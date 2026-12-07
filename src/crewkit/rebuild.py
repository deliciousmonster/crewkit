# Rebuild a crew's workspace from what its flows wrote. The crew's config/layout.yaml accounts for every file a
# workspace can hold:
#
#   generate: [module:function, ...]   each returns {path: text or bytes} computed from the workspace: the derived
#                                      files (the map in AGENTS.md, a table rebuilt from a log, a resume rendered
#                                      from the record). `map` names crewkit's own: the layout's map, rewritten.
#   files: [{path: <glob>, kind: source | template | junk, by: <who writes it>}, ...]
#                                      every other file, first match wins. `source` is what a flow wrote (`by` names
#                                      the flow); `junk` is dropped. A file the crew's templates/workspace/ holds is
#                                      kind template without a rule: the template starts it, a flow or the owner may
#                                      edit it. `*` stays in one folder, `**` crosses them; junk rules match first.
#
#   workspace: {resolve: {field: "<path name or path>:<dotted key>"}, describe: module:function,
#               commands: {word: module:function}}
#                                      a folder is a started workspace once it holds the layout's settings file
#                                      (paths.settings), which also finds it from any folder inside or from the folder
#                                      that holds it (WorkspaceLayout.workspace_of); `resolve` names the fields
#                                      `workspace resolve` reads out of it; `describe(ws, info)` adds a crew's own.
#   upgrades: {<version>: module:function, ...}
#                                      what `workspace upgrade` runs, in version order, on a workspace last built by
#                                      an older release, before refreshing its derived and template files.
#
# `build` copies the sources into a new folder, adds the template files the workspace lacks, runs the generators in
# order and writes the build record; a file no rule names stops a rebuild. `verify` builds twice into a scratch folder
# (the sources linked, not copied) and passes when the second build changes nothing: the rebuild is a fixed point.
import argparse
import hashlib
import importlib
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version as dist_version
from pathlib import Path

import yaml

from crewkit.layout import WorkspaceLayout
from crewkit import workspace
from crewkit.workspace import skeleton, vcs_of

KINDS = ("source", "template", "junk")
SKIP_DIRS = {".git"}
KEEP = ("kept", "current")  # what a second build may report


def glob_rx(pattern: str) -> re.Pattern:
    """A path glob as a regex: `**/` any folders (or none), `**` anything, `*` and `?` within one name; a trailing `/`
    means everything below."""
    if pattern.endswith("/"):
        pattern += "**"
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


@dataclass(frozen=True)
class Rule:
    path: str
    kind: str
    by: str = ""

    def matches(self, rel: str) -> bool:
        return bool(glob_rx(self.path).match(rel))


@dataclass
class Spec:
    """What a crew's workspace is made of: its layout (with `generate:` and `files:`), its template, its name."""
    layout: WorkspaceLayout
    template: Path
    crew: str
    version: str = ""
    root: Path | None = None  # the crew's clone; default the folder above templates/
    rules: list[Rule] = field(init=False)
    generate: list[str] = field(init=False)

    def __post_init__(self):
        self.rules = [Rule(r["path"], r["kind"], r.get("by", "")) for r in self.layout.data.get("files") or []]
        bad = [r.path for r in self.rules if r.kind not in KINDS]
        if bad:
            raise ValueError(f"layout files: unknown kind for {', '.join(bad)} (one of {', '.join(KINDS)})")
        self.generate = list(self.layout.data.get("generate") or [])
        self.root = Path(self.root) if self.root else Path(self.template).parents[1]
        self.onboard = self.layout.data.get("onboard") or {}
        self._rx = [(glob_rx(r.path), r) for r in self.rules]
        if not self.version:
            try:
                self.version = dist_version(self.crew)
            except PackageNotFoundError:
                self.version = "unknown"

    @property
    def settings(self) -> dict:
        return self.layout.data.get("workspace") or {}

    def path(self, name: str) -> str:
        """A layout path name's path, or `name` itself when it names none."""
        return str(self.layout.paths.get(name, name))

    @property
    def marker(self) -> str:
        """The file that makes a folder a started workspace: the layout's settings file."""
        return self.path("settings")

    def root_of(self, where=None) -> Path:
        """The workspace a path names (WorkspaceLayout.workspace_of), resolved."""
        return self.layout.workspace_of(Path(where).expanduser().resolve() if where else None)

    def built(self, ws: Path) -> str | None:
        """The crew release that last built `ws`, from its build record."""
        f = Path(ws) / self.record
        try:
            return str((yaml.safe_load(f.read_text()) or {}).get("version") or "") or None
        except (OSError, yaml.YAMLError):
            return None

    @property
    def record(self) -> str:
        return str(self.layout.paths.get("build", "state/build.yaml"))

    @property
    def template_files(self) -> set[str]:
        if not hasattr(self, "_template"):
            self._template = {str(f.relative_to(self.template)) for f in workspace.files_under(self.template)}
        return self._template

    def classify(self, rel: str) -> Rule | None:
        """The junk rules first, then a file the template holds (kind template), then the first rule that matches."""
        junk = next((r for rx, r in self._rx if r.kind == "junk" and rx.match(rel)), None)
        if junk:
            return junk
        if rel in self.template_files:
            return Rule(rel, "template", "templates/workspace")
        return next((r for rx, r in self._rx if r.kind != "junk" and rx.match(rel)), None)


