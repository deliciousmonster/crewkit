"""The agent SDLC every crew follows: five deliverables per project, three owner gates, and a lint over them.

The deliverables live in the workspace's `sdlc/` folder. A project is a folder holding `brief.md`: `sdlc/` itself, or
`sdlc/<slug>/` when a workspace holds several. Everything here reads
only the deliverables, never `journal/`, `evidence/` or `archive/`, so it costs the same in any size of workspace.
"""
from __future__ import annotations

import os
import subprocess
import re
from dataclasses import dataclass, field
from datetime import date
from importlib import resources
from pathlib import Path

from crewkit.workspace import SKIP
from crewkit.sdlc.doc import REQ_ID, Doc, add_signoff, as_int, digest, set_fields, set_meta

STAGES = ("brief", "interview", "requirements", "design", "development", "acceptance", "done")
GATES = {"requirements": "G1", "design": "G2", "acceptance": "G3"}
DELIVERABLES = ("brief.md", "interview.md", "requirements.md", "design/index.md", "design/feedback.md", "development.md")
HISTORY = ("journal", "evidence", "archive")
FOLDER = "sdlc"  # the workspace's folder for the deliverables
SDLC_MAP = {
    "sdlc/brief.md": "The owner's narrative of what to deliver: informal requirements, sources, outputs, constraints.",
    "sdlc/interview.md": "The agent's questions and the owner's quoted answers, one Q-n entry each.",
    "sdlc/requirements.md": "REQ-n entries with success and acceptance, the owner's sign-off, and change requests.",
    "sdlc/design/": "The design the owner reviews as a set: index.md, one doc per component, feedback.md by round.",
    "sdlc/development.md": "TASK-n rows tracked to done, acceptance per requirement, and the delivery sign-off.",
    "sdlc/<slug>/": "The same five deliverables for each project when a workspace holds several.",
}


@dataclass
class Finding:
    level: str  # error | warning
    code: str
    path: str
    message: str


@dataclass
class Status:
    project: Path
    stage: str
    gates: dict[str, int | None]  # gate -> the rev last signed, or None
    next: str
    findings: list[Finding] = field(default_factory=list)


class Refused(Exception):
    """An approval or change the files do not allow; nothing was written."""


def template_text(rel: str) -> str:
    return resources.files("crewkit").joinpath("templates/sdlc", rel).read_text(encoding="utf-8")


def guide() -> str:
    return template_text("GUIDE.md")


def projects(ws: Path) -> list[Path]:
    """Each folder holding a brief.md: the workspace's sdlc/, then sdlc/* in name order."""
    base = Path(ws) / FOLDER
    found = [base] if (base / "brief.md").is_file() else []
    if base.is_dir():
        found += sorted(p for p in base.iterdir() if p.is_dir() and (p / "brief.md").is_file())
    return found


def applies_values(raw: object) -> set[str]:
    """An Applies field or setting as lower-cased values: a comma-separated string or a YAML list."""
    items = raw if isinstance(raw, list) else str(raw or "").split(",")
    return {v for x in items if (v := str(x).strip().strip("`").strip().lower())}


