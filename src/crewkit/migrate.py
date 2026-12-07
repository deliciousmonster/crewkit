# Gather a folder's agent files into its workspace: aggregate records kept elsewhere (--from), add what the template
# lacks, organize dated evidence, format knowledge, and with sdlc scaffold the deliverables. Commits nothing.
import fnmatch
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from crewkit.workspace import git, skeleton, vcs_of

DATED = re.compile(r"(\d{4}-\d{2}-\d{2})")
DROP = re.compile(r"(^|/)node_modules/.*$|^CLAUDE\.md$")


@dataclass
class Layout:
    ws: str  # the workspace, relative to the folder: agents/<crew>
    template: Path
    marker: str | None = None  # a file in ws that only this layout has; with it there, migrate only gathers --from
    sdlc: bool = False  # scaffold the SDLC deliverables ws lacks; never moves content into them
    sdlc_sources: dict[str, str] = field(default_factory=dict)  # a glob under ws -> the deliverable it is a draft source for


def kebab(text: str) -> str:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", re.sub(r"\.md$", "", text)).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def normalize_knowledge(text: str, name: str) -> tuple[str, str, bool]:
    """A knowledge file in one frontmatter dialect: (name, text, whether it lacked a description)."""
    m = re.match(r"---\n([\s\S]*?)\n---\n?", text)
    fields, body = {}, text
    if m:
        body, section = text[m.end():], ""
        for line in m.group(1).split("\n"):
            if top := re.match(r"([\w-]+):\s*(.*)$", line):
                section = top.group(1)
                if top.group(2).strip():
                    fields[section] = top.group(2).strip()
            elif nested := re.match(r"\s+([\w-]+):\s*(.*)$", line):
                fields[f"{section}.{nested.group(1)}"] = nested.group(2).strip()
    unquote = lambda v: json.loads(v) if v and re.fullmatch(r'".*"', v) else v  # noqa: E731
    load_when = re.search(r"(?m)^Load when:\s*(.+)$", body)
    description = unquote(fields.get("description")) or (f"Load when: {load_when.group(1)}" if load_when else None)
    slug = kebab(unquote(fields.get("name")) or name)
    kind = fields.get("metadata.type") or fields.get("type") or fields.get("metadata.node_type") or "memory"
    kept = [f"  {k[9:]}: {v}" for k, v in fields.items() if k.startswith("metadata.") and k not in ("metadata.type", "metadata.node_type")]
    head = ["---", f"name: {slug}", f"description: {json.dumps(description or '')}", "metadata:", f"  type: {kind}", *kept, "---", ""]
    return slug, "\n".join(head) + "\n" + body.lstrip("\n"), not description


def _files(d: Path) -> list[str]:
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if (p.is_file() or p.is_symlink()) and ".git" not in p.relative_to(d).parts) if d.is_dir() else []


def _aggregate(ws: Path, sources: list[str], present, review: list) -> list[dict]:
    steps = []
    for spec in sources:
        src, _, into = spec.partition("=")
        src = Path(src).expanduser().resolve()
        if not src.is_dir():
            review.append(f"--from {spec}: no such folder")
            continue
        tag = kebab(src.name)
        for rel in _files(src):
            to = str(Path(into) / rel) if into else rel
            if DROP.search(rel):
                continue
            if not present(to):
                steps.append({"kind": "aggregate", "from": src / rel, "to": ws / to})
            elif re.fullmatch(r"journal/\d{4}-\d{2}-\d{2}\.md", rel):
                steps.append({"kind": "append", "from": src / rel, "to": ws / to, "note": f"From {tag}"})
            else:
                kept = (ws / to).with_name(f"{Path(to).stem}.from-{tag}{Path(to).suffix}")
                steps.append({"kind": "aggregate", "from": src / rel, "to": kept})
                review.append(f"{ws / to} collides with {src / rel}; the incoming copy is {kept}")
    return steps


def _organize(ws: Path) -> list[dict]:
    steps = []
    for e in sorted(ws.iterdir()) if ws.is_dir() else []:
        dated = re.fullmatch(r"evidence-(\d{4}-\d{2}-\d{2})", e.name)
        if e.is_dir() and not e.is_symlink() and dated:  # cited paths keep resolving through a link at the old name
            steps.append({"kind": "organize", "from": ws / e.name, "to": ws / "evidence" / dated[1], "link": f"evidence/{dated[1]}"})
        elif e.is_file() and re.search(r"\.(log|txt|json|tsv|out)$", e.name) and e.name != "manifest.json":
            day = (DATED.search(e.name) or [None, date.fromtimestamp(e.stat().st_mtime).isoformat()])[1]
            steps.append({"kind": "organize", "from": ws / e.name, "to": ws / "evidence" / day / e.name})
    return steps


def same(a: Path, b: Path) -> bool:
    """Whether two existing paths are one file, as os.path.samefile says but on the links themselves: INDEX.md and
    index.md on a case-insensitive volume (APFS and NTFS by default). Writing one and unlinking the other loses it."""
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b))
    except OSError:
        return False


def _format(ws: Path, review: list) -> list[dict]:
    steps, targets = [], {}
    for f in sorted((ws / "knowledge").glob("*.md")):
        if f.name == "README.md":
            continue
        slug, text, missing = normalize_knowledge(f.read_text(), f.name)
        to = ws / "knowledge" / f"{slug}.md"
        if to.name != f.name and os.path.lexists(to) and not same(f, to):
            review.append(f"knowledge/{f.name} would replace knowledge/{to.name}; merge them by hand")
            continue
        if text != f.read_text() or to.name != f.name:
            steps.append({"kind": "format", "from": f, "to": to, "text": text})
        if missing:
            review.append(f"knowledge/{f.name} has no description; write one")
        if to in targets:
            review.append(f"knowledge/{f.name} and {targets[to]} both become {to}; merge them by hand")
        targets[to] = f"knowledge/{f.name}"
    return steps


