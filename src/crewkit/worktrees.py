# Worktrees live beside their repository, never inside it: <parent>/<repo>.worktrees/<name>. Inside the repository a
# worktree is a second copy of the code that every tool scanning the repository reads (linters, test runners, editor
# indexers), that Node resolves packages through, and that deleting the repository deletes with it. One shared folder
# for every repository (~/Developer/wt) avoids that but loses which repository and session a worktree belongs to.
#
#   crewkit worktree add <repo> <name> [--branch b] [--base ref | --detach ref]
#   crewkit worktree list [<repo>]          each worktree: where it is, its branch, and whether removing it loses work
#   crewkit worktree prune [<repo>] [--yes] remove the ones that lose nothing (clean, pushed or merged)
#   crewkit worktree move [<repo>] [--yes]  move worktrees made inside the repository to the sibling folder
#   crewkit worktree hook create|remove     Claude Code's WorktreeCreate and WorktreeRemove hooks
#
# The hooks put the worktrees Claude Code makes itself (a subagent's isolation "worktree", `claude --worktree`,
# EnterWorktree) in the sibling folder too, in place of <repo>/.claude/worktrees/.
import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SUFFIX = ".worktrees"


def _git(*args: str, cwd: Path, check: bool = True) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout.strip() if done.returncode == 0 else ""


def repository(folder: Path) -> Path:
    """The main checkout of the repository `folder` is in, from the repository itself or any of its worktrees."""
    common = _git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=Path(folder))
    return Path(common).parent.resolve()


def home(repo: Path) -> Path:
    """Where the repository's worktrees live: the folder beside it named <repo>.worktrees."""
    repo = Path(repo).resolve()
    return repo.parent / f"{repo.name}{SUFFIX}"


def path(repo: Path, name: str) -> Path:
    if not name or "/" in name or name.startswith("."):
        raise ValueError(f"`{name}` is not a worktree name (one folder name, not starting with a dot)")
    return home(repo) / name


def add(repo: Path, name: str, *, branch: str | None = None, base: str = "HEAD", detach: bool = False) -> Path:
    """Make the worktree `name` beside `repo`: on a new branch `branch` cut from `base`, an existing branch `branch`,
    or detached at `base`."""
    repo = repository(repo)
    where = path(repo, name)
    where.parent.mkdir(parents=True, exist_ok=True)
    if detach:
        _git("worktree", "add", "--quiet", "--detach", str(where), base, cwd=repo)
    elif branch and _git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=repo, check=False):
        _git("worktree", "add", "--quiet", str(where), branch, cwd=repo)
    else:
        _git("worktree", "add", "--quiet", "-b", branch or name, str(where), base, cwd=repo)
    return where


@dataclass
class Worktree:
    path: Path
    branch: str  # empty when detached
    head: str
    place: str  # "beside" (the sibling folder), "inside" (within the repository) or "elsewhere"
    changes: int = 0  # files modified or untracked
    unpushed: int = 0  # commits on no remote branch and not on the default branch: work that exists only here
    merged: bool = False  # its branch is merged into the repository's default branch
    locked: bool = False

    @property
    def keeps_work(self) -> bool:
        return bool(self.changes or self.unpushed or self.locked)

    def describe(self) -> str:
        what = [f"branch {self.branch}" if self.branch else f"detached at {self.head[:8]}"]
        what += [f"{self.changes} changed file{'s' * (self.changes != 1)}"] if self.changes else []
        what += [f"{self.unpushed} unpushed commit{'s' * (self.unpushed != 1)}"] if self.unpushed else []
        what += ["merged"] if self.merged else []
        what += ["locked"] if self.locked else []
        return ", ".join(what)


def default_branch(repo: Path) -> str:
    ref = _git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", cwd=repo, check=False)
    if ref:
        return ref
    for b in ("main", "master"):
        if _git("rev-parse", "--verify", "--quiet", f"refs/heads/{b}", cwd=repo, check=False):
            return b
    return "HEAD"


def listing(repo: Path) -> list[Worktree]:
    """Every linked worktree of the repository (not the main checkout), with what removing it would lose."""
    repo = repository(repo)
    beside, base = home(repo), default_branch(repo)
    found: list[dict[str, str]] = []
    entry: dict[str, str] = {}
    for line in _git("worktree", "list", "--porcelain", cwd=repo).splitlines() + [""]:
        if not line:
            if entry and Path(entry["worktree"]).resolve() != repo:
                found.append(entry)
            entry = {}
            continue
        key, _, value = line.partition(" ")
        entry[key] = value
    out = []
    for e in found:
        where = Path(e["worktree"]).resolve()
        place = ("beside" if where.parent == beside else "inside" if where.is_relative_to(repo) else "elsewhere")
        wt = Worktree(where, e.get("branch", "").removeprefix("refs/heads/"), e.get("HEAD", ""), place,
                      locked="locked" in e)
        if where.is_dir():
            wt.changes = len(_git("status", "--porcelain", cwd=where, check=False).splitlines())
            wt.unpushed = len(_git("rev-list", "HEAD", "--not", "--remotes", *([base] if base != "HEAD" else []),
                                   cwd=where, check=False).splitlines())
            wt.merged = base != "HEAD" and subprocess.run(
                ["git", "merge-base", "--is-ancestor", "HEAD", base], cwd=where, capture_output=True).returncode == 0
        out.append(wt)
    return out