@dataclass
class Ctx:
    """What a generator reads: `ws`, the folder being built (sources and every earlier generator's output)."""
    ws: Path
    spec: Spec


def walk(ws: Path) -> list[str]:
    """Every file in the workspace, less .git and what the machine's global gitignore matches."""
    return [str(f.relative_to(ws)) for f in workspace.files_under(ws, [*SKIP_DIRS, *workspace.machine_ignores()])]


def commands_of(block: dict | None) -> dict:
    """A layout block's `commands: {word: "module:function"}`, each resolved: the words a crew adds to one of
    crewkit's commands (`workspace`, `questions`, `mail`) for its own code."""
    return {str(k): resolve(str(v)) for k, v in ((block or {}).get("commands") or {}).items()}


def resolve(ref: str):
    if ref == "map":
        return map_file
    mod, _, attr = ref.partition(":")
    return getattr(importlib.import_module(mod), attr or "files")


def map_file(ctx: Ctx) -> dict:
    """The layout's map, rendered afresh between its markers in the map file."""
    lay = ctx.spec.layout
    rel = str(lay.paths["map"])
    f = ctx.ws / rel
    return {rel: lay.map_text(f.read_text())} if f.is_file() else {}


def _bytes(data) -> bytes:
    return data if isinstance(data, bytes) else data.encode()


def _place(src: Path, dst: Path, link: bool):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if link:
        os.symlink(os.path.realpath(src), dst)
    elif src.is_symlink():
        os.symlink(os.readlink(src), dst)
    else:
        shutil.copy2(src, dst)


def _write(dst: Path, data: bytes):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink() or dst.exists():
        dst.unlink()  # never through a link: in a verify build the link is the owner's file
    dst.write_bytes(data)


def _same(path: Path, data: bytes) -> bool:
    try:
        return path.is_file() and path.read_bytes() == data
    except OSError:
        return False


def record_text(spec: Spec) -> str:
    return ("# Written by the crew's `workspace rebuild`: the crew and release this folder was last built by, and the\n"
            "# functions that regenerate its derived files. Regenerated, never edited.\n"
            + yaml.safe_dump({"crew": spec.crew, "version": spec.version, "generate": spec.generate},
                             sort_keys=False, allow_unicode=True))


