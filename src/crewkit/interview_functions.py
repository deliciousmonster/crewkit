"""The functions crewkit's own interviews name: what this machine has, what an earlier answer implies, and the checks
that hold a block of a crew spec to crewspec's rules before the rest of the spec exists."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import yaml

from crewkit import crewspec
from crewkit.interview import Ctx, function, get
from crewkit.knowledge import DOC_FOLDERS

CLIS = ("gh", "git", "glab", "docker", "kubectl", "aws", "gcloud", "az", "terraform", "npm", "uv", "psql", "jq")
STANDARD_CAPABILITIES = {
    "read": {"summary": "Read and search the workspace and the crew's files.", "tools": ["Read", "Grep", "Glob"]},
    "write": {"summary": "Write files in the workspace.", "tools": ["Write", "Edit"]},
    "web": {"summary": "Search the web and read pages.", "tools": ["WebSearch", "WebFetch"]},
}


@function("default_skill")
def default_skill(ctx: Ctx) -> str:
    from crewkit.new import default_skill as skill

    return skill(str(get(ctx.doc, "name") or ""))


@function("crew_name")
def crew_name(ctx: Ctx) -> list[str]:
    """A name crewspec accepts and no crew in the crews folder already has."""
    name = str(ctx.value or "")
    if not crewspec.NAME.match(name):
        return ["lowercase letters, digits and dashes, starting with a letter"]
    try:
        from crewkit import home

        if name in home.crews():
            return [f"a crew called {name} is already in {home.crews_dir()}"]
    except Exception:  # noqa: BLE001  no crews folder yet is no collision
        pass
    return []


@function("slug")
def slug(ctx: Ctx) -> list[str]:
    return [] if crewspec.NAME.match(str(ctx.value or "")) else ["lowercase letters, digits and dashes"]


@function("machine")
def machine(ctx: Ctx) -> dict:
    """The MCP servers this agent has configured and the command-line tools on PATH: what a crew can connect to."""
    servers: set[str] = set()
    for path in (Path.home() / ".claude.json", Path.home() / ".claude" / "settings.json"):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        servers |= set((data.get("mcpServers") or {}))
        for proj in (data.get("projects") or {}).values():
            if isinstance(proj, dict):
                servers |= set(proj.get("mcpServers") or {})
    return {"mcp_servers": sorted(servers), "clis": [c for c in CLIS if shutil.which(c)],
            "note": "Claude.ai connectors (Gmail, Google Drive, Calendar) are servers named claude_ai_<Name>."}


@function("standard_capabilities")
def standard_capabilities(ctx: Ctx) -> dict:
    return {k: dict(v) for k, v in STANDARD_CAPABILITIES.items()}


@function("approvals_for")
def approvals_for(ctx: Ctx) -> dict:
    """One approval per connection that writes: every tool of a writing MCP connection, or a writing CLI's rules."""
    out = {}
    for name, c in (get(ctx.doc, "connections") or {}).items():
        if not isinstance(c, dict) or not c.get("writes") or c.get("standing"):
            continue  # a standing approval is the owner's yes in advance, not one asked each time
        from crewkit.crewspec import connection_rules

        out[name] = {"description": f"{c.get('summary') or name} (asked each time)", "rules": connection_rules(c)}
    return out


@function("outputs_from_flows")
def outputs_from_flows(ctx: Ctx) -> dict:
    """Each folder a flow writes that the standard workspace doesn't already map, with what the flow says of it."""
    from crewkit.layout import BASE

    standard = {p.split("/")[0] + "/" for p in BASE["paths"].values()}  # every workspace keeps these already
    out: dict = {}
    for f in (get(ctx.doc, "flows") or {}).values():
        for o in (f or {}).get("outputs") or []:
            if o not in standard and o not in out:
                out[o] = f"What {f.get('title', 'its flow')} writes: {f.get('description', '')}".strip()
    return out


def _spec_problems(ctx: Ctx, key: str, ignore: tuple[str, ...] = ()) -> list[str]:
    spec = dict(ctx.doc)
    spec[key] = ctx.value
    spec.setdefault("name", "draftcrew")
    spec.setdefault("skill", "draft")
    spec.setdefault("purpose", "draft")
    found = crewspec.check(spec)
    return [p for p in found if p.split(".")[0].split(":")[0] == key and not any(i in p for i in ignore)]


