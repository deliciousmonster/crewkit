# Onboarding as an interview: the owner's answers fill a new workspace's files through the layout's `onboard:` table,
# keeping every comment, so the same answers on the same template give the same bytes.
import re
from pathlib import Path
from typing import Any

import yaml

from crewkit.crew.layout import based
from crewkit.workspace.workspace import vcs_onboarded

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
    return text[:-4].strip() if text.endswith(("\n...", " ...")) else text.removesuffix("...").strip()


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
    """The line after the block the key on `start` opens; `- ` items at `indent` itself still belong to it."""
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
    """YAML `text` with `dotted` set to `value`, rewritten in place so comments survive; `dotted` may be a list of
    keys, for a key that holds a dot itself."""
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
        lo, hi, indent = i + 1, max(_end(lines, i, indent), i + 1), indent + 2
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
    """Write each answer the table names into its file; the files changed. A field `.` is the whole file."""
    changed = []
    for pattern, fields in writes(layout).items():
        rel = place(pattern, answers)
        if rel is None:
            continue
        f = Path(ws) / rel
        new = text = f.read_text() if f.exists() else ""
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
    """The answers a workspace holds, read back from its files; a whole-file answer still the template's is none."""
    answers: dict = {}
    table = writes(layout)
    for pattern in sorted(table, key=lambda r: bool(PLACE.search(r))):
        rel = place(pattern, answers)
        if rel is None or not (f := Path(ws) / rel).is_file():
            continue
        text, doc = f.read_text(), None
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
    """Run the layout's `onboard.after` functions, each returning lines to print, then declare any `sources` answer
    in knowledge/sources.yaml."""
    from crewkit.workspace import browser, credentials, knowledge
    from crewkit.workspace.rebuild import resolve

    ws, out = Path(ws), []
    for ref in (layout.get("onboard") or {}).get("after") or []:
        out += list(resolve(str(ref))(ws, answers) or [])
    paths = based(layout)["paths"]
    settings = ws / paths["settings"]
    return out + vcs_onboarded(ws, answers, settings) + browser.onboarded(ws, answers, settings) + \
        credentials.onboarded(ws, answers, settings) + knowledge.onboarded(ws, answers, ws / paths["knowledge"])
