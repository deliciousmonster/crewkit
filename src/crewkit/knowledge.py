# Knowledge sources: what a crew (its domain) or a workspace (its project) reads from outside itself, declared in
# knowledge/sources.yaml beside the notes drawn from them (docs/knowledge.md). A source is one of three kinds:
#
#   git   a repository: a submodule at knowledge/sources/<name>/ when the home is in git, pinned to `commit`; a clone
#         in crewkit's cache otherwise. `sync` follows `track` and moves `commit`.
#   web   a site, crawled within `scope` (at most `limit` pages, robots.txt honored) into crewkit's cache as one markdown
#         file a page. The pages are never committed: only the notes drawn from them are.
#   dir   a folder read where it is, relative to the home (the workspace, or the crew's clone).
#
# A web page behind a sign-in (a LinkedIn profile) is fetched by one of the crew's own flows in the owner's browser:
# its source names the flow (`via`) and the file it saves (`copy`), and crewkit reads that file rather than crawl.
# The list is in priority order: the first source is the primary one, and its notes win where two disagree.
#
# `<crew> knowledge --ws <ws> add | list | sync` works on a workspace's sources, `--crew <clone>` on a crew's. Standard
# library and pyyaml only.
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import http.cookiejar
import json
import netrc
import os
import re
import shlex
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
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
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


def problems(home: Path, kdir: Path | None = None, crew: bool = False) -> list[str]:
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
        if (c := s.get("credential")) is not None:
            from crewkit.credentials import USES, covered

            if crew:
                out.append(f"{rel}: {name}: a crew's own sources take no credential; they must be public")
            elif not isinstance(c, dict) or set(c) != {"path", "use"} or c["use"] not in USES.get(str(kind), ()):
                out.append(f"{rel}: {name}: a credential is {{path, use}}, use one of "
                           f"{', '.join(USES.get(str(kind), ())) or 'none for this kind'}")
            elif not covered(str(c["path"]), home / "state" / "workspace.yaml", home):
                out.append(f"{rel}: {name}: its credential {c['path']} is under none of the workspace's credential "
                           "locations, so the guard would not keep agents out of it")
        if kind == "web" and (kdir / FOLDER / name).exists():
            out.append(f"{rel}: {name}: its pages are under {FOLDER}/{name}/; a web source's pages stay in the cache "
                       "and are never kept")
    return out + note_problems(home, kdir, sources)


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


def name_of(target: str, kind: str | None = None) -> str:
    """A source's default name: a repository's own name (`next.js` is `nextjs`), a site's brand and what it holds
    (`https://example.com/docs` and `https://docs.example.org/en/` are `example-docs`), a folder's
    own name. Lowercase letters, digits and dashes."""
    stem = target.rstrip("/").removesuffix(".git")
    u = urllib.parse.urlparse(stem)
    if u.scheme in ("http", "https") and (kind or "web") == "web" and u.netloc.lower().removeprefix("www.") not in GIT_HOSTS:
        labels = u.netloc.lower().removeprefix("www.").split(".")
        brand = next((x for x in labels if x not in ("docs", "doc", "developer", "developers", "help", "api")),
                     labels[0])
        docs = any(x in ("docs", "doc", "documentation", "reference") for x in labels + u.path.lower().split("/"))
        words = [p for p in u.path.lower().split("/") if p and not re.fullmatch(r"[a-z]{2}(-[a-z]{2})?|v?\d+(\.\d+)*", p)]
        stem = f"{brand}-docs" if docs or not words else f"{brand}-{words[-1]}"
    else:
        stem = Path(stem).name
    name = re.sub(r"[^a-z0-9]+", "-", stem.lower().replace(".", "")).strip("-")
    return name or "source"


def declare(home: Path, kdir: Path, target: str, *, name: str | None = None, kind: str | None = None,
            track: str | None = None, paths: list[str] | None = None, scope: str | None = None,
            limit: int | None = None, refresh: str | None = None, via: str | None = None,
            copy: str | None = None, first: bool = False) -> dict:
    """Add a source to sources.yaml without fetching it (at the top with `first`: the primary source); the source as
    written. A web source with `via` is fetched by that crew flow into `copy`, a path in the home."""
    home, kdir = Path(home), Path(kdir)
    kind = kind or kind_of(target, home)
    if kind == "git" and (own := own_checkout(home, target)) is not None:
        target, kind = str(own), "dir"  # the project's own repository: read in place, never a submodule of itself
        paths = paths or doc_paths(own) or None  # its documentation, unless the owner names more (its code is the work)
    if kind not in KINDS:
        raise Refused(f"kind: one of {', '.join(KINDS)}")
    sources = load(kdir)
    name = name or name_of(target, kind)
    if not NAME.match(name):
        raise Refused(f"{name}: a name is lowercase letters, digits and dashes (--name)")
    if any(s.get("name") == name for s in sources):
        raise Refused(f"{name}: already a source here; give another --name")
    if name in (FOLDER, Path(FILE).stem, Path(INDEX).stem) or (kdir / name).exists():
        raise Refused(f"{name}: knowledge/{name} is already taken here, and a source's notes need a folder of their "
                      "own; give another --name")
    source: dict = {"name": name, "kind": kind}
    if kind == "dir":
        folder = folder_of(target, home)
        if folder is None:
            raise Refused(f"{target}: not a folder")
        source["path"] = os.path.relpath(folder, home.resolve())
    else:
        source["url"] = target
    if kind == "git" and track:
        source["track"] = track
    if kind in ("git", "dir") and paths:
        source["paths"] = [str(p) for p in paths]
    if (via or copy) and (kind != "web" or not (via and copy)):
        raise Refused("--via and --copy go together, on a web source a crew flow fetches")
    if kind == "web" and via:
        source["via"], source["copy"] = via, copy
    elif kind == "web":
        source["scope"] = scope or _scope(target)
        source["limit"] = limit or 500
    if refresh:
        if not re.fullmatch(r"\d+[dh]", refresh):
            raise Refused(f"--refresh {refresh}: a count of days or hours, like 7d or 12h")
        source["refresh"] = refresh
    save(kdir, [source, *sources] if first else [*sources, source])
    return source


