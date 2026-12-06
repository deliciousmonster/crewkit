# A crew's workspace layout, read from its config/layout.yaml over crewkit's BASE: the paths its code names, the map
# rendered into the workspace's AGENTS.md (the crew's rows, then crewkit's SDLC deliverables), and where a record sits
# in a working folder in this layout and the one before it. Every crew keeps one; crewkit reads it the same way for all
# of them.
#
#   root: agents              optional: the record's folder inside the working folder (absent: the folder itself)
#   paths: {name: path}       relative to the record; the names code uses, over BASE's
#   map: {path: {holds, load_when?}}   the crew's rows (a list of {path, holds} is still read)
#   files: [{path, kind, by}]  crewkit.rebuild's rules: the crew's, then BASE's for a path the crew does not name
#   sdlc: {load_when, sources}   optional: load_when for the SDLC rows, and legacy draft sources
#   legacy: {root, moves: {old: new}, history}   optional, deprecated (0.41.0): the layout `migrate` moves from
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from crewkit.sdlc import SDLC_MAP

MAP_CLOSE = "<!-- /map -->"

# What every workspace has, whatever the crew: the paths crewkit's own commands name (the state, settings and decision
# files, the journal, evidence, knowledge and archive folders, the SDLC deliverables, and the map file), the junk no
# rebuild keeps, and who writes the files crewkit's sdlc, migrate and onboard write. A crew's layout names only its own.
BASE: dict = {
    "paths": {"map": "AGENTS.md", "state": "state/state.md", "settings": "state/workspace.yaml",
              "decisions": "state/decisions.md", "journal": "journal", "evidence": "evidence", "knowledge": "knowledge",
              "archive": "archive", "brief": "brief.md", "interview": "interview.md", "requirements": "requirements.md",
              "design": "design", "development": "development.md"},
    "files": [{"path": "**/.DS_Store", "kind": "junk", "by": "macOS Finder"},
              {"path": "**/Icon\r", "kind": "junk", "by": "macOS Finder"},
              {"path": "**/__pycache__/", "kind": "junk", "by": "Python's bytecode cache"},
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
    map_key: str = "map"  # the `paths` name of the file the map lives in
    paths: dict = field(init=False)
    map: dict = field(init=False)

    def __post_init__(self):
        self.data = based(self.data)
        self.paths = {k: Path(v) for k, v in (self.data.get("paths") or {}).items()}
        rows = self.data.get("map") or {}
        rows = {r["path"]: {k: v for k, v in r.items() if k != "path"} for r in rows} if isinstance(rows, list) else dict(rows)
        when = (self.data.get("sdlc") or {}).get("load_when")
        self.map = rows | {p: {"holds": h, **({"load_when": when} if when else {})} for p, h in SDLC_MAP.items()}

    @classmethod
    def load(cls, path: Path, **kw) -> "WorkspaceLayout":
        return cls(yaml.safe_load(Path(path).read_text()) or {}, **kw)

    @property
    def root(self) -> str:
        return self.data.get("root") or ""

    @property
    def legacy(self) -> dict:
        return self.data.get("legacy") or {}

    @property
    def map_open(self) -> str:
        return f"<!-- map: the crew's config/layout.yaml; rewritten by {self.by} -->"

    def render_map(self) -> str:
        rows = [f"- `{p}`: {e['holds']}" for p, e in self.map.items()]
        return "\n".join([self.map_open, *rows, MAP_CLOSE])

    def write_map(self, ws: Path) -> bool:
        """Rewrite the map between its markers in the workspace's map file; True when it changed. A file without
        the markers is left as it is, since the owner's own text is never rewritten."""
        f = Path(ws) / self.paths[self.map_key]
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

    def layouts(self) -> list[dict]:
        """Each layout's record folder, state file and settings file, relative to the working folder, this one
        first and then the legacy one when its moves name both, so a guard binds a record kept in either. The
        same list every call, so a caller may compare an entry by identity."""
        if not hasattr(self, "_layouts"):
            self._layouts = self._compute_layouts()
        return self._layouts

    def _compute_layouts(self) -> list[dict]:
        current = [self._entry(self.root, "state", "settings")]
        old = {to: name for name, to in (self.legacy.get("moves") or {}).items()}
        state, settings = str(self.paths.get("state", "")), str(self.paths.get("settings", ""))
        if self.legacy.get("root") and state in old and settings in old:
            lr = self.legacy["root"]
            current.append({"workspace": lr, "state": f"{lr}/{old[state]}", "settings": f"{lr}/{old[settings]}"})
        return current

    def _entry(self, root: str, state: str, settings: str) -> dict:
        join = (lambda p: f"{root}/{p}") if root else str
        return {"workspace": root, "state": join(self.paths[state]), "settings": join(self.paths[settings])}

    def record(self, cwd) -> tuple[Path, dict] | None:
        """(folder, layout) for the nearest folder at or above cwd holding a record in any of `layouts`."""
        d = Path(os.path.abspath(cwd))
        return next(((p, lay) for p in (d, *d.parents) for lay in self.layouts()
                     if (p / lay["settings"]).is_file() or (p / lay["state"]).is_file()), None)
