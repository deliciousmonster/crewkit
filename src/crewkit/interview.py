"""An interview as data: a YAML file of questions that a function asks, checks and records, and that calls a model
only where a question says to.

    interview: crew                       its name
    questions:
      - id: purpose                       unique in the interview
        fills: purpose                    the dotted path in the output document its answer goes to
        type: text                        text, choice, multi, bool, number, cron, path, list or yaml
        ask: What should the crew do?     the question; {a.b} interpolates an earlier answer
        why: It opens the crew's skill.   what the answer is for
        needs: [name]                     questions answered first
        when: {set: connections}          ask only when true: set, unset, equals, all, any, or a function
        options: [..]                     the choices (choice, multi), each a value or {value, label, description}
        default: ..                       the recommended answer, offered first
        answer: ..                        produce the answer instead of asking
        check: {fn: crew_name}            a function returning the problems with an answer
        confirm: true                     show a produced answer: accept it, edit it, or redo it with a note
        optional: true                    a text question a blank answer settles (it writes nothing)
        inputs: [resume.md]               files an inference may read, relative to the output's folder

Any of `options`, `default` and `answer` is a literal, a registered function (`{fn: name, args: {..}}`, or
`{fn: "module:function"}` for one a crew supplies) or an inference (`{infer: <model ref>, prompt: <text or a file
beside the interview>}`). An inference is one call with no tools (crewkit.models.run), billed as `crewkit setup`
recorded, and sees only the question, the answers so far and the declared inputs. Its reply must parse as the
question's type and pass its check; it is retried once with the problems in its prompt, then asked as an ordinary
question with the failed draft as its default.

The record of an interview is `<out stem>.answers.yaml` beside its output: each answer with where it came from
(answered, default, derived, inferred, inferred+edited, agent) and, for an inference, the model and a hash of its
prompt. The output is rebuilt from the record on every write, so the same answers give the same bytes, and a lost
session resumes where it stopped. A `seed` document (an earlier output, or a spec read from an existing crew) fills
what it holds, and those questions are skipped.

Three channels drive the same engine: `run` (a terminal), `next` and `answer` (JSON, for an agent to relay each
question to the owner), and the console. With `agent=True` an inference is handed to the caller as a draft request
instead of calling a model, and the same check gates what comes back.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

import yaml

TYPES = ("text", "choice", "multi", "bool", "number", "cron", "path", "list", "yaml")
PARAMS = {"id", "fills", "type", "ask", "why", "needs", "when", "options", "default", "answer", "check", "confirm",
          "inputs", "other", "optional"}
CRON = re.compile(r"^\S+ \S+ \S+ \S+ \S+$")
ID = re.compile(r"^[a-z][a-z0-9_.-]*$")
SLOT = re.compile(r"\{([a-z_][a-z0-9_.]*)\}")
FENCE = re.compile(r"^```[a-z]*\n(.*?)\n?```\s*$", re.S)
HERE = Path(__file__).parent / "interviews"
UNSET = object()

Infer = Callable[[str, str], str]  # (model ref, prompt) -> reply
FUNCTIONS: dict[str, Callable[..., Any]] = {}


class InterviewError(Exception):
    pass


def function(name: str):
    """Register a function an interview can name as {fn: name}. It is called as f(ctx, **args)."""
    def wrap(f):
        FUNCTIONS[name] = f
        return f
    return wrap


# ---- paths in a document ---------------------------------------------------------------------------------------------

def get(doc: Any, path: str, default: Any = None) -> Any:
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def put(doc: dict, path: str, value: Any) -> None:
    *head, last = path.split(".")
    cur = doc
    for part in head:
        if not isinstance(cur.get(part), dict):
            cur[part] = {}
        cur = cur[part]
    cur[last] = value


def is_set(value: Any) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def show(value: Any) -> str:
    if isinstance(value, str):
        return value
    return yaml.safe_dump(value, sort_keys=False, allow_unicode=True, width=120).strip()


def interpolate(text: str, doc: dict) -> str:
    return SLOT.sub(lambda m: show(get(doc, m.group(1), m.group(0))), text)


# ---- loading and checking an interview -------------------------------------------------------------------------------

def find(name: str | Path, roots: list[Path] | None = None) -> Path:
    """An interview by path, or by name in `roots` and crewkit's own interviews/ folder."""
    p = Path(name).expanduser()
    if p.suffix in (".yaml", ".yml") and p.exists():
        return p.resolve()
    for root in [*(roots or []), HERE]:
        for cand in (root / f"{name}.yaml", root / "interviews" / f"{name}.yaml"):
            if cand.exists():
                return cand.resolve()
    raise InterviewError(f"no interview `{name}` (looked in {', '.join(str(r) for r in [*(roots or []), HERE])})")


