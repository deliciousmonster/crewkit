# One console script per crew, `<prog> <command> [args]`, built the same way for every crew: crewkit's installer
# commands, crewkit's own `sdlc` and `wake`, then the crew's tools. Agents run a literal command every call rather
# than keeping one in a shell variable, which zsh does not word-split. Standard library only: a crew's CLI imports
# nothing it does not run, so `install` works before the crew's own dependencies do.
#
#   from crewkit import app
#   COMMANDS = {"render": "examplecrew.render:main", "report": "examplecrew.tools.report"}
#   def main(argv=None): return app.main("examplecrew", ROOT, COMMANDS, argv)
#
# A command's target is a module, run as __main__ with the arguments (its argparse reads them), or `module:attr`:
# a click command or group (anything with .main), or a callable taking the argument list and returning an exit code.
import importlib
import sys
from pathlib import Path

from crewkit.commands import dispatch

INSTALLER = {"install": "Link the skills and agents, and add the hooks.", "uninstall": "Remove what install added.",
             "doctor": "Check the prerequisites.", "update": "Report a clone or crewkit pin that is behind; change nothing.",
             "lint": "Check every flow's **Tools:** line, and the crew's config against crewkit's schema."}
CREWKIT = {"sdlc": "crewkit.sdlc", "wake": "crewkit.wake", "console": "crewkit.console", "workspace": "crewkit.rebuild"}


def table(commands: dict) -> dict:
    """Every command the crew's CLI answers, installer first, by name to what runs it."""
    return {**{n: "crewkit.install" for n in INSTALLER}, **CREWKIT, **commands}


def usage(prog: str, commands: dict) -> str:
    rows = table(commands)
    width = max(map(len, rows))
    return f"usage: {prog} <command> [args]\n" + "\n".join(
        f"  {n:<{width}}  {INSTALLER.get(n) or rows[n]}" for n in rows)


def run(prog: str, name: str, target: str, args: list) -> int:
    """Run one command's target with its arguments; its exit code."""
    if ":" not in target:
        return dispatch({name: target}, [name, *args], prog=prog)
    module, attr = target.split(":", 1)
    obj = getattr(importlib.import_module(module), attr)
    try:
        if hasattr(obj, "main") and not isinstance(obj, type(sys)):  # a click command or group
            obj.main(args=list(args), prog_name=f"{prog} {name}")
            return 0
        code = obj(list(args))
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return code if isinstance(code, int) else 0


def main(prog: str, root: Path, commands: dict, argv: list | None = None, default=None) -> int:
    """`prog <command> [args]`. An installer command goes to crewkit.install for the crew at `root`; any other
    command to its target. `default`, when given, takes every argument list that names no command (a path, a flag,
    nothing), as a crew's headless run does; without it those print the usage."""
    argv = sys.argv[1:] if argv is None else list(argv)
    word = argv[0] if argv else ""
    if word in INSTALLER:
        from crewkit import install

        return install.main(argv, root=root)
    if word == "console" and "console" not in commands:  # it needs the crew's root and its own command
        from crewkit import console

        return console.main(argv[1:], root=root, prog=prog)
    if word == "workspace" and "workspace" not in commands:  # crewkit's rebuild over the crew's layout and template
        from crewkit import rebuild

        return rebuild.crew_main(argv[1:], root=root, prog=prog)
    rows = table(commands)
    if word in rows:
        return run(prog, word, rows[word], argv[1:])
    if default is not None and (not word or word.startswith(("/", "~", ".", "-")) and word not in ("-h", "--help")):
        return default(argv) or 0
    print(usage(prog, commands), file=sys.stderr)
    return 0 if word in ("", "-h", "--help") else 2