def build(source: Path, out: Path, spec: Spec, *, link: bool = False, strict: bool = True) -> dict:
    """Build `out` from `source`; {path: (status, rule)}, status one of kept, current, refreshed, added, dropped,
    unclassified. With `strict`, an unclassified file stops the build before anything is written."""
    source, out = Path(source), Path(out)
    files = walk(source)
    report: dict[str, tuple[str, Rule | None]] = {}
    for rel in files:
        rule = spec.classify(rel)
        report[rel] = ("unclassified", None) if rule is None else ("dropped" if rule.kind == "junk" else "kept", rule)
    loose = [r for r, (s, _) in report.items() if s == "unclassified"]
    if strict and loose:
        raise ValueError(f"{len(loose)} file(s) no layout rule names, first {loose[0]}; run `workspace files` on it")
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty")
    for rel, (status, _) in report.items():
        if status != "dropped":
            _place(source / rel, out / rel, link)
    present = set(files)
    for rel, text in skeleton(spec.template, vcs_of(source)).items():
        if rel not in present and (spec.classify(rel) or Rule(rel, "template")).kind != "junk":
            _write(out / rel, text.encode())
            report[rel] = ("added", Rule(rel, "template", "templates/workspace"))
    ctx = Ctx(out, spec)
    for ref in spec.generate:
        for rel, data in resolve(ref)(ctx).items():
            data = _bytes(data)
            was = report.get(rel, ("absent",))[0]
            status = ("current" if _same(source / rel, data) else "refreshed") if rel in present else "added"
            if was == "added" and status == "added":
                status = "added"
            _write(out / rel, data)
            report[rel] = (status, Rule(rel, "derived", ref))
    data = record_text(spec).encode()
    status = ("current" if _same(source / spec.record, data) else "refreshed") if spec.record in present else "added"
    _write(out / spec.record, data)
    report[spec.record] = (status, Rule(spec.record, "derived", "crewkit.rebuild:record_text"))
    return report


def verify(source: Path, spec: Spec) -> tuple[dict, dict]:
    """Build twice in a scratch folder, sources linked: (first report, second report). The workspace rebuilds
    deterministically when the second report holds only kept and current files."""
    with tempfile.TemporaryDirectory(prefix="crewkit-rebuild-") as t:
        a, b = Path(t, "a"), Path(t, "b")
        first = build(source, a, spec, link=True, strict=False)
        second = build(a, b, spec, link=True, strict=False)
    return first, second


def restart(source: Path, spec: Spec) -> list[str]:
    """Start a fresh workspace from the template and the answers `source` holds; the fields that come out different
    (none, when onboarding regenerates what this workspace was started with)."""
    from crewkit import onboard

    if not onboard.writes(spec.layout.data):
        return []
    answers = onboard.extract(source, spec.layout.data, spec.template)
    with tempfile.TemporaryDirectory(prefix="crewkit-onboard-") as t:
        for rel, text in skeleton(spec.template, vcs_of(source)).items():
            _write(Path(t, rel), text.encode())
        onboard.apply(Path(t), spec.layout.data, answers)
        again = onboard.extract(Path(t), spec.layout.data, spec.template)
    return [f"{k}: {answers.get(k)!r} -> {again.get(k)!r}" for k in sorted(set(answers) | set(again))
            if answers.get(k) != again.get(k)]


def apply(source: Path, spec: Spec) -> list[str]:
    """Rebuild in place: write each derived and template file that differs or is missing; sources and junk stay."""
    with tempfile.TemporaryDirectory(prefix="crewkit-rebuild-") as t:
        out = Path(t, "a")
        first = build(source, out, spec, link=True, strict=False)
        done = []
        for rel, (status, _) in sorted(first.items()):
            if status in ("refreshed", "added"):
                _write(Path(source) / rel, (out / rel).read_bytes())
                done.append(f"{status} {rel}")
    return done


