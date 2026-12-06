# A crew's workspace layout, read from its config/layout.yaml over crewkit's BASE: the paths its code names, the map
# rendered into the workspace's AGENTS.md (the crew's rows, then crewkit's SDLC deliverables), and where a record sits
# in a working folder. Every crew keeps one; crewkit reads it the same way for all of them.
#
#   root: agents              optional: the record's folder inside the working folder (absent: the folder itself)
#   paths: {name: path}       relative to the record; the names code uses, over BASE's
#   map: {path: {holds, load_when?}}   the crew's rows
#   files: [{path, kind, by}]  crewkit.rebuild's rules: the crew's, then BASE's for a path the crew does not name
#   sdlc: {load_when, sources}   optional: load_when for the SDLC rows, and the files `migrate --sdlc` names as drafts
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from crewkit.sdlc import SDLC_MAP

MAP_CLOSE = "<!-- /map -->"

# What every workspace has, whatever the crew: the paths crewkit's own commands name (the state, settings and decision
# files, the journal, evidence, knowledge and archive folders, the SDLC deliverables, and the map file), the build
# output no rebuild keeps, and who writes the files crewkit's sdlc, migrate and onboard write. A crew's layout names
# only its own. Files the machine's global gitignore matches (an OS's own, like Finder's) are never read at all.
BASE: dict = {
    "paths": {"map": "AGENTS.md", "state": "state/state.md", "settings": "state/workspace.yaml",
              "decisions": "state/decisions.md", "journal": "journal", "evidence": "evidence", "knowledge": "knowledge",
              "archive": "archive", "brief": "brief.md", "interview": "interview.md", "requirements": "requirements.md",
              "design": "design", "development": "development.md"},
    "files": [{"path": "**/__pycache__/", "kind": "junk", "by": "Python's bytecode cache"},
              {"path": "**/.venv/", "kind": "junk", "by": "a virtualenv a tool made; `uv sync` remakes it"},
              {"path": "**/node_modules/", "kind": "junk", "by": "npm; `npm install` remakes it"},
              *({"path": p, "kind": "source", "by": "crewkit sdlc: a deliverable, from `sdlc init`, then the owner"}
                for p in ("brief.md", "interview.md", "requirements.md", "development.md")),
              {"path": "design/", "kind": "source", "by": "crewkit sdlc: the design deliverable"},
              {"path": "archive/", "kind": "source", "by": "migrate and every retirement: retired copies, never rewritten"},
              {"path": "state/onboard*.yaml", "kind": "source",
               "by": "crewkit onboard: the onboarding interview's answers and their record"}],
}


def based(data: dict) -> dict:
    """A crew's layout over BASE: BASE's paths under the crew's, and BASE's file rules after the crew's for each path
    the crew does not name."""
    data = dict(data or {})
    data["paths"] = {**BASE["paths"], **(data.get("paths") or {})}
    named = {r.get("path") for r in data.get("files") or [] if isinstance(r, dict)}
    data["files"] = [*(data.get("files") or []), *(r for r in BASE["files"] if r["path"] not in named)]
    return data


@dataclass
class WorkspaceLayout:
    data: dict
    by: str = "workspace init"  # the command that rewrites the map, named in its opening marker
    paths: dict = field(init=False)
    map: dict = field(init=False)

    def __post_init__(self):
        self.data = based(self.data)
        self.paths = {k: Path(v) for k, v in (self.data.get("paths") or {}).items()}
        rows = dict(self.data.get("map") or {})
        when = (self.data.get("sdlc") or {}).get("load_when")
        self.map = rows | {p: {"holds": h, **({"load_when": when} if when else {})} for p, h in SDLC_MAP.items()}

    @classmethod
    def load(cls, path: Path, **kw) -> "WorkspaceLayout":
        return cls(yaml.safe_load(Path(path).read_text()) or {}, **kw)

    @property
    def root(self) -> str:
        return self.data.get("root") or ""

    @property
    def map_open(self) -> str:
        return f"<!-- map: the crew's config/layout.yaml; rewritten by {self.by} -->"

    def render_map(self) -> str:
        rows = [f"- `{p}`: {e['holds']}" for p, e in self.map.items()]
        return "\n".join([self.map_open, *rows, MAP_CLOSE])

    def write_map(self, ws: Path) -> bool:
        """Rewrite the map between its markers in the workspace's map file; True when it changed. A file without
        the markers is left as it is, since the owner's own text is never rewritten."""
        f = Path(ws) / self.paths["map"]
        if not f.exists():
            return False
        text = f.read_text()
        new = self.map_text(text)
        if new != text:
            f.write_text(new)
        return new != text

    def map_text(self, text: str) -> str:
        """`text` with the map between its markers rendered afresh; unchanged when it has no markers."""
        m = re.search(re.escape(self.map_open.split(":")[0]) + r".*?" + re.escape(MAP_CLOSE), text, re.S)
        return text if not m else text[:m.start()] + self.render_map() + text[m.end():]

    @property
    def place(self) -> dict:
        """The record's folder, state file and settings file, relative to the working folder."""
        join = (lambda p: f"{self.root}/{p}") if self.root else str
        return {"workspace": self.root, "state": join(self.paths["state"]), "settings": join(self.paths["settings"])}

    def record(self, cwd) -> Path | None:
        """The nearest folder at or above cwd that holds a record: its settings or its state file."""
        d, place = Path(os.path.abspath(cwd)), self.place
        return next((p for p in (d, *d.parents) if (p / place["settings"]).is_file() or (p / place["state"]).is_file()),
                    None)
