"""Where crewkit and its crews live on this machine, and the owner's standing choices.

~/.config/crewkit/config.json holds what `crewkit setup` asked: `crews` (the folder crews are cloned or created in),
`host` (the coding agent crewkit last installed for) and `backend` (how a crew's headless runs bill: `plan`, the
agent's own sign-in, or `api`, a key). Nothing else is kept: the crews themselves are found by reading `crews`, and
what each installed is in its own ~/.config/<crew>/install.json.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

from crewkit.spec import config_dir, home

KEYS = ("crews", "host", "backend")
BACKENDS = ("plan", "api", "auto")


def config_path() -> Path:
    return config_dir("crewkit") / "config.json"


def load() -> dict:
    """The saved choices; a missing or unreadable file is no choices, never an error. A process with no HOME reads
    none, so a test or a sandbox that clears the environment can't pick up the machine's choices."""
    if not os.environ.get("HOME"):
        return {}
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in KEYS and isinstance(v, str)} if isinstance(data, dict) else {}


def save(**changes: str | None) -> dict:
    data = load() | {k: v for k, v in changes.items() if v is not None}
    unknown = set(data) - set(KEYS)
    if unknown:
        raise ValueError(f"unknown settings: {', '.join(sorted(unknown))}")
    if data.get("backend") not in (None, *BACKENDS):
        raise ValueError("backend is plan, api or auto")
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return data


def clone() -> Path | None:
    """The crewkit clone this code runs from, when it runs from one (install.sh's, or a developer's checkout)."""
    root = Path(__file__).resolve().parents[2]
    return root if (root / "pyproject.toml").is_file() and (root / "skills" / "crewkit").is_dir() else None


def default_crews() -> Path:
    """Beside the crewkit clone, so crewkit and each crew are sibling repositories; ~/crewkit without a clone."""
    root = clone()
    return root.parent if root else home() / "crewkit"


def crews_dir() -> Path:
    saved = load().get("crews")
    return Path(saved).expanduser() if saved else default_crews()


def crew_name(root: Path) -> str | None:
    """The crew a folder holds: its pyproject's [tool.crewkit] name, else its project name; None for no crew."""
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    table = data.get("tool", {}).get("crewkit")
    if not isinstance(table, dict) or "skills" not in table:
        return None
    return table.get("name") or data.get("project", {}).get("name")


def crews() -> dict[str, Path]:
    """Every crew in the crews folder, by name; crewkit's own clone is not a crew."""
    base, own = crews_dir(), clone()
    found: dict[str, Path] = {}
    for d in sorted(base.iterdir()) if base.is_dir() else []:
        if d.is_dir() and d.resolve() != (own.resolve() if own else None) and (name := crew_name(d)):
            found[name] = d
    return found


SOURCE = re.compile(r"^(?:https://github\.com/|git@github\.com:|github\.com/)?(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)"
                    r"(?:\.git)?/?(?:@(?P<ref>[\w./-]+))?$")


def parse_source(text: str) -> tuple[str, str, str | None]:
    """`owner/repo`, a GitHub URL or `git@github.com:owner/repo`, with an optional `@ref`: (clone URL, folder name,
    ref). Anything else is refused: crewkit installs crews from GitHub or from a local folder (a path)."""
    m = SOURCE.match(text.strip())
    if not m:
        raise ValueError(f"`{text}` is not owner/repo or a GitHub URL")
    owner, repo = m["owner"], m["repo"]
    return f"https://github.com/{owner}/{repo}", repo, m["ref"]
