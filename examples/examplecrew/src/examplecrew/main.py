# `examplecrew <command>`: crewkit's installer, `sdlc` and `wake`, then this crew's own commands (crewkit.app).
import sys
from pathlib import Path

from crewkit import app

ROOT = Path(__file__).resolve().parents[2]
COMMANDS = {"render": "examplecrew.render:main"}


def main(argv=None):
    sys.exit(app.main("examplecrew", ROOT, COMMANDS, argv))