class Set:
    """One project's deliverables, each read once."""

    def __init__(self, project: Path):
        self.root = Path(project)
        read = lambda rel: Doc.read(self.root / rel)  # noqa: E731
        self.brief, self.interview, self.requirements = read("brief.md"), read("interview.md"), read("requirements.md")
        self.index, self.feedback, self.development = read("design/index.md"), read("design/feedback.md"), read("development.md")
        design = self.root / "design"
        names = sorted(p.name for p in design.iterdir() if p.suffix == ".md") if design.is_dir() else []
        self.components = [d for n in names if n not in ("index.md", "feedback.md") and (d := Doc.read(design / n))]

    def profile(self) -> str:
        return str(self.brief.meta.get("profile") or "full") if self.brief else "full"

    def reqs(self) -> dict[str, dict[str, str]]:
        return {e.id: e.fields for e in self.requirements.entries("Requirements")} if self.requirements else {}

    def req_digests(self) -> dict[str, str]:
        """A digest per REQ entry, and `*` for the rest of the Requirements section."""
        if not self.requirements:
            return {}
        rest, out = self.requirements.section("Requirements") or "", {}
        for e in self.requirements.entries("Requirements"):
            out[e.id], rest = digest(e.text), rest.replace(e.text, "")
        return {**out, "*": digest(rest)}

    def changed_reqs(self) -> set[str] | None:
        """The REQs (and `*`) whose text differs from the last approval, or None when it recorded no digests."""
        raw = str(self.requirements.meta.get("signed_reqs") or "") if self.requirements else ""
        signed = dict(p.split("=", 1) for p in raw.split() if "=" in p)
        now = self.req_digests()
        return {k for k in signed.keys() | now.keys() if signed.get(k) != now.get(k)} if signed else None

    def covers(self) -> set[str] | None:
        """The Applies values development.md's `applies` setting names, or None when unset (everything applies)."""
        raw = self.development.meta.get("applies") if self.development else None
        return applies_values(raw) or None

    def applies(self, fields: dict[str, str]) -> bool:
        """Whether a requirement binds this workspace: its Applies (default all) holds all or a value it covers."""
        covers = self.covers()
        return covers is None or bool((applies_values(fields.get("applies")) or {"all"}) & (covers | {"all"}))

    def musts(self, *, applying: bool = True) -> list[str]:
        """The must requirements that apply here, or with applying=False those the `applies` setting leaves out."""
        reqs = self.reqs().items()
        return [i for i, f in reqs if f.get("priority", "").startswith("must") and self.applies(f) is applying]

    def proposed(self) -> dict[str, set[str]]:
        doc = self.requirements
        return {e.id: set(REQ_ID.findall(e.fields.get("affects", ""))) for e in doc.entries("Changes")
                if e.fields.get("status") == "proposed"} if doc else {}

    def tasks(self) -> list[dict[str, str]]:
        return self.development.table("Tasks") if self.development else []

    def hash(self, gate: str) -> str:
        if gate == "requirements":
            return digest(self.requirements.section("Requirements") or "") if self.requirements else ""
        if gate == "design":
            return digest("\n".join(d.without("Sign-off") for d in [self.index, *self.components] if d))
        dev = self.development
        return digest((dev.section("Tasks") or "") + (dev.section("Acceptance") or "")) if dev else ""

    def doc(self, gate: str) -> Doc | None:
        return {"requirements": self.requirements, "design": self.index, "acceptance": self.development}[gate]

    def signoffs(self, gate: str) -> list[dict[str, str]]:
        d = self.doc(gate)
        return d.table("Sign-off") if d else []

    def signed(self, gate: str) -> int | None:
        rows = [r for r in self.signoffs(gate) if r.get("words", "").strip('" ')]
        return (as_int(rows[-1].get("rev")) or len(rows)) if rows else None

    def open_questions(self) -> list[str]:
        return [e.id for e in self.interview.entries() if e.fields.get("state", "open").split()[0:1] == ["open"]] if self.interview else []

    def unaccepted(self) -> list[str]:
        """The must requirements that apply here with no Acceptance row whose Result starts with pass."""
        rows = self.development.table("Acceptance") if self.development else []
        passed = {r.get("req", "") for r in rows if r.get("result", "").lower().startswith("pass")}
        return [i for i in self.musts() if i not in passed]

    def delivered(self) -> bool:
        tasks = self.tasks()
        return bool(tasks) and all(t.get("status") in ("done", "dropped") for t in tasks) and not self.unaccepted()

    def stage(self) -> str:
        if not self.brief or self.brief.status() != "ready":
            return "brief"
        if not self.interview or self.interview.status() != "complete" or self.open_questions():
            return "interview"
        if not self.signed("requirements"):
            return "requirements"
        if not self.signed("design"):
            return "design"
        if not self.delivered():
            return "development"
        return "acceptance" if not self.signed("acceptance") else "done"


