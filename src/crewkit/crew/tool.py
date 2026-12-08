# A crew's tools and its narrative, kept linked both ways: every command is taught in skills/, every taught one exists.
import argparse
import re
import sys
from pathlib import Path

import yaml

from crewkit import app
from crewkit.crew import crewspec
from crewkit.crew.generate import commands_of

NARRATIVE = ("skills", "knowledge")
WORD = r"[a-z][a-z0-9_-]*"


def commands(spec: dict) -> dict[str, str]:
    """Every word `<crew> <word>` runs: crewkit's own, then the spec's."""
    return app.table(commands_of(spec, crewspec.package(spec["name"])))


def taught(root: Path, prog: str) -> dict[str, list[str]]:
    """Each `<prog> <word>` the narrative names in code, with the files that name it."""
    found: dict[str, list[str]] = {}
    # in backticks only: prose saying "the developer crew" is no command
    rx = re.compile(rf"`(?:[^`\n]*? )?(?:{re.escape(prog)}|<crew>) (?!{re.escape(prog)}\b)({WORD})")
    for top in NARRATIVE:
        for f in sorted((Path(root) / top).rglob("*.md")):
            for word in set(rx.findall(f.read_text(encoding="utf-8", errors="replace"))):
                found.setdefault(word, []).append(str(f.relative_to(root)))
    return found


def check(root: Path) -> list[str]:
    """The commands no skill teaches, and the words the skills teach that are no command."""
    spec = yaml.safe_load((Path(root) / "crew.spec.yaml").read_text()) or {}
    prog = str(spec.get("command") or spec.get("name") or Path(root).name)
    known, named = commands(spec), taught(root, prog)
    own = (spec.get("cli") or {}).get("commands") or {}
    stray = app.strays(own)
    problems = [f"cli.commands.{c}: runs crewkit's code; every crew has crewkit's commands under crewkit's names, so "
                "take it out of the spec" for c in stray]
    problems += [f"`{prog} {c}` is a command no file in skills/ teaches; add it to the flow that runs it"
                 for c in own if c not in named and c not in stray]
    problems += [f"`{prog} {w}` is taught in {', '.join(files)} but is no command" for w, files in sorted(named.items())
                 if w not in known]
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit tool", description="Check that a crew's tools and its narrative name "
                                                                  "each other.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="every command is taught, and every taught command exists").add_argument(
        "root", type=Path, nargs="?", default=Path("."))
    problems = check(ap.parse_args(argv).root.expanduser().resolve())
    print("\n".join(problems) or "every command is taught, and every taught command exists")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
