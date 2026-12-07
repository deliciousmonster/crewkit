# Knowledge sources: what a crew (its domain) or a workspace (its project) reads from outside itself, declared in
# knowledge/sources.yaml beside the notes drawn from them (docs/knowledge.md). A source is one of three kinds:
#
#   git   a repository: a submodule at knowledge/sources/<name>/ when the home is in git, pinned to `commit`; a clone
#         in crewkit's cache otherwise. `sync` follows `track` and moves `commit`.
#   web   a site, crawled within `scope` (at most `limit` pages, robots.txt honored) into crewkit's cache as one markdown
#         file a page. The pages are never committed: only the notes drawn from them are.
#   dir   a folder read where it is, relative to the home (the workspace, or the crew's clone).
#
# `<crew> knowledge --ws <ws> add | list | sync` works on a workspace's sources, `--crew <clone>` on a crew's. Standard
# library and pyyaml only.
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

import yaml

KINDS = ("git", "web", "dir")
FILE = "sources.yaml"
FOLDER = "sources"
HEAD = ("# This folder's knowledge sources (crewkit.knowledge; docs/knowledge.md in crewkit). `knowledge add` declares one,\n"
        "# `knowledge sync` fetches it and writes `commit` or `fetched`; the notes drawn from them sit beside this file.\n")
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
GIT_HOSTS = ("github.com", "gitlab.com", "bitbucket.org", "codeberg.org")
AGENT = "crewkit-knowledge (+https://github.com/deliciousmonster/crewkit)"


class Refused(Exception):
    """A request the sources can't take, said in a line."""


# ---- the file ---------------------------------------------------------------------------------------------------------

def path_of(kdir: Path) -> Path:
    return Path(kdir) / FILE


def load(kdir: Path) -> list[dict]:
    f = path_of(kdir)
    if not f.is_file():
        return []
    data = yaml.safe_load(f.read_text()) or {}
    if not isinstance(data, dict) or not isinstance(data.get("sources") or [], list):
        raise Refused(f"{f}: holds no `sources:` list")
    return [dict(s) for s in data.get("sources") or []]


def save(kdir: Path, sources: list[dict]) -> None:
    f = path_of(kdir)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(HEAD + yaml.safe_dump({"sources": sources}, sort_keys=False, allow_unicode=True, width=120))


def problems(home: Path, kdir: Path | None = None) -> list[str]:
    """Where a home's sources.yaml leaves its shape: each source named once, of a known kind, with what that kind
    needs, and no web page kept in the folder (they live in the cache)."""
    home = Path(home)
    kdir = Path(kdir) if kdir else home / "knowledge"
    try:
        sources = load(kdir)
    except (Refused, yaml.YAMLError) as e:
        return [f"{path_of(kdir).relative_to(home)}: {e}"]
    rel, out, seen = path_of(kdir).relative_to(home), [], set()
    for s in sources:
        name = str(s.get("name") or "")
        if not NAME.match(name):
            out.append(f"{rel}: {name or 'a source'}: a name is lowercase letters, digits, dots and dashes")
        elif name in seen:
            out.append(f"{rel}: {name}: named twice")
        seen.add(name)
        kind = s.get("kind")
        if kind not in KINDS:
            out.append(f"{rel}: {name}: kind is one of {', '.join(KINDS)}")
        elif kind in ("git", "web") and not s.get("url"):
            out.append(f"{rel}: {name}: a {kind} source needs its url")
        elif kind == "dir" and not s.get("path"):
            out.append(f"{rel}: {name}: a dir source needs its path")
        elif kind == "dir" and not (home / str(s["path"])).is_dir():
            out.append(f"{rel}: {name}: {s['path']} is not a folder here")
        if kind == "web" and (kdir / FOLDER / name).exists():
            out.append(f"{rel}: {name}: its pages are under {FOLDER}/{name}/; a web source's pages stay in the cache "
                       "and are never kept")
    return out


# ---- where a source sits ----------------------------------------------------------------------------------------------

