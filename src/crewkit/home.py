"""Where crewkit and its crews live, and the owner's choices in ~/.config/crewkit/config.json."""

from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

from crewkit.git import git
from crewkit.spec import config_dir, home

KEYS = ("crews", "backend")
BACKENDS = ("plan", "api", "auto")


def config_path() -> Path:
    return config_dir("crewkit") / "config.json"


def load() -> dict:
    """The saved choices, none when missing, unreadable or HOME is unset (so a sandboxed test reads none)."""
    if not os.environ.get("HOME"):
        return {}
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in KEYS and isinstance(v, str)} if isinstance(data, dict) else {}


def save(**changes: str | None) -> dict:
    data = load() | {k: v for k, v in changes.items() if v is not None}
    if unknown := set(data) - set(KEYS):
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
    own_path = own.resolve() if own else None
    return {name: d for d in (sorted(base.iterdir()) if base.is_dir() else [])
            if d.is_dir() and d.resolve() != own_path and (name := crew_name(d))}


SOURCE = re.compile(r"^(?:https://github\.com/|git@github\.com:|github\.com/)?(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)"
                    r"(?:\.git)?/?(?:@(?P<ref>[\w./-]+))?$")


def parse_source(text: str) -> tuple[str, str, str | None]:
    """(clone URL, folder name, ref) from `owner/repo`, a GitHub URL or `git@github.com:owner/repo`, plus `@ref`."""
    if not (m := SOURCE.match(text.strip())):
        raise ValueError(f"`{text}` is not owner/repo or a GitHub URL")
    return f"https://github.com/{m['owner']}/{m['repo']}", m["repo"], m["ref"]


# The crews folder can be the owner's git repository, crewkit and each crew a pinned submodule, so
# `git clone --recursive` sets up another machine. It never pushes.

HOME_README = """# crewkit home

This folder is your crewkit home: crewkit and each crew you installed or built, each a git submodule pinned at the
release it runs. It's your own repository; crewkit commits here when a crew is installed, upgraded or created, and
never pushes it anywhere.

To set up another machine from it, once you've pushed it somewhere private:

    git clone --recursive <this repository> ~/crewkit
    ~/crewkit/crewkit/install.sh --home ~/crewkit

Each crew's environment (its `.venv`) is rebuilt there, never committed.
"""


def is_repo(folder: Path) -> bool:
    """Whether `folder` is itself the top of a git repository (not merely inside one)."""
    try:
        return Path(git("rev-parse", "--show-toplevel", cwd=folder)).resolve() == folder.resolve()
    except OSError:
        return False


def _commit(base: Path, message: str) -> str | None:
    if not git("diff", "--cached", "--name-only", cwd=base):
        return None
    who = [] if git("config", "user.email", cwd=base, check=False) else ["-c", "user.name=crewkit",
                                                                         "-c", "user.email=crewkit@localhost"]
    git(*who, "commit", "--quiet", "-m", message, cwd=base)
    return git("rev-parse", "--short", "HEAD", cwd=base)


def _pinned(base: Path) -> set[str]:
    out = git("config", "--file", ".gitmodules", "--get-regexp", r"submodule\..*\.path", cwd=base, check=False)
    return {line.split(" ", 1)[1] for line in out.splitlines() if " " in line}


def sync(message: str | None = None) -> list[str]:
    """Make each crew with a remote a submodule of the home repository, stage its commit, and commit once.
    A crew with no remote is named and left out; nothing happens if the crews folder isn't a repository."""
    base = crews_dir()
    if not is_repo(base):
        return []
    said, changed, pinned, own = [], [], _pinned(base), clone()
    folders = {**({"crewkit": own} if own and own.parent.resolve() == base.resolve() else {}), **crews()}
    for name, folder in folders.items():
        rel = folder.resolve().relative_to(base.resolve()).as_posix()
        if rel not in pinned:
            url = git("remote", "get-url", "origin", cwd=folder, check=False)
            if not url:
                said.append(f"{name} has no remote yet, so the home repository leaves it out until it has one")
                continue
            git("submodule", "add", "--quiet", url, rel, cwd=base)
            said.append(f"{name} added to the home repository as a submodule")
        git("add", rel, cwd=base)
        changed.append(name)
    git("add", "--", *[p for p in (".gitmodules", "README.md") if (base / p).exists()], cwd=base)
    described = (f"{n} {git('describe', '--tags', '--always', 'HEAD', cwd=folders[n], check=False) or '?'}"
                 for n in changed)
    if sha := _commit(base, message or "crewkit home: " + ", ".join(described)):
        said.append(f"home repository commit {sha}")
    return said


def restore() -> list[str]:
    """Check out each submodule the home repository pins but this machine lacks; a checked-out one stays put."""
    base = crews_dir()
    if not is_repo(base):
        return []
    missing = [line.split()[1] for line in git("submodule", "status", cwd=base).splitlines() if line.startswith("-")]
    if missing:
        git("submodule", "update", "--init", "--quiet", "--", *missing, cwd=base)
    return [f"checked out {m}, as the home repository pins it" for m in missing]


def remote() -> str:
    """The home repository's first remote, empty for none."""
    base = crews_dir()
    return git("remote", cwd=base, check=False).split("\n")[0] if is_repo(base) else ""


def init() -> list[str]:
    """Make the crews folder the owner's home repository (git init, a README), then sync. Idempotent."""
    base = crews_dir()
    base.mkdir(parents=True, exist_ok=True)
    said = []
    if not is_repo(base):
        git("init", "--quiet", cwd=base)
        said.append(f"{base} is now a git repository: your crewkit home")
    if not (base / "README.md").exists():
        (base / "README.md").write_text(HOME_README)
    return said + sync("crewkit home: crewkit and its crews, each pinned")
