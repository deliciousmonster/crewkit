# A crew's workspace: <workdir>/agents/<crew>/, or <workdir>/agents/ for a folder's only crew, holding one record copied
# from the crew's templates/workspace/ and kept by whatever versions <workdir> (git, a synced drive, nothing).
import fnmatch
import os
import re
import subprocess
from pathlib import Path

import yaml

SYNCED = re.compile(r"/(Google Drive|GoogleDrive|CloudStorage|Mobile Documents|Dropbox|OneDrive)(/|$)")
SKIP = {".git", "node_modules", "target", "dist", "build", ".venv", "worktrees", ".wt", "vendor"}


def git(folder: Path, *args: str) -> str | None:
    done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else None


def vcs_of(folder: Path) -> str:
    """How a folder is versioned: git, drive (a cloud-synced folder) or none."""
    if git(folder, "rev-parse", "--show-toplevel") is not None:
        return "git"
    return "drive" if SYNCED.search(str(Path(folder).resolve())) else "none"


def workdir_of(path: str | Path | None, dirs: list[str], marker: str | None = None) -> Path:
    """The working directory a path names; a path inside one of `dirs` (agents/<crew>, or agents) means the folder
    that holds it. With `marker`, a file relative to the workspace, a folder counts only when it holds one, so a
    project's own agents/ code is never taken for a record."""
    p = Path(path).expanduser().resolve() if path else Path.cwd()
    p = p.parent if p.is_file() else p
    for d in [p, *p.parents]:
        for ws in dirs:
            if str(d).endswith("/" + ws) and (marker is None or (d / marker).is_file()):
                return Path(str(d)[: -len(ws) - 1])
    if not p.is_dir():
        raise NotADirectoryError(p)
    return p


def machine_ignores() -> list[str]:
    """The patterns of this machine's global gitignore (core.excludesFile, else $XDG_CONFIG_HOME/git/ignore): the
    files an OS or an editor makes, like Finder's, which no crew names and crewkit never reads, copies or writes."""
    path = subprocess.run(["git", "config", "--global", "--get", "core.excludesFile"], capture_output=True,
                          text=True).stdout.strip()
    f = Path(os.path.expanduser(path)) if path else \
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "git" / "ignore"
    try:
        lines = f.read_text(errors="replace").splitlines()
    except OSError:
        return []
    return [line.strip() for line in lines if line.strip() and not line.startswith(("#", "!"))]


def ignored(rel: str, is_dir: bool, patterns: list[str]) -> bool:
    """Whether a path relative to a workspace matches one of the gitignore `patterns`: a pattern with no slash matches
    any one name in it, one with a slash the path from the top (after a leading `**/`, from any folder); a trailing
    slash matches a folder only."""
    parts = rel.strip("/").split("/")
    for pat in patterns:
        folder_only, pat = pat.endswith("/"), pat.rstrip("/")
        deep, pat = pat.startswith("**/"), pat.removeprefix("**/")
        anchored, pat = "/" in pat, pat.lstrip("/")
        for i in range(1, len(parts) + 1):
            if folder_only and i == len(parts) and not is_dir:
                continue
            tails = ["/".join(parts[j:i]) for j in range(i)] if deep and anchored else \
                ["/".join(parts[:i])] if anchored else [parts[i - 1]]
            if any(fnmatch.fnmatchcase(t, pat) for t in tails):
                return True
    return False


def files_under(root: Path, patterns: list[str] | None = None) -> list[Path]:
    """Every file under `root`, sorted, less what the machine's global gitignore matches."""
    patterns = machine_ignores() if patterns is None else patterns
    out = []
    for d, dirs, names in os.walk(root):
        rel = os.path.relpath(d, root)
        rel = "" if rel == "." else rel + "/"
        dirs[:] = sorted(x for x in dirs if not ignored(rel + x, True, patterns))
        out += [Path(d) / n for n in names if not ignored(rel + n, False, patterns)]
    return sorted(out)


def skeleton(template: Path, vcs: str) -> dict[str, str]:
    """The template's files by relative path, with {{vcs}} filled in."""
    return {str(f.relative_to(template)): f.read_text().replace("{{vcs}}", vcs) for f in files_under(template)}


def init(workdir: Path, ws: Path, template: Path, *, sdlc: bool = False) -> list[str]:
    """Copy the template into `ws`, never overwriting; with `sdlc`, then the SDLC deliverables the crew's template
    lacks. Returns the files written."""
    written = []
    for rel, text in skeleton(template, vcs_of(workdir)).items():
        dst = ws / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(text)
            written.append(rel)
    if sdlc:
        from crewkit.sdlc import FOLDER, scaffold
        written += [f"{FOLDER}/{rel}" for rel in scaffold(ws / FOLDER)]
    return written


def read_yaml(path: Path) -> dict:
    """A YAML file's mapping; {} when the file is missing or empty."""
    return (yaml.safe_load(path.read_text()) or {}) if path.is_file() else {}