DOC_FOLDERS = ("docs", "doc", "documentation", "adr", "adrs", "rfcs", "design", "requirements", "specs", "context")
DOC_SUFFIXES = (".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc")


def is_doc(rel: str) -> bool:
    """A file an outline indexes: prose by its suffix, or a top-level name like LICENSE; never a dotfile."""
    name = Path(rel).name
    return not name.startswith(".") and (Path(rel).suffix.lower() in DOC_SUFFIXES or "." not in name)


def doc_paths(root: Path) -> list[str]:
    """A checkout's documentation: its README files and the documentation folders it holds."""
    return [f.name for f in sorted(Path(root).iterdir())
            if (f.is_file() and f.name.lower().startswith("readme")) or (f.is_dir() and f.name.lower() in DOC_FOLDERS)]


ENTRY = ("url", "path", "name", "kind", "paths", "track", "scope", "limit", "refresh")


def declare_entry(home: Path, kdir: Path, entry) -> dict:
    """Declare a source a spec names: a bare target (a folder, git URL or site), or a mapping of one with the fields
    sources.yaml takes."""
    if isinstance(entry, str):
        return declare(home, kdir, entry)
    if not isinstance(entry, dict) or not (entry.get("url") or entry.get("path")) or set(entry) - set(ENTRY):
        raise Refused(f"{entry!r}: a source is a target, or a mapping of {', '.join(ENTRY)}")
    paths = entry.get("paths")
    return declare(home, kdir, str(entry.get("url") or entry.get("path")), name=entry.get("name"),
                   kind=entry.get("kind"), track=entry.get("track"),
                   paths=[paths] if isinstance(paths, str) else paths, scope=entry.get("scope"),
                   limit=entry.get("limit"), refresh=entry.get("refresh"))


def _scope(url: str) -> str:
    """The default scope: the URL itself, or the folder of a URL that names a file (`.../index.html`)."""
    u = urllib.parse.urlparse(url)
    last = u.path.rstrip("/").rsplit("/", 1)[-1]
    path = u.path.rsplit("/", 1)[0] + "/" if "." in last else (u.path.rstrip("/") or "/")
    return urllib.parse.urlunparse((u.scheme, u.netloc, path, "", "", ""))


def in_scope(url: str, scope: str) -> bool:
    """Whether a page is under a scope: the scope itself, or below it (`/docs` holds `/docs/a`, not `/docsearch`)."""
    return url.rstrip("/") == scope.rstrip("/") or url.startswith(scope if scope.endswith("/") else scope + "/")


def _same_repo(a: str, b: str) -> bool:
    def key(u: str) -> str:
        u = re.sub(r"^git@([^:]+):", r"https://\1/", u.strip()).removesuffix("/").removesuffix(".git")
        return re.sub(r"^\w+://(?:[^@/]+@)?", "", u).lower()
    return key(a) == key(b)


def own_checkout(home: Path, url: str) -> Path | None:
    """The working folder's checkout when `url` is its own origin (a workspace whose project is that repository)."""
    top = toplevel(home)
    if top is None:
        return None
    origin = _git(["remote", "get-url", "origin"], cwd=top, check=False).stdout.strip()
    return top if origin and _same_repo(origin, url) else None


# ---- fetching ---------------------------------------------------------------------------------------------------------

def _git(args: list[str], cwd: Path | None = None, check: bool = True, url: str = "",
         auth: dict | None = None) -> subprocess.CompletedProcess:
    """One git call that never prompts (a missing credential fails rather than waits); `auth` is the environment a
    source's credential adds (credential_env), never printed."""
    pre = ["-c", "protocol.file.allow=always"] if url.startswith("file://") else []
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in ("GIT_SSH", "GIT_SSH_COMMAND")}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": env.get("GIT_SSH_COMMAND") or "ssh -o BatchMode=yes"}
    env |= auth or {}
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
    if kind == "web" and source.get("via"):
        f = Path(home) / str(source["copy"])
        if not f.is_file():
            raise Refused(f"{source['name']}: fetched by the crew's `{source['via']}` flow, which hasn't saved "
                          f"{source['copy']} yet; run it")
        when = dt.date.fromtimestamp(f.stat().st_mtime).isoformat()
        moved = when != source.get("fetched")
        source["fetched"] = when
        return [f.name] if moved else []
    if kind == "web":
        if not force and source.get("fetched") and not stale(source):
            return []
        dest = cached(source)
        changed = crawl(str(source["url"]), str(source.get("scope") or _scope(str(source["url"]))),
                        int(source.get("limit") or 500), dest, fetch=fetch or credential_get(home, source))
        source["fetched"] = _today()
        return changed
    raise Refused(f"{source.get('name')}: unknown kind {kind}")