def load(path: Path) -> dict:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise InterviewError(f"{path}: an interview is a mapping with `questions:`, a list")
    return data


def _value_form(found: list[str], where: str, value: Any) -> None:
    if isinstance(value, dict) and ("fn" in value or "infer" in value):
        if "fn" in value and not isinstance(value["fn"], str):
            found.append(f"{where}.fn: a function's name")
        if "infer" in value and not isinstance(value.get("prompt"), str):
            found.append(f"{where}: an inference needs `prompt`")


def check(spec: dict, base: Path | None = None) -> list[str]:
    """Every way the interview is malformed, as `where: why`; empty when it can run."""
    found: list[str] = []
    ids: list[str] = []
    for i, q in enumerate(spec.get("questions") or []):
        where = f"questions[{i}]"
        if not isinstance(q, dict):
            found.append(f"{where}: a mapping")
            continue
        qid = q.get("id")
        if not isinstance(qid, str) or not ID.match(qid):
            found.append(f"{where}.id: lowercase letters, digits, _ . -")
            continue
        where = qid
        if qid in ids:
            found.append(f"{qid}: id used twice")
        ids.append(qid)
        found += [f"{qid}.{k}: not a question parameter" for k in q if k not in PARAMS]
        if not isinstance(q.get("fills"), str):
            found.append(f"{qid}.fills: the path its answer goes to")
        if q.get("type", "text") not in TYPES:
            found.append(f"{qid}.type: one of {', '.join(TYPES)}")
        if "answer" not in q and not q.get("ask"):
            found.append(f"{qid}: needs `ask`, or `answer` to produce it")
        if q.get("type") in ("choice",) and "options" not in q:
            found.append(f"{qid}: a choice needs `options`")
        for k in ("options", "default", "answer", "check", "when"):
            if k in q:
                _value_form(found, f"{qid}.{k}", q[k])
        for k in ("options", "default", "answer"):
            v = q.get(k)
            if isinstance(v, dict) and isinstance(v.get("fn"), str) and ":" not in v["fn"] and v["fn"] not in FUNCTIONS:
                found.append(f"{qid}.{k}: no function `{v['fn']}`")
            if isinstance(v, dict) and "infer" in v and base is not None:
                prompt = v.get("prompt") or ""
                if prompt.endswith(".md") and not (base / prompt).exists():
                    found.append(f"{qid}.{k}: no prompt file {prompt}")
        for need in q.get("needs") or []:
            if need not in ids:
                found.append(f"{qid}.needs: `{need}` is not an earlier question")
    return found


# ---- answers ---------------------------------------------------------------------------------------------------------

def options_of(raw: Any) -> list[dict]:
    out = []
    for o in raw or []:
        if isinstance(o, dict) and "value" in o:
            out.append({"value": o["value"], "label": str(o.get("label") or show(o["value"])),
                        **({"description": o["description"]} if o.get("description") else {})})
        else:
            out.append({"value": o, "label": show(o)})
    return out


def strip_fence(text: str) -> str:
    text = text.strip()
    m = FENCE.match(text)
    return m.group(1).strip() if m else text


