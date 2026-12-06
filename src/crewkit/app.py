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
# A module with `crew_main(argv, root, prog)` (crewkit's flow, upload, usage, questions, mail, workspace, sdlc) is called
# with the crew's clone and command instead, since it reads the crew's spec, layout and skills.
import importlib
import sys
from pathlib import Path

from crewkit.commands import dispatch

INSTALLER = {"install": "Link the skills and agents, and add the hooks.", "uninstall": "Remove what install added.",
             "doctor": "Check the prerequisites.", "update": "Report a clone or crewkit pin that is behind; change nothing.",
             "lint": "Check every flow's **Tools:** line, and the crew's config against crewkit's schema."}
CREWKIT = {"sdlc": "crewkit.sdlc", "wake": "crewkit.wake", "console": "crewkit.console", "workspace": "crewkit.rebuild",
           "flow": "crewkit.flow", "upload": "crewkit.upload", "usage": "crewkit.usage", "questions": "crewkit.questions"}


def table(commands: dict) -> dict:
    """Every command the crew's CLI answers, installer first, by name to what runs it."""
    return {**{n: "crewkit.install" for n in INSTALLER}, **CREWKIT, **commands}


def listed(commands: dict) -> dict:
    """The commands the usage lists: the table, less a crewkit word the crew runs under a name of its own
    (`facts: crewkit.questions` lists `facts` alone; `questions` still runs)."""
    aliased = {t for n, t in commands.items() if n not in CREWKIT}
    return {n: t for n, t in table(commands).items() if n in commands or t not in aliased}


def repeats(commands: dict) -> list[str]:
    """The crew's words that only repeat a crewkit default, the same word for the same module."""
    return [n for n, t in commands.items() if CREWKIT.get(n) == t]


def usage(prog: str, commands: dict) -> str:
    rows = listed(commands)
    width = max(map(len, rows))
    return f"usage: {prog} <command> [args]\n" + "\n".join(
        f"  {n:<{width}}  {INSTALLER.get(n) or rows[n]}" for n in rows)


def run(prog: str, name: str, target: str, args: list, root: Path | None = None) -> int:
    """Run one command's target with its arguments; its exit code."""
    if ":" not in target and root is not None and target.startswith("crewkit."):  # importing runs a script
        mod = importlib.import_module(target)
        if hasattr(mod, "crew_main"):
            try:
                import inspect
                word = {"word": name} if "word" in inspect.signature(mod.crew_main).parameters else {}
                return mod.crew_main(list(args), root=root, prog=prog, **word) or 0
            except SystemExit as e:
                if isinstance(e.code, str):
                    print(e.code, file=sys.stderr)
                return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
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
    rows = table(commands)
    if word in rows:
        return run(prog, word, rows[word], argv[1:], root)
    if default is not None and (not word or word.startswith(("/", "~", ".", "-")) and word not in ("-h", "--help")):
        return default(argv) or 0
    print(usage(prog, commands), file=sys.stderr)
    return 0 if word in ("", "-h", "--help") else 2
