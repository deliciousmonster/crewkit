"""crewkit's own commands (setup, install, list, upgrade, remove, home), run through the /crewkit skill.
Nothing changes the agent's configuration, or runs the crew's code, without `--yes`."""

from __future__ import annotations

import argparse
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from crewkit.git import GitError, git
from crewkit.machine import home
from crewkit.machine.install import crew_config, install, plan, short, uninstall
from crewkit.machine.new import version
from crewkit.machine.spec import InstallError, Spec, config_dir, doctor, load_spec
from crewkit.machine.update import newest_tag

SYNC_TIMEOUT = 600
TEST_TIMEOUT = 900


def _run(argv: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)


def _tag(root: Path) -> str | None:
    try:
        return git("describe", "--tags", "--exact-match", "HEAD", cwd=root) or None
    except GitError:
        return None


def _newest(url: str) -> str | None:
    try:
        return newest_tag(url)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _changes(said: list[str]) -> list[str]:
    """An install's report less what was already said: the prerequisite rows and the restart reminder."""
    return [s for s in said if not s.startswith(("[", "restart ", "crew path "))]


def _say(lines: list[str], nexts: list[str]) -> None:
    for line in lines:
        print(short(line))
    for line in nexts:
        print(f"next: {short(line)}")


def setup(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="crewkit setup", description="Install /crewkit for this agent; save choices.")
    ap.add_argument("--crews", type=Path, help="the folder crews are cloned and created in")
    ap.add_argument("--backend", choices=home.BACKENDS, help="how a crew's headless runs bill")
    a = ap.parse_args(argv)
    saved = home.save(crews=str(a.crews.expanduser().resolve()) if a.crews else None, backend=a.backend)
    lines = [f"crewkit {version()}, a command-line tool you drive through Claude Code"]
    nexts: list[str] = []

    code, report = doctor(None)
    lines += [*report, f"[{'ok  ' if shutil.which('claude') else 'warn'}] Claude Code CLI (claude)"]

    clone = home.clone()
    if clone is None:
        lines.append("[warn] crewkit is not running from a clone, so /crewkit can't be installed; "
                     "use install.sh (https://github.com/deliciousmonster/crewkit)")
    else:
        lines += [f"  {line}" for line in _changes(install(load_spec(clone)))]
        lines += ["/crewkit installed",
                  "worktrees: every worktree Claude Code makes goes beside its repository, in <repo>.worktrees/<name>, "
                  "not <repo>/.claude/worktrees/ (crewkit's WorktreeCreate hook); `crewkit worktree move <repo>` "
                  "brings existing ones over"]

    crews = home.crews_dir()
    lines += home.restore()
    found = home.crews()
    lines.append(f"crews folder: {crews}" + ("" if "crews" in saved else " (default, not yet confirmed)"))
    lines += [f"  crew {n}: {p}" for n, p in found.items()] or ["  no crews yet"]
    lines.append(f"headless runs bill: {saved.get('backend') or 'not chosen'}")
    repo = home.is_repo(crews) if crews.is_dir() else False
    lines.append(f"home repository: {'yes, each crew a pinned submodule' if repo else 'no'}")

    if code:
        nexts.append("tell the owner which prerequisites failed above and how to fix each; fix none without their yes")
    if "crews" not in saved:
        nexts.append(f"ask the owner where crews should live (default {crews}), then run "
                     f"`crewkit setup --crews <folder>`")
    if not saved.get("backend"):
        nexts.append("ask the owner how a crew's headless runs should bill: `plan` (their own sign-in to this agent, "
                     "no key) or `api` (an API key), then run `crewkit setup --backend plan|api`")
    for name, folder in found.items():
        if not (config_dir(name) / "install.json").is_file():
            nexts.append(f"{name} is in the crews folder but not installed; ask the owner whether to "
                         f"install it, then run `crewkit install {folder}` and show them the plan")
    if not repo and "crews" in saved:
        nexts.append("offer the owner to keep the crews folder as their own git repository, each crew a submodule "
                     "pinned at its release (nothing is pushed anywhere); on their yes run `crewkit home init`")
    nexts.append("tell the owner to restart the agent (or open a new session) so the crewkit skill loads, and that "
                 "they start it with `/crewkit`: `install <owner/repo>` for an existing crew, `new` to "
                 "build one")
    _say(lines, nexts)
    return code


