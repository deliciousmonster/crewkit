"""What a crew still wants to know from its owner, kept beside what each answer would fill, in a workspace YAML store.

    <crew> questions [--ws <path>] list                       the questions as JSON for the console: {"questions": [...]}
    <crew> questions ask --about A --question Q [--why W] [--by ROLE]
                                                              add an open question; prints its id
    <crew> questions answer <id> [--state answered|deferred] [--by owner] [--words TEXT]
                                                              the owner's words, verbatim (stdin unless --words)
    <crew> questions file <id> --facts ID[,ID...]             once the answer is written as facts: append the question,
                                                              the answer and those ids to <archive>/<today>.md, and take
                                                              it out of the store
    <crew> questions withdraw <id> [--why TEXT]               no longer needed: archived as withdrawn, taken out

The layout's `questions:` block names the store and what a question may be about:

    questions:
      store: facts                        a layout path name (or a path): the YAML file holding `questions:`
      archive: interviews                 a layout path name: the folder of dated archives
      places: {person: About you, ...}    what an answer may fill, with the label the console shows
      fields: [person]                    places an answer may name a field of (`person.email`)
      items: {list: roles, label: company, facts: facts}
                                          a list in the store whose entries' ids are places too; `file` names facts
                                          from their `facts` lists

A question is never read by anything that writes for the owner; only what it is filed as is. This module rewrites
the store's `questions:` block alone and reads the file back, so every comment and key around it stays as it was.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

STATES = ("open", "answered", "deferred")
HEADER = ("# What the crew still wants to know from you, beside what each answer would fill. Nothing the crew writes for\n"
          "# you reads these; an answer counts once the crew files it, and the question moves to the archive.\n")
# The block runs from `questions:` through its indented and blank lines; a comment at column 0 belongs to the next key.
BLOCK = re.compile(r"(?m)^questions:.*\n(?:(?:[ \t].*|[ \t]*)\n)*")
QID = re.compile(r"\bq-(\d+)\b")


class Refused(Exception):
    """A change the store doesn't allow; nothing was written."""


@dataclass
class Store:
    path: Path  # the YAML file
    archive: Path  # the folder of dated archives
    places: dict[str, str] = field(default_factory=dict)
    fields: list[str] = field(default_factory=list)
    items: dict = field(default_factory=dict)
    header: str = HEADER

    @classmethod
    def of(cls, ws: Path, layout: dict) -> "Store":
        cfg = layout.get("questions") or {}
        paths = layout.get("paths") or {}
        if not cfg.get("store"):
            raise Refused("the crew's layout names no questions store (layout questions.store)")
        at = lambda name: Path(ws) / str(paths.get(name, name))
        return cls(at(str(cfg["store"])), at(str(cfg.get("archive") or "interviews")), dict(cfg.get("places") or {}),
                   list(cfg.get("fields") or []), dict(cfg.get("items") or {}), str(cfg.get("header") or HEADER))

    # reading and writing the block
    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def load(self) -> tuple[dict, list]:
        doc = yaml.safe_load(self.text()) or {}
        qs = doc.get("questions") or []
        if not isinstance(qs, list) or not all(isinstance(q, dict) for q in qs):
            raise Refused(f"{self.path.name}: `questions:` is not a list of questions")
        return doc, qs

    @staticmethod
    def dump(qs: list) -> str:
        if not qs:
            return "questions: []\n"
        body = yaml.safe_dump(qs, sort_keys=False, allow_unicode=True, width=110, default_flow_style=False)
        return "questions:\n" + "".join(f"  {line}\n" if line else "\n" for line in body.rstrip("\n").split("\n"))

    def save(self, qs: list) -> None:
        before = self.text()
        block = self.dump(qs)
        m = BLOCK.search(before)
        if m:
            after = before[:m.start()] + block + ("\n" if m.end() < len(before) else "") + before[m.end():]
        else:
            after = before.rstrip("\n") + "\n\n" + self.header + block
        try:
            parsed, old = yaml.safe_load(after) or {}, yaml.safe_load(before) or {}
        except yaml.YAMLError as e:
            raise Refused(f"{self.path.name} would not parse after the change ({e}); nothing written")
        rest = lambda d: {k: v for k, v in d.items() if k != "questions"}
        if (parsed.get("questions") or []) != qs or rest(parsed) != rest(old):
            raise Refused(f"{self.path.name} would change outside `questions:`; nothing written")
        self.path.write_text(after, encoding="utf-8")

    # where a question points
    def entries(self, doc: dict) -> dict[str, dict]:
        if not self.items.get("list"):
            return {}
        return {str(e.get("id")): e for e in doc.get(self.items["list"]) or [] if isinstance(e, dict) and e.get("id")}

    def place(self, doc: dict, about: str) -> str:
        """The label a question's `about` shows under; Refused when it names nothing."""
        entries = self.entries(doc)
        if about in entries:
            return str(entries[about].get(self.items.get("label") or "id") or about)
        head = about.split(".", 1)[0]
        if head in self.places and (head in self.fields or "." not in about):
            return self.places[head]
        kinds = ", ".join(self.places) + (f" ({', '.join(f'{f}.<field>' for f in self.fields)} too)" if self.fields else "")
        raise Refused(f"`{about}` is not " + (f"an id in `{self.items['list']}` nor " if self.items.get("list") else "")
                      + f"one of {kinds}")

    def known_facts(self, doc: dict) -> set[str]:
        key = self.items.get("facts")
        return {str(f.get("id")) for e in self.entries(doc).values() for f in (e.get(key) or [] if key else [])
                if isinstance(f, dict)}

    def next_id(self, qs: list) -> str:
        seen = [int(m.group(1)) for q in qs for m in [QID.fullmatch(str(q.get("id", "")))] if m]
        for f in self.archive.glob("*.md") if self.archive.is_dir() else []:
            seen += [int(n) for n in QID.findall(f.read_text(errors="ignore"))]
        return f"q-{max(seen, default=0) + 1:03d}"


