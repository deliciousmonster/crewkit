"""`crewkit sdlc status | next | lint | init | approve | change | questions | answer | retire | guide`. Exit 0 clean, 1 findings or a
refusal, 2 usage. A crew adds it to its console script with `"sdlc": "crewkit.sdlc"` in its dispatch table."""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

from crewkit import sdlc
from crewkit.sdlc.doc import digest
from crewkit.sdlc.lint import lint


def workspace(path: Path) -> Path:
    """The workspace a path names: itself when it holds a brief.md or projects/, else its agents/ when that exists."""
    p = path.expanduser().resolve()
    if not (p / "brief.md").exists() and not (p / "projects").is_dir() and (p / "agents").is_dir():
        return p / "agents"
    return p


class Usage(Exception):
    """A command line that names nothing to act on."""


def chosen(ws: Path, slug: str | None, *, all_ok: bool, create: bool = False) -> list[Path]:
    if slug is None:
        return sdlc.projects(ws) if all_ok else [ws]
    if not re.fullmatch(r"[\w][\w.-]*", slug):
        raise Usage(f"--project {slug!r} is not a project name")
    project = ws / "projects" / slug
    if not create and not (project / "brief.md").is_file():
        raise Usage(f"no project {slug!r}: {project} holds no brief.md")
    return [project]


def _status(found: list[Path], ws: Path) -> int:
    if not found:
        print(sdlc.line(ws))
        return 0
    for p in found:
        st = sdlc.status(p)
        gates = ", ".join(f"{sdlc.GATES[g]} {'rev ' + str(r) if r else 'open'}" for g, r in st.gates.items())
        errors = sum(f.level == "error" for f in st.findings)
        print(f"{p.relative_to(ws) if p != ws else '.'}: stage {st.stage}; {gates}; "
              f"{errors} error(s), {len(st.findings) - errors} warning(s)")
        s = sdlc.Set(p)
        print(f"  brief_hash: {digest(s.brief.body) if s.brief else '-'}")
        if (covers := s.covers()) is not None:
            print(f"  applies: {', '.join(sorted(covers))} (development.md); "
                  f"{len(s.musts(applying=False))} must requirement(s) left out")
        print(f"  next: {st.next}")
    return 0


def _lint(found: list[Path], ws: Path, strict: bool, as_json: bool) -> int:
    if not found:
        print(sdlc.line(ws))
        return 1
    results = {str(p.relative_to(ws)) if p != ws else ".": lint(p) for p in found}
    if as_json:
        print(json.dumps({k: [asdict(f) for f in v] for k, v in results.items()}, indent=2))
    else:
        for k, findings in results.items():
            prefix = "" if k == "." else f"{k}/"
            print("\n".join(f"{f.level}: {prefix}{f.path}: {f.message} [{f.code}]" for f in findings) or f"{k}: clean")
    failing = [f for v in results.values() for f in v if f.level == "error" or strict]
    return 1 if failing else 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="crewkit sdlc", description="The agent SDLC: stage, next gate, lint, approvals.")
    ap.add_argument("--ws", type=Path, default=Path("."), help="the workspace (default: ./agents, or .)")
    ap.add_argument("--project", help="a project under projects/ (default: every project; the root for writes)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("next")
    p = sub.add_parser("lint")
    p.add_argument("--strict", action="store_true", help="warnings fail too")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("init")
    p.add_argument("--profile", choices=("full", "light"), default="full")
    p = sub.add_parser("approve")
    p.add_argument("gate", help="requirements, design, acceptance or CR-<n>")
    p.add_argument("--by", default="owner")
    p.add_argument("--words", required=True, help="the approver's own words, quoted")
    p.add_argument("--kind", choices=("approved", "adopted"), default="approved")
    p = sub.add_parser("change")
    p.add_argument("title")
    p.add_argument("--affects", required=True, help="REQ ids, comma separated")
    p.add_argument("--why", default="")
    p.add_argument("--by", default="owner")
    sub.add_parser("questions", help="interview.md's questions as JSON, for the console")
    p = sub.add_parser("answer", help="record the owner's answer to an interview.md question")
    p.add_argument("question", help="Q-<n>")
    p.add_argument("--words", help="the owner's own words (default: read from stdin)")
    p.add_argument("--by", default="owner")
    p.add_argument("--state", choices=("answered", "deferred"), default="answered")
    p = sub.add_parser("retire")
    p.add_argument("paths", nargs="+", help="files relative to the workspace")
    sub.add_parser("guide")
    return ap


def _write(a: argparse.Namespace, ws: Path) -> None:
    project = chosen(ws, a.project, all_ok=False, create=a.cmd == "init")[0]
    if a.cmd == "init":
        written = sdlc.scaffold(project, a.profile)
        print("\n".join(f"wrote {project / w}" for w in written) or "init: every deliverable exists; nothing written")
    elif a.cmd == "approve":
        print(f"approve {a.gate}: signed in {sdlc.approve(project, a.gate, a.by, a.words, a.kind)}")
    elif a.cmd == "answer":
        words = a.words if a.words is not None else ("" if sys.stdin.isatty() else sys.stdin.read())
        print(f"answer {a.question}: {a.state} in {sdlc.answer(project, a.question, words, a.by, a.state)}")
    elif a.cmd == "change":
        print(sdlc.change(project, a.title, [x.strip() for x in a.affects.split(",") if x.strip()], a.why, a.by))


def main(argv: list[str] | None = None) -> int:
    try:
        a = parser().parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    try:
        return _run(a, workspace(a.ws))
    except (sdlc.Refused, Usage, OSError, UnicodeError, ValueError) as e:
        print(f"sdlc: {e}", file=sys.stderr)
        return 1 if isinstance(e, sdlc.Refused) else 2


def _run(a: argparse.Namespace, ws: Path) -> int:
    found = chosen(ws, a.project, all_ok=True, create=a.cmd == "init")
    if a.cmd == "status":
        return _status(found, ws)
    if a.cmd == "lint":
        return _lint(found, ws, a.strict, a.json)
    if a.cmd == "guide":
        print(sdlc.guide(), end="")
    elif a.cmd == "next":
        print("\n".join(sdlc.next_gate(p) for p in found) or sdlc.line(ws))
    elif a.cmd == "questions":
        print(json.dumps({"questions": [q for p in found for q in sdlc.questions(p)]}))
    elif a.cmd == "retire":
        print("\n".join(sdlc.retire(ws, a.paths)))
    else:
        _write(a, ws)
    return 0


if __name__ == "__main__":
    sys.exit(main())
