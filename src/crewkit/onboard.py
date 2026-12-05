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


def get(doc: Any, dotted: str, default=UNSET):
    for part in dotted.split("."):
        if not isinstance(doc, dict) or part not in doc:
            return default
        doc = doc[part]
    return doc


def put(doc: dict, dotted: str, value) -> None:
    *head, last = dotted.split(".")
    for part in head:
        doc = doc.setdefault(part, {})
    doc[last] = value


def _scalar(value) -> str:
    if value is None:
        return ""
    text = yaml.safe_dump(value, default_flow_style=True, width=10**9, allow_unicode=True).strip()
    return text[:-4].strip() if text.endswith("\n...") or text.endswith(" ...") else text.removesuffix("...").strip()


def _block(value: dict, indent: int) -> list[str]:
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
    """The line after the block that the key on `start` opens: up to the next line at `indent` or less."""
    i = start + 1
    while i < len(lines):
        s = lines[i]
        if s.strip() and not s.lstrip().startswith("#") and len(s) - len(s.lstrip()) <= indent:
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


def set_text(text: str, dotted: str, value) -> str:
    """`text`, a YAML document, with `dotted` set to `value`: the key's line rewritten in place (its trailing comment
    kept), a mapping value written as a block under it, a missing key added at the end of its parent's block."""
    lines = text.split("\n")
    lo, hi, indent = 0, len(lines), 0
    parts = dotted.split(".")
    for n, part in enumerate(parts):
        i = _find(lines, lo, hi, indent, part)
        last = n == len(parts) - 1
        if i is None:
            sub = value
            for p in reversed(parts[n + 1:]):
                sub = {p: sub}
            new = _block({part: sub}, indent) if isinstance(sub, dict) or not last else [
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
            if isinstance(value, dict) and value:
                lines[i:end] = [" " * indent + f"{part}:" + _comment(m["rest"]), *_block(value, indent + 2)]
            else:
                body, note = (" " * indent + f"{part}: {_scalar(value)}").rstrip(), _comment(m["rest"]).strip()
                col = lines[i].rfind(note) if note else 0  # the comment keeps its column when the value fits
                lines[i:end] = [body + (" " * max(col - len(body), 2) + note if note else "")]
            return "\n".join(lines)
        if m["rest"].split("#")[0].strip() not in ("", "{}"):
            lines[i] = " " * indent + f"{part}:" + _comment(m["rest"])  # an empty flow mapping opens as a block
        lo, hi, indent = i + 1, _end(lines, i, indent), indent + 2
        hi = max(hi, lo)
    return "\n".join(lines)


def writes(layout: dict) -> dict[str, dict[str, str]]:
    return ((layout.get("onboard") or {}).get("writes")) or {}


def apply(ws: Path, layout: dict, answers: dict) -> list[str]:
    """Write each answer the table names into its file; the files changed."""
    changed = []
    for rel, fields in writes(layout).items():
        f = Path(ws) / rel
        text = f.read_text() if f.exists() else ""
        new = text
        for field, source in fields.items():
            value = get(answers, source)
            if value is not UNSET:
                new = set_text(new, field, value)
        if new != text:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(new)
            changed.append(rel)
    return changed


def extract(ws: Path, layout: dict) -> dict:
    """The answers a workspace holds: each field the table names, read back from its file; unset fields are left out."""
    answers: dict = {}
    for rel, fields in writes(layout).items():
        f = Path(ws) / rel
        doc = (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}
        for field, source in fields.items():
            value = get(doc, field)
            if value is not UNSET and value not in (None, "", [], {}):
                put(answers, source, value)
    return answers