def _find(qs: list, qid: str) -> dict:
    q = next((q for q in qs if q.get("id") == qid), None)
    if q is None:
        raise Refused(f"no question {qid}")
    return q


def _stamp(by: str, today: date | None) -> str:
    return f"{(today or date.today()).isoformat()} ({by})"


def ask(store: Store, about: str, question: str, why: str = "", by: str = "lead", today: date | None = None) -> str:
    doc, qs = store.load()
    store.place(doc, about)
    if not question.strip():
        raise Refused("a question needs its text")
    if any(q.get("question", "").strip() == question.strip() and q.get("about") == about for q in qs):
        raise Refused("that is already asked")
    qid = store.next_id(qs)
    entry = {"id": qid, "about": about, "asked": _stamp(by, today), "question": question.strip()}
    if why.strip():
        entry["why"] = why.strip()
    entry["state"] = "open"
    store.save([*qs, entry])
    return qid


def answer(store: Store, qid: str, words: str, state: str = "answered", by: str = "owner",
           today: date | None = None) -> dict:
    if state not in ("answered", "deferred"):
        raise Refused(f"state is answered or deferred, not {state}")
    words = words.strip()
    if state == "answered" and not words:
        raise Refused("an answer needs the owner's words")
    _, qs = store.load()
    q = _find(qs, qid)
    if words:
        q["answer"] = words
    if state == "answered":
        q["answered"] = _stamp(by, today)
    q["state"] = state
    store.save(qs)
    return q


def _archive(store: Store, q: dict, last: str, today: date | None) -> Path:
    day = (today or date.today()).isoformat()
    path = store.archive / f"{day}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"## {q['id']} {q.get('about', '')}", f"- Asked: {q.get('asked', '')}", f"- Question: {q.get('question', '')}"]
    if q.get("why"):
        lines.append(f"- Why: {q['why']}")
    if q.get("answer"):
        lines += [f"- Answer: \"{q['answer']}\"", f"- Answered: {q.get('answered', '')}"]
    lines.append(last)
    head = "" if path.is_file() else (f"# Interview, {day}\n\nQuestions filed from {store.path.name}: each one, "
                                      "the owner's words, and what they became.\n")
    with path.open("a", encoding="utf-8") as f:
        f.write(head + "\n" + "\n".join(lines) + "\n")
    return path


def file(store: Store, qid: str, fact_ids: list[str], today: date | None = None) -> Path:
    doc, qs = store.load()
    q = _find(qs, qid)
    if q.get("state") != "answered":
        raise Refused(f"{qid} has no answer to file")
    unknown = [i for i in fact_ids if i not in store.known_facts(doc)]
    if not fact_ids or unknown:
        raise Refused(f"file names the facts the answer became; not in the store: {', '.join(unknown)}"
                      if unknown else "file names the facts the answer became (--facts)")
    path = _archive(store, q, f"- Filed: {(today or date.today()).isoformat()} as {', '.join(fact_ids)}", today)
    store.save([x for x in qs if x is not q])
    return path


