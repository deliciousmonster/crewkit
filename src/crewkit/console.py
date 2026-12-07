"""The crews' console: one local web page over every workspace registered with it, each shown as its crew's
config/ui.yaml declares (docs/console.md), with a switcher between them.

    <crew> console [--ws PATH] [--name NAME] [--port N] [--open] [--check]
    <crew> console add [--ws PATH] [--name NAME] | remove NAME | list
    crewkit console [--port N] [--open]

`<crew> console` finds the workspace (--ws or the cwd, walked up to the file ui.yaml's `workspace` names), adds it
to the list in ~/.config/crewkit/console.yaml, and serves every workspace on that list; `crewkit console` serves the
list alone. It prints `http://127.0.0.1:<port>/?t=<token>` and serves until interrupted. The token is kept in that
file, readable by its owner alone, so the address stays the same from one start to the next. The port is 3000, or the next free one up to
3019 when 3000 is taken and --port wasn't given; --port N takes N or fails. The page shows the views ui.yaml declares, each
fed by a layout file or a provider (a crew command that prints JSON), and runs its actions. This release runs `tool`
actions, a crew command with no model; `headless` and `session` actions are declared and shown but not yet run.
A `questions` view shows what the crew is waiting to hear from the owner, from a provider printing
`{"questions": [...]}`, and records each answer by running the view's `answer` command with the owner's words on
stdin. `<crew> sdlc questions` and `<crew> sdlc answer` serve the SDLC's sdlc/interview.md this way.

The console keeps no state of its own: it reads the workspace and writes only by running the crew's commands.
It binds 127.0.0.1, answers only requests carrying its token, and refuses a Host that isn't loopback.
Standard library and yaml only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml

PORT, PORTS_TRIED = 3000, 20  # the default port, and how many from it to try when it's taken
PROVIDER_TIMEOUT = 30  # seconds a provider may take to print its JSON
TOOL_TIMEOUT = 600  # seconds a tool action may run before it is killed
POLL = 1.0  # seconds between checks of the watched paths
HEARTBEAT = 15  # seconds between keep-alive comments on the event stream
OUTPUT_LINES = 5000  # lines of a run's output kept
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
PAGE = Path(__file__).with_name("console.html")
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


class ConsoleError(Exception):
    """A request the console refuses or can't serve, with the HTTP status to answer it with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def find_workspace(start: Path, marker: str) -> Path | None:
    """The nearest folder at or above `start` holding `marker`, or None."""
    start = start.expanduser().resolve()
    for d in (start, *start.parents):
        if (d / marker).exists():
            return d
    return None


def _stamp(path: Path) -> tuple:
    """What changes when anything at `path` changes: a file's mtime and size, a folder's every entry's."""
    try:
        st = path.stat()
    except OSError:
        return ()
    if not path.is_dir():
        return (st.st_mtime_ns, st.st_size)
    out = []
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            try:
                s = os.stat(os.path.join(dirpath, name))
            except OSError:
                continue
            out.append((dirpath, name, s.st_mtime_ns, s.st_size))
    return tuple(out)


QID = re.compile(r"[A-Za-z0-9][\w.-]{0,63}")
ANSWER_STATES = ("answered", "deferred")