@function("spec_block")
def spec_block(ctx: Ctx, key: str, ignore: list[str] | None = None) -> list[str]:
    """crewspec's problems with one block of the spec, the rest as answered so far; `ignore` drops problems that
    only a later answer can settle (a flow no role runs yet)."""
    return _spec_problems(ctx, key, tuple(ignore or ()))


@function("env")
def env(ctx: Ctx, name: str) -> str:
    return os.environ.get(name, "")


@function("from_file")
def from_file(ctx: Ctx, path: str, field: str):
    """A value already in a workspace file, offered as the default: args `path` (relative to the output's folder, so
    `../facts/facts.yaml` from state/onboard.yaml) and `field` (dotted); None when the file or the field is empty."""
    import yaml

    from crewkit.onboard import UNSET, get as field_of

    f = ctx.folder / path
    doc = (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}
    value = field_of(doc, field, None)
    return None if value is UNSET or value in ("", [], {}) else value


@function("answer_of")
def answer_of(ctx: Ctx, field: str):
    """An earlier answer, offered as this one's default: args `field` (dotted)."""
    return get(ctx.doc, field)


def _crew_spec(ctx: Ctx) -> dict:
    import yaml

    f = ctx.folder / "crew.spec.yaml"
    return (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}


@function("tool_name")
def tool_name(ctx: Ctx) -> list[str]:
    """A command word no command of the crew's (crewkit's or its own) already is."""
    import re

    from crewkit.tool import commands

    name = str(ctx.value or "")
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        return ["lowercase letters, digits and dashes, starting with a letter"]
    return [f"`{name}` is already a command"] if name in commands(_crew_spec(ctx)) else []


@function("skill_files")
def skill_files(ctx: Ctx) -> list[dict]:
    """The crew's skill files, each a choice: SKILL.md first, then its flows."""
    root = ctx.folder
    files = sorted((root / "skills").rglob("*.md"), key=lambda f: (f.name != "SKILL.md", str(f)))
    return [{"value": str(f.relative_to(root)), "label": str(f.relative_to(root))} for f in files
            if "/roles/" not in str(f)]


@function("tool_usage")
def tool_usage(ctx: Ctx) -> str:
    spec = _crew_spec(ctx)
    prog = str(spec.get("command") or spec.get("name") or "<crew>")
    return (f"`{prog} {get(ctx.doc, 'name')} --ws <ws>` {str(get(ctx.doc, 'purpose') or '').rstrip('.')[:1].lower()}"
            f"{str(get(ctx.doc, 'purpose') or '').rstrip('.')[1:]}. With `--check` it says what it would do and "
            "changes nothing.")


@function("answer_or_file")
def answer_or_file(ctx: Ctx, answer: str, path: str, field: str):
    """An earlier answer when there is one (a drafted document's field), else a value already in a workspace file."""
    value = get(ctx.doc, answer)
    return value if value not in (None, "", [], {}) else from_file(ctx, path, field)


DOCUMENTS = (".pdf", ".docx", ".md", ".txt", ".rtf")


@function("files_at")
def files_at(ctx: Ctx, path: str = "..", types: list | None = None, exclude: list | None = None) -> list[dict]:
    """The files at the top of a folder (relative to the output's folder; `..` is the workspace from state/), of the
    given suffixes, newest first, each a choice whose value is its path from that folder."""
    base = (ctx.folder / path).resolve()
    kinds = {t.lower() for t in (types or DOCUMENTS)}
    skip = set(exclude or ())
    found = [f for f in base.iterdir() if f.is_file() and f.suffix.lower() in kinds and not f.name.startswith(".")
             and f.name not in skip] if base.is_dir() else []
    found.sort(key=lambda f: (-f.stat().st_mtime, f.name))
    return [{"value": f.name, "label": f.name} for f in found]


def document_text(f: Path) -> str:
    """A document's text: pdftotext -layout for a PDF, the paragraphs of a .docx, the file itself otherwise."""
    import re
    import subprocess
    import zipfile

    if f.suffix.lower() == ".pdf":
        done = subprocess.run(["pdftotext", "-layout", str(f), "-"], capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(f"pdftotext could not read {f.name}: {done.stderr.strip()}")
        return done.stdout
    if f.suffix.lower() == ".docx":
        with zipfile.ZipFile(f) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        paras = re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)
        return "\n".join(re.sub(r"<[^>]+>", "", re.sub(r"<w:tab/>", "\t", p)) for p in paras)
    return f.read_text(encoding="utf-8", errors="replace")