def credential_file(home: Path, source: dict) -> tuple[Path, str] | None:
    """(the file, how it is used) a source connects with, or None. Only crewkit's process opens the file."""
    c = source.get("credential")
    if not c:
        return None
    from crewkit.credentials import expand

    f = expand(str(c["path"]), Path(home))
    if not f.is_file():
        raise Refused(f"{source['name']}: its credential file is missing; ask the owner to put it back")
    return f, str(c["use"])


def credential_env(home: Path, source: dict) -> dict:
    """The environment a git source's credential adds: an ssh key for ssh URLs, or a token as an HTTP header."""
    found = credential_file(home, source)
    if not found:
        return {}
    f, use = found
    if use == "ssh-key":
        return {"GIT_SSH_COMMAND": f"ssh -i {shlex.quote(str(f))} -o IdentitiesOnly=yes -o BatchMode=yes"}
    if use == "token":
        basic = base64.b64encode(f"x-access-token:{f.read_text().strip()}".encode()).decode()
        return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}"}
    raise Refused(f"{source['name']}: a git source connects with an ssh-key or a token, not {use}")


def credential_get(home: Path, source: dict):
    """The page fetcher for a web source: crewkit's own, with the source's token, cookies or netrc login added."""
    found = credential_file(home, source)
    if not found:
        return _get
    f, use = found
    headers: dict = {}
    handlers: list = []
    if use == "token":
        headers["Authorization"] = f"Bearer {f.read_text().strip()}"
    elif use == "cookies":
        jar = http.cookiejar.MozillaCookieJar(str(f))
        jar.load(ignore_discard=True, ignore_expires=True)
        handlers.append(urllib.request.HTTPCookieProcessor(jar))
    elif use == "netrc":
        login = netrc.netrc(str(f)).authenticators(urllib.parse.urlparse(str(source["url"])).hostname or "")
        if not login:
            raise Refused(f"{source['name']}: its netrc file holds no login for this site")
        headers["Authorization"] = "Basic " + base64.b64encode(f"{login[0]}:{login[2]}".encode()).decode()
    else:
        raise Refused(f"{source['name']}: a web source connects with a token, cookies or netrc, not {use}")
    opener = urllib.request.build_opener(*handlers)

    def get(url: str) -> tuple[str, str]:
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, **headers})
        with opener.open(req, timeout=30) as r:
            ctype = r.headers.get("Content-Type", "")
            return ctype, r.read(5_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
    return get


AUTH = re.compile(r"Authentication failed|could not read Username|Permission denied \(publickey|terminal prompts "
                  r"disabled|Repository not found|HTTP Error 40[13]|returned error: 40[13]|Host key verification")


def _sync_git(home: Path, kdir: Path, source: dict) -> list[str]:
    url, track = str(source["url"]), source.get("track")
    auth = credential_env(home, source)
    dest = where(home, kdir, source)
    top = toplevel(home)
    first = not (dest / ".git").exists()
    paths = [str(p) for p in source.get("paths") or []]
    slim = ["--depth", "1", "--filter=blob:none"]  # one commit, and only the blobs the checkout reads
    if first:
        dest.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", "--quiet", *slim, "--no-checkout", *(["--branch", track] if track else []), "--", url,
              str(dest)], url=url, auth=auth)
        if paths:
            _git(["sparse-checkout", "set", "--no-cone", *[f"/{p.strip('/')}/" if not Path(p).suffix else f"/{p}"
                                                         for p in paths]], cwd=dest)
        _git(["checkout", "--quiet"], cwd=dest)
        if top:  # the clone becomes a shallow submodule, so the home's repository pins what the crew read
            rel = os.path.relpath(dest, top)
            _git(["submodule", "add", "--quiet", *(["-b", track] if track else []), "--", url, rel], cwd=top,
                 url=url, auth=auth)
            _git(["config", "-f", ".gitmodules", f"submodule.{rel}.shallow", "true"], cwd=top)
            _git(["add", ".gitmodules"], cwd=top)
    old = source.get("commit") if not first else None
    if not first:
        _git(["fetch", "--quiet", *slim, "origin", *([track] if track else [])], cwd=dest, url=url, auth=auth)
        _git(["checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=dest)
        if old and _git(["cat-file", "-e", f"{old}^{{commit}}"], cwd=dest, check=False).returncode:
            _git(["fetch", "--quiet", *slim, "origin", str(old)], cwd=dest, url=url, auth=auth, check=False)
    if not track:
        head = _git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=dest, check=False).stdout.strip()
        source["track"] = head.removeprefix("origin/") or "main"
    new = _git(["rev-parse", "HEAD"], cwd=dest).stdout.strip()
    source["commit"], source["fetched"] = new[:12], _today()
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
        except Exception as e:
            code = getattr(e, "code", None)
            if url == start.split("#")[0] and code in (401, 403):
                raise Refused(f"the start page answered HTTP {code}: the site wants a credential") from e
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
            if in_scope(link, scope) and link not in seen:
                seen.add(link)
                queue.append(link)
        if delay and queue:
            time.sleep(delay)
    for rel in set(before) - set(pages):
        (dest / rel).unlink(missing_ok=True)
    index.write_text(json.dumps(pages, indent=1, sort_keys=True) + "\n")
    return sorted(r for r, p in pages.items() if (before.get(r) or {}).get("sha") != p["sha"]) + \
        sorted(f"{r} (gone)" for r in set(before) - set(pages))


# ---- notes ------------------------------------------------------------------------------------------------------------
#
# A source's notes are knowledge/<source>/<topic>.md, each opening with the frontmatter every workspace note has
# (its kebab-case name, a description specific enough to decide whether to load it, and its type: `reference` for a
# note drawn from a source), and the files it was drawn from:
#
#   ---
#   name: table-replication
#   description: "How a table replicates between nodes and what a write waits for; read before designing a write path"
#   metadata:
#     type: reference
#   sources:
#     - {source: harper-docs, path: docs/replication/overview.md}
#   ---
#
# knowledge/sources.md is derived from that frontmatter by `knowledge index`: one line a note, by source.

INDEX = "sources.md"
NOT_TEXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".bmp", ".tif", ".tiff", ".woff", ".woff2",
            ".ttf", ".otf", ".eot", ".zip", ".gz", ".tgz", ".tar", ".jar", ".bin", ".exe", ".dll", ".so", ".dylib",
            ".mp3", ".mp4", ".mov", ".webm", ".lock", ".pyc", ".class", ".o"}
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def front(text: str) -> dict | None:
    m = FRONT.match(text)
    if not m:
        return None
    try:
        doc = yaml.safe_load(m.group(1))
    except yaml.YAMLError:
        return None
    return doc if isinstance(doc, dict) else None


