# Credentials: where a workspace keeps keys, named so the crew can use them and never read them (docs/credentials.md).
#
# A workspace's state/workspace.yaml lists the files and folders that hold keys:
#
#   credentials:
#     - {path: ~/.ssh/, holds: "ssh keys"}
#     - {path: ../.env, holds: "the project's API tokens"}    relative to the workspace, as a dir source is
#     - {path: ~/.config/vercel/TOKEN, holds: "Vercel token", env: VERCEL_TOKEN}
#
# A location with `env` is one file holding one key, and `<crew> credentials --ws <ws> exec -- <command>` runs the
# command with that variable set from it: how a CLI the crew drives (vercel, gh, a cloud's) signs in, while the agent
# sees only the command's output. The guard matches the command after `exec --` like any other.
#
# crewkit's guard hook (crewkit.hook) refuses any tool call that would read one: Read, Edit, Write, Grep or Glob at or
# under it, or a shell command that names it, except `<crew> credentials ...`, which only records where they are. A
# knowledge source names the one it connects with (`credential: {path, use}` in knowledge/sources.yaml), and
# crewkit's own process reads it when `knowledge sync` connects; the agent sees whether it worked, never the value.
# `<crew> credentials --ws <ws> ask` prints what the Lead should ask the owner: where keys live, and which sources
# were refused for want of one.
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

import yaml

USES = {"git": ("ssh-key", "token"), "web": ("token", "cookies", "netrc")}
USE_HELP = {"ssh-key": "a private ssh key file, for a git URL over ssh",
            "token": "a file holding one bearer token (a GitHub token, an API key)",
            "cookies": "a Netscape cookies.txt exported from a signed-in browser",
            "netrc": "a .netrc file with the site's login"}
READERS = {"cat", "less", "more", "head", "tail", "cp", "mv", "scp", "rsync", "base64", "xxd", "od", "hexdump",
           "strings", "grep", "rg", "egrep", "sed", "awk", "perl", "python", "python3", "node", "ruby", "open", "vi",
           "vim", "nano", "emacs", "code", "bat", "tar", "zip", "gzip", "openssl", "ssh-keygen", "curl", "wget", "nc",
           "tee", "dd", "file", "stat", "diff", "cmp", "source", ".", "eval", "env", "printenv", "security"}


class Refused(Exception):
    """A request the credentials list can't take, said in a line."""


# ---- the list ---------------------------------------------------------------------------------------------------------

def _doc(settings: Path) -> dict:
    f = Path(settings)
    return (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}


def locations(settings: Path) -> list[dict]:
    """The workspace's credential locations, as written: [{path, holds}]."""
    found = _doc(settings).get("credentials") or []
    return [dict(c) for c in found if isinstance(c, dict)]


def expand(path: str, base: Path) -> Path:
    """A location as an absolute path: `~` expanded, a relative path from the workspace (as a `dir` source's is)."""
    p = Path(os.path.expanduser(str(path)))
    return Path(os.path.abspath(p if p.is_absolute() else Path(base) / p))


def problems(data) -> list[str]:
    """Where a workspace.yaml's `credentials:` leaves its shape: a list of {path, holds}."""
    value = (data or {}).get("credentials") if isinstance(data, dict) else None
    if value is None:
        return []
    if not isinstance(value, list):
        return ["credentials: a list of {path, holds}"]
    out = []
    for c in value:
        if not isinstance(c, dict) or not isinstance(c.get("path"), str) or not c["path"].strip():
            out.append(f"credentials: {c!r}: each names a `path`, a file or folder, and what it `holds`")
        elif set(c) - {"path", "holds", "env"}:
            out.append(f"credentials: {c['path']}: only `path`, `holds` and `env`; the key itself is never written here")
        elif c.get("env") is not None and not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(c["env"])):
            out.append(f"credentials: {c['path']}: `env` is the variable the key is given as, like VERCEL_TOKEN")
    return out


def _write(settings: Path, found: list[dict]) -> None:
    """Rewrite the `credentials:` block of workspace.yaml in place, keeping every other line and comment."""
    f = Path(settings)
    text = f.read_text() if f.is_file() else ""
    block = ("credentials:  # where keys are kept: the crew uses them and never reads them (crewkit.credentials)\n"
             + "".join(f"  - {{path: {json.dumps(c['path'])}, holds: {json.dumps(c.get('holds') or '')}"
                       + (f", env: {c['env']}" if c.get("env") else "") + "}\n" for c in found)) if found else ""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if re.match(r"^credentials:", line)), None)
    if start is None:
        new = text + ("" if not text or text.endswith("\n") else "\n") + block
    else:
        end = start + 1
        while end < len(lines) and (lines[end].startswith((" ", "\t")) or not lines[end].strip()):
            end += 1
        new = "".join(lines[:start]) + block + "".join(lines[end:])
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(new)


