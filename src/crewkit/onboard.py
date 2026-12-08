# Onboarding as an interview: the crew's interviews/onboard.yaml asks what only the owner can say about a new workspace,
# and the answers fill the workspace's starting files through the layout's `onboard:` table, field by field:
#
#   onboard:
#     interview: interviews/onboard.yaml        the interview, in the crew
#     answers: state/onboard.yaml               its output, in the workspace (the record sits beside it)
#     writes:                                   file -> {field in the file: field in the answers}
#       state/workspace.yaml: {vcs.commit: vcs.commit, mail: mail}
#
# `apply` writes each answer into its file's YAML text, keeping every comment, so the same answers on the same
# template give the same bytes. `extract` reads the same fields back out of a workspace, so an existing workspace
# yields the answers that would start it again: extract, then apply to a fresh template, gives the same fields.
import re
from pathlib import Path
from typing import Any

import yaml

KEY = re.compile(r"^(?P<indent> *)(?P<key>[^\s#:][^:#]*?):(?P<rest>.*)$")
UNSET = object()


def get(doc: Any, dotted: str, default: Any = None) -> Any:
    """The value at a dotted path, or `default` (UNSET, to tell a missing field from an empty one)."""
    for part in dotted.split("."):
        if not isinstance(doc, dict) or part not in doc:
            return default
        doc = doc[part]
    return doc


def put(doc: dict, dotted: str, value: Any) -> None:
    """Set the value at a dotted path, making each mapping on the way."""
    *head, last = dotted.split(".")
    for part in head:
        if not isinstance(doc.get(part), dict):
            doc[part] = {}
        doc = doc[part]
    doc[last] = value


def _scalar(value) -> str:
    if value is None:
        return ""
    text = yaml.safe_dump(value, default_flow_style=True, width=10**9, allow_unicode=True).strip()
    return text[:-4].strip() if text.endswith("\n...") or text.endswith(" ...") else text.removesuffix("...").strip()


def _block(value: dict | list, indent: int) -> list[str]:
    text = yaml.safe_dump(value, default_flow_style=False, sort_keys=False, width=10**9, allow_unicode=True)
    return [" " * indent + line for line in text.rstrip("\n").split("\n")]


def _comment(rest: str) -> str:
    """The trailing comment of a value, with the spaces before it: kept when the value is replaced."""
    m = re.search(r"(\s+#.*)$", rest)
    if not m:
        return ""
    before = rest[:m.start()]
    return m.group(1) if before.count('"') % 2 == 0 and before.count("'") % 2 == 0 else ""


def _end(lines: list[str], start: int, indent: int) -> int:
    """The line after the block that the key on `start` opens: up to the next line at `indent` or less (a list's
    `- ` items at `indent` itself still belong to the key above them)."""
    i = start + 1
    while i < len(lines):
        s = lines[i]
        at = len(s) - len(s.lstrip())
        if s.strip() and not s.lstrip().startswith("#") and at <= indent and not (at == indent and s.lstrip().startswith("- ")):
            break
        i += 1
    while i > start + 1 and (not lines[i - 1].strip() or (lines[i - 1].lstrip().startswith("#")
                                                          and len(lines[i - 1]) - len(lines[i - 1].lstrip()) <= indent)):
        i -= 1  # the blank lines and the comments that open the next key stay with it
    return i


def _find(lines: list[str], lo: int, hi: int, indent: int, key: str) -> int | None:
    for i in range(lo, hi):
        m = KEY.match(lines[i])
        if m and len(m["indent"]) == indent and m["key"].strip().strip("'\"") == key:
            return i
    return None


def set_text(text: str, dotted: str | list[str], value) -> str:
    """`text`, a YAML document, with `dotted` set to `value`: the key's line rewritten in place (its trailing comment
    kept), a mapping or a list written as a block under it, a missing key added at the end of its parent's block.
    `dotted` may be a list of keys, for a key that holds a dot itself (a file name)."""
    lines = text.split("\n")
    lo, hi, indent = 0, len(lines), 0
    parts = list(dotted) if isinstance(dotted, list) else dotted.split(".")
    for n, part in enumerate(parts):
        i = _find(lines, lo, hi, indent, part)
        last = n == len(parts) - 1
        if i is None:
            sub = value
            for p in reversed(parts[n + 1:]):
                sub = {p: sub}
            new = _block({part: sub}, indent) if isinstance(sub, (dict, list)) or not last else [
                " " * indent + f"{part}: {_scalar(sub)}".rstrip()]
            at = hi
            while at > lo and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = new
            return "\n".join(lines)
        m = KEY.match(lines[i])
        assert m is not None  # _find matched this line
        if last:
            end = _end(lines, i, indent)
            if isinstance(value, (dict, list)) and value:
                lines[i:end] = [" " * indent + f"{part}:" + _comment(m["rest"]), *_block(value, indent + 2)]
            else:
                body, note = (" " * indent + f"{part}: {_scalar(value)}").rstrip(), _comment(m["rest"]).strip()
                col = lines[i].rfind(note) if note else 0  # the comment keeps its column when the value fits
                lines[i:end] = [body + (" " * max(col - len(body), 2) + note if note else "")]
            return "\n".join(lines)
        if m["rest"].split("#")[0].strip():  # an empty flow mapping (or a scalar) opens as a block
            lines[i] = " " * indent + f"{part}:" + _comment(m["rest"])
        lo, hi, indent = i + 1, _end(lines, i, indent), indent + 2
        hi = max(hi, lo)
    return "\n".join(lines)