def parse(q: dict, raw: Any, options: list[dict] | None = None) -> tuple[Any, list[str]]:
    """The answer as the question's type, and what's wrong with it."""
    kind = q.get("type", "text")
    values = [o["value"] for o in options or []]
    other = bool(q.get("other"))
    if isinstance(raw, str):
        raw = strip_fence(raw)
    if kind == "text":
        text = raw if isinstance(raw, str) else ("" if raw is None else show(raw))
        if not text.strip() and q.get("optional"):
            return "", []
        return (text.strip(), []) if text.strip() else (None, ["an answer is needed"])
    if kind == "path":
        text = str(raw or "").strip()
        return (text, []) if text else (None, ["a path is needed"])
    if kind == "choice":
        if isinstance(raw, str) and raw not in values:
            loaded = yaml.safe_load(raw) if raw else None
            raw = loaded if loaded in values else raw
        if raw in values or (other and is_set(raw)):
            return raw, []
        return None, [f"one of: {', '.join(show(v) for v in values)}"]
    if kind in ("multi", "list"):
        if isinstance(raw, str):
            loaded = yaml.safe_load(raw) if raw.strip() else []
            raw = loaded if isinstance(loaded, list) else [s.strip() for s in raw.split(",") if s.strip()]
        if raw is None:
            raw = []
        if not isinstance(raw, list):
            return None, ["a list"]
        if kind == "multi" and options is not None and not other:
            bad = [v for v in raw if v not in values]
            if bad:
                return None, [f"not an option: {', '.join(show(b) for b in bad)}"]
        return raw, []
    if kind == "bool":
        if isinstance(raw, bool):
            return raw, []
        text = str(raw).strip().lower()
        if text in ("y", "yes", "true", "1"):
            return True, []
        if text in ("n", "no", "false", "0"):
            return False, []
        return None, ["yes or no"]
    if kind == "number":
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return raw, []
        try:
            text = str(raw).strip()
            return (int(text) if re.fullmatch(r"-?\d+", text) else float(text)), []
        except ValueError:
            return None, ["a number"]
    if kind == "cron":
        text = str(raw or "").strip()
        return (text, []) if CRON.match(text) else (None, ["five fields: minute hour day month weekday"])
    if kind == "yaml":
        if isinstance(raw, str):
            try:
                raw = yaml.safe_load(raw)
            except yaml.YAMLError as e:
                return None, [f"not YAML: {e}"]
        return (raw, []) if raw is not None else (None, ["an answer is needed"])
    return None, [f"unknown type {kind}"]


# ---- the engine ------------------------------------------------------------------------------------------------------

@dataclass
class Ctx:
    """What a function or an inference sees."""
    doc: dict
    question: dict
    interview: "Interview"
    args: dict = field(default_factory=dict)
    value: Any = None  # the answer a check is judging

    @property
    def folder(self) -> Path:
        return self.interview.out.parent


def model_infer(ref: str, prompt: str) -> str:
    from crewkit import crewspec, models

    return models.run(models.resolve(crewspec.models_config({}), ref), prompt)


