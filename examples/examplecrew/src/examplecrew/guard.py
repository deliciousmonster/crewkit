# Claude Code's PreToolUse hook for /example, over the .claude/roles.json `examplecrew render` writes. crewkit.hook is
# the guard every crew shares; add a check of this crew's own to CHECKS: (event, policy) -> a reason to deny, or None.
import sys
from pathlib import Path

from crewkit import hook

ROLES = Path(__file__).resolve().parents[2] / ".claude" / "roles.json"
CHECKS = ()


def main(argv=None) -> int:
    return hook.main(ROLES, ["pre"], checks=CHECKS)


if __name__ == "__main__":
    sys.exit(main())
