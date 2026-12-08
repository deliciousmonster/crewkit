# A crew's workspace layout, config/layout.yaml over crewkit's BASE: the paths its code names, the map rendered into
# the workspace's AGENTS.md, and where the record sits in a working folder.
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from crewkit.sdlc import SDLC_MAP

MAP_CLOSE = "<!-- /map -->"

# What every workspace has, whatever the crew; a crew's layout names only its own. Files the machine's global
# gitignore matches are never read.
BASE: dict = {
    "paths": {"map": "AGENTS.md", "state": "state/state.md", "settings": "state/workspace.yaml",
              "decisions": "state/decisions.md", "journal": "journal", "evidence": "evidence", "knowledge": "knowledge",
              "archive": "archive", "sdlc": "sdlc", "brief": "sdlc/brief.md", "interview": "sdlc/interview.md",
              "requirements": "sdlc/requirements.md", "design": "sdlc/design", "development": "sdlc/development.md"},
    "files": [{"path": "state/", "kind": "source", "by": "the Lead: what is true now, at each milestone"},
              {"path": "journal/", "kind": "source", "by": "every flow: one file a day"},
              {"path": "evidence/", "kind": "source", "by": "every flow: what each run read"},
              {"path": "**/__pycache__/", "kind": "junk", "by": "Python's bytecode cache"},
              {"path": ".claude/", "kind": "source", "by": "Claude Code: the owner's settings and permissions for this folder"},
              {"path": "**/.gitignore", "kind": "source", "by": "the owner: what the folder's git keeps out"},
              {"path": "**/.venv/", "kind": "junk", "by": "a virtualenv a tool made; `uv sync` remakes it"},
              {"path": "**/node_modules/", "kind": "junk", "by": "npm; `npm install` remakes it"},
              {"path": "sdlc/", "kind": "source", "by": "crewkit sdlc: the deliverables, from `sdlc init`, then the owner"},
              {"path": "archive/", "kind": "source", "by": "every retirement (`sdlc retire`): retired copies, never rewritten"},
              {"path": "knowledge/sources.yaml", "kind": "source",
               "by": "crewkit knowledge: the sources declared here, from `knowledge add` and `sync`"},
              {"path": "knowledge/sources/", "kind": "source",
               "by": "crewkit knowledge: each git source's checkout, a submodule pinned by `knowledge sync`"},
              {"path": "state/onboard*.yaml", "kind": "source",
               "by": "crewkit onboard: the onboarding interview's answers and their record"},
              {"path": "knowledge/", "kind": "source",
               "by": "the crew and the ingest flow: notes, each source's under knowledge/<source>/, and their index"}],
}


def based(data: dict) -> dict:
    """A crew's layout over BASE: the crew's paths and file rules win, BASE fills what the crew doesn't name."""
    data = dict(data or {})
    data["paths"] = {**BASE["paths"], **(data.get("paths") or {})}
    named = {r.get("path") for r in data.get("files") or [] if isinstance(r, dict)}
    data["files"] = [*(data.get("files") or []), *(r for r in BASE["files"] if r["path"] not in named)]
    return data


def place_of(data: dict) -> dict:
    """A layout's record place: its root, and its state and settings files, relative to the working folder."""
    lay = based(data if isinstance(data, dict) else {})
    root = lay.get("root") or ""
    join = (lambda p: f"{root}/{p}") if root else str
    return {"workspace": root, "state": join(lay["paths"]["state"]), "settings": join(lay["paths"]["settings"])}


@dataclass
class WorkspaceLayout:
    data: dict
    by: str = "workspace init"  # the command that rewrites the map, named in its opening marker
    paths: dict = field(init=False)
    map: dict = field(init=False)

    def __post_init__(self):
        self.data = based(self.data)
        self.paths = {k: Path(v) for k, v in (self.data.get("paths") or {}).items()}
        when = (self.data.get("sdlc") or {}).get("load_when")
        self.map = dict(self.data.get("map") or {}) | {p: {"holds": h, **({"load_when": when} if when else {})} for p, h in SDLC_MAP.items()}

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
        return "\n".join([self.map_open, *(f"- `{p}`: {e['holds']}" for p, e in self.map.items()), MAP_CLOSE])

    def write_map(self, ws: Path) -> bool:
        """Rewrite the map between its markers; True when it changed. Without markers the owner's text is left alone."""
        f = Path(ws) / self.paths["map"]
        if not f.exists() or (new := self.map_text(text := f.read_text())) == text:
            return False
        f.write_text(new)
        return True

    def map_text(self, text: str) -> str:
        """`text` with the map between its markers rendered afresh; unchanged when it has no markers."""
        m = re.search(re.escape(self.map_open.split(":")[0]) + r".*?" + re.escape(MAP_CLOSE), text, re.S)
        return text if not m else text[:m.start()] + self.render_map() + text[m.end():]

    @property
    def place(self) -> dict:
        return place_of(self.data)

    def record(self, cwd) -> Path | None:
        """The nearest working folder at or above cwd that holds a record: its settings file under the root."""
        d, settings = Path(os.path.abspath(cwd)), self.place["settings"]
        return next((p for p in (d, *d.parents) if (p / settings).is_file()), None)

    def workspace_of(self, where=None) -> Path:
        """The workspace a path names: the record at or above it, else the folder's root/ (or the folder itself)."""
        p = Path(os.path.abspath(Path(where).expanduser() if where else Path.cwd()))
        p = p.parent if p.is_file() else p
        settings = self.paths["settings"]
        for d in (p, *p.parents):
            if (d / settings).is_file() and (not self.root or str(d).endswith(f"/{self.root}")):
                return d
            if self.root and (d / self.root / settings).is_file():
                return d / self.root
        return p if not self.root or str(p).endswith(f"/{self.root}") else p / self.root

    def workdir_of(self, ws: Path) -> Path:
        """The working folder that holds the workspace `ws`: ws itself with no root."""
        ws = Path(ws)
        return Path(str(ws)[: -len(self.root) - 1]) if self.root and str(ws).endswith(f"/{self.root}") else ws
