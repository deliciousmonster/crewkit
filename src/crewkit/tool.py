# A crew's tools and its narrative, kept linked. `crewkit tool add` adds a tool from an interview (interviews/tool.yaml):
# the module and its test, the spec's `cli.commands` entry (then `crewkit spec generate`), a paragraph in the skill
# file whose flow runs it, and, when it writes a new kind of workspace file, the layout's `files:` rule naming it.
# `crewkit tool check` (and every crew's contract test) holds the link both ways: each command the spec names is
# taught somewhere in skills/, and each `<crew> <word>` the skills teach is a command.
import argparse
import re
import sys
from pathlib import Path

import yaml

from crewkit import app

NARRATIVE = ("skills", "knowledge")
WORD = r"[a-z][a-z0-9_-]*"


def _spec(root: Path) -> dict:
    return yaml.safe_load((Path(root) / "crew.spec.yaml").read_text()) or {}


def commands(spec: dict) -> dict[str, str]:
    """Every word `<crew> <word>` runs: crewkit's own, then the spec's."""
    from crewkit.generate import commands_of

    return app.table(commands_of(spec, _package(spec)))


def taught(root: Path, prog: str) -> dict[str, list[str]]:
    """Each `<prog> <word>` the narrative names in code, with the files that name it."""
    found: dict[str, list[str]] = {}
    # in code only: a backticked command, `<crew>` standing for the crew's command (prose saying "the developer crew"
    # is no command)
    rx = re.compile(rf"`(?:[^`\n]*? )?(?:{re.escape(prog)}|<crew>) (?!{re.escape(prog)}\b)({WORD})")
    for top in NARRATIVE:
        for f in sorted((Path(root) / top).rglob("*.md")):
            for word in set(rx.findall(f.read_text(encoding="utf-8", errors="replace"))):
                found.setdefault(word, []).append(str(f.relative_to(root)))
    return found


def check(root: Path) -> list[str]:
    """The commands no skill teaches, and the words the skills teach that are no command."""
    spec = _spec(root)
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


def _package(spec: dict) -> str:
    return str(spec.get("package") or str(spec.get("name") or "crew").replace("-", "_"))


def module_text(name: str, prog: str, purpose: str, writes: str | None) -> str:
    title = purpose.rstrip(".") + "."
    out = f" It writes {writes} in the workspace." if writes else ""
    return f'''"""{title}{out}

Usage: {prog} {name} --ws <workspace> [--check]
"""
import argparse
import sys
from pathlib import Path


def run(ws: Path, check: bool = False) -> list[str]:
    """What the tool did (or, with check, would do), a line each."""
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="{prog} {name}", description=__doc__.splitlines()[0])
    ap.add_argument("--ws", type=Path, default=Path("."), help="the workspace")
    ap.add_argument("--check", action="store_true", help="say what it would do, and change nothing")
    a = ap.parse_args(argv)
    for line in run(a.ws.expanduser().resolve(), a.check):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def test_text(name: str, pkg: str, module: str) -> str:
    return f'''"""`{name}`: the tool `crewkit tool add` started; replace this with what it must do."""
import tempfile
import unittest
from pathlib import Path

from {module.rsplit(".", 1)[0]} import {module.rsplit(".", 1)[1]} as tool