def cache_root() -> Path:
    base = os.environ.get("CREWKIT_CACHE") or os.path.join(os.environ.get("XDG_CACHE_HOME") or "~/.cache", "crewkit")
    return Path(base).expanduser() / "sources"


def cached(source: dict) -> Path:
    digest = hashlib.sha1(str(source["url"]).encode()).hexdigest()[:8]
    return cache_root() / f"{source['name']}-{digest}"


def toplevel(home: Path) -> Path | None:
    r = _git(["rev-parse", "--show-toplevel"], cwd=home, check=False)
    return Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None


def where(home: Path, kdir: Path, source: dict) -> Path:
    """The folder a source is read from."""
    kind = source.get("kind")
    if kind == "dir":
        return (Path(home) / str(source["path"])).resolve()
    if kind == "git" and toplevel(home):
        return Path(kdir) / FOLDER / source["name"]
    return cached(source)


# ---- adding -----------------------------------------------------------------------------------------------------------

def folder_of(target: str, home: Path) -> Path | None:
    """The folder a target names: itself when absolute, else under the home, the working folder that holds it (a
    project's `docs/` for a workspace kept in its `agents/`), or the current folder."""
    t = Path(target).expanduser()
    for f in ([t] if t.is_absolute() else [Path(home) / t, Path(home).parent / t, Path.cwd() / t]):
        if f.is_dir():
            return f.resolve()
    return None


def kind_of(target: str, home: Path) -> str:
    if folder_of(target, home):
        return "dir"
    if target.startswith(("git@", "ssh://", "file://")) or target.endswith(".git"):
        return "git"
    u = urllib.parse.urlparse(target)
    if u.scheme not in ("http", "https"):
        raise Refused(f"{target}: neither a folder here nor an http(s) or git URL")
    parts = [p for p in u.path.split("/") if p]
    return "git" if u.netloc.lower().removeprefix("www.") in GIT_HOSTS and len(parts) == 2 else "web"


def name_of(target: str) -> str:
    stem = target.rstrip("/").removesuffix(".git")
    u = urllib.parse.urlparse(stem)
    if u.scheme in ("http", "https") and not u.path.strip("/"):
        stem = u.netloc.removeprefix("www.").removeprefix("docs.").split(".")[0] + "-docs"
    name = re.sub(r"[^a-z0-9._-]+", "-", Path(stem).name.lower()).strip("-.")
    return name or "source"


def declare(home: Path, kdir: Path, target: str, *, name: str | None = None, kind: str | None = None,
            track: str | None = None, paths: list[str] | None = None, scope: str | None = None,
            limit: int | None = None, refresh: str | None = None) -> dict:
    """Add a source to sources.yaml without fetching it; the source as written."""
    home, kdir = Path(home), Path(kdir)
    kind = kind or kind_of(target, home)
    if kind not in KINDS:
        raise Refused(f"kind: one of {', '.join(KINDS)}")
    sources = load(kdir)
    name = name or name_of(target)
    if not NAME.match(name):
        raise Refused(f"{name}: a name is lowercase letters, digits, dots and dashes (--name)")
    if any(s.get("name") == name for s in sources):
        raise Refused(f"{name}: already a source here; give another --name")
    source: dict = {"name": name, "kind": kind}
    if kind == "dir":
        folder = folder_of(target, home)
        if folder is None:
            raise Refused(f"{target}: not a folder")
        source["path"] = os.path.relpath(folder, home.resolve())
    else:
        source["url"] = target
    if kind == "git":
        if track:
            source["track"] = track
        if paths:
            source["paths"] = list(paths)
    if kind == "web":
        source["scope"] = scope or _scope(target)
        source["limit"] = limit or 500
    if refresh:
        if not re.fullmatch(r"\d+[dh]", refresh):
            raise Refused(f"--refresh {refresh}: a count of days or hours, like 7d or 12h")
        source["refresh"] = refresh
    save(kdir, [*sources, source])
    return source


def _scope(url: str) -> str:
    u = urllib.parse.urlparse(url)
    path = u.path if u.path.endswith("/") else u.path.rsplit("/", 1)[0] + "/"
    return urllib.parse.urlunparse((u.scheme, u.netloc, path or "/", "", "", ""))


