# `__PROG__ <command>`: crewkit's installer, `sdlc` and `wake`, then this crew's own commands (crewkit.app).
import sys
from pathlib import Path

from crewkit import app

ROOT = Path(__file__).resolve().parents[2]
COMMANDS = {"render": "__PKG__.render:main", "path": "__PKG__.main:path"}


def path(argv=None) -> int:
    """This crew's clone, for a skill to read its flows from."""
    print(ROOT)
    return 0


def main(argv=None):
    sys.exit(app.main("__PROG__", ROOT, COMMANDS, argv))