def notes(kdir: Path, name: str) -> list[Path]:
    d = Path(kdir) / name
    return sorted(f for f in d.rglob("*.md") if f.is_file()) if d.is_dir() else []


def root_of(home: Path, kdir: Path, source: dict) -> Path:
    """The folder a source's files are read from: the checkout, the folder, the cached pages, or the folder holding
    the copy a crew flow saved."""
    if source.get("kind") == "web" and source.get("via"):
        return (Path(home) / str(source["copy"])).parent
    return cached(source) if source.get("kind") == "web" else where(home, kdir, source)


def note_problems(home: Path, kdir: Path, sources: list[dict]) -> list[str]:
    """Every note under a source's folder opens with its name (its file's), a description, `metadata.type: reference`
    and its citations, and each citation
    names a declared source and, where that source is here to read, a file in it; the index is current."""
    home, kdir = Path(home), Path(kdir)
    named = {str(s.get("name")): s for s in sources}
    out = []
    for s in sources:
        for f in notes(kdir, str(s.get("name"))):
            rel = f.relative_to(home)
            fm = front(f.read_text())
            if fm is None:
                out.append(f"{rel}: opens with no frontmatter (name, description, metadata.type, sources)")
                continue
            if str(fm.get("name") or "") != f.stem:
                out.append(f"{rel}: its `name` is not its file's name, {f.stem}")
            if not str(fm.get("description") or "").strip():
                out.append(f"{rel}: no `description`")
            if ((fm.get("metadata") or {}) if isinstance(fm.get("metadata"), dict) else {}).get("type") != "reference":
                out.append(f"{rel}: `metadata.type` is not `reference`, the type of a note drawn from a source")
            cites = fm.get("sources")
            if not isinstance(cites, list) or not cites:
                out.append(f"{rel}: cites nothing; `sources:` names each file a claim came from")
                continue
            for c in cites:
                c = c if isinstance(c, dict) else {}
                src, path = named.get(str(c.get("source"))), str(c.get("path") or "")
                if src is None:
                    out.append(f"{rel}: cites {c.get('source')!r}, which is not a source here")
                elif not path:
                    out.append(f"{rel}: a citation of {src['name']} names no path")
                elif (root := root_of(home, kdir, src)).is_dir() and not (root / path).exists():
                    out.append(f"{rel}: cites {src['name']}:{path}, which is not in it")
    index = kdir / INDEX
    if (index.is_file() or any(notes(kdir, str(s.get("name"))) for s in sources)) and \
            (not index.is_file() or index.read_text() != index_text(home, kdir, sources)):
        out.append(f"{index.relative_to(home)}: not current; `knowledge index` rewrites it")
    return out


def index_text(home: Path, kdir: Path, sources: list[dict]) -> str:
    lines = ["# Knowledge sources", "",
             "<!-- Rewritten by `knowledge index` from sources.yaml and each note's frontmatter; never by hand. -->", "",
             "Read a note when its description fits the work. The sources are in priority order, the first the primary one: "
             "where two disagree, the earlier wins, and a workspace's note outranks the crew's (its domain).", ""]
    for s in sources:
        where_ = s.get("url") or s.get("path")
        where_ = f"{where_}, saved by the `{s['via']}` flow to {s['copy']}" if s.get("via") else where_
        at = f", at {str(s['commit'])[:7]}" if s.get("commit") else (f", fetched {s['fetched']}" if s.get("fetched") else "")
        lines += [f"## {s.get('name')}", "", f"{s.get('kind')}: {where_}{at}.", ""]
        found = notes(kdir, str(s.get("name")))
        for f in found:
            fm = front(f.read_text()) or {}
            lines.append(f"- `{f.relative_to(kdir)}`: {' '.join(str(fm.get('description') or '').split())}")
        lines += (["- no notes yet; the ingest flow (`knowledge guide`) draws them"] if not found else []) + [""]
    return "\n".join(lines).rstrip("\n") + "\n"


def write_index(home: Path, kdir: Path) -> Path:
    f = Path(kdir) / INDEX
    f.write_text(index_text(home, kdir, load(kdir)))
    return f


# ---- the outline: an index of the whole source, written by crewkit, no reader needed --------------------------------

