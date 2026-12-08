# The command words: one console script per crew, `<prog> <command> [args]`, built the same way for every crew
# (crewkit's installer commands, crewkit's own `sdlc` and `wake`, then the crew's tools), and the words `crewkit`
# answers without a crew clone (CLONELESS). Agents run a literal command every call rather
# than keeping one in a shell variable, which zsh does not word-split. Standard library only: a crew's CLI imports
# nothing it does not run, so `install` works before the crew's own dependencies do.
#
#   from crewkit import app
#   COMMANDS = {"render": "examplecrew.render:main", "report": "examplecrew.tools.report"}
#   def main(argv=None): return app.main("examplecrew", ROOT, COMMANDS, argv)
#
# A command's target is a module, run as __main__ with the arguments (its argparse reads them), or `module:attr`:
# a click command or group (anything with .main), or a callable taking the argument list and returning an exit code.
# A module with `crew_main(argv, root, prog)` (crewkit's flow, upload, usage, questions, mail, workspace, sdlc,
# knowledge, credentials, browser) is called
# with the crew's clone and command instead, since it reads the crew's spec, layout and skills. crewkit's commands run
# under crewkit's names in every crew; a crew's own commands run its own code.
import importlib
import runpy
import sys
from pathlib import Path

INSTALLER = {"install": "Link the skills and agents, and add the hooks.", "uninstall": "Remove what install added.",
             "doctor": "Check the prerequisites.", "update": "Report a clone or crewkit pin that is behind; change nothing.",
             "lint": "Check every flow's **Tools:** line, and the crew's config against crewkit's schema."}
CREWKIT = {"sdlc": "crewkit.sdlc", "wake": "crewkit.wake", "console": "crewkit.console", "workspace": "crewkit.rebuild",
           "flow": "crewkit.flow", "upload": "crewkit.upload", "usage": "crewkit.usage", "questions": "crewkit.questions",
           "mail": "crewkit.mail", "knowledge": "crewkit.knowledge",
           "credentials": "crewkit.credentials", "browser": "crewkit.browser"}
# The words `crewkit` itself answers with no crew clone (crewkit.install.main).
CLONELESS = {"sdlc": "crewkit.sdlc.__main__", "denylist": "crewkit.denylist", "new": "crewkit.new",
             "interview": "crewkit.interview", "spec": "crewkit.generate", "tool": "crewkit.tool",
             "flow": "crewkit.flow", "onboard": "crewkit.onboard",
             "knowledge": "crewkit.knowledge", "credentials": "crewkit.credentials",
             "browser": "crewkit.browser"}


def table(commands: dict) -> dict:
    """Every command the crew's CLI answers, installer first, by name to what runs it."""
    return {**dict.fromkeys(INSTALLER, "crewkit.install"), **CREWKIT, **commands}


def strays(commands: dict) -> list[str]:
    """The crew's words that run crewkit's code: a crewkit command runs under crewkit's name, in every crew."""
    return [n for n, t in commands.items() if str(t).split(":")[0].split(".")[0] == "crewkit"]


def usage(prog: str, commands: dict) -> str:
    rows = table(commands)
    width = max(map(len, rows))
    return f"usage: {prog} <command> [args]\n" + "\n".join(
        f"  {n:<{width}}  {INSTALLER.get(n) or rows[n]}" for n in rows)


def _code(e: SystemExit) -> int:
    """The exit code a SystemExit carries; a string is a usage line, printed as sys.exit would print it."""
    if isinstance(e.code, str):
        print(e.code, file=sys.stderr)
    return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)


def run(prog: str, name: str, target: str, args: list, root: Path | None = None) -> int:
    """Run one command's target with its arguments; its exit code. A module runs as __main__ with `<prog> <name>`
    as its program name, unless it is crewkit's own and has crew_main, which takes the crew's clone."""
    try:
        if ":" not in target:
            mod = importlib.import_module(target) if root is not None and target.startswith("crewkit.") else None
            if mod is not None and hasattr(mod, "crew_main"):
                return mod.crew_main(list(args), root=root, prog=prog) or 0
            saved, sys.argv = sys.argv, [f"{prog} {name}", *args]
            try:
                runpy.run_module(target, run_name="__main__")
            finally:
                sys.argv = saved
            return 0
        module, attr = target.split(":", 1)
        obj = getattr(importlib.import_module(module), attr)
        if hasattr(obj, "main") and not isinstance(obj, type(sys)):  # a click command or group
            obj.main(args=list(args), prog_name=f"{prog} {name}")
            return 0
        code = obj(list(args))
    except SystemExit as e:
        return _code(e)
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
    if default is not None and (not word or (word.startswith(("/", "~", ".", "-")) and word not in ("-h", "--help"))):
        return default(argv) or 0
    print(usage(prog, commands), file=sys.stderr)
    return 0 if word in ("", "-h", "--help") else 2