def next_gate(project: Path) -> str:
    """One sentence: what is missing before the next gate, and who acts."""
    s = Set(project)
    stage = s.stage()
    at = where(Path(project))
    if stage == "brief":
        return f"Brief: the owner and the agent write {at}brief.md and set status: ready."
    if stage == "interview" and not s.interview:
        return f"Interview: the agent writes {at}interview.md from the brief and asks the owner its questions."
    if stage == "interview":
        n = len(s.open_questions())
        return f"Interview: the agent asks the owner the {n} open question(s), then sets {at}interview.md status: complete."
    if stage in GATES:
        what = {"requirements": f"{at}requirements.md", "design": f"{at}design/", "acceptance": "the delivery"}[stage]
        return f"{GATES[stage]}: the owner approves {what}; the Lead records it with `sdlc approve {stage}`."
    if stage == "development":
        tasks = s.tasks()
        left = [t.get("id", "?") for t in tasks if t.get("status") not in ("done", "dropped")]
        return (f"Development: the crew finishes {len(left)} of {len(tasks)} task(s); "
                f"{len(s.unaccepted())} must requirement(s) lack a passing Acceptance row{left_out(s)}.")
    return "Done: the owner accepted the delivery."


def where(project: Path) -> str:
    """The project's folder as the workspace names it: `sdlc/`, or `sdlc/<slug>/`."""
    return f"{FOLDER}/" if project.name == FOLDER else f"{FOLDER}/{project.name}/"


def left_out(s: Set) -> str:
    """A clause naming how many musts the `applies` setting leaves out, or nothing when it leaves none."""
    if not (out := s.musts(applying=False)):
        return ""
    return f"; {len(out)} must requirement(s) left out by `applies: {', '.join(sorted(s.covers() or ()))}` in {where(s.root)}development.md"


def status(project: Path) -> Status:
    from crewkit.sdlc.lint import lint

    s = Set(project)
    return Status(Path(project), s.stage(), {g: s.signed(g) for g in GATES}, next_gate(project), lint(project))


def scaffold(project: Path, profile: str = "full") -> list[str]:
    """Write each missing deliverable from the templates; never overwrites. Returns the paths written."""
    written = []
    for rel in DELIVERABLES:
        dst = Path(project) / rel
        if dst.exists():
            continue
        text = template_text(rel)
        if rel == "brief.md" and profile != "full":
            text = re.sub(r"(?m)^profile: full", f"profile: {profile}", text)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text, encoding="utf-8")
        written.append(rel)
    return written


def _row(rev: int, by: str, kind: str, words: str, digest_: str) -> str:
    quoted = '"' + words.strip().strip('"').replace("|", "\\|") + '"'
    return f"| {rev} | {date.today().isoformat()} | {by} | {kind} | {quoted} | {digest_} |"


def _ready(s: Set, gate: str) -> None:
    """Refuse unless the project has reached the gate's stage and lint has no error but the drift approval clears."""
    from crewkit.sdlc.lint import lint

    stage = s.stage()
    if STAGES.index(stage) < STAGES.index(gate):
        raise Refused(f"{gate}: the project is at stage {stage}; {next_gate(s.root)}")
    doc = s.doc(gate)
    own = str(doc.path.relative_to(s.root)) if doc else ""
    errors = [f for f in lint(s.root) if f.level == "error" and not (f.code == "edited-after-signoff" and f.path == own)]
    if errors:
        raise Refused(f"{gate}: lint has {len(errors)} error(s): " + "; ".join(f"{f.path} {f.code}" for f in errors))