OUTLINE = "outline-"  # an outline note's file name starts with this; `knowledge outline` owns every such file
BIG = 150  # a folder with more pages than this is outlined by its subfolders
SMALL = 8  # subfolders with fewer pages than this share one note
HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
ANCHOR = re.compile(r"\[\u200b?\]\((\S+?)\)")


def every_file(home: Path, kdir: Path, source: dict) -> list[str]:
    """Every text file of a source, as `plan` lists them before the first ingest."""
    return [f for f in plan(home, kdir, {**source, "ingested": None, "commit": source.get("commit") or "x"})
            if not f.endswith(" (gone)")]


def link_of(source: dict, rel: str, root: Path, note_dir: Path, pages: dict) -> str:
    """Where a file can be read at its original location: the page's URL, the file on GitHub at the pinned commit,
    or (a folder, or a repository elsewhere) the file's path from the note."""
    kind, url = source.get("kind"), str(source.get("url") or "")
    if kind == "web":
        return str((pages.get(rel) or {}).get("url") or url)
    m = re.match(r"^(?:https://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$", url) if kind == "git" else None
    if m and source.get("commit"):
        return f"https://github.com/{m.group(1)}/blob/{source['commit']}/{rel}"
    return os.path.relpath(Path(root).resolve() / rel, Path(note_dir).resolve())


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "top"


def sections(text: str, base: str) -> tuple[str, list[tuple[str, str]]]:
    """(title, [(heading, link)]) of a markdown page: its first heading, and its second- and third-level headings,
    each linked to its anchor (the page's own anchor link where it carries one)."""
    title, fence = "", False
    found: list[tuple[str, str]] = []
    seen: dict[str, int] = {}  # a repeated heading's anchor is numbered, as GitHub numbers it
    for line in text.splitlines():
        if line.startswith("```"):
            fence = not fence
        m = None if fence else HEADING.match(line)
        if not m:
            continue
        anchor = ANCHOR.search(m.group(2))
        words = " ".join(ANCHOR.sub("", m.group(2)).replace("\u200b", "").split()).strip("# ")
        if not words:
            continue
        if not title and len(m.group(1)) == 1:
            title = re.split(r"\s+\|\s+", words)[0]
            continue
        if len(m.group(1)) in (2, 3) and len(found) < 24:
            slug = _slug(words)
            n, seen[slug] = seen.get(slug, 0), seen.get(slug, 0) + 1
            link = anchor.group(1) if anchor else f"{base}#{slug}{f'-{n}' if n else ''}"
            found.append(("  " * (len(m.group(1)) - 2) + words, link))
    return title, found


def groups(files: list[str]) -> dict[str, list[str]]:
    """The files by folder, a big folder by its subfolders and its small subfolders together."""
    out: dict[str, list[str]] = {}
    for f in files:
        out.setdefault(f.split("/")[0] if "/" in f else "top", []).append(f)
    for top in [k for k, v in out.items() if len(v) > BIG]:
        subs: dict[str, list[str]] = {}
        for f in out.pop(top):
            parts = f.split("/")
            subs.setdefault(f"{top}-{parts[1]}" if len(parts) > 2 else top, []).append(f)
        for k, v in subs.items():
            out.setdefault(k if len(v) >= SMALL or k == top else f"{top}-more", []).extend(v)
    return {k: sorted(v) for k, v in sorted(out.items())}


def outline(home: Path, kdir: Path, source: dict) -> list[Path]:
    """Write `knowledge/<source>/outline-<folder>.md` for every folder of the source: each page's title and
    sections, linked to the original. Rewrites every outline note, and removes those whose folder is gone."""
    home, kdir = Path(home), Path(kdir)
    root, name = root_of(home, kdir, source), str(source["name"])
    if not root.is_dir():
        raise Refused(f"{name}: nothing fetched yet; `knowledge sync {name}` first")
    pages = json.loads((root / "pages.json").read_text()) if (root / "pages.json").is_file() else {}
    files = every_file(home, kdir, source)
    if source.get("kind") == "web" and source.get("via"):
        files = [Path(str(source["copy"])).name]
    files = [f for f in files if is_doc(f)] or files
    folder = kdir / name
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for group, members in groups(files).items():
        note = folder / f"{OUTLINE}{_slug(group)}.md"
        lines, cites, titles = [], [], []
        for rel in members:
            f = root / rel
            text = f.read_text(errors="replace") if f.is_file() else ""
            base = link_of(source, rel, root, folder, pages)
            here = os.path.relpath(f.resolve(), folder.resolve()) if source.get("via") else base  # a flow's copy: its sections are here
            title, heads = sections(text, here)
            title = title or Path(rel).stem.replace("-", " ").replace("_", " ")
            titles.append(title)
            cites.append({"source": name, "path": rel})
            lines.append(f"- [{title}]({base})" + (f" `{rel}`" if source.get("kind") != "web" else ""))
            lines += [f"  - [{h.lstrip()}]({link})" if not h.startswith("  ") else f"    - [{h.lstrip()}]({link})"
                      for h, link in heads]
        shown = "; ".join(dict.fromkeys(titles[:4]))
        fm = {"name": note.stem,
              "description": f"Index of {name}, {group}: {len(members)} {'page' if len(members) == 1 else 'pages'} ({shown}"
                             f"{', and more' if len(members) > 4 else ''}), each with its sections, linked to the "
                             "original; read to find where the source covers a topic",
              "metadata": {"type": "reference"}, "generated": "knowledge outline"}
        body = (f"# {name}: {group}\n\nWritten by `knowledge outline` from every page of this folder; never edit it. "
                "Each entry links to the original, and each section to its place on the page. The notes beside this "
                "one carry the detail on key points.\n\n" + "\n".join(lines) + "\n")
        cited = "".join(f"  - {{source: {json.dumps(c['source'])}, path: {json.dumps(c['path'])}}}\n" for c in cites)
        note.write_text("---\n" + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=10_000)
                        + "sources:\n" + cited + "---\n\n" + body)
        written.append(note)
    for old in folder.glob(f"{OUTLINE}*.md"):
        if old not in written:
            old.unlink()
    return written