def set_block(settings: Path, key: str, block: str, intro: str = "") -> None:
    """Write workspace.yaml's top-level `key:` block in place, keeping every other line and comment as it was; a new
    block goes at the end, after `intro` (comment lines). ValueError, and nothing written, when the result would
    change anything outside `key`."""
    f = Path(settings)
    text = f.read_text() if f.is_file() else ""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if re.match(rf"^{re.escape(key)}:", line)), None)
    if start is None:
        new = text + ("" if not text or text.endswith("\n") else "\n") + intro + block
    else:
        end = start + 1
        while end < len(lines) and (lines[end].startswith((" ", "\t")) or not lines[end].strip()):
            end += 1
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1  # the blank lines after the block stay
        new = "".join(lines[:start]) + block + "".join(lines[end:])
    old_doc, new_doc = yaml.safe_load(text) or {}, yaml.safe_load(new) or {}
    if {k: v for k, v in old_doc.items() if k != key} != {k: v for k, v in new_doc.items() if k != key}:
        raise ValueError(f"{f.name} would change outside `{key}:`; nothing written")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(new)


def policy(workdir: Path, ws: Path) -> dict:
    """workspace.yaml's vcs block over what the folder shows: kind, commit, push, decided."""
    vcs = {"kind": vcs_of(workdir), "commit": "ask", "push": "ask", "decided": None,
           **(read_yaml(ws / "workspace.yaml").get("vcs") or {})}
    return vcs | {k: _word(vcs[k]) for k in ("commit", "push")}


VCS = {"commit-push": ("yes", "yes"), "commit": ("yes", "no"), "ask": ("ask", "ask"), "none": ("no", "no")}


def vcs_onboarded(ws: Path, answers: dict, settings: Path) -> list[str]:
    """Write the onboarding interview's `vcs` answer as workspace.yaml's `vcs:` commit and push, keeping its other
    keys (kind, base, merge) and every other line of the file."""
    import datetime as dt
    import json

    import yaml

    choice = answers.get("vcs")
    if not isinstance(choice, str) or choice not in VCS:
        return []  # no answer, or a crew that asks commit and push apart and writes them through `fills`
    f = Path(settings)
    text = f.read_text() if f.is_file() else ""
    old = ((yaml.safe_load(text) or {}).get("vcs") or {}) if text else {}
    commit, push = VCS[choice]
    kind = old.get("kind") or vcs_of(Path(ws))  # what the folder shows, unless the owner already said
    vcs = {"kind": kind, **{k: v for k, v in old.items() if k != "kind"}, "commit": commit, "push": push,
           "decided": dt.date.today().isoformat()}
    block = "vcs:\n" + "".join(f"  {k}: {json.dumps(str(v)) if k == 'decided' else v}\n"
                                for k, v in vcs.items() if v is not None)
    set_block(f, "vcs", block)
    return [f"vcs: commit {commit}, push {push}"]


def _word(value):
    """A bare yes or no, which YAML reads as a boolean, as the word written."""
    return {True: "yes", False: "no"}.get(value, value) if isinstance(value, bool) else value


# state/workspace.yaml, the same keys in every crew's workspace: how the folder is versioned (`vcs`), the account the
# crew acts as (`account`), and what the guard lets its roles do here (`roles`, read by crewkit.hook). Each value is one
# a tool can read: commit and push are yes, no or ask; merge says whether the record's changes reach `base` directly or
# only by a pull request; `decided` keeps the owner's words. Any other top-level key is the crew's own.
SETTINGS: dict[str, dict] = {
    "vcs": {"kind": ("git", "drive", "none"), "commit": ("yes", "no", "ask"), "push": ("yes", "no", "ask"),
            "merge": ("direct", "pr"), "base": str, "remote": str, "decided": str},
    "account": {"github": str, "git_author": str, "decided": str},
    "roles": {"grant": dict, "revoke": dict, "never": list, "subagents": dict, "gate": dict, "allow": list,
              "decided": str},
}


def settings_problems(data) -> list[str]:
    """Each way a workspace.yaml's `vcs`, `account` and `roles` leave crewkit's shape, as `key: why`; empty when they
    hold it. A blank value is allowed (asked later)."""
    if not isinstance(data, dict):
        return ["workspace.yaml: expected a mapping"]
    found = []
    for block, fields in SETTINGS.items():
        value = data.get(block)
        if value is None:
            continue
        if not isinstance(value, dict):
            found.append(f"{block}: expected a mapping")
            continue
        for key, v in value.items():
            want = fields.get(key)
            if want is None:
                found.append(f"{block}.{key}: not one of {', '.join(fields)}")
            elif v is None:
                continue
            elif isinstance(want, tuple):
                if _word(v) not in want:
                    found.append(f"{block}.{key}: `{v}` is not one of {', '.join(want)}")
            elif not isinstance(v, want):
                found.append(f"{block}.{key}: expected {'text' if want is str else want.__name__}")
    from crewkit import browser, credentials

    return found + credentials.problems(data) + browser.problems(data)