def approve(project: Path, gate: str, by: str, words: str, kind: str = "approved") -> Path:
    """Append a Sign-off row for a gate (requirements, design, acceptance) or an approved CR-n; returns the file."""
    if not words.strip():
        raise Refused("the approver's words are required")
    if kind not in ("approved", "adopted"):
        raise Refused(f"kind is approved or adopted, not {kind}")
    s = Set(project)
    if re.fullmatch(r"CR-\d+", gate):
        return _approve_change(s, gate, by, words, kind)
    if gate not in GATES:
        raise Refused(f"gate is requirements, design, acceptance or CR-<n>, not {gate}")
    if gate == "requirements" and (rev := s.signed(gate)):
        raise Refused(f"requirements: approved at rev {rev}; a change goes through `sdlc change` and `sdlc approve CR-<n>`")
    _ready(s, gate)
    if gate == "requirements":
        _check_requirements(s)
    doc = s.doc(gate)
    assert doc is not None  # _ready's lint requires it
    text = set_meta(doc.text, "status", "accepted" if gate == "acceptance" else "approved")
    if gate == "requirements":
        text = set_meta(text, "signed_reqs", " ".join(f"{k}={v}" for k, v in s.req_digests().items()))
    rev = as_int(doc.meta.get("rev")) or 1 if gate == "requirements" else len(s.signoffs(gate)) + 1
    doc.path.write_text(add_signoff(text, _row(rev, by, kind, words, s.hash(gate))), encoding="utf-8")
    return doc.path


ANSWER_STATES = ("answered", "deferred")


def questions(project: Path) -> list[dict]:
    """interview.md's questions in the console's shape (crewkit.console): id, topic, the question, notes (its
    options and the agent's proposed answer), the answer with when and by whom, and the state."""
    doc = Doc.read(Path(project) / "interview.md")
    out = []
    for e in doc.entries() if doc else []:
        if not e.id.startswith("Q-"):
            continue
        f = e.fields
        answered, _, by = f.get("answered", "").partition(" ")
        notes = [f"Likely answers: {f['options']}"] if f.get("options") else []
        notes += [f"The crew's guess, to correct or confirm: {f['proposed']}"] if f.get("proposed") else []
        out.append({"id": e.id, "topic": e.title, "question": f.get("question", ""), "notes": notes,
                    "answer": f.get("answer", "").strip().strip('"'), "answered": answered, "by": by.strip("()"),
                    "state": (f.get("state") or "open").split()[0]})
    return out


def answer(project: Path, qid: str, words: str, by: str = "owner", state: str = "answered",
           today: date | None = None) -> Path:
    """Record the owner's answer to one interview.md question: `Answer` (their words, quoted, on one line),
    `Answered` (the date and who), `State`. `deferred` keeps the question for later and needs no words."""
    if not re.fullmatch(r"Q-\d+", qid):
        raise Refused(f"{qid!r} is not a question id (Q-<n>)")
    if state not in ANSWER_STATES:
        raise Refused(f"state is {' or '.join(ANSWER_STATES)}, not {state}")
    words = " / ".join(p.strip() for p in re.split(r"\n\s*\n", words.strip()) if p.strip())
    words = re.sub(r"\s*\n\s*", " ", words)
    if state == "answered" and not words:
        raise Refused("an answer needs the owner's words")
    path = Path(project) / "interview.md"
    doc = Doc.read(path)
    if doc is None:
        raise Refused(f"no interview.md in {project}")
    if qid not in {e.id for e in doc.entries()}:
        raise Refused(f"interview.md has no {qid}")
    values = {"Answer": f'"{words}"'} if words else {}
    if state == "answered":
        values["Answered"] = f"{(today or date.today()).isoformat()} ({by})"
    values["State"] = state
    path.write_text(set_fields(doc.text, qid, values), encoding="utf-8")
    return path


def _check_requirements(s: Set) -> None:
    reqs = s.reqs()
    if not reqs:
        raise Refused("requirements: no REQ entries to approve")
    gaps = [i for i in s.musts() if not (reqs[i].get("success") and reqs[i].get("acceptance"))]
    if gaps:
        raise Refused(f"requirements: must entries without Success or Acceptance: {', '.join(gaps)}")
    listed = (s.requirements.section("Assumptions") or "") if s.requirements else ""
    hidden = [i for i, f in reqs.items() if f.get("source", "").strip("` ").startswith("assumed") and i not in listed]
    if hidden:
        raise Refused(f"requirements: assumed entries not listed under Assumptions and open items: {', '.join(hidden)}")