class {"".join(p.title() for p in re.split(r"[-_]", name))}(unittest.TestCase):
    def test_it_runs_on_an_empty_workspace(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(tool.run(Path(t), check=True), [])
            self.assertEqual(tool.main(["--ws", t, "--check"]), 0)


if __name__ == "__main__":
    unittest.main()
'''


def narrative_text(prog: str, name: str, usage: str) -> str:
    return f"\n## `{prog} {name}`\n\n{usage.strip()}\n"


def spec_text(text: str, name: str, module: str) -> str:
    """crew.spec.yaml with `cli.commands.<name>: <module>` added, every comment kept."""
    from crewkit.onboard import set_text

    return set_text(text, f"cli.commands.{name}", module)


def files_rule_text(text: str, glob: str, by: str) -> str:
    """crew.spec.yaml with a `files:` rule for `glob` added to the layout, after its junk rules (first match wins), in
    the style the list already has (flow mappings or block mappings)."""
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if re.match(r"^ {4}files:\s*$", line)), None)
    if start is None:
        raise ValueError("the spec's layout has no files: list; add one (crewkit.rebuild) before adding a tool that writes")
    item = re.compile(r"^( *)- ")
    m = next((item.match(lines[i]) for i in range(start + 1, len(lines)) if lines[i].strip()), None)
    if not m or len(m.group(1)) < 4:
        raise ValueError("the layout's files: list is empty")
    ind = m.group(1)
    starts, i = [], start + 1  # each item's first line, then the line after the list
    while i < len(lines) and (not lines[i].strip() or lines[i].startswith(ind + "- ") or lines[i].startswith(ind + "  ")):
        if lines[i].startswith(ind + "- "):
            starts.append(i)
        i += 1
    bounds = list(zip(starts, starts[1:] + [i]))
    at = next((a for a, b in bounds if "kind: junk" not in "\n".join(lines[a:b])), i)
    q = lambda v: '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'
    if lines[starts[0]].lstrip().startswith("- {"):
        new = [f"{ind}- {{path: {q(glob)}, kind: source, by: {q(by)}}}"]
    else:
        new = [f"{ind}- path: {q(glob)}", f"{ind}  kind: source", f"{ind}  by: {q(by)}"]
    lines[at:at] = new
    return "\n".join(lines)


def add(root: Path, answers: dict, check: bool = False) -> list[str]:
    """Write the tool the answers describe into the crew at `root`; the files written, or with check, would be."""
    root = Path(root)
    spec_path = root / "crew.spec.yaml"
    spec = _spec(root)
    prog, pkg = str(spec.get("command") or spec["name"]), _package(spec)
    name = str(answers["name"])
    module = f"{pkg}.tools.{name.replace('-', '_')}"
    if name in commands(spec):
        raise ValueError(f"`{prog} {name}` is already a command")
    files = {
        Path("src") / pkg / "tools" / f"{name.replace('-', '_')}.py": module_text(name, prog, answers["purpose"],
                                                                                    None if answers.get("writes") in (None, "", "none") else answers["writes"]),
        Path("tests") / f"test_{name.replace('-', '_')}.py": test_text(name, pkg, module),
    }
    init = Path("src") / pkg / "tools" / "__init__.py"
    if not (root / init).exists():
        files[init] = ""
    for rel in files:
        if (root / rel).exists():
            raise FileExistsError(f"{rel} is already there")
    flow = root / str(answers["flow"])
    if not flow.is_file():
        raise FileNotFoundError(f"{answers['flow']}: no such skill file")
    text = spec_text(spec_path.read_text(), name, module)
    writes = answers.get("writes")
    writes = None if writes in (None, "", "none") else str(writes)
    if writes:
        text = files_rule_text(text, writes, f"`{prog} {name}`, taught in {answers['flow']}: "
                               + str(answers["purpose"]).rstrip("."))
    from crewkit import generate

    generate.files(text, root)  # the new spec must generate before anything is written
    done = [str(r) for r in files] + ["crew.spec.yaml", str(answers["flow"])]
    if check:
        return done
    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body)
    spec_path.write_text(text)
    flow.write_text(flow.read_text().rstrip("\n") + "\n" + narrative_text(prog, name, answers["usage"]))
    code, lines = generate.generate(root, check=False)
    if code:
        raise RuntimeError("\n".join(lines))
    return done + [line for line in lines if line.startswith("wrote ")]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit tool", description="Add a tool to a crew, or check that its tools and its "
                                                                  "narrative name each other.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="every command is taught, and every taught command exists")
    c.add_argument("root", type=Path, nargs="?", default=Path("."))
    a_ = sub.add_parser("add", help="add the tool an answers document describes (the tool interview's output)")
    a_.add_argument("root", type=Path, nargs="?", default=Path("."))
    a_.add_argument("--answers", type=Path, required=True, help="`crewkit interview run tool --out <it>`")
    a_.add_argument("--check", action="store_true", help="list what it would write, and write nothing")
    a = ap.parse_args(argv)
    root = a.root.expanduser().resolve()
    try:
        if a.cmd == "check":
            problems = check(root)
            print("\n".join(problems) or "every command is taught, and every taught command exists")
            return 1 if problems else 0
        answers = yaml.safe_load(a.answers.read_text()) or {}
        print("\n".join(add(root, answers, a.check)))
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, yaml.YAMLError) as e:
        print(f"crewkit tool: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