def fetch(source: str) -> tuple[Path, list[str]]:
    """Clone or refresh `source` in the crews folder at its newest release tag (or @ref); build its environment."""
    said: list[str] = []
    local = Path(source).expanduser()
    if local.is_dir():
        return local.resolve(), [f"local crew folder {local.resolve()}"]
    url, folder, ref = home.parse_source(source)
    dest = home.crews_dir() / folder
    if (dest / ".git").is_dir():
        origin = git("remote", "get-url", "origin", cwd=dest)
        if origin.rstrip("/").removesuffix(".git") != url:
            raise InstallError(f"{dest} is a clone of {origin}, not {url}; move it aside or pick another crews folder")
        if git("status", "--porcelain", cwd=dest):
            raise InstallError(f"{dest} has uncommitted changes; nothing fetched")
        git("fetch", "--quiet", "--tags", "origin", cwd=dest)
        said.append(f"fetched {url} into existing {dest}")
    elif dest.exists():
        raise InstallError(f"{dest} exists and is not a clone of {url}; move it aside")
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--quiet", url, str(dest))
        said.append(f"cloned {url} into {dest}")
    ref = ref or _newest(url)
    if ref:
        git("-c", "advice.detachedHead=false", "checkout", "--quiet", ref, cwd=dest)
        said.append(f"at {ref}")
    else:
        said.append("no release tag; at the default branch")
    return dest, said


def check(root: Path) -> tuple[Spec, list[str], bool]:
    """Build the crew's environment and lint it; (spec, lines, ok). Runs none of the crew's own code."""
    spec = load_spec(root)
    sync = _run(["uv", "sync", "--quiet"], root, SYNC_TIMEOUT)
    if sync.returncode:
        return spec, [f"[FAIL] uv sync: {sync.stderr.strip()[-400:]}"], False
    lines = ["[ok  ] environment built (uv sync)"]
    if crew_config(spec) is None:
        return spec, [*lines, "[FAIL] no src/<package>/config/: a crew holds crewkit's schema there"], False
    lint_run = _run(["uv", "run", "--quiet", "python", "-c",
                     "import sys; from crewkit.machine import install; sys.exit(install.main(['lint', '--root', '.']))"],
                    root, SYNC_TIMEOUT)
    ok = lint_run.returncode == 0
    lines += [f"  {line}" for line in lint_run.stdout.strip().splitlines()]
    lines.append(f"[{'ok  ' if ok else 'FAIL'}] crewkit lint")
    return spec, lines, ok


def tests(root: Path) -> tuple[bool, str]:
    if not (root / "tests").is_dir():
        return True, "no tests/ folder"
    r = _run(["uv", "run", "--quiet", "python", "-m", "unittest", "discover", "-s", "tests"], root, TEST_TIMEOUT)
    return r.returncode == 0, (r.stderr.strip().splitlines() or ["(no output)"])[-1]


def install_source(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="crewkit install", description="Install a crew from GitHub or a folder.")
    ap.add_argument("source", help="owner/repo, a GitHub URL, either with @tag, or a local folder")
    ap.add_argument("--yes", action="store_true", help="the owner approved the plan: run the tests and install")
    ap.add_argument("--force", action="store_true", help="move a conflicting file aside and replace it")
    a = ap.parse_args(argv)
    root, lines = fetch(a.source)
    spec, checked, ok = check(root)
    lines += checked
    if not ok:
        _say(lines, ["tell the owner the crew failed its checks above; nothing was installed"])
        return 1
    code, report = doctor(spec)
    lines += [*report, "install would add:", *[f"  {line}" for line in plan(spec)]]
    if code:
        _say(lines, ["tell the owner which prerequisites failed and how to fix each; install after they are fixed"])
        return 1
    if not a.yes:
        _say(lines, [f"show the owner this plan and ask whether to install {spec.name}; on their yes run "
                     f"`crewkit install {shlex.quote(a.source)} --yes`. Its tests run then, before anything is "
                     "installed"])
        return 0
    passed, tail = tests(root)
    lines.append(f"[{'ok  ' if passed else 'FAIL'}] the crew's tests: {tail}")
    if not passed:
        _say(lines, ["tell the owner the crew's own tests failed; nothing was installed"])
        return 1
    lines += [f"  {line}" for line in _changes(install(spec, force=a.force))]
    lines += [f"  {line}" for line in home.sync(f"crewkit home: install {spec.name} {_tag(root) or ''}".strip())]
    skills = " or ".join(f"`/{s}`" for s in spec.skills)
    _say(lines, [f"tell the owner {spec.name} is installed; after a restart of the agent they start it with {skills}, "
                 "in the folder they want it to work in"])
    return 0


def list_crews(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="crewkit list", description="The crews in the crews folder.").parse_args(argv)
    found = home.crews()
    print(short(f"crews folder: {home.crews_dir()}"))
    for name, root in found.items():
        try:
            spec = load_spec(root)
            skills = ", ".join(f"/{s}" for s in spec.skills)
        except InstallError as e:
            skills = f"(unreadable: {e})"
        installed = (config_dir(name) / "install.json").is_file()
        print(short(f"{name}  {_tag(root) or 'untagged'}  {'installed' if installed else 'not installed'}  "
                          f"{skills}  {root}"))
    if not found:
        print("no crews; `crewkit install <owner/repo>` or `crewkit new <name>`")
    return 0