def add(settings: Path, path: str, holds: str = "", env: str | None = None) -> bool:
    """Name a location; False when it is already named (its `holds` and `env` are filled in if they were empty)."""
    if env and not re.fullmatch(r"[A-Z][A-Z0-9_]*", env):
        raise Refused(f"--env {env}: a variable name, like VERCEL_TOKEN")
    found = locations(settings)
    same = next((c for c in found if c.get("path") == path), None)
    if same is not None:
        if (holds and not same.get("holds")) or (env and not same.get("env")):
            same.update({k: v for k, v in (("holds", holds), ("env", env)) if v and not same.get(k)})
            _write(settings, found)
        return False
    _write(settings, [*found, {"path": path, "holds": holds, **({"env": env} if env else {})}])
    return True


def environment(settings: Path, base: Path) -> dict:
    """{variable: key} for every location that names an `env`: the file's contents, stripped. Only `exec` calls it."""
    out = {}
    for c in locations(settings):
        if c.get("env"):
            f = expand(c["path"], base)
            if not f.is_file():
                raise Refused(f"{c['path']}: not a file holding one key, as `env: {c['env']}` needs; ask the owner")
            out[str(c["env"])] = f.read_text().strip()
    return out


def run(settings: Path, base: Path, command: list[str]) -> int:
    """Run a command with the workspace's keys in its environment; its own output, never the keys."""
    import subprocess

    if not command:
        raise Refused("exec: give the command after --")
    keys = environment(settings, base)
    if not keys:
        raise Refused("exec: no credential location names an `env`; `credentials add <file> --env NAME`")
    return subprocess.run(command, env={**os.environ, **keys}).returncode


def remove(settings: Path, path: str) -> bool:
    found = locations(settings)
    kept = [c for c in found if c.get("path") != path]
    if len(kept) == len(found):
        return False
    _write(settings, kept)
    return True


def covered(path: str, settings: Path, base: Path) -> bool:
    """Whether a path sits at or under one of the workspace's locations."""
    p = expand(path, base)
    return any(p == loc or loc in p.parents for loc in (expand(c["path"], base) for c in locations(settings)))


# ---- the guard's side -------------------------------------------------------------------------------------------------

def touched(event: dict, locs: list[Path], cwd: Path) -> Path | None:
    """The credential location a tool call would read, or None."""
    tool, given = event.get("tool_name", ""), event.get("tool_input") or {}
    if tool in ("Read", "Edit", "Write", "NotebookEdit", "Grep", "Glob"):
        raw = given.get("file_path") or given.get("notebook_path") or given.get("path")
        if not raw:
            return None
        p = expand(str(raw), cwd)
        return next((loc for loc in locs if p == loc or loc in p.parents), None)
    if tool != "Bash":
        return None
    for line in str(given.get("command") or "").splitlines():
        try:
            words = shlex.split(line)
        except ValueError:
            words = line.split()
        while words and re.fullmatch(r"\w+=\S*|sudo|time|command|exec|nohup|timeout|\d+[smhd]?", words[0]):
            words = words[1:]
        if words[:2] == ["uv", "run"]:
            rest, i = words[2:], 0
            while i < len(rest) and rest[i].startswith("-"):
                i += 2 if rest[i] in ("--project", "--directory", "--with", "--python", "--extra") else 1
            words = rest[i:]
        if len(words) > 1 and words[1] == "credentials" and Path(words[0]).name not in READERS:
            if "exec" not in words:
                continue  # `<crew> credentials add <path>`: names where a key is, reads nothing
            inner = " ".join(words[words.index("--") + 1:] if "--" in words else words[words.index("exec") + 1:])
            if re.search(r"\$\{?[A-Z_][A-Z0-9_]*|\b(?:printenv|env|set|export|declare)\b|/proc/", inner):
                return Path("<the keys exec sets>")  # a command that would print the keys it was given
            line = inner
        for loc in locs:
            forms = {str(loc), str(loc).replace(str(Path.home()), "~", 1), str(loc).replace(str(Path.home()), "$HOME", 1)}
            if loc.is_relative_to(cwd) and loc != cwd:
                rel = str(loc.relative_to(cwd))
                forms |= {rel, f"./{rel}"}
            for form in forms:
                if re.search(rf"(?<![\w./-]){re.escape(form.rstrip('/'))}(?![\w.-])", line):
                    return loc
    return None


def reason(loc: Path) -> str:
    if str(loc) == "<the keys exec sets>":
        return ("`credentials exec` gives a command the workspace's keys; a command that reads variables or the "
                "environment back would print them. Run the tool itself (`exec -- vercel deploy`).")
    return (f"{str(loc).replace(str(Path.home()), '~', 1)} holds credentials (state/workspace.yaml, `credentials:`): "
            "no agent reads it, in any form. crewkit uses it where a source names it (`knowledge sync`); if a key is "
            "missing or wrong, ask the owner to fix it.")


# ---- asking -----------------------------------------------------------------------------------------------------------

