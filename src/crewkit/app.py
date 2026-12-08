# One console script per crew, `<prog> <command> [args]`. Standard library only, so `install` works before the
# crew's own dependencies do. A target is a module run as __main__, or `module:attr`.
import importlib
import runpy
import sys
from pathlib import Path

INSTALLER = {"install": "Link the skills and agents, and add the hooks.", "uninstall": "Remove what install added.",
             "doctor": "Check the prerequisites.", "update": "Report a clone or crewkit pin that is behind; change nothing.",
             "lint": "Check every flow's **Tools:** line, and the crew's config against crewkit's schema."}
CREWKIT = {"sdlc": "crewkit.sdlc", "wake": "crewkit.hooks.wake", "console": "crewkit.workspace.console", "workspace": "crewkit.workspace.rebuild",
           "flow": "crewkit.crew.flow", "upload": "crewkit.workspace.upload", "usage": "crewkit.hooks.usage", "questions": "crewkit.interview.questions",
           "mail": "crewkit.workspace.mail", "knowledge": "crewkit.workspace.knowledge", "credentials": "crewkit.workspace.credentials",
           "browser": "crewkit.workspace.browser"}
# The words `crewkit` itself answers with no crew clone (crewkit.machine.install.main).
CLONELESS = {"sdlc": "crewkit.sdlc.__main__", "denylist": "crewkit.machine.denylist", "new": "crewkit.machine.new",
             "interview": "crewkit.interview.interview", "spec": "crewkit.crew.generate", "tool": "crewkit.crew.tool",
             "knowledge": "crewkit.workspace.knowledge", "credentials": "crewkit.workspace.credentials", "browser": "crewkit.workspace.browser"}


def table(commands: dict) -> dict:
    """Every command the crew's CLI answers, installer first, by name to what runs it."""
    return {**dict.fromkeys(INSTALLER, "crewkit.machine.install"), **CREWKIT, **commands}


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
    """Run one command's target and return its exit code; a crewkit module with crew_main gets the crew's clone."""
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
    """`prog <command> [args]`. `default`, when given, takes any argument list that names no command (a crew's
    headless run); without it those print the usage."""
    argv = sys.argv[1:] if argv is None else list(argv)
    word = argv[0] if argv else ""
    if word in INSTALLER:
        from crewkit.machine import install

        return install.main(argv, root=root)
    if word == "console" and "console" not in commands:  # it needs the crew's root and its own command
        from crewkit.workspace import console

        return console.main(argv[1:], root=root, prog=prog)
    rows = table(commands)
    if word in rows:
        return run(prog, word, rows[word], argv[1:], root)
    if default is not None and (not word or (word.startswith(("/", "~", ".", "-")) and word not in ("-h", "--help"))):
        return default(argv) or 0
    print(usage(prog, commands), file=sys.stderr)
    return 0 if word in ("", "-h", "--help") else 2
