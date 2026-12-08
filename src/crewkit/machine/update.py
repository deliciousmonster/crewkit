"""`<crew> update`: is the clone behind its remote, or its crewkit pin behind the newest tag? Changes nothing;
the answer is cached in ~/.config/<crew>/update-check.json for the day, so a busy day asks GitHub once."""
import datetime
import json
import re
import shlex
import subprocess
import tomllib
from functools import partial
from pathlib import Path

from crewkit.git import git
from crewkit.machine.install import InstallError, _kind

TIMEOUT = 8  # seconds per git call
_git = partial(git, timeout=TIMEOUT)


def _version(tag: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
    return tuple(map(int, m.groups())) if m else None


def pin(root: Path) -> tuple[str, str] | None:
    """(git url, tag) of the crewkit source the crew's pyproject pins, or None when it pins none."""
    src = tomllib.loads((root / "pyproject.toml").read_text()).get("tool", {}).get("uv", {}).get("sources", {})
    s = src.get("crewkit") or {}
    return (s["git"], s["tag"]) if s.get("git") and s.get("tag") else None


def newest_tag(url: str, git=_git) -> str | None:
    refs = git("ls-remote", "--tags", "--refs", url).splitlines()
    tags = [t for r in refs if _version(t := r.rsplit("refs/tags/", 1)[-1])]
    return max(tags, key=lambda t: _version(t) or ()) if tags else None


def newer_tag(url: str, pinned: str, git=_git) -> str | None:
    """The newest x.y.z tag at `url` if newer than `pinned`, else None; ValueError when either has no x.y.z tag."""
    if not (have := _version(pinned)):
        raise ValueError(f"the pin {pinned} is not an x.y.z tag")
    if not (new := newest_tag(url, git)):
        raise ValueError(f"{url} has no x.y.z tag")
    return new if (_version(new) or ()) > have else None


def _ancestor(root: Path, older: str, newer: str, git) -> bool:
    try:
        git("merge-base", "--is-ancestor", older, newer, cwd=root)
        return True
    except OSError:
        return False


def clone_state(root: Path, git=_git) -> str:
    """'current', 'ahead', 'behind', 'diverged', or 'unfetched' when the upstream tip is missing (it never fetches)."""
    up = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", cwd=root).strip()  # origin/main
    remote, branch = up.split("/", 1)
    heads = git("ls-remote", remote, f"refs/heads/{branch}", cwd=root).split()
    if not heads:
        raise InstallError(f"{remote} has no branch {branch}, which {root} tracks; point the clone at another "
                           f"(`git -C {shlex.quote(str(root))} branch --set-upstream-to=<remote>/<branch>`) and run "
                           "update again")
    theirs = heads[0]
    ours = git("rev-parse", "HEAD", cwd=root).strip()
    if theirs == ours:
        return "current"
    try:
        git("cat-file", "-e", f"{theirs}^{{commit}}", cwd=root)
    except OSError:
        return "unfetched"
    if _ancestor(root, theirs, ours, git):
        return "ahead"
    return "behind" if _ancestor(root, ours, theirs, git) else "diverged"


def _key(root: Path, pinned: tuple[str, str] | None, today: str, git) -> dict:
    """What a check looks at: day, clone, commit and pin; a kept answer serves only the same key."""
    try:
        head = git("rev-parse", "HEAD", cwd=root).strip()
    except (OSError, subprocess.TimeoutExpired):
        head = None  # not a clone: the check says so and keeps nothing
    return {"date": today, "root": str(root), "head": head, "pin": list(pinned) if pinned else None}


def _kept(cache: Path, key: dict, cmd: str) -> list[str] | None:
    """The answer kept for `key`, or None. InstallError, writing nothing, for a shape this code didn't write."""
    again = f"; delete it, or run `{cmd} update --force` to ask again and replace it"
    try:
        text = cache.read_text()
    except (OSError, ValueError) as e:
        raise InstallError(f"{cache} cannot be read ({e}){again}") from e
    try:
        kept = json.loads(text)
    except ValueError:
        return None  # not JSON at all: asked again and replaced, as it always was
    if not isinstance(kept, dict):
        raise InstallError(f"{cache} holds {_kind(kept)}, not a kept answer{again}")
    if any(kept.get(k) != v for k, v in key.items()):
        return None
    lines = kept.get("lines")
    if not isinstance(lines, list) or not all(isinstance(l, str) for l in lines):
        raise InstallError(f"{cache} holds a kept answer with no list of lines{again}")
    return [*lines, f"(checked earlier today; `{cmd} update --force` asks again)"]


def _headline(behind: bool, checked: list[str], unchecked: list[str]) -> str:
    """Names what was and was not looked at, since "up to date" would claim more than the check did."""
    if behind:
        return "update: something is behind"
    if not unchecked:
        return "update: up to date"
    if not checked:
        return f"update: not checked: {' and '.join(unchecked)}"
    return f"update: {' and '.join(checked)} not behind; {' and '.join(unchecked)} not checked"


def check(root: Path, name: str, cache: Path | None = None, force: bool = False, today: str | None = None,
          git=_git, *, command: str | None = None) -> list[str]:
    """Report lines, the first saying whether anything is behind. Never raises for a network failure; InstallError
    for a malformed kept answer or a tracked branch the remote no longer has."""
    cmd, p = command or name, pin(root)
    key = _key(root, p, today or datetime.date.today().isoformat(), git) if cache else {}
    if cache and not force and cache.is_file() and (kept := _kept(cache, key, cmd)) is not None:
        return kept
    lines, behind, checked, unchecked = [], False, [], []
    try:
        state, q = clone_state(root, git), shlex.quote(str(root))
        behind |= state not in ("current", "ahead")
        checked.append("the clone")
        said = {"behind": f"behind; `git -C {q} pull --ff-only`, then `{cmd} install`",
                "unfetched": f"the remote has moved on since the last fetch, so behind or diverged; `git -C {q} fetch`,"
                             f" then `{cmd} update --force` tells which"}
        lines.append(f"{name} clone: {said.get(state, state)}")
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        unchecked.append("the clone")
        lines.append(f"{name} clone: not checked ({e})")
    if p:
        try:
            new = newer_tag(*p, git)
            checked.append("the crewkit pin")
            behind |= bool(new)
            lines.append(f"crewkit: {name} pins {p[1]}, newest is {new}; bump the tag in pyproject.toml, `uv lock`, "
                         f"run the tests, `{cmd} install`" if new else f"crewkit: {p[1]} is the newest")
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            unchecked.append("the crewkit pin")
            lines.append(f"crewkit: not checked ({e})")
    lines.insert(0, _headline(behind, checked, unchecked))
    if cache and not unchecked:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({**key, "lines": lines}))
        except OSError as e:
            lines.append(f"(answer not kept in {cache}: {e})")
    return lines