def dir_files(home: Path, root: Path, source: dict) -> list[str]:
    """A folder source's files, relative to it: the tracked files when it sits in a git checkout (what .gitignore
    keeps out, like node_modules/ and build output, never), else every file but dot-paths; under its `paths` when it
    names some; never the record itself (the workspace's own folder, when the source holds it)."""
    root = Path(root).resolve()
    top = toplevel(root) if (root / ".git").exists() or toplevel(root) else None
    if top is not None:
        listed = _git(["ls-files", "-z", "--", "."], cwd=root).stdout.split("\0")
        files = [f for f in listed if f and (root / f).is_file()]
    else:
        files = [str(f.relative_to(root)) for f in sorted(root.rglob("*"))
                 if f.is_file() and not any(part.startswith(".") for part in f.relative_to(root).parts)]
    record = Path(home).resolve()
    if record != root and root in record.parents:
        mine = str(record.relative_to(root)) + "/"
        files = [f for f in files if not f.startswith(mine)]
    wanted = [str(p).strip("/") for p in source.get("paths") or []]
    if wanted:
        files = [f for f in files if any(f == w or f.startswith(w + "/") for w in wanted)]
    return sorted(files)


def plan(home: Path, kdir: Path, source: dict) -> list[str]:
    """The files of a source to read for its notes: those changed since `ingested` (every file before the first
    ingest), less images, fonts, archives and binaries; a removed file as `<path> (gone)`."""
    root, kind = root_of(home, kdir, source), source.get("kind")
    if not root.is_dir():
        return []
    keep = (lambda p: Path(p.removesuffix(" (gone)")).suffix.lower() not in NOT_TEXT)
    ingested = source.get("ingested")
    if kind == "git":
        if not source.get("commit") or str(ingested) == str(source["commit"]):
            return []
        paths = [str(p) for p in source.get("paths") or []]
        if ingested:
            out = []
            for line in _git(["diff", "--name-status", str(ingested), "HEAD", "--", *paths], cwd=root).stdout.splitlines():
                status, _, name = line.partition("\t")
                name = name.split("\t")[-1]
                out.append(f"{name} (gone)" if status.startswith("D") else name)
        else:
            out = _git(["ls-files", "--", *paths], cwd=root).stdout.splitlines()
    elif kind == "web" and not source.get("via"):
        pages = json.loads((root / "pages.json").read_text()) if (root / "pages.json").is_file() else {}
        snap = root / "pages.ingested.json"
        before = json.loads(snap.read_text()) if snap.is_file() and ingested else {}
        out = [r for r, p in pages.items() if (before.get(r) or {}).get("sha") != p.get("sha")]
        out += [f"{r} (gone)" for r in before if r not in pages]
    else:
        since = dt.datetime.fromisoformat(str(ingested)).timestamp() if ingested else 0.0
        out = [rel for rel in dir_files(Path(home), root, source)
               if (root / rel).stat().st_mtime > since
               and (not source.get("via") or Path(rel).name == Path(str(source["copy"])).name)]
    return sorted(p for p in out if p and keep(p))


def done(home: Path, kdir: Path, source: dict) -> None:
    """The notes are drawn from what `plan` listed: `ingested` moves to what was read."""
    kind = source.get("kind")
    if kind == "git":
        if not source.get("commit"):
            raise Refused(f"{source['name']}: not fetched; `knowledge sync` first")
        source["ingested"] = source["commit"]
    elif kind == "web" and not source.get("via"):
        root = cached(source)
        if not (root / "pages.json").is_file():
            raise Refused(f"{source['name']}: not fetched; `knowledge sync` first")
        (root / "pages.ingested.json").write_text((root / "pages.json").read_text())
        source["ingested"] = source.get("fetched")
    else:
        source["ingested"] = dt.datetime.now().isoformat()


def summary(home: Path, kdir: Path) -> dict | None:
    """For `workspace resolve`: how many sources, which are older than their refresh, and which have files their
    notes have not been drawn from. None when the home declares no sources."""
    if not path_of(kdir).is_file():
        return None
    try:
        sources = load(kdir)
    except Refused:
        return None
    behind = []
    for s in sources:
        try:
            if plan(home, kdir, s):
                behind.append(s["name"])
        except Refused:
            continue
    return {"sources": len(sources), "stale": [s["name"] for s in sources if stale(s)], "behind": behind}


def guide() -> str:
    return (Path(__file__).parent / "templates" / "knowledge" / "GUIDE.md").read_text()


# ---- reading them back ------------------------------------------------------------------------------------------------