class Replay:
    """Inference replies kept by the hash of their prompt: replayed when present, recorded through `infer` when not
    (or refused, with `strict`). The same interview, answers and replies then give the same output."""

    def __init__(self, path: Path, infer: Infer | None = None, strict: bool = False):
        self.path, self.infer, self.strict = Path(path), infer, strict
        self.replies: dict = (yaml.safe_load(self.path.read_text()) or {}) if self.path.exists() else {}

    def __call__(self, ref: str, prompt: str) -> str:
        key = sha(prompt)
        if key in self.replies:
            return self.replies[key]["reply"]
        if self.strict or self.infer is None:
            raise InterviewError(f"no recorded reply for prompt {key} ({ref})")
        reply = self.infer(ref, prompt)
        self.keep(prompt, ref, reply)
        return reply

    def keep(self, prompt: str, ref: str, reply: str) -> None:
        """Record `reply` as the answer to `prompt`, whoever wrote it (a model, or the agent relaying a draft)."""
        self.replies[sha(prompt)] = {"model": ref, "reply": reply}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(yaml.safe_dump(self.replies, sort_keys=True, allow_unicode=True))


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class Interview:
    def __init__(self, path: Path, out: Path, *, seed: dict | None = None, infer: Infer | None = None,
                 agent: bool = False, today: str | None = None):
        self.path, self.out = Path(path).resolve(), Path(out).resolve()
        self.spec = load(self.path)
        problems = check(self.spec, self.path.parent)
        if problems:
            raise InterviewError(f"{self.path}: " + "; ".join(problems))
        self.questions: list[dict] = self.spec["questions"]
        self.by_id = {q["id"]: q for q in self.questions}
        self.infer, self.agent = infer or model_infer, agent
        self.today = today or date.today().isoformat()
        self.record_path = self.out.with_name(self.out.name.split(".")[0] + ".answers.yaml")
        rec = yaml.safe_load(self.record_path.read_text()) if self.record_path.exists() else None
        self.record: dict = rec or {"interview": self.spec.get("interview") or self.path.stem, "seed": seed or {},
                                    "answers": {}, "pending": {}}
        if seed is not None and rec is not None:
            self.record["seed"] = seed
        self.record.setdefault("answers", {})
        self.record.setdefault("pending", {})

    # the document the answers make
    def doc(self) -> dict:
        doc = copy.deepcopy(self.record.get("seed") or {})
        for q in self.questions:
            a = self.record["answers"].get(q["id"])
            if a is not None and "value" in a:
                put(doc, q["fills"], copy.deepcopy(a["value"]))
        return doc

    def write(self) -> None:
        self.out.parent.mkdir(parents=True, exist_ok=True)
        _atomic(self.out, yaml.safe_dump(self.doc(), sort_keys=False, allow_unicode=True, width=120))
        _atomic(self.record_path, yaml.safe_dump(self.record, sort_keys=False, allow_unicode=True, width=120))

    # values: literal, function or inference
    def resolve(self, q: dict, value: Any, doc: dict, note: str = "") -> tuple[Any, dict]:
        """(value, provenance) of one parameter."""
        if isinstance(value, dict) and "fn" in value:
            return self.call(value, q, doc), {"source": "derived", "fn": value["fn"]}
        if isinstance(value, dict) and "infer" in value:
            prompt = self.prompt(q, value, doc, note)
            replayed = isinstance(self.infer, Replay) and sha(prompt) in self.infer.replies
            if self.agent and not replayed:  # an agent drafts it, unless the reply to this very prompt is on record
                raise NeedsAgent(prompt, str(value["infer"]))
            return self.infer(str(value["infer"]), prompt), {"source": "inferred", "model": str(value["infer"]),
                                                            "prompt": sha(prompt)}
        if isinstance(value, str):
            return interpolate(value, doc), {"source": "default"}
        return copy.deepcopy(value), {"source": "default"}

    def call(self, value: dict, q: dict, doc: dict, answer: Any = None) -> Any:
        name = value["fn"]
        if name in FUNCTIONS:
            f = FUNCTIONS[name]
        elif ":" in name:
            mod, _, attr = name.partition(":")
            f = getattr(importlib.import_module(mod), attr)
        else:
            raise InterviewError(f"{q['id']}: no function `{name}`")
        args = dict(value.get("args") or {})
        return f(Ctx(doc, q, self, args, answer), **args)

    def prompt(self, q: dict, value: dict, doc: dict, note: str = "") -> str:
        text = value["prompt"]
        file = self.path.parent / text
        if text.endswith(".md") and file.exists():
            text = file.read_text(encoding="utf-8")
        parts = [interpolate(text, doc).strip()]
        for name in [*(q.get("inputs") or []), *(value.get("inputs") or [])]:
            if isinstance(name, dict) and "fn" in name:  # a function's text: what's on this machine, a catalog
                body, name = show(self.call(name, q, doc)), name.get("title") or name["fn"]
            else:
                p = (self.out.parent / interpolate(str(name), doc)).resolve()
                body = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else "(missing)"
            parts.append(f"## Input: {name}\n\n{body.strip()}")
        parts.append("## Answers so far\n\n" + (show(doc) if doc else "(none)"))
        kind = q.get("type", "text")
        parts.append(f"## Reply\n\nReply with the value for `{q['fills']}` alone, as {kind}"
                     + (" (YAML)" if kind in ("yaml", "multi", "list") else "") + ", with no prose around it.")
        if note:
            parts.append(f"## Correction\n\n{note}")
        return "\n\n".join(parts) + "\n"

    def problems(self, q: dict, value: Any, doc: dict) -> list[str]:
        c = q.get("check")
        if not c:
            return []
        if not isinstance(c, dict) or "fn" not in c:
            raise InterviewError(f"{q['id']}.check: a function, {{fn: name}}")
        out = self.call(c, q, doc, value)
        return [out] if isinstance(out, str) else list(out or [])

    def when(self, cond: Any, doc: dict, q: dict) -> bool:
        if cond is None:
            return True
        if isinstance(cond, dict):
            if "fn" in cond:
                return bool(self.call(cond, q, doc))
            if "set" in cond:
                return is_set(get(doc, cond["set"]))
            if "unset" in cond:
                return not is_set(get(doc, cond["unset"]))
            if "equals" in cond:
                path, want = cond["equals"]
                return get(doc, path) == want
            if "all" in cond:
                return all(self.when(c, doc, q) for c in cond["all"])
            if "any" in cond:
                return any(self.when(c, doc, q) for c in cond["any"])
        raise InterviewError(f"{q['id']}.when: set, unset, equals, all, any or fn")

    # the loop
    def open(self) -> list[dict]:
        """The questions still to settle, in order, without producing anything."""
        doc = self.doc()
        return [q for q in self.questions if q["id"] not in self.record["answers"]
                and not is_set(get(doc, q["fills"])) and self.when(q.get("when"), doc, q)]

    def step(self) -> dict | None:
        """Settle every question that needs no one, and return the next that does, or None when all are done."""
        while True:
            doc = self.doc()
            q = next((q for q in self.questions if q["id"] not in self.record["answers"]
                      and not is_set(get(doc, q["fills"])) and self.when(q.get("when"), doc, q)), None)
            if q is None:
                self.record["pending"] = {}
                self.write()
                return None
            pend = self.record["pending"].get(q["id"])
            if pend is None:
                try:
                    pend = self.prepare(q, doc)
                except NeedsAgent as need:
                    return self.view(q, {"prompt": need.prompt, "model": need.model, "agent": True})
                self.record["pending"][q["id"]] = pend
                self.write()
            if pend.get("auto"):
                self.settle(q, pend["draft"], pend["prov"])
                continue
            return self.view(q, pend)

    def prepare(self, q: dict, doc: dict) -> dict:
        """What the owner is shown for `q`: its options, default, and a produced draft if it has `answer`."""
        pend: dict = {}
        if "options" in q:
            opts, _ = self.resolve(q, q["options"], doc)
            pend["options"] = options_of(opts if isinstance(opts, list) else [])
        if "answer" in q:
            draft, prov, errors = self.produce(q, doc, pend.get("options"))
            if not errors and not q.get("confirm"):
                return {"auto": True, "draft": draft, "prov": prov}
            pend |= {"draft": draft, "prov": prov}
            if errors:
                pend["errors"] = errors
                pend["default"] = draft
            return pend
        if "default" in q:
            try:
                d, prov = self.resolve(q, q["default"], doc)
            except NeedsAgent as need:  # the agent proposes it: the prompt goes out beside the question
                pend["default_prompt"], pend["default_model"] = need.prompt, need.model
                return pend
            if prov["source"] == "inferred":
                d, errs = parse(q, d, pend.get("options"))
                if errs:
                    d = None
            if d is not None:
                pend["default"] = d
                pend["default_prov"] = prov
        return pend

    def produce(self, q: dict, doc: dict, options: list[dict] | None, note: str = "") -> tuple[Any, dict, list[str]]:
        raw, prov = self.resolve(q, q["answer"], doc, note)
        value, errors = parse(q, raw, options)
        if not errors:
            errors = self.problems(q, value, doc)
        if errors and prov["source"] == "inferred":
            retry = (note + "\n\n" if note else "") + "Your last reply had these problems; fix them:\n" + \
                "\n".join(f"- {e}" for e in errors) + f"\n\nYour last reply:\n\n{show(raw)}"
            raw, prov = self.resolve(q, q["answer"], doc, retry)
            value, errors = parse(q, raw, options)
            if not errors:
                errors = self.problems(q, value, doc)
            prov["retried"] = True
        return (value if value is not None else raw), prov, errors

    def view(self, q: dict, pend: dict) -> dict:
        doc = self.doc()
        total = len([x for x in self.questions if self.when(x.get("when"), doc, x)])
        done = len(self.record["answers"])
        out: dict = {"id": q["id"], "type": q.get("type", "text"), "fills": q["fills"],
                     "ask": interpolate(q.get("ask") or f"Confirm {q['fills']}", doc),
                     "progress": f"{done + 1} of {max(total, done + 1)}"}
        if q.get("why"):
            out["why"] = interpolate(q["why"], doc)
        for k in ("options", "default", "draft", "errors", "prompt", "model", "default_prompt", "default_model"):
            if k in pend:
                out[k] = pend[k]
        if pend.get("agent"):
            out["kind"] = "draft"
        elif "draft" in pend and not pend.get("errors"):
            out["kind"] = "confirm"
        else:
            out["kind"] = "ask"
        return out

    def settle(self, q: dict, value: Any, prov: dict) -> None:
        self.record["answers"][q["id"]] = {"value": value, **prov, "at": self.today}
        self.record["pending"].pop(q["id"], None)
        self.write()

    def current(self) -> dict | None:
        return self.step()

    def answer(self, qid: str, value: Any = UNSET, *, accept: bool = False, redo: str | None = None) -> dict:
        """Answer the question `qid`: a value, accept its draft, or redo the draft with a note. Returns
        {"errors": [...]} without writing anything, or {"next": the next question or None}."""
        view = self.step()
        if view is None:
            return {"errors": ["the interview is done"]}
        if view["id"] != qid:
            return {"errors": [f"the open question is `{view['id']}`, not `{qid}`"]}
        q, doc = self.by_id[qid], self.doc()
        pend = self.record["pending"].get(qid, {})
        if redo is not None:
            if "answer" not in q:
                return {"errors": [f"`{qid}` has no produced answer to redo"]}
            draft, prov, errors = self.produce(q, doc, pend.get("options"), note=redo)
            self.record["pending"][qid] = {**pend, "draft": draft, "prov": prov,
                                           **({"errors": errors, "default": draft} if errors else {})}
            if not errors:
                self.record["pending"][qid].pop("errors", None)
            self.write()
            return {"next": self.step()}
        if accept:
            if "draft" not in pend or pend.get("errors"):
                return {"errors": [f"`{qid}` has no draft that passed its check; answer it"]}
            self.settle(q, pend["draft"], pend["prov"])
            return {"next": self.step()}
        if value is UNSET:
            if "default" not in pend:
                return {"errors": [f"`{qid}` has no default; give an answer"]}
            value = pend["default"]
            prov = dict(pend.get("default_prov") or {"source": "default"})
        else:
            prov = {"source": "answered"}
        parsed, errors = parse(q, value, pend.get("options"))
        if not errors:
            errors = self.problems(q, parsed, doc)
        if errors:
            return {"errors": errors}
        if view.get("kind") == "draft":
            prov = {"source": "agent", "model": view.get("model"), "prompt": sha(view.get("prompt") or "")}
            if isinstance(self.infer, Replay):  # kept as the reply to that prompt, so a rerun replays it
                self.infer.keep(view.get("prompt") or "", str(view.get("model")),
                                value if isinstance(value, str) else yaml.safe_dump(parsed, sort_keys=False, allow_unicode=True))
            if q.get("confirm"):
                self.record["pending"][qid] = {**pend, "draft": parsed, "prov": prov}
                self.write()
                return {"next": self.step()}
        elif "draft" in pend:
            prov = {**pend["prov"], "source": "inferred+edited"} if parsed != pend["draft"] else pend["prov"]
        elif "default" in pend and parsed == pend["default"] and prov["source"] == "answered":
            prov = dict(pend.get("default_prov") or {"source": "default"})
        self.settle(q, parsed, prov)
        return {"next": self.step()}