class Console:
    """One crew's ui.yaml over one workspace. `paths` is layout.yaml's paths; `runner` is the argv prefix that
    runs the crew's console script (`[/path/to/employmentcrew]`), each command's words following it."""

    def __init__(self, ui: dict, paths: dict, ws: Path, runner: list, token: str | None = None):
        self.ui, self.paths, self.ws, self.runner = ui, dict(paths), Path(ws), list(runner)
        self.token = token or secrets.token_urlsafe(24)
        self.runs: dict[str, dict] = {}
        self._busy = threading.Lock()  # one run at a time in a workspace
        self._runs = threading.Lock()

    # ---- what the crew declared

    def _find(self, key: str, ident: str) -> dict:
        for item in self.ui.get(key) or []:
            if item.get("id") == ident:
                return item
        raise ConsoleError(f"no {key[:-1]} `{ident}` in ui.yaml", 404)

    def path(self, name: str) -> Path:
        return self.ws / self.paths[name]

    def argv(self, command: list) -> list:
        return [*self.runner, *(w.replace("{ws}", str(self.ws)) for w in command)]

    def describe(self) -> dict:
        """What the page draws its frame from: the title, the workspace, and each view, action and config entry."""
        return {
            "title": self.ui.get("title") or "Console",
            "workspace": str(self.ws),
            "views": [{"id": v["id"], "title": v.get("title") or v["id"], "kind": v["kind"]}
                      for v in self.ui.get("views") or []],
            "actions": [{"id": a["id"], "label": a["label"], "mode": a["mode"], "confirm": bool(a.get("confirm")),
                         "status": bool(a.get("status")),
                         "undo": (a.get("undo") or {}).get("label") or "",
                         "fields": [{"id": f["id"], "label": f["label"], "kind": f.get("kind", "text"),
                                     "required": bool(f.get("required", True)), "hint": str(f.get("hint") or "")}
                                    for f in a.get("fields") or []],
                         "available": a["mode"] == "tool",
                         "why": "" if a["mode"] == "tool" else f"{a['mode']} actions run in a later crewkit release"}
                        for a in self.ui.get("actions") or []],
            "config": [{"id": c["id"], "title": c.get("title") or c["id"], "path": self.paths[c["path"]]}
                       for c in self.ui.get("config") or []],
        }

    # ---- reading

    def provide(self, name: str) -> dict | list:
        """Run provider `name` and parse what it prints; ConsoleError (502) when it fails or prints no JSON."""
        spec = (self.ui.get("providers") or {}).get(name)
        if spec is None:
            raise ConsoleError(f"no provider `{name}` in ui.yaml", 404)
        try:
            done = subprocess.run(self.argv(spec["command"]), cwd=self.ws, capture_output=True, text=True,
                                  timeout=PROVIDER_TIMEOUT, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise ConsoleError(f"provider `{name}` ran past {PROVIDER_TIMEOUT}s", 504)
        except OSError as e:
            raise ConsoleError(f"provider `{name}` did not start: {e}", 502)
        if done.returncode != 0:
            tail = (done.stderr or done.stdout).strip().splitlines()[-5:]
            raise ConsoleError(f"provider `{name}` exited {done.returncode}: " + " / ".join(tail), 502)
        try:
            return json.loads(done.stdout)
        except json.JSONDecodeError as e:
            raise ConsoleError(f"provider `{name}` printed something other than JSON ({e})", 502)

    def view(self, ident: str) -> dict:
        v = self._find("views", ident)
        if v["kind"] == "questions":
            data = self.provide(v["provider"])
            qs = data.get("questions") if isinstance(data, dict) else None
            if not isinstance(qs, list):
                raise ConsoleError(f"provider `{v['provider']}` printed no `questions` list", 502)
            return {"id": ident, "kind": "questions", "questions": qs}
        if v["kind"] == "markdown":
            p = self.path(v["path"])
            return {"id": ident, "kind": "markdown", "path": self.paths[v["path"]],
                    "text": p.read_text(errors="replace") if p.is_file() else None}
        return {"id": ident, "kind": v["kind"], "data": self.provide(v["provider"])}

    def config_file(self, ident: str) -> dict:
        c = self._find("config", ident)
        p = self.path(c["path"])
        return {"id": ident, "path": self.paths[c["path"]], "text": p.read_text(errors="replace") if p.is_file() else None}

    def answer(self, view: str, qid: str, body: dict) -> dict:
        """Record the owner's answer to question `qid` of questions view `view` by running the view's `answer`
        command with the words on stdin; the view as it reads after."""
        v = self._find("views", view)
        if v["kind"] != "questions":
            raise ConsoleError(f"`{view}` is not a questions view", 404)
        if not QID.fullmatch(qid):
            raise ConsoleError(f"{qid!r} is not a question id")
        words, state = body.get("answer", ""), body.get("state", "answered")
        if not isinstance(words, str) or state not in ANSWER_STATES:
            raise ConsoleError('an answer is {"answer": text, "state": "answered" or "deferred"}')
        if state == "answered" and not words.strip():
            raise ConsoleError("write an answer first, or choose Not now")
        if not self._busy.acquire(blocking=False):
            raise ConsoleError("the crew is working in this folder; save again when it's done", 409)
        try:
            argv = [w.replace("{id}", qid).replace("{state}", state) for w in self.argv(v["answer"])]
            done = subprocess.run(argv, cwd=self.ws, input=words, capture_output=True, text=True,
                                  timeout=PROVIDER_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ConsoleError(f"the answer was not saved: {e}", 502)
        finally:
            self._busy.release()
        if done.returncode != 0:
            raise ConsoleError("the answer was not saved: " + (done.stderr or done.stdout).strip(), 502)
        return self.view(view)

    # ---- actions

    @staticmethod
    def _values(a: dict, values) -> str | None:
        """An action's field values as the JSON its command reads on stdin, or None for an action without fields.
        Only the declared fields pass; each is a string, and a required one is not blank."""
        fields = a.get("fields") or []
        if not fields:
            return None
        values = values if isinstance(values, dict) else {}
        known = {f["id"] for f in fields}
        if set(values) - known or not all(isinstance(v, str) for v in values.values()):
            raise ConsoleError(f"`{a['id']}` takes {', '.join(sorted(known))}, each as text", 400)
        for f in fields:
            if f.get("required", True) and not values.get(f["id"], "").strip():
                raise ConsoleError(f"{f['label']}: this needs an answer", 400)
        return json.dumps({f["id"]: values.get(f["id"], "") for f in fields})

    def action_status(self, ident: str) -> dict:
        """What an action with a `status` provider has set up: {"set": bool, "summary": str}."""
        a = self._find("actions", ident)
        if not a.get("status"):
            raise ConsoleError(f"`{ident}` has no status", 404)
        out = self.provide(a["status"])
        if not isinstance(out, dict) or not isinstance(out.get("set"), bool):
            raise ConsoleError(f"provider `{a['status']}` must print {{\"set\": true|false, \"summary\": ...}}", 502)
        return {"set": out["set"], "summary": str(out.get("summary") or "")}

    def start(self, ident: str, values: dict | None = None, undo: bool = False) -> dict:
        """Start action `ident` in the background and return its run; ConsoleError while another run holds the
        workspace, or for a mode this release doesn't run. An action's field values go to its command's stdin and
        nowhere else: not its argv, not the run record, not a file."""
        a = self._find("actions", ident)
        if a["mode"] != "tool":
            raise ConsoleError(f"`{ident}` is a {a['mode']} action; this crewkit runs tool actions only", 501)
        if undo and not a.get("undo"):
            raise ConsoleError(f"`{ident}` has nothing to undo", 404)
        stdin = None if undo else self._values(a, values)
        if not self._busy.acquire(blocking=False):
            running = next((r["action"] for r in self.runs.values() if r["code"] is None), "another action")
            raise ConsoleError(f"`{running}` is running in this workspace; wait for it to end", 409)
        command = a["undo"]["command"] if undo else a["command"]
        run: dict = {"id": uuid.uuid4().hex[:12], "action": f"{ident}:undo" if undo else ident,
                     "argv": self.argv(command), "started": time.time(),
               "ended": None, "code": None, "output": []}
        with self._runs:
            self.runs[run["id"]] = run
        threading.Thread(target=self._run, args=(run, stdin), daemon=True).start()
        return self.run_state(run["id"])

    def _run(self, run: dict, stdin: str | None = None) -> None:
        try:
            try:
                proc = subprocess.Popen(run["argv"], cwd=self.ws, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
                                        text=True, bufsize=1, errors="replace")
            except OSError as e:
                run["output"].append(f"did not start: {e}")
                run["code"] = 127
                return
            if stdin is not None:
                assert proc.stdin is not None
                try:
                    proc.stdin.write(stdin)
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
                stdin = None
            timer = threading.Timer(TOOL_TIMEOUT, proc.kill)
            timer.start()
            assert proc.stdout is not None
            for line in proc.stdout:
                run["output"].append(line.rstrip("\n"))
                del run["output"][:-OUTPUT_LINES]
            proc.stdout.close()
            run["code"] = proc.wait()
            if not timer.is_alive():
                run["output"].append(f"killed after {TOOL_TIMEOUT}s")
            timer.cancel()
        finally:
            run["ended"] = time.time()
            if run["code"] is None:
                run["code"] = 1
            self._busy.release()

    def run_state(self, ident: str, since: int = 0) -> dict:
        run = self.runs.get(ident)
        if run is None:
            raise ConsoleError(f"no run `{ident}`", 404)
        lines = list(run["output"])
        return {k: run[k] for k in ("id", "action", "started", "ended", "code")} | \
            {"running": run["code"] is None, "lines": lines[since:], "next": len(lines)}

    # ---- watching

    def watched(self) -> dict[str, list[Path]]:
        """Each view's id, with the workspace paths whose change means it should be fetched again."""
        providers = self.ui.get("providers") or {}
        out = {}
        for v in self.ui.get("views") or []:
            names = [v["path"]] if v["kind"] == "markdown" else (providers.get(v.get("provider")) or {}).get("watch") or []
            out[v["id"]] = [self.path(n) for n in names]
        for c in self.ui.get("config") or []:
            out[f"config:{c['id']}"] = [self.path(c["path"])]
        for a in self.ui.get("actions") or []:
            if a.get("status"):
                out[f"action:{a['id']}"] = [self.path(n) for n in (providers.get(a["status"]) or {}).get("watch") or []]
        return out

    def stamps(self) -> dict[str, tuple]:
        return {k: tuple(_stamp(p) for p in ps) for k, ps in self.watched().items()}

    @staticmethod
    def changed(before: dict, after: dict) -> list[str]:
        return [k for k in after if before.get(k) != after[k]]


SLUG = re.compile(r"[^a-z0-9]+")
REGISTRY_ENV = "CREWKIT_CONSOLE_CONFIG"  # another registry file, for tests


class Hub:
    """Every workspace one console serves, by slug, and the token they share. An entry that couldn't be loaded
    (its crew uninstalled, its folder moved) stays in the list with the reason, so the page can say so."""

    def __init__(self, token: str | None = None):
        self.token = token or secrets.token_urlsafe(24)
        self.entries: dict[str, dict] = {}

    def add(self, slug: str, name: str, crew: str, ws: str, console: Console | None = None, error: str = "") -> None:
        self.entries[slug] = {"name": name, "crew": crew, "ws": ws, "console": console, "error": error}

    def get(self, slug: str) -> Console:
        e = self.entries.get(slug)
        if e is None:
            raise ConsoleError(f"no workspace `{slug}` in this console", 404)
        if e["console"] is None:
            raise ConsoleError(f"{e['name']} can't be shown: {e['error']}", 503)
        return e["console"]

    def describe(self) -> list[dict]:
        return [{"slug": s, "name": e["name"], "crew": e["crew"], "workspace": e["ws"], "error": e["error"]}
                for s, e in self.entries.items()]


def registry_path() -> Path:
    from crewkit.spec import config_dir

    return Path(os.environ.get(REGISTRY_ENV) or config_dir("crewkit") / "console.yaml")


def read_registry(path: Path | None = None) -> dict:
    path = path or registry_path()
    try:
        data = yaml.safe_load(path.read_text()) if path.is_file() else {}
    except yaml.YAMLError as e:
        raise ConsoleError(f"{path} does not parse: {e}")
    data = data if isinstance(data, dict) else {}
    data["workspaces"] = [w for w in data.get("workspaces") or [] if isinstance(w, dict) and w.get("ws")]
    return data


def write_registry(data: dict, path: Path | None = None) -> None:
    """Write the registry readable by its owner alone (it holds the page's token)."""
    path = path or registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("# The workspaces `crewkit console` serves, and its token. Written by `<crew> console`; "
                "`<crew> console add|remove|list` changes it.\n")
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def token_of(data: dict) -> str:
    """The registry's token, made once and then kept."""
    if not isinstance(data.get("token"), str) or len(data["token"]) < 24:
        data["token"] = secrets.token_urlsafe(24)
    return data["token"]


def register(data: dict, name: str, crew: str, root: Path, command: str, ws: Path) -> dict:
    """Add a workspace to the registry, or rename it when it's there; the entry. A workspace is one entry however
    many times it is added."""
    ws = Path(ws).resolve()
    found = next((w for w in data["workspaces"] if Path(w["ws"]).resolve() == ws), None)
    if found is None:
        found = {"name": name, "crew": crew, "root": str(Path(root).resolve()), "command": command, "ws": str(ws)}
        data["workspaces"].append(found)
    else:
        found.update(crew=crew, root=str(Path(root).resolve()), command=command, name=name or found.get("name"))
    return found


def slugs(data: dict) -> list[str]:
    """Each registered workspace's slug, from its name, unique in the list."""
    out: list[str] = []
    for w in data["workspaces"]:
        base = SLUG.sub("-", str(w.get("name") or Path(w["ws"]).name).lower()).strip("-") or "workspace"
        s, n = base, 2
        while s in out:
            s, n = f"{base}-{n}", n + 1
        out.append(s)
    return out


def hub_of(data: dict, runners: dict | None = None) -> Hub:
    """A Hub over every registered workspace. `runners` maps a crew's command to the argv that runs it; one not
    given is the command on PATH, else `uv run --project <root> <command>`."""
    hub = Hub(token_of(data))
    for slug, w in zip(slugs(data), data["workspaces"]):
        name, crew, ws = str(w.get("name") or slug), str(w.get("crew") or ""), str(w["ws"])
        try:
            ui, paths = load(Path(w.get("root") or ""))
            if find_workspace(Path(ws), str(paths["settings"])) != Path(ws).resolve():
                raise ConsoleError(f"{ws} is not a {crew} workspace any more (no {paths['settings']})")
            command = str(w.get("command") or crew)
            runner = (runners or {}).get(command) or runner_for(command) or \
                ["uv", "run", "--quiet", "--project", str(w.get("root")), command]
            hub.add(slug, name, crew, ws, Console(ui, paths, Path(ws), runner))
        except (ConsoleError, OSError) as e:
            hub.add(slug, name, crew, ws, error=str(e).splitlines()[0])
    return hub


def handler(target: Console | Hub) -> type[BaseHTTPRequestHandler]:
    hub = target if isinstance(target, Hub) else Hub(target.token)
    if isinstance(target, Console):
        hub.add("main", target.ui.get("title") or "Console", "", str(target.ws), target)

    class Handler(BaseHTTPRequestHandler):
        server_version = "crewkit-console"
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):  # quiet: the terminal shows the URL and nothing else
            pass

        def _send(self, status: int, body: bytes, kind: str, extra: dict | None = None) -> None:
            self.send_response(status)
            for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": CSP, **(extra or {})}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data) -> None:
            self._send(status, json.dumps(data).encode(), "application/json")

        def _loopback(self) -> bool:
            host = self.headers.get("Host") or ""
            host = host[1:host.find("]")] if host.startswith("[") else host.rsplit(":", 1)[0]
            return host in LOOPBACK

        def _allowed(self, query: dict, header_only: bool) -> bool:
            if not self._loopback():
                return False
            given = self.headers.get("X-Crewkit-Token") or ("" if header_only else (query.get("t") or [""])[0])
            return secrets.compare_digest(given.encode(), hub.token.encode())

        def _route(self, method: str) -> None:
            url = urlsplit(self.path)
            query, parts = parse_qs(url.query), [p for p in url.path.split("/") if p]
            # The page itself holds no data, so a reload without ?t= still loads it; it keeps the token in
            # sessionStorage and every /api request must carry it.
            page = method == "GET" and not parts
            if not self._allowed(query, header_only=method == "POST") and not (page and self._loopback()):
                return self._send(403, b"Open the URL the console printed when it started.\n", "text/plain")
            try:
                if page:
                    return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                if parts[:1] != ["api"]:
                    raise ConsoleError("not found", 404)
                if method == "GET" and parts[1:] == ["workspaces"]:
                    return self._json(200, hub.describe())
                if parts[1:2] != ["w"] or len(parts) < 4:
                    raise ConsoleError("not found", 404)
                console, route = hub.get(parts[2]), parts[3:]
                if method == "GET" and route == ["ui"]:
                    return self._json(200, console.describe())
                if method == "GET" and route == ["events"]:
                    return self._events(console)
                if method == "GET" and len(route) == 2 and route[0] == "view":
                    return self._json(200, console.view(route[1]))
                if method == "GET" and len(route) == 2 and route[0] == "config":
                    return self._json(200, console.config_file(route[1]))
                if method == "GET" and len(route) == 2 and route[0] == "run":
                    since = int((query.get("since") or ["0"])[0] or 0)
                    return self._json(200, console.run_state(route[1], since))
                if method == "GET" and len(route) == 3 and route[0] == "action" and route[2] == "status":
                    return self._json(200, console.action_status(route[1]))
                if method == "POST" and len(route) == 3 and route[0] == "action" and route[2] == "undo":
                    return self._json(202, console.start(route[1], undo=True))
                if method == "POST" and len(route) == 2 and route[0] == "action":
                    return self._json(202, console.start(route[1], self._body().get("fields")))
                if method == "POST" and len(route) == 3 and route[0] == "answer":
                    return self._json(200, console.answer(route[1], route[2], self._body()))
                raise ConsoleError("not found", 404)
            except ConsoleError as e:
                return self._json(e.status, {"error": str(e)})
            except ValueError as e:
                return self._json(400, {"error": str(e)})

        def _events(self, console: Console) -> None:
            self.send_response(200)
            for k, v in {"Content-Type": "text/event-stream", "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Connection": "close"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.close_connection = True
            before, quiet = console.stamps(), 0.0
            try:
                self.wfile.write(b": open\n\n")
                self.wfile.flush()
                while True:
                    time.sleep(POLL)
                    after = console.stamps()
                    changed = Console.changed(before, after)
                    before = after
                    if changed:
                        self.wfile.write(f"event: changed\ndata: {json.dumps(changed)}\n\n".encode())
                        quiet = 0.0
                    else:
                        quiet += POLL
                        if quiet >= HEARTBEAT:
                            self.wfile.write(b": keep-alive\n\n")
                            quiet = 0.0
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def do_GET(self):
            self._route("GET")

        def _body(self) -> dict:
            try:
                data = json.loads(self.body or b"{}")
            except json.JSONDecodeError:
                raise ConsoleError("the request body is not JSON")
            if not isinstance(data, dict):
                raise ConsoleError("the request body is not a JSON object")
            return data

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > 1 << 16:
                return self._json(413, {"error": "the request is too large"})
            self.body = self.rfile.read(length) if length else b""
            self._route("POST")

    return Handler


def serve(target: Console | Hub, port: int = 0) -> ThreadingHTTPServer:
    """A server for a Hub, or for one Console as workspace `main`, on 127.0.0.1 (port 0 picks a free one), not
    yet serving."""
    server = ThreadingHTTPServer(("127.0.0.1", port), handler(target))
    server.daemon_threads = True
    return server


def bind(console: Console | Hub, port: int | None) -> ThreadingHTTPServer:
    """serve() on `port`, or with None on PORT or the next free port after it (PORTS_TRIED in all)."""
    if port is not None:
        return serve(console, port)
    for p in range(PORT, PORT + PORTS_TRIED):
        try:
            return serve(console, p)
        except OSError:
            continue
    raise ConsoleError(f"ports {PORT} to {PORT + PORTS_TRIED - 1} are all taken; pass --port")


def runner_for(prog: str) -> list | None:
    """The argv prefix that runs this crew's console script: the script that started this process when it is
    that script, else `prog` on PATH."""
    started = Path(sys.argv[0]) if sys.argv and sys.argv[0] else None
    if started and started.name == prog and started.is_file() and os.access(started, os.X_OK):
        return [str(started.absolute())]
    found = shutil.which(prog)
    return [found] if found else None


def load(root: Path) -> tuple[dict, dict]:
    """(ui.yaml, layout.yaml's paths) of the crew at `root`; ConsoleError when it declares no console or its
    ui.yaml breaks the schema."""
    from crewkit import schema
    from crewkit.install import crew_config
    from crewkit.spec import InstallError, load_spec

    try:
        config = crew_config(load_spec(Path(root)))
    except InstallError as e:
        raise ConsoleError(f"the crew isn't installed at {root} any more ({e})")
    if config is None or not (config / "ui.yaml").is_file():
        raise ConsoleError(f"the crew at {root} declares no console (config/ui.yaml); docs/console.md has the format")
    try:
        ui = yaml.safe_load((config / "ui.yaml").read_text()) or {}
        layout = yaml.safe_load((config / "layout.yaml").read_text()) if (config / "layout.yaml").is_file() else {}
    except yaml.YAMLError as e:
        raise ConsoleError(f"ui.yaml or layout.yaml does not parse: {e}")
    from crewkit.layout import based

    raw = (layout or {}).get("paths") or {}
    paths = based(layout if isinstance(layout, dict) else {})["paths"] if isinstance(raw, dict) else {}
    problems = schema.check_ui(ui, paths)
    if problems:
        raise ConsoleError("ui.yaml breaks the console's schema:\n  " + "\n  ".join(problems))
    return ui, paths


def _serve(hub: Hub, port: int | None, open_page: bool, slug: str | None, prog: str) -> int:
    try:
        server = bind(hub, port)
    except (ConsoleError, OSError) as e:
        print(f"{prog}: {e}", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={hub.token}" + (f"#{slug}" if slug else "")
    names = ", ".join(e["name"] + (" (can't be shown)" if e["error"] else "") for e in hub.entries.values())
    print(f"console: {names}\n{url}\nCtrl-C stops it.", flush=True)
    for entry in hub.entries.values():
        if entry["error"]:
            print(f"  {entry['name']}: {entry['error']}", file=sys.stderr)
    if open_page:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main_all(argv: list | None = None) -> int:
    """`crewkit console`: serve every registered workspace."""
    ap = argparse.ArgumentParser(prog="crewkit console", description="Serve every workspace on the console's list.")
    ap.add_argument("--port", type=int, help=f"the port on 127.0.0.1 (default: {PORT}, or the next free one)")
    ap.add_argument("--open", action="store_true", help="open the page in the default browser")
    a = ap.parse_args(argv)
    try:
        data = read_registry()
    except ConsoleError as e:
        print(f"crewkit console: {e}", file=sys.stderr)
        return 1
    if not data["workspaces"]:
        print("crewkit console: no workspaces yet; run `<crew> console --ws <folder>` once for each", file=sys.stderr)
        return 1
    hub = hub_of(data)
    write_registry(data)  # keeps a token made just now
    return _serve(hub, a.port, a.open, None, "crewkit console")


def _list(data: dict) -> int:
    for slug, w in zip(slugs(data), data["workspaces"]):
        print(f"{slug}: {w.get('name')} ({w.get('crew')}) {w['ws']}")
    print(f"{len(data['workspaces'])} workspace(s) in {registry_path()}")
    return 0


def _remove(data: dict, which: str) -> int:
    keep = [(s, w) for s, w in zip(slugs(data), data["workspaces"])
            if which not in (s, w.get("name"), w["ws"]) and Path(which).expanduser().resolve() != Path(w["ws"]).resolve()]
    if len(keep) == len(data["workspaces"]):
        print(f"console: no workspace `{which}` on the list", file=sys.stderr)
        return 1
    data["workspaces"] = [w for _, w in keep]
    write_registry(data)
    print(f"console: removed {which}; the workspace itself is untouched")
    return 0


def main(argv: list | None = None, root: Path | None = None, prog: str = "crew", runner: list | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sub = argv[0] if argv and argv[0] in ("add", "remove", "list") else None
    ap = argparse.ArgumentParser(prog=f"{prog} console" + (f" {sub}" if sub else ""),
                                 description="Serve the console over this workspace and every other on its list.")
    if sub == "remove":
        ap.add_argument("which", help="the workspace's name, slug or folder")
    elif sub != "list":
        ap.add_argument("--ws", type=Path, help="the workspace, or any folder inside it (default: the current folder)")
        ap.add_argument("--name", help="what the switcher calls it (default: its folder's name)")
    if sub is None:
        ap.add_argument("--port", type=int, help=f"the port on 127.0.0.1 (default: {PORT}, or the next free one)")
        ap.add_argument("--open", action="store_true", help="open the page in the default browser")
        ap.add_argument("--check", action="store_true", help="load ui.yaml and find the workspace, then exit")
    a = ap.parse_args(argv[1:] if sub else argv)
    try:
        data = read_registry()
        if sub == "list":
            return _list(data)
        if sub == "remove":
            return _remove(data, a.which)
        if root is None:
            raise ConsoleError("run this from a crew's own command: <crew> console")
        ui, paths = load(root)
        ws = find_workspace(a.ws or Path.cwd(), str(paths["settings"]))
        if ws is None:
            raise ConsoleError(f"no workspace at or above {a.ws or Path.cwd()} (none holds {paths['settings']}); "
                               "pass --ws")
        runner = runner or runner_for(prog)
        if runner is None:
            raise ConsoleError(f"`{prog}` is not on PATH; run `{prog} install` first")
        if sub is None and a.check:
            print(f"console: {len(ui.get('views') or [])} views, {len(ui.get('actions') or [])} actions over {ws}")
            return 0
        from crewkit.spec import load_spec

        entry = register(data, a.name or "", load_spec(Path(root)).name, root, prog, ws)
        entry["name"] = entry.get("name") or ws.name
        token_of(data)
        write_registry(data)
    except (ConsoleError, OSError) as e:
        print(f"{prog} console: {e}", file=sys.stderr)
        return 1
    if sub == "add":
        print(f"console: {entry['name']} ({ws}) is on the list; `crewkit console` serves it")
        return 0
    hub = hub_of(data, {prog: runner})
    slug = slugs(data)[data["workspaces"].index(entry)]
    return _serve(hub, a.port, a.open, slug, f"{prog} console")