def _approve_change(s: Set, cr: str, by: str, words: str, kind: str) -> Path:
    doc = s.requirements
    if doc is None or not s.signed("requirements"):
        raise Refused(f"{cr}: requirements are not approved yet, so there is nothing to change")
    if cr not in (proposed := s.proposed()):
        raise Refused(f"{cr}: no proposed change request by that id")
    if (rev := as_int(doc.meta.get("rev") or 1)) is None:
        raise Refused(f"{cr}: requirements.md rev {doc.meta.get('rev')!r} is not a number")
    changed = s.changed_reqs()
    if outside := sorted((changed if changed is not None else {"*"}) - proposed[cr]):
        raise Refused(f"{cr}: changed text outside what it affects: {', '.join(outside)}")
    _ready(s, "requirements")
    text = set_meta(set_meta(doc.text, "rev", rev + 1), "status", "amended")
    text = set_meta(text, "signed_reqs", " ".join(f"{k}={v}" for k, v in s.req_digests().items()))
    head = re.search(rf"(?m)^### +{cr}\b.*$", text)
    assert head is not None  # the entry was parsed from this text
    end = m.start() if (m := re.compile(r"(?m)^#{2,3} ").search(text, head.end())) else len(text)
    block = re.sub(r"(?m)^- +Status:.*$", f"- Status: approved\n- Rev: {rev + 1}", text[head.end(): end], count=1)
    text = text[: head.end()] + block + text[end:]
    doc.path.write_text(add_signoff(text, _row(rev + 1, by, kind, words, s.hash("requirements"))), encoding="utf-8")
    return doc.path


def change(project: Path, title: str, affects: list[str], why: str = "", by: str = "owner") -> str:
    """Append a proposed CR under requirements.md's Changes; returns its id."""
    s = Set(project)
    doc = s.requirements
    if doc is None:
        raise Refused("change: requirements.md is missing")
    if bad := [a for a in affects if not REQ_ID.fullmatch(a)]:
        raise Refused(f"change: not REQ ids: {', '.join(bad)}")
    if unknown := [a for a in affects if a not in s.reqs()]:
        raise Refused(f"change: no such requirement: {', '.join(unknown)}; write the entry first, then propose the change")
    ids = [int(m) for m in re.findall(r"(?m)^### +CR-(\d+)", doc.body)]
    cr = f"CR-{max(ids, default=0) + 1:03d}"
    entry = (f"\n### {cr} {title}\n- What: {title}\n- Why: {why}\n- Requested by: {by}\n"
             f"- Affects: {', '.join(affects)}\n- Status: proposed\n")
    m = re.search(r"(?m)^## +Sign-off", doc.text)
    pos = m.start() if m else len(doc.text)
    doc.path.write_text(doc.text[:pos].rstrip("\n") + "\n" + entry + "\n" + doc.text[pos:], encoding="utf-8")
    return cr


def md_files(ws: Path):
    """Markdown files under ws, never descending into a journal/, evidence/, archive/ or hidden folder."""
    for d, dirs, names in os.walk(ws):
        dirs[:] = [n for n in dirs if not n.startswith(".") and n not in HISTORY and n not in SKIP]
        yield from (Path(d) / n for n in names if n.endswith(".md"))


EDGE = r"(?<![\w./~-]){}(?![\w-]|\.[\w-])"  # a whole path: not another path's tail nor a longer name's start; a period ends it