# ---- fetching ---------------------------------------------------------------------------------------------------------

def _git(args: list[str], cwd: Path | None = None, check: bool = True, url: str = "") -> subprocess.CompletedProcess:
    pre = ["-c", "protocol.file.allow=always"] if url.startswith("file://") else []
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in ("GIT_SSH", "GIT_SSH_COMMAND")}
    r = subprocess.run(["git", *pre, *args], cwd=cwd, capture_output=True, text=True, env=env)
    if check and r.returncode:
        said = (r.stderr or r.stdout).strip().splitlines()
        raise Refused(f"git {' '.join(args[:2])}: {said[-1] if said else 'failed'}")
    return r


def _today() -> str:
    return dt.date.today().isoformat()


def sync_one(home: Path, kdir: Path, source: dict, force: bool = False, fetch=None) -> list[str]:
    """Bring one source current; the files that changed (every file, on a first fetch). Updates `source` in place."""
    kind = source.get("kind")
    if kind == "dir":
        return []
    if kind == "git":
        return _sync_git(Path(home), Path(kdir), source)
    if kind == "web":
        if not force and source.get("fetched") and not stale(source):
            return []
        dest = cached(source)
        changed = crawl(str(source["url"]), str(source.get("scope") or _scope(str(source["url"]))),
                        int(source.get("limit") or 500), dest, fetch=fetch)
        source["fetched"] = _today()
        return changed
    raise Refused(f"{source.get('name')}: unknown kind {kind}")