def questions(home: Path, kdir: Path, settings: Path) -> list[dict]:
    """What the Lead asks the owner: where keys live when none is named, then each source refused for want of one."""
    from crewkit import knowledge

    out: list[dict] = []
    if not locations(settings):
        out.append({"id": "locations", "ask": "Where do you keep keys or credentials the crew may use but must never "
                    "read? Files or folders, like ~/.ssh/ or a project's .env; none is fine.",
                    "record": "credentials --ws <ws> add <path> --holds \"<what it holds>\""})
    for s in knowledge.load(kdir):
        if s.get("credential") or not (s.get("blocked") or (s.get("kind") == "git" and _ssh(str(s.get("url"))))):
            continue
        uses = USES.get(str(s.get("kind")), ())
        out.append({"id": f"source:{s['name']}", "source": s["name"], "url": s.get("url"),
                    "why": s.get("blocked") or "an ssh URL connects with a key",
                    "ask": f"{s['name']} ({s.get('url')}) needs a credential to connect. Which file holds it?",
                    "uses": {u: USE_HELP[u] for u in uses},
                    "record": f"knowledge --ws <ws> credential {s['name']} <path> --use <{'|'.join(uses)}>"})
    return out


def _ssh(url: str) -> bool:
    return url.startswith(("git@", "ssh://"))


# ---- the command ------------------------------------------------------------------------------------------------------

def parser(prog: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=prog, description="Where a workspace keeps keys: used, never read.")
    ap.add_argument("--ws", type=Path, help="the workspace (default: the one holding the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="the locations named")
    p = sub.add_parser("add", help="name a file or folder that holds keys")
    p.add_argument("path")
    p.add_argument("--holds", default="", help="what it holds, in a few words")
    p.add_argument("--env", help="a file holding one key: the variable `exec` gives it as, like VERCEL_TOKEN")
    p = sub.add_parser("exec", help="run a command with the keys of every location that names an --env")
    p.add_argument("command", nargs=argparse.REMAINDER)
    p = sub.add_parser("remove", help="stop naming a location")
    p.add_argument("path")
    sub.add_parser("ask", help="what to ask the owner, as JSON: where keys live, and each source refused for one")
    return ap


def main(argv: list[str] | None = None, home_of=None, settings_of=None, kdir_of=None,
         prog: str = "crewkit credentials") -> int:
    try:
        a = parser(prog).parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    home = Path(home_of(a.ws)) if home_of else (a.ws or Path.cwd()).expanduser().resolve()
    settings = Path(settings_of(home)) if settings_of else home / "state" / "workspace.yaml"
    kdir = Path(kdir_of(home)) if kdir_of else home / "knowledge"
    if a.cmd == "list":
        found = locations(settings)
        print("\n".join(f"{c['path']}: {c.get('holds') or ''}" for c in found)
              or f"credentials: none named in {settings}; `credentials add <path> --holds \"...\"`")
    elif a.cmd == "add":
        try:
            print(f"named {a.path}" if add(settings, a.path, a.holds, a.env) else f"{a.path}: already named")
        except Refused as e:
            print(f"credentials: {e}", file=sys.stderr)
            return 1
    elif a.cmd == "exec":
        try:
            return run(settings, home, a.command[1:] if a.command[:1] == ["--"] else a.command)
        except Refused as e:
            print(f"credentials: {e}", file=sys.stderr)
            return 1
    elif a.cmd == "remove":
        print(f"no longer named: {a.path}" if remove(settings, a.path) else f"{a.path}: not named")
    else:
        print(json.dumps({"questions": questions(home, kdir, settings)}, indent=1))
    return 0


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> credentials ...`: the workspace resolved through the crew's layout, its settings file from it."""
    from crewkit import rebuild

    name = f"{prog} credentials" if prog else "crewkit credentials"
    try:
        spec = rebuild.crew_spec(Path(root), prog)
    except FileNotFoundError:
        return main(argv, prog=name)
    return main(argv, spec.root_of, lambda h: Path(h) / spec.path("settings"),
                lambda h: Path(h) / spec.path("knowledge"), prog=name)


def onboarded(ws: Path, answers: dict, settings: Path) -> list[str]:
    """Name the onboarding interview's `credentials` answer in the workspace's settings: each a path, or a mapping
    {path, holds, env}."""
    out = []
    for c in answers.get("credentials") or []:
        c = c if isinstance(c, dict) else {"path": str(c)}
        path = str(c.get("path") or "").strip()
        if path and add(settings, path, str(c.get("holds") or ""), c.get("env")):
            out.append(f"named credential location {path}" + (f", given as {c['env']}" if c.get("env") else ""))
    return out


__all__ = ["READERS", "USES", "Refused", "add", "covered", "expand", "locations", "main", "onboarded", "problems",
           "questions", "reason", "remove", "touched"]


if __name__ == "__main__":
    sys.exit(main())