def describe(ws: Path, spec: Spec) -> dict:
    """What `workspace resolve` prints: the folder, whether it is started (its settings file), how it is versioned, the
    release that last built it, the fields the layout's `workspace.resolve` names, and the crew's own additions."""
    from crewkit import onboard

    ws = Path(ws)
    info: dict = {"workdir": str(spec.layout.workdir_of(ws)), "ws": str(ws), "exists": (ws / spec.marker).is_file(),
                  "crew": spec.crew, "version": spec.version, "built": spec.built(ws)}
    for name, ref in (spec.settings.get("resolve") or {}).items():
        file, _, field_ = str(ref).partition(":")
        f = ws / spec.path(file)
        doc = (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}
        value = onboard.get(doc, field_) if field_ else doc
        info[name] = None if value is onboard.UNSET else value
    settings = ws / spec.path("settings")
    info["vcs"] = workspace.policy(ws, settings.parent)
    info["account"] = workspace.read_yaml(settings).get("account") or {}  # who the crew acts as: github, git_author
    from crewkit import knowledge

    if (known := knowledge.summary(ws, ws / spec.path("knowledge"))) is not None:
        info["knowledge"] = known  # {sources, stale, behind}: the Lead offers `knowledge sync` or the ingest flow
    from crewkit import browser

    info["browser"] = browser.summary(settings, spec.layout.by.split()[0])  # {agent, check}: the Lead's check, every session
    if spec.settings.get("describe"):
        info.update(resolve(str(spec.settings["describe"]))(ws, info) or {})
    return info


def init(ws: Path, spec: Spec) -> dict:
    """Start `ws` from the template, never overwriting (a folder not yet started gets the SDLC deliverables too),
    then refresh its derived files: a rebuild right after changes nothing."""
    from crewkit import workspace

    ws = Path(ws)
    started = (ws / spec.marker).is_file()
    written = workspace.init(spec.layout.workdir_of(ws), ws, spec.template, sdlc=not started)
    done = apply(ws, spec)
    return {**describe(ws, spec), "wrote": written, "derived": done}


def _key(version: str) -> tuple:
    """A release's sort key: its leading numbers (0.7.0 < 0.10.0); anything else sorts as 0."""
    return tuple(int(x) for x in re.findall(r"\d+", str(version).split("+")[0])[:3]) or (0,)


def upgrade(ws: Path, spec: Spec) -> list[str]:
    """Bring a workspace an older release built up to this one: each `upgrades:` step newer than the release that
    built it, in order, then the derived and template files refreshed and the build record rewritten."""
    ws = Path(ws)
    was = spec.built(ws)
    done = []
    for v, ref in sorted((spec.layout.data.get("upgrades") or {}).items(), key=lambda kv: _key(str(kv[0]))):
        if (was is None or _key(str(v)) > _key(was)) and _key(str(v)) <= _key(spec.version or "0"):
            done += [f"{v}: {line}" for line in resolve(str(ref))(ws) or []] or [f"{v}: ran {ref}"]
    done += apply(ws, spec)
    return [f"built by {was or 'no recorded release'}; now {spec.crew} {spec.version}", *done]


def digest(ws: Path) -> str:
    """One hash over every file's path and bytes, links followed: two folders with the same digest hold the same."""
    h = hashlib.sha256()
    for rel in walk(ws):
        h.update(rel.encode() + b"\0" + (Path(ws) / rel).read_bytes() + b"\0")
    return h.hexdigest()


def summary(report: dict, limit: int = 12) -> str:
    counts = Counter(s for s, _ in report.values())
    by_rule = Counter((r.kind, r.path) for s, r in report.values() if r is not None and s != "dropped")
    lines = [", ".join(f"{counts[s]} {s}" for s in
                       ("kept", "current", "refreshed", "added", "dropped", "unclassified") if counts[s])]
    for status in ("refreshed", "added", "dropped", "unclassified"):
        paths = sorted(p for p, (s, _) in report.items() if s == status)
        for p in paths[:limit]:
            rule = report[p][1]
            lines.append(f"  {status:12} {p}" + (f"  ({rule.kind}: {rule.by})" if rule and rule.by else ""))
        if len(paths) > limit:
            lines.append(f"  {status:12} ... and {len(paths) - limit} more")
    lines.append("by rule:")
    lines += [f"  {n:6} {kind:8} {path}" for (kind, path), n in sorted(by_rule.items(), key=lambda kv: -kv[1])]
    return "\n".join(lines)


COMMANDS = ("files", "verify", "rebuild", "apply", "interview", "onboard", "extract", "resolve", "init", "upgrade",
            "migrate")