def _move(folder: Path, src: Path, dst: Path, tracked: bool) -> None:
    """Move a file: `git mv` for a tracked one, so the index follows; else a rename."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if tracked:
        subprocess.run(["git", "-C", str(folder), "mv", str(src.relative_to(folder)), str(dst.relative_to(folder))],
                       check=True)
    else:
        src.rename(dst)


def retire(ws: Path, paths: list[str]) -> list[str]:
    """Move draft-source files to archive/pre-sdlc/, rewrite references outside journal/, evidence/ and archive/, and log
    each move in archive/path-moves.md. Refuses, moving nothing, when a target exists or a path is outside ws."""
    from crewkit.workspace import git

    ws = Path(ws).resolve()
    moves = []
    for p in paths:
        src = (ws / p).resolve()
        if not src.is_relative_to(ws) or not src.is_file():
            raise Refused(f"retire: {p} is not a file in {ws}")
        rel = str(src.relative_to(ws))
        if (ws / "archive/pre-sdlc" / rel).exists():
            raise Refused(f"retire: archive/pre-sdlc/{rel} exists")
        moves.append((rel, f"archive/pre-sdlc/{rel}"))
    folder = Path(git(ws, "rev-parse", "--show-toplevel") or ws)
    for old, new in moves:
        _move(folder, ws / old, ws / new, bool(git(ws, "ls-files", "--", old)))
    # A reference is the retired file's path from the workspace, from the folder that holds it, or absolute.
    spellings = {f"{base}{old}": f"{base}{new}" for old, new in moves for base in ("", f"{ws.name}/", f"{ws}/")}
    rx = re.compile(EDGE.format("(?:" + "|".join(map(re.escape, sorted(spellings, key=len, reverse=True))) + ")"))
    rewritten = []
    for f in md_files(ws):
        text = f.read_text(encoding="utf-8", errors="surrogateescape")
        if (new_text := rx.sub(lambda m: spellings[m.group(0)], text)) != text:
            f.write_text(new_text, encoding="utf-8", errors="surrogateescape")
            rewritten.append(str(f.relative_to(ws)))
    log = ws / "archive/path-moves.md"
    head = "" if log.exists() else "# Path moves\n\nEach old path and where it is now.\n"
    with log.open("a", encoding="utf-8") as fh:
        fh.write(head + f"\n## Retired to archive/pre-sdlc/, {date.today().isoformat()}\n\n| Old path | New path |\n|---|---|\n")
        fh.writelines(f"| `{old}` | `{new}` |\n" for old, new in moves)
    return [f"retire: {old} -> {new}" for old, new in moves] + [f"reference: {r}" for r in rewritten]


def line(ws: Path) -> str:
    """One line for a SessionStart hook: each project's stage and next gate."""
    found = projects(ws)
    if not found:
        return "sdlc: no sdlc/brief.md in this workspace; `sdlc init` starts one."
    return " | ".join(f"sdlc {p.name if p != Path(ws) / FOLDER else 'project'}: {Set(p).stage()}; next: {next_gate(p)}" for p in found)


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> sdlc ...`: crewkit's own command, with its arguments and exit codes. After `init`, the workspace's map
    is rendered afresh through the crew's layout, so the deliverables it wrote are mapped."""
    from crewkit import rebuild
    from crewkit.sdlc import __main__ as cli

    try:
        spec = rebuild.crew_spec(Path(root), prog)
    except FileNotFoundError:  # a crew with no layout: the workspace is the folder named
        return cli.main(argv)
    code = cli.main(argv, spec.root_of)
    try:
        a = cli.parser().parse_args(argv)
    except SystemExit:
        return code
    if code or a.cmd != "init":
        return code
    lay = spec.layout
    ws = spec.root_of(a.ws)
    print(f"map: {ws / lay.paths['map']} " + ("refreshed" if lay.write_map(ws) else "current"))
    return code


__all__ = ["DELIVERABLES", "FOLDER", "SDLC_MAP", "STAGES", "Finding", "Refused", "Status", "approve", "change", "crew_main", "guide", "line",
           "next_gate", "projects", "retire", "scaffold", "status"]