def upgrade(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="crewkit upgrade", description="Move a crew to its newest release tag.")
    ap.add_argument("crew")
    ap.add_argument("--yes", action="store_true", help="the owner approved: check out the tag, test and reinstall")
    ap.add_argument("--now", action="store_true", help="upgrade even while a session of the crew may be running")
    a = ap.parse_args(argv)
    root = home.crews().get(a.crew)
    if root is None:
        raise InstallError(f"no crew `{a.crew}` in {home.crews_dir()}")
    current = _tag(root)
    url = git("remote", "get-url", "origin", cwd=root)
    newest = _newest(url)
    if not newest or newest == current:
        print(f"{a.crew}: {current or 'untagged'} is the newest release")
        return 0
    git("fetch", "--quiet", "--tags", "origin", cwd=root)
    lines = [f"{a.crew}: {current or 'untagged'} -> {newest}"]
    if current:
        log = git("log", "--oneline", f"{current}..{newest}", cwd=root).splitlines()
        lines += [f"  {line}" for line in log[:30]] + ([f"  ... {len(log) - 30} more"] if len(log) > 30 else [])
        changed = git("diff", "--name-only", current, newest, "--", "pyproject.toml", ".claude", cwd=root).split()
        if changed:
            lines.append(f"  changes what install writes (hooks, permissions, agents): {', '.join(changed)}")
    if not a.yes:
        _say(lines, [f"show the owner these changes and ask whether to upgrade; on their yes run "
                     f"`crewkit upgrade {a.crew} --yes`"])
        return 0
    if git("status", "--porcelain", cwd=root):
        raise InstallError(f"{root} has uncommitted changes; nothing upgraded")
    if (busy := running(root)) and not a.now:
        _say([f"{a.crew}: {len(busy)} process{'es' * (len(busy) != 1)} running from its environment, so a session "
              "may be open:", *[f"  {b[:140]}" for b in busy[:5]]],
             [f"an upgrade rebuilds {a.crew}'s environment, which every open session of it runs from; ask the owner to "
              f"finish those sessions first, or on their word run `crewkit upgrade {a.crew} --yes --now`"])
        return 1
    git("-c", "advice.detachedHead=false", "checkout", "--quiet", newest, cwd=root)
    spec, checked, ok = check(root)
    passed, tail = tests(root) if ok else (False, "not run")
    lines += [*checked, f"[{'ok  ' if passed else 'FAIL'}] the crew's tests: {tail}"]
    if not (ok and passed):
        if current:
            git("-c", "advice.detachedHead=false", "checkout", "--quiet", current, cwd=root)
            _run(["uv", "sync", "--quiet"], root, SYNC_TIMEOUT)
        _say(lines, [f"tell the owner {newest} failed its checks, so {a.crew} stays at {current}"])
        return 1
    lines += [f"  {line}" for line in _changes(install(spec))]
    lines += [f"  {line}" for line in home.sync(f"crewkit home: upgrade {a.crew} to {newest}")]
    _say(lines, [f"tell the owner {a.crew} is at {newest}; restart the agent to load it"])
    return 0


def running(root: Path) -> list[str]:
    """Processes running from the crew's environment (its hooks and tools in an open session), as `pid command`."""
    venv = str(root.resolve() / ".venv")
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line.strip() for line in out.splitlines() if venv in line]


def remove(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="crewkit remove", description="Uninstall a crew from the agent; keep its folder.")
    ap.add_argument("crew")
    a = ap.parse_args(argv)
    lines = uninstall(a.crew)
    root = home.crews().get(a.crew)
    _say(lines, [f"tell the owner {a.crew} is uninstalled" + (f"; its folder {root} is kept, and deleting it is "
                 "theirs to do" if root else "")])
    return 0


def home_cmd(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="crewkit home", description="The crews folder as the owner's git repository.")
    ap.add_argument("action", choices=("init", "sync"), help="init: make it one; sync: record each crew's commit")
    ap.add_argument("--crews", type=Path, help="init: the crews folder, saved as crewkit's choice")
    a = ap.parse_args(argv)
    if a.crews:
        home.save(crews=str(a.crews.expanduser().resolve()))
    lines = home.init() if a.action == "init" else home.sync()
    if not home.is_repo(home.crews_dir()):
        _say([f"{home.crews_dir()} is not a git repository"], ["run `crewkit home init` on the owner's yes"])
        return 1
    _say(lines or ["home repository: already current"],
         ["ask the owner whether to push the home repository somewhere private, so another machine can clone it "
          "(`git clone --recursive`); never push it without their yes"]
         if a.action == "init" and not home.remote() else [])
    return 0


def run(func, argv: list[str]) -> int:
    try:
        return func(argv)
    except (InstallError, ValueError, OSError, subprocess.TimeoutExpired) as e:
        print(f"crewkit: {e}", file=sys.stderr)
        return 1


COMMANDS = {"setup": setup, "list": list_crews, "upgrade": upgrade, "remove": remove, "home": home_cmd}