class NeedsAgent(Exception):
    def __init__(self, prompt: str, model: str):
        super().__init__(model)
        self.prompt, self.model = prompt, model


def _atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ---- the terminal channel --------------------------------------------------------------------------------------------

def run(iv: Interview, read: Callable[[str], str] = input, say: Callable[[str], None] = print) -> int:
    view = iv.step()
    while view is not None:
        say(f"\n[{view['progress']}] {view['ask']}")
        if view.get("why"):
            say(f"  ({view['why']})")
        for e in view.get("errors") or []:
            say(f"  problem: {e}")
        opts = view.get("options") or []
        for i, o in enumerate(opts, 1):
            mark = " (Recommended)" if "default" in view and o["value"] == view["default"] else ""
            say(f"  {i}. {o['label']}{mark}" + (f": {o['description']}" if o.get("description") else ""))
        if view["kind"] == "confirm":
            say("  draft:\n" + "\n".join("    " + line for line in show(view["draft"]).splitlines()))
            got = read("  accept, edit (paste a new value, end with a blank line), or redo <note>? [a] ").strip()
            if got in ("", "a", "accept"):
                result = iv.answer(view["id"], accept=True)
            elif got.startswith("redo"):
                result = iv.answer(view["id"], redo=got[4:].strip() or "try again")
            else:
                result = iv.answer(view["id"], _more(got, read) if view["type"] == "yaml" else got)
        else:
            hint = f" [{show(view['default'])}]" if "default" in view and not opts else ""
            got = read(f"  >{hint} ").strip()
            if view["type"] == "yaml" and got:
                got = _more(got, read)
            if not got:
                result = iv.answer(view["id"])
            elif opts and view["type"] == "choice" and got.isdigit() and 0 < int(got) <= len(opts):
                result = iv.answer(view["id"], opts[int(got) - 1]["value"])
            elif opts and view["type"] == "multi" and re.fullmatch(r"[\d ,]+", got):
                picks = [opts[int(n) - 1]["value"] for n in re.findall(r"\d+", got) if 0 < int(n) <= len(opts)]
                result = iv.answer(view["id"], picks)
            else:
                result = iv.answer(view["id"], got)
        for e in result.get("errors") or []:
            say(f"  problem: {e}")
        view = result["next"] if "next" in result else iv.step()
    say(f"\ndone: {iv.out}")
    return 0