def withdraw(store: Store, qid: str, why: str = "", today: date | None = None) -> Path:
    _, qs = store.load()
    q = _find(qs, qid)
    path = _archive(store, q, f"- Withdrawn: {(today or date.today()).isoformat()}" + (f": {why}" if why else ""), today)
    store.save([x for x in qs if x is not q])
    return path


def for_console(store: Store) -> dict:
    """The console's question shape (crewkit.console): topic is where the answer goes, notes say what it adds."""
    doc, qs = store.load()
    out = []
    for q in qs:
        try:
            topic = store.place(doc, str(q.get("about", "")))
        except Refused:
            topic = str(q.get("about", ""))
        answered, _, by = str(q.get("answered", "")).partition(" ")
        out.append({"id": q.get("id"), "topic": topic, "question": q.get("question", ""),
                    "notes": [f"What it adds: {q['why']}"] if q.get("why") else [],
                    "answer": q.get("answer", ""), "answered": answered, "by": by.strip("()"),
                    "state": q.get("state") if q.get("state") in STATES else "open"})
    return {"questions": out}


def main(argv: list[str], store_of, prog: str = "<crew> questions") -> int:
    """The CLI over a store: `store_of(ws_arg)` gives the Store a `--ws` names."""
    ap = argparse.ArgumentParser(prog=prog, description="The questions a crew keeps for its owner.")
    ap.add_argument("--ws", help="the workspace (default: found from the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("questions")  # the name employmentcrew's console used first
    p = sub.add_parser("ask")
    p.add_argument("--about", required=True)
    p.add_argument("--question", required=True)
    p.add_argument("--why", default="")
    p.add_argument("--by", default="lead")
    p = sub.add_parser("answer")
    p.add_argument("id")
    p.add_argument("--state", choices=("answered", "deferred"), default="answered")
    p.add_argument("--by", default="owner")
    p.add_argument("--words")
    p = sub.add_parser("file")
    p.add_argument("id")
    p.add_argument("--facts", required=True, help="the fact ids the answer became, comma separated")
    p = sub.add_parser("withdraw")
    p.add_argument("id")
    p.add_argument("--why", default="")
    for p in sub.choices.values():  # `--ws` after the command word too, as a flow writes it
        p.add_argument("--ws", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        store = store_of(a.ws)
        if a.cmd in ("list", "questions"):
            print(json.dumps(for_console(store)))
        elif a.cmd == "ask":
            print(ask(store, a.about, a.question, a.why, a.by))
        elif a.cmd == "answer":
            words = a.words if a.words is not None else ("" if sys.stdin.isatty() else sys.stdin.read())
            print(f"{a.id}: {answer(store, a.id, words, a.state, a.by)['state']}")
        elif a.cmd == "file":
            print(f"{a.id}: filed in {file(store, a.id, [x.strip() for x in a.facts.split(',') if x.strip()])}")
        else:
            print(f"{a.id}: withdrawn in {withdraw(store, a.id, a.why)}")
    except (Refused, OSError, yaml.YAMLError) as e:
        print(f"questions: {e}", file=sys.stderr)
        return 1
    return 0


def crew_main(argv: list[str], root: Path, prog: str | None = None, word: str | None = None) -> int:
    """`<crew> <word>`: the questions in the store the layout's `questions:` names, and the words its `commands:` add,
    each `function(argv, ws_of) -> int` (employmentcrew's `facts check`)."""
    from crewkit import rebuild

    spec = rebuild.crew_spec(root, prog)
    own = rebuild.commands_of(spec.layout.data.get("questions"))
    words = [a for i, a in enumerate(argv) if not a.startswith("-") and (i == 0 or argv[i - 1] != "--ws")]
    if words[:1] and words[0] in own:
        rest = list(argv)
        rest.remove(words[0])
        return own[words[0]](rest, spec.root_of) or 0
    return main(argv, lambda ws: Store.of(spec.root_of(ws), spec.layout.data), f"{prog or spec.crew} {word or 'questions'}")
