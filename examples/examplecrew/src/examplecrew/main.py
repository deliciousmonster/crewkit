# Generated from crew.spec.yaml by `crewkit spec generate`; edit the spec, then generate.
# `examplecrew <command>`: crewkit's installer, `sdlc`, `wake` and `console`, then this crew's commands
# (crewkit.app).
import sys
from pathlib import Path

from crewkit import app

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = app.INSTALLER
COMMANDS = {
    "render": "examplecrew.render:main",
    "path": "examplecrew.main:path",
}


def path(argv=None) -> int:
    """This crew's clone, for a skill to read its flows from."""
    print(ROOT)
    return 0


def main(argv=None):
    sys.exit(app.main("examplecrew", ROOT, COMMANDS, argv))


if __name__ == "__main__":
    main()
