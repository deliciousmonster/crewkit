"""The one standard for crewkit, every crew repository and every workspace: what sits at the top of each, the
sections its README.md and AGENTS.md hold, and that CLAUDE.md only points at AGENTS.md. docs/standard.md says why;
this module is what `crewkit lint` and crewkit's own tests check.

    repository   README.md (for people) and AGENTS.md (for agents), CLAUDE.md = `@AGENTS.md`, CHANGELOG.md, LICENSE,
                 pyproject.toml, .gitignore, src/, tests/; uv.lock, .github/, scripts/ and docs/ when it has them
    crew         the same, and crew.spec.yaml, skills/, templates/, .claude/; interviews/, knowledge/, .crewkit-allow
    crewkit      the same as a repository, and examples/, skills/, install.sh
    workspace    AGENTS.md (the map), CLAUDE.md = `@AGENTS.md`, crewkit's folders, the crew's mapped folders; .claude/
                 and .gitignore when it has them. A layout's file rule names nothing at the top the map does not.
"""
from __future__ import annotations

import fnmatch
import re
import subprocess
import tomllib
from pathlib import Path

CLAUDE = "@AGENTS.md\n"
README_SECTIONS = ("Quickstart", "Usage", "How it works", "Workspace", "Development", "License")
# crewkit's own README is a user's path through it, start to finish; how it works lives in docs/, and how to work on
# it in AGENTS.md
CREWKIT_README_SECTIONS = ("Install", "Create a New Crew", "Import an Existing Crew", "Deploy New Crew Workspace",
                           "Add Crew to Existing Workspace", "Full Crewkit CLI", "License")
AGENTS_SECTIONS = ("What this is", "Install", "Layout", "Rules for working here")

REPO_REQUIRED = ("README.md", "AGENTS.md", "CLAUDE.md", "CHANGELOG.md", "LICENSE", "pyproject.toml", ".gitignore",
                 "src/", "tests/")
REPO_OPTIONAL = ("uv.lock", ".github/", "scripts/", "docs/")
KINDS = {
    "crew": (("crew.spec.yaml", "skills/", "templates/", ".claude/"),
             ("interviews/", "knowledge/", ".crewkit-allow", ".gitmodules")),  # .gitmodules: its git domain sources
    "crewkit": (("examples/", "skills/", "install.sh"), ()),
}
WORKSPACE_TOP = ("AGENTS.md", "CLAUDE.md", ".claude/", ".gitignore")


def entries(root: Path) -> list[str]:
    """The repository's top-level names, a folder ending in `/`: what git tracks or would add (untracked and not
    ignored), or outside git, what is there less what its .gitignore names."""
    root = Path(root)
    git = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard"], capture_output=True,
                         text=True)
    if git.returncode == 0 and (root / ".git").exists():
        names = {p.split("/")[0] + ("/" if "/" in p else "") for p in git.stdout.splitlines() if p}
        return sorted(n for n in names if (root / n.rstrip("/")).exists())
    ignore = root / ".gitignore"
    patterns = [p.strip().rstrip("/") for p in (ignore.read_text().splitlines() if ignore.is_file() else [])
                if p.strip() and not p.startswith("#")]
    return sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir()
                  if p.name != ".git" and not any(fnmatch.fnmatch(p.name, pat) for pat in patterns))


def sections(text: str) -> list[str]:
    """The `## ` headings outside fenced code blocks, in order."""
    out, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            out.append(line[3:].strip())
    return out


def in_order(have: list[str], want: tuple[str, ...]) -> list[str]:
    """The wanted headings missing from `have`, or out of their order (other headings may sit between them)."""
    missing = [w for w in want if w not in have]
    if missing:
        return [f"no `## {w}`" for w in missing]
    at = [have.index(w) for w in want]
    return [] if at == sorted(at) else [f"its sections are not in the order {', '.join(want)}"]


