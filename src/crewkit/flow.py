"""A crew's flows: print one, or only the sections of it a step needs, so an agent never reads a whole flow file; and
add a new one to a crew.

    <crew> flow <name> [<section words> ...]      a flow's head and its sections' sizes, or the sections named
    <crew> flow rules                             the skill's rules.md, whole
    crewkit flow add <clone> <name> --title T --role R [--reads ..] [--tools ..] [--purpose ..]

A crew's flows live where its pyproject's `[tool.crewkit.flows] path` says (`skills/<skill>/flows/{flow}.md`).
With no section, `flow <name>` prints the flow's head (its **Reads:** and **Tools:** lines and what comes before the
first `## ` heading) and a list of its sections with their sizes; with words, each `## ` section whose heading holds
any of them (case-insensitive). Headings inside fenced code blocks don't split a flow.

`flow add` writes a flow's frame (its title, **Reads:** and **Tools:** lines, what it is for, and a first step to
replace), and names it in the spec as one of the role's flows (`config.crew.roles.<role>.claude_code.flows`), then
regenerates the crew; `crewkit lint` then holds its **Tools:** line to what the role may use.
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

import yaml


def sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(head, [(heading, body)]) split at `## ` headings outside fenced code blocks."""
    cuts, fenced, pos = [], False, 0
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            cuts.append(pos)
        pos += len(line)
    bounds = cuts + [len(text)]
    parts = [text[:bounds[0]]] + [text[a:b] for a, b in zip(bounds, bounds[1:])]
    return parts[0], [(p.splitlines()[0][3:].strip(), p) for p in parts[1:]]


def pattern(root: Path) -> str:
    """The crew's flow path, `{flow}` standing for the name."""
    try:
        data = tomllib.loads((Path(root) / "pyproject.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    cfg = (data.get("tool") or {}).get("crewkit") or {}
    path = (cfg.get("flows") or {}).get("path")
    if path:
        return str(path)
    skill = (cfg.get("skills") or [None])[0]
    if not skill:
        raise FileNotFoundError(f"{root}: pyproject names no [tool.crewkit.flows] path and no skill")
    for kind in ("flows", "modes"):  # a crew whose skill splits into modes (developercrew) keeps them there
        if (Path(root) / "skills" / skill / kind).is_dir():
            return f"skills/{skill}/{kind}/{{flow}}.md"
    return f"skills/{skill}/flows/{{flow}}.md"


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
        print(__doc__.split("\n\n")[1].replace("<crew> ", f"{prog or '<crew>'} "))
        return 0 if argv else 2
    print(show(root, argv[0], argv[1:], prog or "<crew>"), end="")
    return 0


# ---- adding a flow ---------------------------------------------------------------------------------------------------

NAME = re.compile(r"^[a-z][a-z0-9-]*$")


def frame(title: str, purpose: str, reads: list[str], tools: list[str]) -> str:
    lines = [f"# {title}", ""]
    if reads:
        lines.append("**Reads:** " + ", ".join(f"`{r}`" for r in reads) + ".")
    lines.append("**Tools:** " + (", ".join(f"`{t}`" for t in tools) or "none") + ".")
    lines += ["", purpose.strip().rstrip(".") + "." if purpose.strip() else "What this flow is for, in a sentence.", "",
              "1. The first step: what the role reads, runs (each command written out in full) and writes.", ""]
    return "\n".join(lines)


def add(root: Path, name: str, title: str, role: str, purpose: str = "", reads: list[str] | None = None,
        tools: list[str] | None = None, check: bool = False) -> list[str]:
    """Write a flow's frame and give it to `role` in the spec; the files written (with `check`, would be)."""
    from crewkit import generate
    from crewkit.onboard import get, set_text

    root = Path(root)
    if not NAME.match(name):
        raise ValueError(f"{name}: a flow name is lowercase letters, digits and dashes")
    path = root / pattern(root).replace("{flow}", name)
    if path.exists():
        raise FileExistsError(f"{path.relative_to(root)} is already there")
    spec_path = root / "crew.spec.yaml"
    text = spec_path.read_text()
    spec = yaml.safe_load(text) or {}
    roles = get(spec, "config.crew.roles", {})
    if not isinstance(roles, dict) or role not in roles:
        raise ValueError(f"{role}: not a role in the spec's config.crew.roles ({', '.join(roles or {})})")
    have = list(get(spec, f"config.crew.roles.{role}.claude_code.flows", []) or [])
    text = set_text(text, ["config", "crew", "roles", role, "claude_code", "flows"], [*have, name])
    generate.files(text, root)  # the new spec must generate before anything is written
    done = [str(path.relative_to(root)), "crew.spec.yaml"]
    if check:
        return done
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(frame(title, purpose, reads or [], tools or []))
    spec_path.write_text(text)
    code, lines = generate.generate(root, check=False)
    if code:
        raise RuntimeError("\n".join(lines))
    return done + [line for line in lines if line.startswith("wrote ")]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit flow", description="Add a flow to a crew.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a_ = sub.add_parser("add", help="write a flow's frame and give it to a role")
    a_.add_argument("root", type=Path, help="the crew's clone")
    a_.add_argument("name")
    a_.add_argument("--title", required=True)
    a_.add_argument("--role", required=True, help="the role that runs it")
    a_.add_argument("--purpose", default="")
    a_.add_argument("--reads", default="", help="comma-separated paths it reads")
    a_.add_argument("--tools", default="", help="comma-separated tools it uses")
    a_.add_argument("--check", action="store_true", help="list what it would write, and write nothing")
    a = ap.parse_args(argv)
    split = lambda s: [x.strip() for x in s.split(",") if x.strip()]
    try:
        print("\n".join(add(a.root.expanduser().resolve(), a.name, a.title, a.role, a.purpose, split(a.reads),
                            split(a.tools), a.check)))
        return 0
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as e:
        print(f"crewkit flow: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