def _more(first: str, read: Callable[[str], str]) -> str:
    lines = [first]
    while True:
        line = read("  ")
        if not line.strip():
            return "\n".join(lines)
        lines.append(line)


# ---- the command -----------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit interview",
                                 description="Run an interview: ask, check and record answers into a document.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("run", "next", "answer", "status", "check"):
        p = sub.add_parser(cmd)
        p.add_argument("interview", help="a name (crewkit's interviews/) or a path")
        if cmd == "check":
            continue
        p.add_argument("--out", type=Path, required=True, help="the document the answers fill")
        p.add_argument("--seed", type=Path, help="a document whose values are taken as given")
        p.add_argument("--replies", type=Path, help="recorded inference replies: replayed, and new ones recorded")
        p.add_argument("--agent", action="store_true", help="hand inferences to the caller instead of a model")
        if cmd == "answer":
            p.add_argument("id")
            p.add_argument("value", nargs="?", help="the answer; - reads it from stdin; omit to take the default")
            p.add_argument("--accept", action="store_true", help="accept the draft")
            p.add_argument("--redo", help="produce the draft again, with this note")
    a = ap.parse_args(argv)
    try:
        path = find(a.interview)
        if a.cmd == "check":
            problems = check(load(path), path.parent)
            print("\n".join(problems) or f"{path.name}: {len(load(path)['questions'])} questions, no problems")
            return 1 if problems else 0
        seed = yaml.safe_load(a.seed.read_text()) if a.seed else None
        infer: Infer = Replay(a.replies, model_infer) if a.replies else model_infer
        iv = Interview(path, a.out, seed=seed, infer=infer, agent=a.agent)
        if a.cmd == "run":
            return run(iv)
        if a.cmd == "status":
            print(json.dumps({"answered": list(iv.record["answers"]), "open": [q["id"] for q in iv.open()],
                              "out": str(iv.out)}, indent=2))
            return 0
        if a.cmd == "next":
            view = iv.step()
            print(json.dumps(view if view else {"done": True, "out": str(iv.out)}, indent=2, default=str))
            return 0
        value: Any = UNSET if a.value is None else (sys.stdin.read() if a.value == "-" else a.value)
        result = iv.answer(a.id, value, accept=a.accept, redo=a.redo)
        if "errors" in result:
            print(json.dumps(result, indent=2))
            return 1
        print(json.dumps(result["next"] or {"done": True, "out": str(iv.out)}, indent=2, default=str))
        return 0
    except (InterviewError, OSError, yaml.YAMLError, RuntimeError) as e:
        print(f"crewkit interview: {e}", file=sys.stderr)
        return 2


from crewkit import interview_functions as _builtins  # noqa: E402,F401  registers crewkit's own functions

if __name__ == "__main__":
    sys.exit(main())