def rows(home: Path, kdir: Path) -> list[str]:
    out = []
    for i, s in enumerate(load(kdir)):
        kind, name = s.get("kind"), s.get("name")
        at = Path(home) / str(s["copy"]) if s.get("via") else where(home, kdir, s)
        shown = str(at).replace(str(Path.home()), "~")
        if at.resolve().is_relative_to(Path(home).resolve().parent):
            shown = os.path.relpath(at, home)
        if kind == "dir":
            state = "read in place" if at.is_dir() else "missing"
        elif kind == "git":
            state = f"at {s['commit'][:7]} of {s.get('track')}, fetched {s.get('fetched')}" if s.get("commit") \
                else "not fetched; `knowledge sync`"
        elif s.get("via"):
            state = f"saved by the `{s['via']}` flow, fetched {s.get('fetched')}" if s.get("fetched") \
                else f"not fetched; the crew's `{s['via']}` flow saves it"
        else:
            n = len(json.loads((at / "pages.json").read_text())) if (at / "pages.json").is_file() else 0
            state = f"{n} pages, fetched {s.get('fetched')}" if s.get("fetched") else "not fetched; `knowledge sync`"
        if s.get("refresh") and stale(s):
            state += f"; older than {s['refresh']}"
        notes = "no notes yet" if not s.get("ingested") else (
            "notes behind" if plan(home, kdir, s) else "notes current")
        out.append(f"{name:<20} {kind:<4} {shown}{'  (primary)' if i == 0 else ''}\n{'':<25} {state}; {notes}")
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
    p.add_argument("--via", help="web: the crew's flow that fetches it in the owner's browser (a page behind a sign-in)")
    p.add_argument("--copy", help="web, with --via: the file that flow saves, a path in the home")
    p.add_argument("--first", action="store_true", help="put it first: the primary source")
    p.add_argument("--no-fetch", action="store_true", help="declare it only; `sync` fetches it")
    sub.add_parser("list", help="each source, where it is read from, and how current it is")
    p = sub.add_parser("sync", help="fetch each source (or the one named) and list what changed")
    p.add_argument("name", nargs="?")
    p.add_argument("--force", action="store_true", help="web: recrawl even when it is not yet stale")
    p = sub.add_parser("plan", help="the files to read for each source's notes: those changed since its last ingest")
    p.add_argument("name", nargs="?")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("done", help="the notes are drawn: move the source's `ingested` to what was read")
    p.add_argument("name")
    p = sub.add_parser("outline", help="write each source's index: every page's title and sections, linked to the original")
    p.add_argument("name", nargs="?")
    p = sub.add_parser("credential", help="name the file a source connects with (crewkit reads it; no agent does)")
    p.add_argument("name")
    p.add_argument("path", nargs="?", help="the file, under one of the workspace's `credentials:` locations")
    p.add_argument("--use", choices=("ssh-key", "token", "cookies", "netrc"))
    p.add_argument("--clear", action="store_true", help="the source connects without one")
    sub.add_parser("check", help="sources.yaml's shape, every note's frontmatter and citations, and the index")
    sub.add_parser("index", help=f"rewrite knowledge/{INDEX} from the notes' frontmatter")
    sub.add_parser("guide", help="the ingest flow: how the Lead and its readers draw notes from the sources")
    return ap


def main(argv: list[str] | None = None, home_of=None, kdir_of=None, prog: str = "crewkit knowledge",
         settings_of=None) -> int:
    """`home_of(ws)` resolves a workspace (a crew's layout); `kdir_of(home)` its knowledge folder, `settings_of(home)`
    its settings file (its credential locations). A crew's clone (`--crew`) has no settings: its sources are public."""
    try:
        a = parser(prog).parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    settings: Path | None = None
    if a.crew:
        home = a.crew.expanduser().resolve()
        kdir = home / "knowledge"
    else:
        home = Path(home_of(a.ws)) if home_of else (a.ws or Path.cwd()).expanduser().resolve()
        kdir = Path(kdir_of(home)) if kdir_of else home / "knowledge"
        settings = Path(settings_of(home)) if settings_of else home / "state" / "workspace.yaml"
    try:
        return _run(a, home, kdir, settings)
    except (Refused, OSError, yaml.YAMLError) as e:
        print(f"knowledge: {e}", file=sys.stderr)
        return 1


def credential(home: Path, kdir: Path, settings: Path | None, name: str, path: str | None, use: str | None,
               clear: bool = False) -> dict:
    """Name (or clear) the credential a source connects with; the source as written."""
    from crewkit import credentials

    sources = load(kdir)
    s = next((x for x in sources if x.get("name") == name), None)
    if s is None:
        raise Refused(f"{name}: no such source; `knowledge list`")
    if clear:
        s.pop("credential", None)
    else:
        if settings is None:
            raise Refused("a crew's own sources take no credential; they must be public")
        if not path or not use:
            raise Refused("credential: give the file and --use, or --clear")
        if use not in credentials.USES.get(str(s.get("kind")), ()):
            raise Refused(f"{name}: a {s.get('kind')} source connects with "
                          f"{' or '.join(credentials.USES.get(str(s.get('kind')), ())) or 'nothing'}, not {use}")
        if not credentials.covered(path, settings, home):
            raise Refused(f"{path}: not under any of the workspace's credential locations; name the folder first "
                          "(`credentials add <folder>`), so the guard keeps every agent out of it")
        s["credential"] = {"path": path, "use": use}
        s.pop("blocked", None)
    save(kdir, sources)
    return s