EDGE = r"(?<![\w./~-]){}(?![\w-]|\.[\w-])"  # a whole path: not another path's tail nor a longer name's start; a period ends it


def _sdlc(planned: dict, layout: Layout) -> dict:
    """Add a scaffold step for each missing SDLC deliverable, and a review line for each draft source found."""
    from crewkit.sdlc import DELIVERABLES, FOLDER, md_files, template_text

    ws = planned["ws"]
    missing = [rel for rel in DELIVERABLES if not os.path.lexists(ws / FOLDER / rel)]
    if not missing:
        return planned
    planned["steps"] = [*planned["steps"], *({"kind": "scaffold", "to": ws / FOLDER / rel, "text": template_text(rel)}
                                             for rel in missing)]
    planned["review"] = [r for r in planned["review"] if "nothing to do" not in r]
    found = list(md_files(ws)) if layout.sdlc_sources else []
    for pattern, into in layout.sdlc_sources.items():
        for f in found:
            rel = str(f.relative_to(ws))
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(rel, pattern.removeprefix("**/")):
                planned["review"].append(f"{rel}: draft source for {into}; `sdlc retire {rel}` once drafted")
    return planned


def plan(folder: Path, layout: Layout, sources: list[str] = ()) -> dict:
    planned = _plan(folder, layout, sources)
    return _sdlc(planned, layout) if layout.sdlc else planned


def _plan(folder: Path, layout: Layout, sources: list[str] = ()) -> dict:
    folder = Path(folder).resolve()
    ws, review = folder / layout.ws, []
    present = lambda rel: os.path.lexists(ws / rel)  # noqa: E731
    steps = _aggregate(ws, list(sources), present, review)
    if layout.marker and (ws / layout.marker).is_file():  # already in this layout: --from still gathers
        review += [] if sources else [f"{ws.relative_to(folder)}/ is already in this layout ({layout.marker}); nothing to do"]
        return {"folder": folder, "ws": ws, "vcs": vcs_of(folder), "steps": steps, "review": review, "migrated": True}
    steps += [{"kind": "add", "to": ws / rel, "text": t} for rel, t in skeleton(layout.template, vcs_of(folder)).items() if not present(rel)]
    steps += _organize(ws) + _format(ws, review)
    return {"folder": folder, "ws": ws, "vcs": vcs_of(folder), "steps": steps, "review": review}


def _rename_case(folder: Path, src: Path, dst: Path, tracked: bool):
    """Rename a file through a free name beside it, so neither name is ever written over the other even where the
    two are one file; git mv for a tracked file, so the index follows on a case-sensitive volume as well."""
    free = next(p for n in range(1000) if not os.path.lexists(p := src.with_name(f".{src.name}.case-{n}")))
    for a, b in ((src, free), (free, dst)):
        if tracked:
            subprocess.run(["git", "-C", str(folder), "mv", str(a.relative_to(folder)), str(b.relative_to(folder))], check=True)
        else:
            a.rename(b)


def _tracked(folder: Path, path: Path) -> bool:
    return bool(git(folder, "ls-files", "--", str(path.relative_to(folder))))


def _move(folder: Path, step: dict):
    """Move a file or folder: git mv for a tracked one (`how: git`), else a rename, merging into a folder already
    there; with `link`, a link at the old path to the new one."""
    src, dst = step["from"], step["to"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    if same(src, dst):  # one file under two spellings: rename it, never move onto it
        if src.name != dst.name:
            _rename_case(folder, src, dst, step.get("how") == "git")
        return
    if step.get("how") == "git":
        subprocess.run(["git", "-C", str(folder), "mv", str(src.relative_to(folder)), str(dst.relative_to(folder))], check=True)
    elif dst.exists():
        shutil.copytree(src, dst, dirs_exist_ok=True)
        shutil.rmtree(src)
    else:
        src.rename(dst)
    if step.get("link"):
        src.symlink_to(step["link"])


def apply(planned: dict) -> list[str]:
    """Carry out the plan in order."""
    done, folder = [], planned["folder"]
    for s in planned["steps"]:
        kind, dst = s["kind"], s["to"]
        if kind == "organize":
            _move(folder, s)
        elif kind == "aggregate":
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s["from"], dst, follow_symlinks=False)
        elif kind == "append":
            with dst.open("a") as f:
                f.write(f"\n## {s['note']}\n\n" + re.sub(r"^# .*\n+", "", s["from"].read_text()))
        elif kind == "format" and s["from"] != dst and ((tracked := _tracked(folder, s["from"])) or same(s["from"], dst)):
            s["from"].write_text(s["text"])  # one file under two spellings on this volume, or a tracked file whose
            _rename_case(folder, s["from"], dst, tracked)  # index entry must follow on any volume
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(s["text"])
            if kind == "format" and s["from"] != dst:
                s["from"].unlink()
        done.append(f"{kind}: {s['from'].relative_to(folder) if 'from' in s and s['from'].is_relative_to(folder) else s.get('from', '')} -> {dst.relative_to(folder)}")
    return done


def summary(planned: dict) -> str:
    counts = {}
    for s in planned["steps"]:
        counts[s["kind"]] = counts.get(s["kind"], 0) + 1
    lines = [f"migrate {planned['folder']} -> {planned['ws'].relative_to(planned['folder'])}/ (vcs {planned['vcs']})"]
    lines += [f"  {k}: {n}" for k, n in counts.items()]

    if links := sum(1 for s in planned["steps"] if s.get("link")):
        lines.append(f"  links left at the old paths: {links}")
    return "\n".join(lines + [f"  review: {r}" for r in planned["review"]])