@function("text_of")
def text_of(ctx: Ctx, field: str, path: str = "..") -> str:
    """The text of the document an earlier answer names (args `field`, its folder `path` from the output's folder)."""
    name = get(ctx.doc, field)
    if not name:
        return ""
    return document_text((ctx.folder / path / str(name)).resolve())


@function("newest_at")
def newest_at(ctx: Ctx, path: str = "..", types: list | None = None, exclude: list | None = None):
    """The newest of files_at's files, offered as the default; None when there is none."""
    found = files_at(ctx, path, types, exclude)
    return found[0]["value"] if found else None




def _git_out(folder: Path, *args: str) -> str | None:
    import subprocess

    r = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _vcs_folder(ctx: Ctx, path: str, up: bool) -> Path:
    folder = (ctx.folder / path).resolve()
    return folder.parent if up else folder


def _recorded(ctx: Ctx, key: str) -> str | None:
    """The workspace's own `vcs.<key>` in workspace.yaml beside the interview's output, when it records one."""
    f = ctx.folder / "workspace.yaml"
    try:
        vcs = (yaml.safe_load(f.read_text()) or {}).get("vcs") or {} if f.is_file() else {}
    except yaml.YAMLError:
        return None
    value = vcs.get(key) if isinstance(vcs, dict) else None
    return str(value) if value else None


@function("vcs_base_default")
def vcs_base_default(ctx: Ctx, path: str = "..", up: bool = False) -> str:
    """The branch the record's changes reach: what the workspace records, else origin's default branch
    (`origin/main`), else the branch checked out, else nothing (a folder outside git)."""
    if recorded := _recorded(ctx, "base"):
        return recorded
    folder = _vcs_folder(ctx, path, up)
    head = _git_out(folder, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return head or _git_out(folder, "branch", "--show-current") or ""


@function("vcs_merge_default")
def vcs_merge_default(ctx: Ctx, path: str = "..", up: bool = False) -> str:
    """What the workspace records, else by a pull request when the repository has an origin, else directly."""
    if recorded := _recorded(ctx, "merge"):
        return recorded
    return "pr" if _git_out(_vcs_folder(ctx, path, up), "remote", "get-url", "origin") else "direct"


@function("account_github_default")
def account_github_default(ctx: Ctx) -> str:
    """The GitHub login `gh` is signed in as, or nothing."""
    import shutil
    import subprocess

    if not shutil.which("gh"):
        return ""
    r = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=20)
    return r.stdout.strip() if r.returncode == 0 else ""


@function("account_author_default")
def account_author_default(ctx: Ctx, path: str = "..", up: bool = False) -> str:
    """`Name <email>` as git would author a commit in the folder, or nothing."""
    folder = _vcs_folder(ctx, path, up)
    name, email = _git_out(folder, "config", "user.name"), _git_out(folder, "config", "user.email")
    return f"{name} <{email}>" if name and email else ""


@function("found_sources")
@function("vcs_default")
def vcs_default(ctx: Ctx, path: str = "..", up: bool = False) -> str:
    """The onboarding `vcs` default from the working folder: no git, `none`; a clone of a repository with an origin,
    `commit` (commit here, never push, since the origin may not be the owner's); a repository of its own, `ask`."""
    import subprocess

    folder = (ctx.folder / path).resolve()
    folder = folder.parent if up else folder
    if subprocess.run(["git", "rev-parse", "--git-dir"], cwd=folder, capture_output=True).returncode:
        return "none"
    origin = subprocess.run(["git", "remote", "get-url", "origin"], cwd=folder, capture_output=True, text=True)
    return "commit" if origin.returncode == 0 and origin.stdout.strip() else "ask"


def found_sources(ctx: Ctx, path: str = "..", up: bool = False) -> list[str]:
    """The onboarding `sources` default: the folders of project knowledge the workspace already holds (docs/, adr/,
    requirements/ and their like), as paths from the workspace (`path` from the output's folder); with `up`, the
    working folder that holds the workspace too (a project's docs/ beside its agents/)."""
    ws = (ctx.folder / path).resolve()
    out = []
    for base, prefix in ((ws, ""), *(((ws.parent, "../"),) if up else ())):
        out += [f"{prefix}{f.name}" for f in sorted(base.iterdir()) if f.is_dir() and f.name.lower() in DOC_FOLDERS] \
            if base.is_dir() else []
    return out