def migrate_ws(ws: Path, spec: Spec, sources: list[str], sdlc: bool, do: bool) -> str:
    """`<crew> workspace migrate`: gather a folder's agent files into its workspace (crewkit.migrate): records kept
    elsewhere (--from), loose evidence and knowledge put in shape, and with sdlc the deliverables it lacks. Commits
    nothing; without `do`, only the plan."""
    from crewkit import migrate

    lay = spec.layout
    layout = migrate.Layout(lay.root, spec.template, marker=spec.marker, sdlc=sdlc,
                            sdlc_sources=dict((lay.data.get("sdlc") or {}).get("sources") or {}))
    planned = migrate.plan(lay.workdir_of(ws), layout, sources)
    out = [migrate.summary(planned)]
    if do:
        done = migrate.apply(planned)
        lay.write_map(ws)  # the map only, so a rerun on a workspace in shape changes no byte
        out.append(f"applied {len(done)} steps; nothing committed")
    return "\n".join(out)


def interview(argv: list[str], spec: Spec, ws: Path) -> int:
    """`<crew> workspace interview <ws> next|answer|status ...`: the onboarding interview, its output in the workspace."""
    from crewkit import interview as iv

    if not spec.onboard.get("interview"):
        print(f"{spec.crew} has no onboarding interview (layout onboard.interview)", file=sys.stderr)
        return 2
    cmd, rest = (argv[0], argv[1:]) if argv else ("next", [])
    agent = [] if cmd == "run" else ["--agent"]
    out = ws / spec.onboard["answers"]
    replies = ws / spec.onboard.get("replies", str(Path(spec.onboard["answers"]).with_suffix("")) + ".replies.yaml")
    return iv.main([cmd, str(spec.root / spec.onboard["interview"]), "--out", str(out), *agent,
                    *(["--replies", str(replies)] if cmd != "status" else []), *rest])


def from_spec(ws: Path, spec: Spec, file: Path) -> int:
    """Answer the onboarding interview from a workspace spec (the shape of state/onboard.yaml), each answer held to
    the question's own check; then onboard. It walks the interview from its open question, so running it again
    picks up where the last run stopped. A question the spec leaves out is asked as usual: its JSON is printed and
    the exit code is 3. An answer the workspace already holds that the spec contradicts is reported, never
    overwritten."""
    import contextlib
    import io
    import json

    from crewkit import onboard

    doc = yaml.safe_load(Path(file).read_text()) or {}
    if not isinstance(doc, dict):
        print(f"{file}: a workspace spec is a mapping, in the shape of state/onboard.yaml", file=sys.stderr)
        return 2
    out = ws / spec.onboard["answers"]

    def call(*argv) -> dict:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            interview(list(argv), spec, ws)
        return json.loads(buf.getvalue() or "{}")

    held = (yaml.safe_load(out.read_text()) or {}) if out.is_file() else {}
    questions = (yaml.safe_load((spec.root / spec.onboard["interview"]).read_text()) or {}).get("questions") or []
    differ = [f"{q['id']}: the workspace holds {json.dumps(have, default=str)}, the spec says {json.dumps(want)}"
              for q in questions
              if (want := onboard.get(doc, str(q.get("fills") or q["id"]))) is not onboard.UNSET
              and (have := onboard.get(held, str(q.get("fills") or q["id"]))) is not onboard.UNSET and have != want]
    if differ:
        print(f"{file}: answered differently before; change the spec or the workspace's {spec.onboard['answers']}:\n"
              + "\n".join(f"  {d}" for d in differ), file=sys.stderr)
        return 2
    by_id = {q["id"]: q for q in questions}
    nxt = call("next")
    while not nxt.get("done"):
        q = by_id.get(nxt.get("id"), {})
        value = onboard.get(doc, str(q.get("fills") or nxt.get("id")))
        if value is onboard.UNSET:
            print(json.dumps(nxt, indent=2))
            return 3
        nxt = call("answer", q["id"], value if isinstance(value, str) else json.dumps(value))  # the next question
        if nxt.get("errors"):
            print(f"{file}: {nxt.get('id', q['id'])}: " + "; ".join(nxt["errors"]), file=sys.stderr)
            return 2
    answers = yaml.safe_load(out.read_text()) or {}
    changed = onboard.apply(ws, spec.layout.data, answers)
    print("\n".join([f"wrote {c}" for c in changed] + onboard.after(ws, spec.layout.data, answers)))
    return 0