def _run(a: argparse.Namespace, home: Path, kdir: Path, settings: Path | None = None) -> int:
    if a.cmd == "outline":
        for s in [s for s in load(kdir) if not a.name or s.get("name") == a.name]:
            written = outline(home, kdir, s)
            cited = sum(len((front(w.read_text()) or {}).get("sources") or []) for w in written)
            print(f"{s['name']}: {len(written)} outline notes, from {cited} files")
        write_index(home, kdir)
        return 0
    if a.cmd == "credential":
        s = credential(home, kdir, settings, a.name, a.path, a.use, a.clear)
        print(f"{s['name']}: " + (f"connects with the {s['credential']['use']} at {s['credential']['path']}"
                                  if s.get("credential") else "connects without a credential"))
        return 0
    if a.cmd == "guide":
        print(guide(), end="")
        return 0
    if a.cmd == "index":
        print(f"wrote {write_index(home, kdir)}")
        return 0
    if a.cmd in ("plan", "done"):
        sources = load(kdir)
        picked = [s for s in sources if not a.name or s.get("name") == a.name]
        if a.name and not picked:
            raise Refused(f"{a.name}: no such source; `knowledge list`")
        if a.cmd == "done":
            done(home, kdir, picked[0])
            save(kdir, sources)
            print(f"{a.name}: ingested at {picked[0]['ingested']}")
            return 0
        found = [{"name": s["name"], "kind": s["kind"], "root": str(root_of(home, kdir, s)),
                  "files": plan(home, kdir, s)} for s in picked]
        if a.json:
            print(json.dumps({"sources": found}, indent=1))
        for f in [] if a.json else found:
            print(f"{f['name']} ({f['kind']}, {f['root']}): " + (f"{len(f['files'])} files to read" if f["files"]
                                                                 else "notes current"))
            print("".join(f"  {x}\n" for x in f["files"]), end="")
        return 0
    if a.cmd == "check":
        off = problems(home, kdir)
        print("\n".join(off) or f"knowledge: {len(load(kdir))} sources and their notes hold their shape")
        return 1 if off else 0
    if a.cmd == "list":
        print("\n".join(rows(home, kdir)) or f"knowledge: no sources in {path_of(kdir)}; `knowledge add <dir | url>`")
        return 0
    if a.cmd == "add":
        s = declare(home, kdir, a.target, name=a.name, kind=a.kind, track=a.track, paths=a.paths, scope=a.scope,
                    limit=a.limit, refresh=a.refresh, via=a.via, copy=a.copy, first=a.first)
        print(f"added {s['name']} ({s['kind']}) to {path_of(kdir)}")
        if a.no_fetch or s["kind"] == "dir" or s.get("via"):
            return 0
        a.name, a.force = s["name"], True
    sources = load(kdir)
    picked = [s for s in sources if not a.name or s.get("name") == a.name]
    if a.name and not picked:
        raise Refused(f"{a.name}: no such source; `knowledge list`")
    failed = 0
    for s in picked:
        try:
            changed = sync_one(home, kdir, s, force=a.force)
        except Refused as e:
            failed += 1
            if AUTH.search(str(e)) or "wants a credential" in str(e):
                s["blocked"] = str(e)
                save(kdir, sources)
                print(f"{s['name']}: refused for want of a credential ({e}); `credentials --ws <ws> ask` says what to "
                      "ask the owner", file=sys.stderr)
            else:
                print(f"{s['name']}: {e}", file=sys.stderr)
            continue
        s.pop("blocked", None)
        save(kdir, sources)
        if changed or not list((kdir / s["name"]).glob(f"{OUTLINE}*.md")):
            outline(home, kdir, s)  # mechanical, so it runs on every sync that brings something
        if s["kind"] == "dir":
            continue
        head = f"{s['name']}: " + (f"at {s['commit'][:7]}" if s["kind"] == "git" else f"fetched {s.get('fetched')}")
        print(head + (f", {len(changed)} files changed" if changed else ", nothing changed"))
        for c in changed[:20]:
            print(f"  {c}")
        if len(changed) > 20:
            print(f"  and {len(changed) - 20} more")
    write_index(home, kdir)  # the list names each source's pin, so it moves with them
    return 1 if failed else 0


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> knowledge ...`: a workspace resolved through the crew's layout, its knowledge folder from the layout."""
    from crewkit import rebuild

    name = f"{prog} knowledge" if prog else "crewkit knowledge"
    try:
        spec = rebuild.crew_spec(Path(root), prog)
    except FileNotFoundError:
        return main(argv, prog=name)
    return main(argv, spec.root_of, lambda home: Path(home) / spec.path("knowledge"), prog=name,
                settings_of=lambda home: Path(home) / spec.path("settings"))


def onboarded(ws: Path, answers: dict, kdir: Path | None = None) -> list[str]:
    """Declare the onboarding interview's `sources` answer (folders, repositories or sites) in the workspace's
    sources.yaml, unfetched; the lines to print."""
    kdir = Path(kdir) if kdir else Path(ws) / "knowledge"
    have = {s.get("url") or s.get("path") for s in load(kdir)}
    out = []
    for entry in answers.get("sources") or []:
        target = str(entry.get("url") or entry.get("path") or "").strip() if isinstance(entry, dict) else str(entry).strip()
        if not target or target in have:
            continue
        try:
            s = declare_entry(Path(ws), kdir, entry)
            out.append(f"declared knowledge source {s['name']} ({s['kind']}); `knowledge sync` fetches it")
        except Refused as e:
            out.append(f"knowledge source not declared: {e}")
    return out


__all__ = ["KINDS", "Refused", "crawl", "declare", "done", "front", "guide", "index_text", "load", "main", "notes",
           "onboarded", "plan", "problems", "rows", "save", "stale", "summary", "sync_one", "to_markdown", "write_index"]