def version(root: Path) -> str | None:
    try:
        return str(tomllib.loads((Path(root) / "pyproject.toml").read_text())["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return None


def repo_problems(root: Path, kind: str) -> list[str]:
    """Where a crew's (kind `crew`) or crewkit's (`crewkit`) repository leaves the standard."""
    root = Path(root)
    extra_required, extra_optional = KINDS[kind]
    required = (*REPO_REQUIRED, *extra_required)
    allowed = {*required, *REPO_OPTIONAL, *extra_optional}
    have = entries(root)
    out = [f"{n}: missing at the top of the repository" for n in required if n not in have]
    out += [f"{n}: not part of the standard (docs/standard.md in crewkit); move it or fold it into README.md or "
            f"AGENTS.md" for n in have if n not in allowed]
    claude = root / "CLAUDE.md"
    if claude.is_file() and claude.read_text() != CLAUDE:
        out.append("CLAUDE.md: holds anything but `@AGENTS.md`; what it says belongs in AGENTS.md")
    readme = CREWKIT_README_SECTIONS if kind == "crewkit" else README_SECTIONS
    for name, want in (("README.md", readme), ("AGENTS.md", AGENTS_SECTIONS)):
        f = root / name
        if f.is_file():
            text = f.read_text()
            if not text.startswith("# "):
                out.append(f"{name}: does not open with a `# ` title")
            out += [f"{name}: {p}" for p in in_order(sections(text), want)]
    if kind == "crew":
        from crewkit import knowledge

        out += [f"templates/workspace/{p}" for p in workspace_problems(root / "templates" / "workspace")]
        out += knowledge.problems(root, crew=True)
    log, v = root / "CHANGELOG.md", version(root)
    if log.is_file() and v and not re.search(rf"(?m)^## {re.escape(v)}\b", log.read_text()):
        out.append(f"CHANGELOG.md: no `## {v}` entry for the version pyproject.toml names")
    return out


def workspace_problems(ws: Path) -> list[str]:
    """Where a workspace (or a crew's template for one) leaves the standard's two top-level files, or its knowledge
    sources their shape."""
    ws, out = Path(ws), []
    if not (ws / "AGENTS.md").is_file():
        out.append("AGENTS.md: missing; it is the workspace's map")
    claude = ws / "CLAUDE.md"
    if not claude.is_file():
        out.append("CLAUDE.md: missing; it holds `@AGENTS.md`")
    elif claude.read_text() != CLAUDE:
        out.append("CLAUDE.md: holds anything but `@AGENTS.md`; what it says belongs in AGENTS.md")
    from crewkit import knowledge

    return out + knowledge.problems(ws)


def top(path: str) -> str | None:
    """A layout path's top-level name (a folder ending in `/`), or None for a pattern at any depth (`**/x`)."""
    if path.startswith("**/"):
        return None
    head, sep, _ = path.partition("/")
    return head + "/" if sep else head


def layout_problems(data: dict) -> list[str]:
    """Where a crew's layout (read over crewkit's BASE) names a top-level path its map does not: every file rule and
    path must sit under a mapped folder, crewkit's, or one of the workspace's own top-level files."""
    from crewkit.layout import based
    from crewkit.sdlc import SDLC_MAP

    lay = based(data)
    mapped = {t for p in (lay.get("map") or {}) if (t := top(str(p)))}
    mapped |= {t for p in SDLC_MAP if (t := top(p))}
    mapped |= {t if "/" in str(p) or "." in str(p) else f"{p}/" for p in lay["paths"].values() if (t := top(str(p)))}
    allowed = mapped | set(WORKSPACE_TOP)
    out = []
    for rule in lay.get("files") or []:
        t = top(str(rule.get("path", "")))
        if t and any(ch in t for ch in "*?["):
            out.append(f"files: {rule['path']}: a pattern at the top of the workspace; name the folder or file")
        elif t and t not in allowed and t.rstrip("/") + "/" not in allowed:
            out.append(f"files: {rule['path']}: {t} is not in the map; map it or drop the rule")
    return out


__all__ = ["AGENTS_SECTIONS", "CLAUDE", "README_SECTIONS", "entries", "layout_problems", "repo_problems", "sections",
           "workspace_problems"]
