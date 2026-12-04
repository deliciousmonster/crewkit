# `__PROG__ render [--check]`: the role briefs, their agents and .claude/roles.json from config/, by crewkit's
# standard renderer. A crew that needs briefs of its own shape composes them from crewkit.render's pieces instead.
from pathlib import Path

from crewkit import render, schema

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "src" / "__PKG__" / "config"


def files() -> dict:
    return render.standard(schema.load(CONFIG), prog="__PROG__", skill="__SKILL__", prefix="__PREFIX__",
                           workspace="state/state.md", sources="src/__PKG__/config/")


def main(argv=None) -> int:
    return render.sync(files(), ROOT, [".claude/agents", "skills/__SKILL__/roles"], "__PROG__ render",
                       check="--check" in (argv or []))