def remove(repo: Path, wt: Worktree) -> str:
    """Remove a worktree that keeps no work, and its branch when that branch is merged. Never forces."""
    if wt.keeps_work:
        raise RuntimeError(f"{wt.path} holds work ({wt.describe()}); not removed")
    _git("worktree", "remove", str(wt.path), cwd=repo)
    if wt.branch and wt.merged:
        _git("branch", "-d", wt.branch, cwd=repo, check=False)
    folder = home(repo)
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
    return f"removed {wt.path}" + (f" and its merged branch {wt.branch}" if wt.branch and wt.merged else "")


def move(repo: Path, wt: Worktree) -> str:
    target = path(repo, wt.path.name)
    if target.exists():
        raise RuntimeError(f"{target} exists; {wt.path} not moved")
    if wt.locked:
        raise RuntimeError(f"{wt.path} is locked; not moved")
    target.parent.mkdir(parents=True, exist_ok=True)
    _git("worktree", "move", str(wt.path), str(target), cwd=repo)
    return f"moved {wt.path} to {target}"


def hook(action: str, event: dict) -> int:
    """Claude Code's WorktreeCreate (stdin: cwd, name; print the path last) and WorktreeRemove (stdin: worktree_path).
    A non-zero exit fails the creation; a removal that leaves the folder in place (it holds work) is reported."""
    try:
        if action == "create":
            repo = repository(Path(event.get("cwd") or "."))
            name = event.get("name") or ""
            where = add(repo, name, branch=f"worktree-{name}")
            print(f"crewkit: worktree {name} beside the repository", file=sys.stderr)
            print(where)
            return 0
        where = Path(event.get("worktree_path") or "")
        if not where.is_dir():
            return 0
        repo = repository(where)
        wt = next((w for w in listing(repo) if w.path == where.resolve()), None)
        if wt is None:
            return 0
        print(f"crewkit: {remove(repo, wt)}", file=sys.stderr)
        return 0
    except (RuntimeError, ValueError, OSError) as e:
        print(f"crewkit worktree hook: {e}", file=sys.stderr)
        return 1


def _repos(arg: str | None) -> list[Path]:
    return [repository(Path(arg or ".").expanduser())]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit worktree", description="Worktrees beside their repository.")
    sub = ap.add_subparsers(dest="action", required=True)
    a_add = sub.add_parser("add", help="make a worktree in <repo>.worktrees/")
    a_add.add_argument("repo")
    a_add.add_argument("name")
    a_add.add_argument("--branch", help="the branch (new from --base, or existing); default: the name")
    a_add.add_argument("--base", default="HEAD")
    a_add.add_argument("--detach", action="store_true", help="detached at --base, no branch")
    for word, text in (("list", "each worktree and what removing it would lose"),
                       ("prune", "remove the worktrees that hold no work"),
                       ("move", "move worktrees inside the repository to <repo>.worktrees/")):
        p = sub.add_parser(word, help=text)
        p.add_argument("repo", nargs="?", help="default: the repository of the current folder")
        if word != "list":
            p.add_argument("--yes", action="store_true", help="the owner approved the plan just shown")
    a_hook = sub.add_parser("hook", help="Claude Code's WorktreeCreate / WorktreeRemove hook (reads stdin)")
    a_hook.add_argument("event", choices=("create", "remove"))
    a = ap.parse_args(argv)

    if a.action == "hook":
        try:
            event = json.load(sys.stdin)
        except ValueError:
            event = {}
        return hook(a.event, event)
    try:
        if a.action == "add":
            print(add(Path(a.repo).expanduser(), a.name, branch=a.branch, base=a.base, detach=a.detach))
            return 0
        (repo,) = _repos(a.repo)
        found = listing(repo)
        if a.action == "list":
            for w in found:
                flag = "keeps work" if w.keeps_work else "removable"
                print(f"{w.place:9} {flag:10} {w.path}  ({w.describe()})")
            print(f"{len(found)} worktree{'s' * (len(found) != 1)} of {repo}; they belong in {home(repo)}")
            return 0
        chosen = ([w for w in found if not w.keeps_work] if a.action == "prune"
                  else [w for w in found if w.place == "inside"])
        if not chosen:
            print(f"crewkit worktree {a.action}: nothing to do in {repo}")
            return 0
        if not a.yes:
            for w in chosen:
                print(f"would {'remove' if a.action == 'prune' else 'move'} {w.path}  ({w.describe()})")
            kept = [w for w in found if w.keeps_work and a.action == "prune"]
            for w in kept:
                print(f"keeps {w.path}  ({w.describe()})")
            print(f"next: show the owner this plan; on their yes run `crewkit worktree {a.action} {repo} --yes`")
            return 0
        code = 0
        for w in chosen:
            try:
                print(remove(repo, w) if a.action == "prune" else move(repo, w))
            except RuntimeError as e:
                print(e)
                code = 1
        return code
    except (RuntimeError, ValueError) as e:
        print(f"crewkit worktree: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