def _sync_git(home: Path, kdir: Path, source: dict) -> list[str]:
    url, track = str(source["url"]), source.get("track")
    dest = where(home, kdir, source)
    top = toplevel(home)
    first = not (dest / ".git").exists()
    if first and top:
        rel = os.path.relpath(dest, top)
        _git(["submodule", "add", "--quiet", *(["-b", track] if track else []), "--", url, rel], cwd=top, url=url)
    elif first:
        dest.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", "--quiet", *(["--branch", track] if track else []), "--", url, str(dest)], url=url)
    old = source.get("commit") if not first else None
    if not first:
        _git(["fetch", "--quiet", "origin", *([track] if track else [])], cwd=dest, url=url)
        _git(["checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=dest)
    if not track:
        head = _git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=dest, check=False).stdout.strip()
        source["track"] = head.removeprefix("origin/") or "main"
    new = _git(["rev-parse", "HEAD"], cwd=dest).stdout.strip()
    source["commit"], source["fetched"] = new[:12], _today()
    paths = [str(p) for p in source.get("paths") or []]
    if old and old != new[:12]:
        out = _git(["diff", "--name-only", old, new, "--", *paths], cwd=dest).stdout
    elif old:
        out = ""
    else:
        out = _git(["ls-files", "--", *paths], cwd=dest).stdout
    return [line for line in out.splitlines() if line]


def stale(source: dict, now: dt.date | None = None) -> bool:
    """Whether a source is older than its `refresh` (never, without one)."""
    every, fetched = source.get("refresh"), source.get("fetched")
    if not every or not fetched:
        return bool(every)
    n, unit = int(str(every)[:-1]), str(every)[-1]
    age = (now or dt.date.today()) - dt.date.fromisoformat(str(fetched))
    return age >= (dt.timedelta(days=n) if unit == "d" else dt.timedelta(hours=n))


# ---- the crawler ------------------------------------------------------------------------------------------------------

SKIP = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form", "button", "iframe", "template"}
BLOCK = {"p", "div", "section", "article", "main", "table", "tr", "ul", "ol", "dl", "blockquote", "figure", "hr"}


class Markdown(HTMLParser):
    """An HTML page as markdown: headings, paragraphs, lists, links, code and emphasis; navigation, scripts and forms
    dropped, and only the page's <main> or <article> when it has one. Also collects every link, for the crawl."""

    def __init__(self, base: str, scoped: bool):
        super().__init__(convert_charrefs=True)
        self.base, self.scoped = base, scoped
        self.out: list[str] = []
        self.links: list[str] = []
        self.title = ""
        self.skip = self.inside = self.pre = 0
        self.lists: list[str] = []
        self.href: str | None = None
        self.in_title = False

    def _on(self) -> bool:
        return not self.skip and (self.inside > 0 or not self.scoped)

    def emit(self, s: str):
        if self._on():
            self.out.append(s)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.append(urllib.parse.urljoin(self.base, a["href"]))
        if tag == "title":
            self.in_title = True
        if tag in ("main", "article"):
            self.inside += 1
        if tag in SKIP:
            self.skip += 1
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.emit("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in ("ul", "ol"):
            self.lists.append(tag)
            self.emit("\n")
        elif tag == "li":
            self.emit("\n" + "  " * (len(self.lists) - 1) + ("1. " if self.lists[-1:] == ["ol"] else "- "))
        elif tag == "pre":
            self.pre += 1
            self.emit("\n\n```\n")
        elif tag == "code" and not self.pre:
            self.emit("`")
        elif tag in ("strong", "b"):
            self.emit("**")
        elif tag in ("em", "i"):
            self.emit("*")
        elif tag == "br":
            self.emit("\n")
        elif tag == "a" and a.get("href") and not self.pre:
            self.href = urllib.parse.urljoin(self.base, a["href"])
            self.emit("[")
        elif tag in BLOCK or tag in ("td", "th", "dt", "dd"):
            self.emit("\n\n" if tag in BLOCK else " ")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            self.emit("\n")
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self.emit(("" if self.out and self.out[-1].endswith("\n") else "\n") + "```\n\n")
        elif tag == "code" and not self.pre:
            self.emit("`")
        elif tag in ("strong", "b"):
            self.emit("**")
        elif tag in ("em", "i"):
            self.emit("*")
        elif tag == "a" and self.href is not None:
            self.emit(f"]({self.href})")
            self.href = None
        elif re.fullmatch(r"h[1-6]", tag) or tag in BLOCK:
            self.emit("\n\n")
        if tag in ("main", "article"):
            self.inside = max(0, self.inside - 1)

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        self.emit(data if self.pre else re.sub(r"\s+", " ", data))

    def text(self) -> str:
        md = "".join(self.out)
        md = re.sub(r"[ \t]+\n", "\n", md)
        md = re.sub(r"\n{3,}", "\n\n", md).strip()
        title = " ".join(self.title.split())
        return (f"# {title}\n\n" if title and not md.startswith("# ") else "") + md + "\n"


def to_markdown(html: str, base: str) -> tuple[str, list[str]]:
    """A page's markdown and the links it holds."""
    scoped = bool(re.search(r"<(main|article)\b", html, re.I))
    p = Markdown(base, scoped)
    p.feed(html)
    p.close()
    return p.text(), p.links


def _get(url: str) -> tuple[str, str]:
    """(content type, text) of one page."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        ctype = r.headers.get("Content-Type", "")
        charset = r.headers.get_content_charset() or "utf-8"
        return ctype, r.read(5_000_000).decode(charset, "replace")


def page_file(url: str, scope: str) -> str:
    """The cache file a page is kept in, by its path under the scope."""
    rel = urllib.parse.urlparse(url).path[len(urllib.parse.urlparse(scope).path):].strip("/")
    rel = re.sub(r"\.(html?|php|aspx?)$", "", rel) or "index"
    return re.sub(r"[^A-Za-z0-9._/-]+", "-", rel) + ".md"


def crawl(start: str, scope: str, limit: int, dest: Path, fetch=None, delay: float = 0.2) -> list[str]:
    """Crawl from `start` within `scope`, breadth first, honoring robots.txt, into `dest` as one markdown file a page;
    the files that are new or changed. `dest/pages.json` records each page's URL and digest."""
    fetch = fetch or _get
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    index = dest / "pages.json"
    before = json.loads(index.read_text()) if index.is_file() else {}
    robots = urllib.robotparser.RobotFileParser()
    u = urllib.parse.urlparse(scope)
    try:
        robots.parse(fetch(f"{u.scheme}://{u.netloc}/robots.txt")[1].splitlines())
    except Exception:
        robots.parse([])
    seen, queue = {start.split("#")[0]}, [start.split("#")[0]]
    pages: dict[str, dict] = {}
    while queue and len(pages) < limit:
        url = queue.pop(0)
        if not robots.can_fetch(AGENT, url):
            continue
        try:
            ctype, html = fetch(url)
        except Exception:
            continue
        if "html" not in ctype and not html.lstrip().lower().startswith(("<!doctype html", "<html")):
            continue
        md, links = to_markdown(html, url)
        rel = page_file(url, scope)
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        (dest / rel).write_text(f"<!-- {url} -->\n{md}")
        pages[rel] = {"url": url, "sha": hashlib.sha1(md.encode()).hexdigest()[:12]}
        for link in links:
            link = link.split("#")[0]
            if link.startswith(scope) and link not in seen:
                seen.add(link)
                queue.append(link)
        if delay and queue:
            time.sleep(delay)
    for rel in set(before) - set(pages):
        (dest / rel).unlink(missing_ok=True)
    index.write_text(json.dumps(pages, indent=1, sort_keys=True) + "\n")
    return sorted(r for r, p in pages.items() if (before.get(r) or {}).get("sha") != p["sha"]) + \
        sorted(f"{r} (gone)" for r in set(before) - set(pages))


# ---- reading them back ------------------------------------------------------------------------------------------------

def rows(home: Path, kdir: Path) -> list[str]:
    out = []
    for s in load(kdir):
        kind, name = s.get("kind"), s.get("name")
        at = where(home, kdir, s)
        shown = str(at).replace(str(Path.home()), "~")
        if at.resolve().is_relative_to(Path(home).resolve().parent):
            shown = os.path.relpath(at, home)
        if kind == "dir":
            state = "read in place" if at.is_dir() else "missing"
        elif kind == "git":
            state = f"at {s['commit'][:7]} of {s.get('track')}, fetched {s.get('fetched')}" if s.get("commit") \
                else "not fetched; `knowledge sync`"
        else:
            n = len(json.loads((at / "pages.json").read_text())) if (at / "pages.json").is_file() else 0
            state = f"{n} pages, fetched {s.get('fetched')}" if s.get("fetched") else "not fetched; `knowledge sync`"
        if s.get("refresh") and stale(s):
            state += f"; older than {s['refresh']}"
        notes = "no notes yet" if not s.get("ingested") else (
            "notes current" if s.get("ingested") in (s.get("commit"), s.get("fetched")) else "notes behind")
        out.append(f"{name:<20} {kind:<4} {shown}\n{'':<25} {state}; {notes}")
    return out


# ---- the command ------------------------------------------------------------------------------------------------------

def parser(prog: str = "crewkit knowledge") -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=prog, description="A crew's or a workspace's knowledge sources (docs/knowledge.md).")
    at = ap.add_mutually_exclusive_group()
    at.add_argument("--ws", type=Path, help="the workspace (default: the one holding the current folder)")
    at.add_argument("--crew", type=Path, help="a crew's clone: its domain sources")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add", help="declare a source (a folder, a git URL, or a site) and fetch it")
    p.add_argument("target")
    p.add_argument("--name")
    p.add_argument("--kind", choices=KINDS)
    p.add_argument("--track", help="git: the branch to follow (default: the remote's own)")
    p.add_argument("--path", dest="paths", action="append", help="git: read only this folder (repeatable)")
    p.add_argument("--scope", help="web: only pages under this URL prefix (default: the URL's folder)")
    p.add_argument("--limit", type=int, help="web: pages at most (default 500)")
    p.add_argument("--refresh", help="the age, like 7d, after which the wake offers a sync")
    p.add_argument("--no-fetch", action="store_true", help="declare it only; `sync` fetches it")
    sub.add_parser("list", help="each source, where it is read from, and how current it is")
    p = sub.add_parser("sync", help="fetch each source (or the one named) and list what changed")
    p.add_argument("name", nargs="?")
    p.add_argument("--force", action="store_true", help="web: recrawl even when it is not yet stale")
    sub.add_parser("check", help="sources.yaml's shape")
    return ap


def main(argv: list[str] | None = None, home_of=None, kdir_of=None, prog: str = "crewkit knowledge") -> int:
    """`home_of(ws)` resolves a workspace (a crew's layout); `kdir_of(home)` its knowledge folder."""
    try:
        a = parser(prog).parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if a.crew:
        home = a.crew.expanduser().resolve()
        kdir = home / "knowledge"
    else:
        home = Path(home_of(a.ws)) if home_of else (a.ws or Path.cwd()).expanduser().resolve()
        kdir = Path(kdir_of(home)) if kdir_of else home / "knowledge"
    try:
        return _run(a, home, kdir)
    except (Refused, OSError, yaml.YAMLError) as e:
        print(f"knowledge: {e}", file=sys.stderr)
        return 1


def _run(a: argparse.Namespace, home: Path, kdir: Path) -> int:
    if a.cmd == "check":
        found = problems(home, kdir)
        print("\n".join(found) or f"knowledge: {len(load(kdir))} sources hold their shape")
        return 1 if found else 0
    if a.cmd == "list":
        print("\n".join(rows(home, kdir)) or f"knowledge: no sources in {path_of(kdir)}; `knowledge add <dir | url>`")
        return 0
    if a.cmd == "add":
        s = declare(home, kdir, a.target, name=a.name, kind=a.kind, track=a.track, paths=a.paths, scope=a.scope,
                    limit=a.limit, refresh=a.refresh)
        print(f"added {s['name']} ({s['kind']}) to {path_of(kdir)}")
        if a.no_fetch or s["kind"] == "dir":
            return 0
        a.name, a.force = s["name"], True
    sources = load(kdir)
    picked = [s for s in sources if not a.name or s.get("name") == a.name]
    if a.name and not picked:
        raise Refused(f"{a.name}: no such source; `knowledge list`")
    for s in picked:
        changed = sync_one(home, kdir, s, force=a.force)
        save(kdir, sources)
        if s["kind"] == "dir":
            continue
        head = f"{s['name']}: " + (f"at {s['commit'][:7]}" if s["kind"] == "git" else f"fetched {s.get('fetched')}")
        print(head + (f", {len(changed)} files changed" if changed else ", nothing changed"))
        for c in changed[:20]:
            print(f"  {c}")
        if len(changed) > 20:
            print(f"  and {len(changed) - 20} more")
    return 0


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> knowledge ...`: a workspace resolved through the crew's layout, its knowledge folder from the layout."""
    from crewkit import rebuild

    name = f"{prog} knowledge" if prog else "crewkit knowledge"
    try:
        spec = rebuild.crew_spec(Path(root), prog)
    except FileNotFoundError:
        return main(argv, prog=name)
    return main(argv, spec.root_of, lambda home: Path(home) / spec.path("knowledge"), prog=name)


def onboarded(ws: Path, answers: dict, kdir: Path | None = None) -> list[str]:
    """Declare the onboarding interview's `sources` answer (folders, repositories or sites) in the workspace's
    sources.yaml, unfetched; the lines to print."""
    kdir = Path(kdir) if kdir else Path(ws) / "knowledge"
    have = {s.get("url") or s.get("path") for s in load(kdir)}
    out = []
    for target in answers.get("sources") or []:
        target = str(target).strip()
        if not target or target in have:
            continue
        try:
            s = declare(Path(ws), kdir, target)
            out.append(f"declared knowledge source {s['name']} ({s['kind']}); `knowledge sync` fetches it")
        except Refused as e:
            out.append(f"knowledge source not declared: {e}")
    return out


__all__ = ["KINDS", "Refused", "crawl", "declare", "load", "main", "onboarded", "problems", "rows", "save", "stale",
           "sync_one", "to_markdown"]