def writes(layout: dict) -> dict[str, dict[str, str]]:
    return ((layout.get("onboard") or {}).get("writes")) or {}


PLACE = re.compile(r"\{([\w.]+)\}")
WHOLE = "."  # a `writes` field that stands for the whole file: a text document an answer holds entire


def place(rel: str, answers: dict) -> str | None:
    """A `writes` path with `{dotted}` answers filled in (`reports/{report.slug}.md`); None while one is unset."""
    values = {m: get(answers, m, UNSET) for m in PLACE.findall(rel)}
    if any(v is UNSET or v in (None, "") for v in values.values()):
        return None
    return PLACE.sub(lambda m: str(values[m.group(1)]), rel)


def apply(ws: Path, layout: dict, answers: dict) -> list[str]:
    """Write each answer the table names into its file; the files changed. A field `.` writes the answer as the whole
    file (a text document); a path's `{dotted}` parts are answers too."""
    changed = []
    for pattern, fields in writes(layout).items():
        rel = place(pattern, answers)
        if rel is None:
            continue
        f = Path(ws) / rel
        text = f.read_text() if f.exists() else ""
        new = text
        for field, source in fields.items():
            value = get(answers, source, UNSET)
            if value is UNSET:
                continue
            new = (str(value).rstrip("\n") + "\n") if field == WHOLE else set_text(new, field, value)
        if new != text:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(new)
            changed.append(rel)
    return changed


def extract(ws: Path, layout: dict, template: Path | None = None) -> dict:
    """The answers a workspace holds: each field the table names, read back from its file; unset fields are left out.
    Paths with `{dotted}` parts are read once the answers they name are. A whole-file answer is no answer while the
    file is still the template's copy."""
    answers: dict = {}
    table = writes(layout)
    for pattern in sorted(table, key=lambda r: bool(PLACE.search(r))):
        rel = place(pattern, answers)
        if rel is None or not (Path(ws) / rel).is_file():
            continue
        f = Path(ws) / rel
        text = f.read_text()
        doc = None
        for field, source in table[pattern].items():
            if field == WHOLE:
                same = template is not None and (Path(template) / rel).is_file() and (Path(template) / rel).read_text() == text
                value = text if text.strip() and not same else UNSET
            else:
                doc = (yaml.safe_load(text) or {}) if doc is None else doc
                value = get(doc, field, UNSET)
            if value is not UNSET and value not in (None, "", [], {}):
                put(answers, source, value)
    return answers


def after(ws: Path, layout: dict, answers: dict) -> list[str]:
    """The layout's `onboard.after` functions, run once the answers are written: each `function(ws, answers)` returns
    the lines to print (what it built from them, such as a record built from a file the owner gave). Then the
    `sources` answer, when there is one, is declared in the workspace's knowledge/sources.yaml (crewkit.knowledge)."""
    from crewkit import browser, credentials, knowledge
    from crewkit.layout import based
    from crewkit.rebuild import resolve

    out: list[str] = []
    for ref in (layout.get("onboard") or {}).get("after") or []:
        out += list(resolve(str(ref))(Path(ws), answers) or [])
    paths = based(layout)["paths"]
    from crewkit.workspace import vcs_onboarded

    return out + vcs_onboarded(Path(ws), answers, Path(ws) / paths["settings"]) + \
        browser.onboarded(Path(ws), answers, Path(ws) / paths["settings"]) + \
        credentials.onboarded(Path(ws), answers, Path(ws) / paths["settings"]) + \
        knowledge.onboarded(Path(ws), answers, Path(ws) / paths["knowledge"])


# ---- growing a crew's onboarding: `crewkit onboard add` --------------------------------------------------------------

