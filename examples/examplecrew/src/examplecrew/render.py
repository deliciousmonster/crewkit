# `examplecrew render [--check]`: the role briefs, their agents and .claude/roles.json from config/, by crewkit's
# standard renderer. A crew that needs briefs of its own shape composes them from crewkit.render's pieces instead.
from pathlib import Path

from crewkit import render, schema

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "src" / "examplecrew" / "config"


def files() -> dict:
    return render.standard(schema.load(CONFIG), prog="examplecrew", skill="example", prefix="example-",
                           workspace="state/state.md", sources="src/examplecrew/config/")


def main(argv=None) -> int:
    return render.sync(files(), ROOT, [".claude/agents", "skills/example/roles"], "examplecrew render",
                       check="--check" in (argv or []))
