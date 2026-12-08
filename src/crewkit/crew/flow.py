"""A crew's flows, printed whole or by section; an agent reads no more than a step needs. Help: flow.md."""
from __future__ import annotations

import itertools
import tomllib
from pathlib import Path


def sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(head, [(heading, body)]) split at `## ` headings outside fenced code blocks."""
    cuts, fenced, pos = [], False, 0
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            cuts.append(pos)
        pos += len(line)
    bounds = [*cuts, len(text)]
    parts = [text[:bounds[0]]] + [text[a:b] for a, b in itertools.pairwise(bounds)]
    return parts[0], [(p.splitlines()[0][3:].strip(), p) for p in parts[1:]]


def pattern(root: Path) -> str:
    """The crew's flow path, `{flow}` standing for the name: its pyproject's [tool.crewkit.flows] path."""
    try:
        data = tomllib.loads((Path(root) / "pyproject.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    path = (((data.get("tool") or {}).get("crewkit") or {}).get("flows") or {}).get("path")
    if not path:
        raise FileNotFoundError(f"{root}: pyproject names no [tool.crewkit.flows] path; `crewkit spec generate` writes it")
    return str(path)


def folder(root: Path) -> Path:
    return Path(root) / Path(pattern(root).replace("{flow}", "x")).parent


def show(root: Path, name: str, wanted: list[str], prog: str = "<crew>") -> str:
    flows = folder(root)
    path = flows.parent / "rules.md" if name == "rules" else Path(root) / pattern(root).replace("{flow}", name)
    if not path.exists():
        raise SystemExit(f"no flow {name}: " + ", ".join(sorted(f.stem for f in flows.glob("*.md"))))
    text = path.read_text(encoding="utf-8")
    if name == "rules" and not wanted:
        return text
    head, secs = sections(text)
    if not wanted:
        listing = "\n".join(f"- {h} ({len(body):,} chars)" for h, body in secs)
        return head.rstrip() + (f"\n\nSections (`{prog} flow {name} <words>` prints one):\n{listing}\n" if secs else "\n")
    out = [body.rstrip() for h, body in secs if any(w.lower() in h.lower() for w in wanted)]
    if not out:
        raise SystemExit(f"no section of {name} matches {wanted}; sections: " + "; ".join(h for h, _ in secs))
    return "\n\n".join(out) + "\n"


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> flow <name> [<section> ...]`."""
    if not argv or {"-h", "--help"} & set(argv):
        print(Path(__file__).with_suffix(".md").read_text().split("\n\n")[1].replace("<crew> ", f"{prog or '<crew>'} "))
        return 0 if argv else 2
    print(show(root, argv[0], argv[1:], prog or "<crew>"), end="")
    return 0
