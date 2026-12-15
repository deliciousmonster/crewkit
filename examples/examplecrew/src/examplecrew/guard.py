# Generated from crew.spec.yaml by `crewkit spec generate`; edit the spec, then generate.
"""Claude Code's hooks for /example, over the .claude/roles.json `render` writes: crewkit.hooks.hook's
guard (the never-lists, each role held to its capabilities, the guarded acts), then this crew's own checks."""

import sys
from pathlib import Path

from crewkit.hooks import hook


ROLES = Path(__file__).resolve().parents[2] / ".claude" / "roles.json"
CHECKS = ()


def pre(event: dict, policy: dict) -> str | None:
    """The reason to deny this call, or None."""
    return hook.pre(event, policy, CHECKS)


def main(argv=None) -> int:
    return hook.main(ROLES, argv or ['pre'], checks=CHECKS)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