INTERVIEW_HEAD = ("# The crew's onboarding interview: what only the owner can say about a new workspace. Its output is the\n"
                  "# workspace's state/onboard.yaml; `<crew> workspace onboard <ws>` writes each answer into its file\n"
                  "# through the layout's `onboard.writes`. `crewkit onboard add` adds a question here and its row there.\n"
                  "interview: onboard\nquestions:\n")


def question_text(q: dict) -> str:
    body = yaml.safe_dump([q], sort_keys=False, allow_unicode=True, width=110, default_flow_style=False)
    return "\n" + "".join(f"  {line}\n" for line in body.rstrip("\n").split("\n"))


def add(root: Path, question: dict, file: str, field: str, check: bool = False) -> list[str]:
    """Add a question to the crew's onboarding interview, the row that writes its answer into `file` at `field`, and
    that field to the workspace template's copy of `file`; the files written (with `check`, would be)."""
    from crewkit import generate, interview

    root = Path(root)
    spec_path = root / "crew.spec.yaml"
    text = spec_path.read_text()
    spec = yaml.safe_load(text) or {}
    layout = get(spec, "config.layout")
    if not isinstance(layout, dict):
        raise ValueError("the spec has no config.layout; run `crewkit spec generate` on a version-2 spec first")
    ob = layout.get("onboard") or {}
    iv_rel = str(ob.get("interview") or "interviews/onboard.yaml")
    if not ob.get("interview"):
        text = set_text(text, "config.layout.onboard.interview", iv_rel)
    if not ob.get("answers"):
        text = set_text(text, "config.layout.onboard.answers", "state/onboard.yaml")
    q = {"id": str(question["id"]), "fills": str(question.get("fills") or question["id"]),
         **{k: v for k, v in question.items() if k not in ("id", "fills") and v not in (None, "")}}
    if field in ((ob.get("writes") or {}).get(file) or {}):
        raise ValueError(f"{file}: {field} is already written by the onboarding interview")
    text = set_text(text, ["config", "layout", "onboard", "writes", file, field], q["fills"])
    iv_path = root / iv_rel
    iv_text = iv_path.read_text() if iv_path.is_file() else INTERVIEW_HEAD
    have = yaml.safe_load(iv_text) or {}
    if any(x.get("id") == q["id"] for x in have.get("questions") or []):
        raise ValueError(f"{iv_rel} already asks {q['id']}")
    iv_text = iv_text.rstrip("\n") + "\n" + question_text(q)
    problems = interview.check(yaml.safe_load(iv_text), iv_path.parent)
    if problems:
        raise ValueError(f"{iv_rel}: " + "; ".join(problems))
    tpl = root / "templates" / "workspace" / file
    tpl_text = tpl.read_text() if tpl.is_file() else ""
    new_tpl = tpl_text if get(yaml.safe_load(tpl_text) or {}, field, UNSET) is not UNSET else set_text(tpl_text, field, None)
    generate.files(text, root)  # the new spec must generate before anything is written
    done = [iv_rel, "crew.spec.yaml"] + ([f"templates/workspace/{file}"] if new_tpl != tpl_text else [])
    if check:
        return done
    iv_path.parent.mkdir(parents=True, exist_ok=True)
    iv_path.write_text(iv_text)
    spec_path.write_text(text)
    if new_tpl != tpl_text:
        tpl.parent.mkdir(parents=True, exist_ok=True)
        tpl.write_text(new_tpl)
    code, lines = generate.generate(root, check=False)
    if code:
        raise RuntimeError("\n".join(lines))
    return done + [line for line in lines if line.startswith("wrote ")]


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    ap = argparse.ArgumentParser(prog="crewkit onboard", description="Grow a crew's onboarding interview.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add", help="ask the owner one more thing when a workspace starts, and write it into a file")
    p.add_argument("root", type=Path, help="the crew's clone")
    p.add_argument("--id", required=True)
    p.add_argument("--ask", required=True, help="the question")
    p.add_argument("--file", required=True, help="the workspace file the answer goes into, e.g. state/workspace.yaml")
    p.add_argument("--field", required=True, help="its dotted field there")
    p.add_argument("--fills", help="where it goes in the interview's output (default: the id)")
    p.add_argument("--type", default="text")
    p.add_argument("--why", default="")
    p.add_argument("--default", help="a literal default")
    p.add_argument("--check", action="store_true", help="list what it would write, and write nothing")
    a = ap.parse_args(argv)
    q = {"id": a.id, "fills": a.fills, "type": None if a.type == "text" else a.type, "ask": a.ask, "why": a.why,
         "default": a.default}
    try:
        print("\n".join(add(a.root.expanduser().resolve(), q, a.file, a.field, a.check)))
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, yaml.YAMLError) as e:
        print(f"crewkit onboard: {e}", file=sys.stderr)
        return 2