def main(argv: list[str], spec: Spec, ws_of=None) -> int:
    """`<crew> workspace files|verify|rebuild|apply|interview|onboard|extract`: account for, prove, copy or refresh a
    workspace, and onboard it from an interview's answers."""
    ws_of = ws_of or spec.root_of
    own = commands_of(spec.settings)
    if argv[:1] and argv[0] in own:  # a crew's own `workspace <word>`, from the layout's `workspace.commands`
        return own[argv[0]](argv[1:], ws_of) or 0
    if argv[:1] == ["interview"]:
        rest = argv[1:]
        where = rest.pop(0) if rest and rest[0] not in ("next", "answer", "status", "run") else None
        return interview(rest, spec, Path(ws_of(where) if ws_of else (where or ".")).expanduser().resolve())
    ap = argparse.ArgumentParser(prog=f"{spec.crew} workspace", description=main.__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, doc in (("files", "each file's rule; the files no rule names"),
                      ("verify", "rebuild twice in a scratch folder; passes when the second rebuild changes nothing"),
                      ("rebuild", "write the rebuilt workspace to a new folder"),
                      ("apply", "refresh the derived and template files in place; sources are never touched"),
                      ("onboard", "write the onboarding interview's answers into the workspace's files"),
                      ("extract", "the answers the workspace holds, as the onboarding interview's output"),
                      ("resolve", "the workspace a path names, as JSON: started or not, its release, its fields"),
                      ("init", "start a workspace from the template; refresh what is derived"),
                      ("upgrade", "bring a workspace an older release built up to this one"),
                      ("migrate", "gather the folder's agent files into the workspace; --apply to carry it out")):
        p = sub.add_parser(name, help=doc)
        p.add_argument("ws", nargs="?", help="the workspace (default: found from the current folder)")
        if name == "rebuild":
            p.add_argument("out", type=Path, help="a new folder")
        if name in ("files", "verify"):
            p.add_argument("--all", action="store_true", help="list every path, not the first few of each status")
        if name == "extract":
            p.add_argument("--write", action="store_true", help="write them to the interview's output in the workspace")
        if name == "onboard":
            p.add_argument("--answers", type=Path, help="an answers document (default: the interview's output)")
        if name == "init":
            p.add_argument("--spec", type=Path, help="the workspace's onboarding answers, in the shape of its "
                                                     "state/onboard.yaml: each question is answered from it, the "
                                                     "rest are asked, and it onboards when none is left")
        if name == "migrate":
            p.add_argument("--from", dest="sources", action="append", default=[],
                           help="<dir>[=<into>], a record kept elsewhere; repeatable")
            p.add_argument("--sdlc", action="store_true", help="also scaffold the SDLC deliverables it lacks")
            p.add_argument("--apply", dest="do", action="store_true", help="carry the plan out; without it, print it")
    for name in own:  # listed in the help; they ran above
        if name not in sub.choices:
            sub.add_parser(name, help=f"the crew's own ({spec.settings['commands'][name]})")
    a = ap.parse_args(argv)
    ws = Path(ws_of(a.ws)).expanduser().resolve()
    if a.cmd == "migrate":
        print(migrate_ws(ws, spec, a.sources, a.sdlc, a.do))
        return 0
    if a.cmd in ("resolve", "init"):
        import json

        if a.cmd == "init":
            ws.mkdir(parents=True, exist_ok=True)
        print(json.dumps(describe(ws, spec) if a.cmd == "resolve" else init(ws, spec), indent=2, default=str))
        if a.cmd == "init" and getattr(a, "spec", None):
            return from_spec(ws, spec, Path(a.spec))
        return 0
    if a.cmd == "upgrade":
        print("\n".join(upgrade(ws, spec)))
        return 0
    if a.cmd in ("onboard", "extract"):
        from crewkit import onboard

        data = spec.layout.data
        if not onboard.writes(data):
            print(f"{spec.crew} names no onboarding fields (layout onboard.writes)", file=sys.stderr)
            return 2
        if a.cmd == "extract":
            text = yaml.safe_dump(onboard.extract(ws, data, spec.template), sort_keys=False, allow_unicode=True)
            if a.write:
                out = ws / spec.onboard["answers"]
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(text)
                print(f"wrote {out}")
            else:
                print(text, end="")
            return 0
        src = a.answers or ws / spec.onboard["answers"]
        if not Path(src).is_file():
            print(f"no answers at {src}: run `{spec.crew} workspace interview {ws} next` first", file=sys.stderr)
            return 2
        answers = yaml.safe_load(Path(src).read_text()) or {}
        changed = onboard.apply(ws, data, answers)
        print("\n".join([f"wrote {c}" for c in changed] + onboard.after(ws, data, answers))
              or "every answer was already in place")
        return 0
    if a.cmd == "files":
        report = {rel: (("unclassified", None) if (r := spec.classify(rel)) is None else (r.kind, r)) for rel in walk(ws)}
        loose = [p for p, (s, _) in report.items() if s == "unclassified"]
        print(summary({p: (("dropped" if s == "junk" else "kept") if s != "unclassified" else s, r)
                       for p, (s, r) in report.items()}, 10**9 if a.all else 12))
        return 1 if loose else 0
    if a.cmd == "verify":
        first, second = verify(ws, spec)
        print(f"{ws}\nfirst rebuild:  " + summary(first, 10**9 if a.all else 12))
        moved = {p: v for p, v in second.items() if v[0] not in KEEP}
        print("second rebuild: " + ("nothing changed: the rebuild is a fixed point" if not moved else summary(moved)))
        lost = restart(ws, spec)
        if spec.onboard.get("writes"):
            print("onboarding: " + ("its answers start a fresh workspace with the same fields" if not lost
                                    else "these fields do not survive a fresh start:\n  " + "\n  ".join(lost)))
        settings = ws / spec.path("settings")
        bad = workspace.settings_problems(workspace.read_yaml(settings)) if settings.is_file() else []
        print(f"settings: {spec.path('settings')} " + ("holds crewkit's shape" if not bad else
                                                        "leaves crewkit's shape:\n  " + "\n  ".join(bad)))
        from crewkit import standard

        off = standard.workspace_problems(ws)
        print("standard: " + ("the map and CLAUDE.md hold crewkit's standard" if not off else
                              "leaves crewkit's standard:\n  " + "\n  ".join(off)))
        unclassified = any(s == "unclassified" for s, _ in first.values())
        return 0 if not moved and not lost and not bad and not off and not unclassified else 1
    if a.cmd == "rebuild":
        report = build(ws, a.out.expanduser().resolve(), spec)
        print(f"{a.out}\n" + summary(report) + f"\ndigest {digest(a.out)}")
        return 0
    for line in apply(ws, spec) or ["nothing to refresh"]:
        print(line)
    return 0


def crew_spec(root: Path, prog: str | None = None) -> Spec:
    """The spec of the crew cloned at `root`: its package's config/layout.yaml and its templates/workspace/."""
    layouts = sorted(Path(root, "src").glob("*/config/layout.yaml"))
    if not layouts:
        raise FileNotFoundError(f"{root}: no src/<package>/config/layout.yaml")
    crew = layouts[0].parts[-3]
    try:
        import tomllib

        release = str(tomllib.loads(Path(root, "pyproject.toml").read_text())["project"]["version"])
    except (OSError, KeyError, ValueError):
        release = ""
    return Spec(WorkspaceLayout.load(layouts[0], by=f"{prog or crew} workspace init"),
                Path(root, "templates", "workspace"), crew, version=release, root=Path(root))


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> workspace <command>` (COMMANDS) for a crew with no workspace command of its own."""
    return main(argv, crew_spec(root, prog))


if __name__ == "__main__":
    sys.exit("crewkit.rebuild runs through a crew: `<crew> workspace files|verify|rebuild|apply`")
