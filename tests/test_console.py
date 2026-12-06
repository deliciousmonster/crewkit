import contextlib
import copy
import http.client
import io
import json
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

from crewkit import app, console, schema

# A crew command stand-in: `crew.py <command> [--ws <ws>]`, as a crew's console script would run it.
CREW = textwrap.dedent("""\
    import json, pathlib, sys, time
    cmd = sys.argv[1]
    ws = pathlib.Path(sys.argv[sys.argv.index("--ws") + 1]) if "--ws" in sys.argv else None
    if cmd == "lanes":
        print(json.dumps({"columns": [{"id": "triage", "title": "Triage", "items": [{"id": "a", "title": "Acme"}]}]}))
    elif cmd == "fail":
        print("boom", file=sys.stderr); sys.exit(3)
    elif cmd == "junk":
        print("not json")
    elif cmd == "rebuild":
        print("one"); print("two", flush=True); (ws / "state" / "out.md").write_text("rebuilt\\n")
    elif cmd == "connect":  # keeps what it read on stdin, says only that it did
        (ws / "connected.json").write_text(sys.stdin.read())
        print("connected")
    elif cmd == "linked":
        f = ws / "connected.json"
        print(json.dumps({"set": f.exists(), "summary": "Connected" if f.exists() else ""}))
    elif cmd == "unlink":
        (ws / "connected.json").unlink()
        print("disconnected")
    elif cmd == "slow":
        time.sleep(float(sys.argv[2]))
    elif cmd == "qs":
        print((ws / "state" / "qs.json").read_text())
    elif cmd == "answer":
        qid, state, words = sys.argv[sys.argv.index("--ws") + 2], sys.argv[-1], sys.stdin.read()
        path = ws / "state" / "qs.json"
        data = json.loads(path.read_text())
        q = next((q for q in data["questions"] if q["id"] == qid), None)
        if q is None:
            print(f"no question {qid}", file=sys.stderr); sys.exit(1)
        q.update(state=state, answer=words or q["answer"])
        path.write_text(json.dumps(data))
""")

PATHS = {"settings": "facts.yaml", "state": "state/state.md", "log": "state/log.json", "targets": "state/targets.yaml",
         "out": "state/out.md", "qs": "state/qs.json"}
QS = {"questions": [{"id": "q-001", "topic": "Moxie", "question": "How large was your team?", "notes": [],
                     "answer": "", "answered": "", "by": "", "state": "open"}]}
UI = {
    "title": "Demo",
    "providers": {"lanes": {"command": ["lanes", "--ws", "{ws}"], "watch": ["log"]},
                  "broken": {"command": ["fail"]}, "junk": {"command": ["junk"]},
                  "qs": {"command": ["qs", "--ws", "{ws}"], "watch": ["qs"]},
                  "linked": {"command": ["linked", "--ws", "{ws}"], "watch": ["targets"]}},
    "views": [{"id": "pipeline", "title": "Pipeline", "kind": "board", "provider": "lanes"},
              {"id": "state", "kind": "markdown", "path": "state"},
              {"id": "out", "kind": "markdown", "path": "out"},
              {"id": "broken", "kind": "table", "provider": "broken"},
              {"id": "junk", "kind": "table", "provider": "junk"},
              {"id": "ask", "title": "Questions", "kind": "questions", "provider": "qs",
               "answer": ["answer", "--ws", "{ws}", "{id}", "{state}"]}],
    "actions": [{"id": "rebuild", "label": "Rebuild", "mode": "tool", "command": ["rebuild", "--ws", "{ws}"]},
                {"id": "slow", "label": "Slow", "mode": "tool", "command": ["slow", "1"]},
                {"id": "inbox", "label": "Inbox", "mode": "headless", "prompt": "/demo inbox"},
                {"id": "connect", "label": "Connect mail", "mode": "tool", "command": ["connect", "--ws", "{ws}"],
                 "status": "linked", "undo": {"label": "Disconnect", "command": ["unlink", "--ws", "{ws}"]},
                 "fields": [{"id": "address", "label": "Address"},
                            {"id": "password", "label": "App password", "kind": "secret", "hint": "From Google"},
                            {"id": "note", "label": "Note", "required": False}]}],
    "config": [{"id": "targets", "title": "Targets", "path": "targets"}],
}


def ui_problems(change):
    ui = copy.deepcopy(UI)
    change(ui)
    return schema.check_ui(ui, PATHS)


class UiSchema(unittest.TestCase):
    def test_a_ui_that_holds_the_contract_has_no_problems(self):
        self.assertEqual(schema.check_ui(UI, PATHS), [])

    def test_lint_checks_ui_yaml_when_it_is_there_and_not_when_it_is_not(self):
        from test_schema import GOOD

        config = copy.deepcopy(GOOD)
        self.assertEqual(schema.check(config), [])
        config["ui"] = {"views": [{"id": "v", "kind": "markdown", "path": "nowhere"}]}
        self.assertEqual(schema.check(config), ["ui.yaml: views.v.path: `nowhere` is not a path name in layout.yaml"])
        config["ui"] = yaml.YAMLError("bad")
        self.assertEqual(schema.check(config), ["ui.yaml: does not parse: bad"])

    def test_every_name_must_resolve_and_every_entry_take_its_shape(self):
        cases = [
            (lambda u: u.update(workspace="facts.yaml"),
             "ui.yaml: workspace: not a ui key; a workspace is the folder holding layout.yaml's settings file"),
            (lambda u: u["views"][0].update(kind="chart"), "ui.yaml: views.pipeline.kind: `chart` is not one of board, table, markdown, questions"),
            (lambda u: u["views"][0].update(provider="ghost"), "ui.yaml: views.pipeline.provider: `ghost` is not under providers"),
            (lambda u: u["views"][1].pop("path"), "ui.yaml: views.state: a markdown view names a layout `path`"),
            (lambda u: u["views"][1].update(id="pipeline"), "ui.yaml: views[1].id: `pipeline` is used twice"),
            (lambda u: u["views"][1].update(id="Bad Id"), "ui.yaml: views[1].id: expected lowercase letters, digits and hyphens"),
            (lambda u: u["providers"]["lanes"].update(command="lanes"), "ui.yaml: providers.lanes.command: expected a list of words, the crew command's arguments"),
            (lambda u: u["providers"]["lanes"].update(watch=["nowhere"]), "ui.yaml: providers.lanes.watch: `nowhere` is not a path name in layout.yaml"),
            (lambda u: u["actions"][0].pop("command"), "ui.yaml: actions.rebuild.command: expected a list of words, the crew command's arguments"),
            (lambda u: u["actions"][2].pop("prompt"), "ui.yaml: actions.inbox: a headless action needs a `prompt`"),
            (lambda u: u["actions"][2].update(mode="cron"), "ui.yaml: actions.inbox.mode: `cron` is not one of tool, headless, session"),
            (lambda u: u["actions"][0].update(confirm="yes"), "ui.yaml: actions.rebuild.confirm: expected true or false"),
            (lambda u: u["actions"][3]["fields"][1].update(kind="pin"), "ui.yaml: actions.connect.fields[1].kind: `pin` is not one of text, secret"),
            (lambda u: u["actions"][3]["fields"][1].update(id="address"), "ui.yaml: actions.connect.fields[1].id: `address` appears twice"),
            (lambda u: u["actions"][2].update(fields=[{"id": "a", "label": "A"}]), "ui.yaml: actions.inbox.fields: only a tool action takes fields"),
            (lambda u: u["actions"][3].update(status="ghost"), "ui.yaml: actions.connect.status: `ghost` is not under providers"),
            (lambda u: u["actions"][3]["undo"].pop("label"), "ui.yaml: actions.connect.undo.label: expected the words the owner reads"),
            (lambda u: u["actions"][0].update(undo=["x"]), "ui.yaml: actions.rebuild.undo: expected {label, command} on a tool action"),
            (lambda u: u["config"][0].update(path="facts"), "ui.yaml: config.targets.path: `facts` is not a path name in layout.yaml"),
            (lambda u: u.update(views=[]), "ui.yaml: views: the console needs at least one view"),
            (lambda u: u["views"][5].pop("answer"), "ui.yaml: views.ask.answer: expected a list of words, the crew command's arguments"),
            (lambda u: u["views"][5].update(provider="ghost"), "ui.yaml: views.ask.provider: `ghost` is not under providers"),
        ]
        for change, problem in cases:
            with self.subTest(problem=problem):
                self.assertIn(problem, ui_problems(change))


class Fixture(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.ws = self.tmp / "ws"
        (self.ws / "state").mkdir(parents=True)
        (self.ws / "facts.yaml").write_text("name: x\n")
        (self.ws / "state" / "state.md").write_text("# State\n\nAll quiet.\n")
        (self.ws / "state" / "log.json").write_text("[]\n")
        (self.ws / "state" / "qs.json").write_text(json.dumps(QS))
        (self.tmp / "crew.py").write_text(CREW)
        self.runner = [sys.executable, str(self.tmp / "crew.py")]
        self.console = console.Console(UI, PATHS, self.ws, self.runner, token="tok")

    def wait(self, run_id, seconds=10):
        end = time.time() + seconds
        while time.time() < end:
            state = self.console.run_state(run_id)
            if not state["running"]:
                return state
            time.sleep(0.05)
        self.fail("the run did not end")


class Reading(Fixture):
    def test_describe_marks_only_tool_actions_available(self):
        d = self.console.describe()
        self.assertEqual(d["title"], "Demo")
        self.assertEqual([v["id"] for v in d["views"]], ["pipeline", "state", "out", "broken", "junk", "ask"])
        self.assertEqual({a["id"]: a["available"] for a in d["actions"]}, {"rebuild": True, "slow": True, "inbox": False, "connect": True})
        self.assertEqual(d["config"], [{"id": "targets", "title": "Targets", "path": "state/targets.yaml"}])

    def test_a_provider_view_carries_what_the_crew_command_printed(self):
        v = self.console.view("pipeline")
        self.assertEqual(v["data"]["columns"][0]["items"], [{"id": "a", "title": "Acme"}])

    def test_a_markdown_view_reads_its_layout_file_and_says_when_it_is_missing(self):
        self.assertEqual(self.console.view("state")["text"], "# State\n\nAll quiet.\n")
        self.assertIsNone(self.console.view("out")["text"])

    def test_a_failing_or_non_json_provider_is_a_502_naming_it(self):
        with self.assertRaises(console.ConsoleError) as e:
            self.console.view("broken")
        self.assertEqual((e.exception.status, str(e.exception)), (502, "provider `broken` exited 3: boom"))
        with self.assertRaises(console.ConsoleError) as e:
            self.console.view("junk")
        self.assertIn("printed something other than JSON", str(e.exception))

    def test_an_unknown_view_is_a_404(self):
        with self.assertRaises(console.ConsoleError) as e:
            self.console.view("nope")
        self.assertEqual(e.exception.status, 404)

    def test_a_change_under_a_watched_path_names_the_views_that_read_it(self):
        before = self.console.stamps()
        (self.ws / "state" / "log.json").write_text('[{"company": "Acme"}]\n')
        self.assertEqual(console.Console.changed(before, self.console.stamps()), ["pipeline"])
        before = self.console.stamps()
        (self.ws / "state" / "targets.yaml").write_text("titles: []\n")
        self.assertEqual(console.Console.changed(before, self.console.stamps()), ["config:targets", "action:connect"])


class Questions(Fixture):
    def test_a_questions_view_carries_what_the_provider_printed(self):
        self.assertEqual(self.console.view("ask")["questions"], QS["questions"])

    def test_an_answer_runs_the_answer_command_with_the_words_on_stdin(self):
        v = self.console.answer("ask", "q-001", {"answer": "About 40 people.", "state": "answered"})
        self.assertEqual((v["questions"][0]["state"], v["questions"][0]["answer"]), ("answered", "About 40 people."))
        v = self.console.answer("ask", "q-001", {"answer": "", "state": "deferred"})
        self.assertEqual(v["questions"][0]["state"], "deferred")

    def test_refusals_name_why(self):
        cases = [(("ask", "q-001", {"answer": "  "}), 400, "write an answer first, or choose Not now"),
                 (("ask", "q-001", {"answer": "x", "state": "filed"}), 400, 'an answer is {"answer": text'),
                 (("ask", "../etc", {"answer": "x"}), 400, "is not a question id"),
                 (("pipeline", "q-001", {"answer": "x"}), 404, "is not a questions view"),
                 (("ask", "q-999", {"answer": "x"}), 502, "the answer was not saved: no question q-999")]
        for args, status, why in cases:
            with self.subTest(why=why), self.assertRaises(console.ConsoleError) as e:
                self.console.answer(*args)
            self.assertEqual(e.exception.status, status)
            self.assertIn(why, str(e.exception))

    def test_no_answer_is_written_while_a_run_holds_the_workspace(self):
        run = self.console.start("slow")
        with self.assertRaises(console.ConsoleError) as e:
            self.console.answer("ask", "q-001", {"answer": "x"})
        self.assertEqual(e.exception.status, 409)
        self.wait(run["id"])


class Actions(Fixture):
    def test_a_tool_action_runs_the_crew_command_in_the_workspace_and_keeps_its_output(self):
        run = self.console.start("rebuild")
        self.assertTrue(run["running"])
        done = self.wait(run["id"])
        self.assertEqual((done["code"], done["lines"]), (0, ["one", "two"]))
        self.assertEqual((self.ws / "state" / "out.md").read_text(), "rebuilt\n")
        self.assertEqual(self.console.run_state(run["id"], since=1)["lines"], ["two"])

    def test_one_run_at_a_time_in_a_workspace(self):
        first = self.console.start("slow")
        with self.assertRaises(console.ConsoleError) as e:
            self.console.start("rebuild")
        self.assertEqual((e.exception.status, str(e.exception)), (409, "`slow` is running in this workspace; wait for it to end"))
        self.wait(first["id"])
        self.wait(self.console.start("rebuild")["id"])

    def test_field_values_reach_the_command_on_stdin_and_nowhere_else(self):
        secret = "abcd-efgh-ijkl-mnop"
        run = self.console.start("connect", {"address": "pat@example.com", "password": secret})
        self.assertNotIn(secret, json.dumps(run))
        done = self.wait(run["id"])
        self.assertEqual((done["code"], done["lines"]), (0, ["connected"]))
        self.assertEqual(json.loads((self.ws / "connected.json").read_text()),
                         {"address": "pat@example.com", "password": secret, "note": ""})
        self.assertNotIn(secret, json.dumps({k: v for k, v in self.console.runs[run["id"]].items()}))
        described = next(a for a in self.console.describe()["actions"] if a["id"] == "connect")
        self.assertEqual([(f["id"], f["kind"], f["required"]) for f in described["fields"]],
                         [("address", "text", True), ("password", "secret", True), ("note", "text", False)])

    def test_an_action_says_what_it_set_up_and_undo_takes_it_back(self):
        self.assertEqual(self.console.action_status("connect"), {"set": False, "summary": ""})
        self.wait(self.console.start("connect", {"address": "pat@example.com", "password": "p"})["id"])
        self.assertEqual(self.console.action_status("connect"), {"set": True, "summary": "Connected"})
        run = self.console.start("connect", undo=True)
        self.assertEqual(run["action"], "connect:undo")
        self.assertEqual(self.wait(run["id"])["lines"], ["disconnected"])
        self.assertFalse(self.console.action_status("connect")["set"])
        with self.assertRaises(console.ConsoleError):
            self.console.start("rebuild", undo=True)
        with self.assertRaises(console.ConsoleError):
            self.console.action_status("rebuild")
        self.assertIn("action:connect", self.console.watched())

    def test_field_values_are_checked_before_anything_runs(self):
        for values, why in (({"address": "a"}, "App password: this needs an answer"),
                            ({"address": "a", "password": "p", "extra": "x"}, "`connect` takes address, note, password, each as text"),
                            ({"address": "a", "password": 4}, "`connect` takes address, note, password, each as text")):
            with self.subTest(values=values), self.assertRaises(console.ConsoleError) as e:
                self.console.start("connect", values)
            self.assertEqual(str(e.exception), why)
        self.assertEqual(self.console.runs, {})

    def test_headless_actions_are_declared_but_not_run_yet(self):
        with self.assertRaises(console.ConsoleError) as e:
            self.console.start("inbox")
        self.assertEqual(e.exception.status, 501)

    def test_a_command_that_does_not_start_ends_the_run_and_frees_the_workspace(self):
        broken = console.Console(UI, PATHS, self.ws, [str(self.tmp / "no-such-crew")], token="tok")
        done = None
        run = broken.start("rebuild")
        end = time.time() + 5
        while time.time() < end and (done := broken.run_state(run["id"]))["running"]:
            time.sleep(0.02)
        self.assertEqual(done["code"], 127)
        self.assertTrue(done["lines"][0].startswith("did not start"))
        broken.start("rebuild")  # not refused as busy


class Http(Fixture):
    def setUp(self):
        super().setUp()
        self.server = console.serve(self.console)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.putrequest(method, path, skip_host=True)
        c.putheader("Host", host or f"127.0.0.1:{self.port}")
        for k, v in (headers or {}).items():
            c.putheader(k, v)
        c.putheader("Content-Length", "0")
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body, r

    def test_the_page_loads_on_loopback_and_carries_a_content_security_policy(self):
        status, body, r = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"<title>Console</title>", body)
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))

    def test_the_api_answers_only_its_token(self):
        self.assertEqual(self.request("GET", "/api/w/main/ui")[0], 403)
        self.assertEqual(self.request("GET", "/api/w/main/ui", {"X-Crewkit-Token": "wrong"})[0], 403)
        status, body, _ = self.request("GET", "/api/w/main/ui", {"X-Crewkit-Token": "tok"})
        self.assertEqual((status, json.loads(body)["title"]), (200, "Demo"))
        self.assertEqual(self.request("GET", "/api/w/main/ui?t=tok")[0], 200)

    def test_a_host_that_is_not_loopback_is_refused_even_with_the_token(self):
        self.assertEqual(self.request("GET", "/api/w/main/ui", {"X-Crewkit-Token": "tok"}, host="evil.example:80")[0], 403)
        self.assertEqual(self.request("GET", "/", host="evil.example")[0], 403)
        self.assertEqual(self.request("GET", "/api/w/main/ui", {"X-Crewkit-Token": "tok"}, host=f"localhost:{self.port}")[0], 200)

    def test_an_action_needs_the_token_in_a_header_not_the_url(self):
        self.assertEqual(self.request("POST", "/api/w/main/action/rebuild?t=tok")[0], 403)
        status, body, _ = self.request("POST", "/api/w/main/action/rebuild", {"X-Crewkit-Token": "tok"})
        self.assertEqual(status, 202)
        self.wait(json.loads(body)["id"])
        status, body, _ = self.request("POST", "/api/w/main/action/inbox", {"X-Crewkit-Token": "tok"})
        self.assertEqual(status, 501)
        self.assertIn("headless", json.loads(body)["error"])

    def test_an_answer_is_posted_as_json_with_the_token_in_a_header(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        body = json.dumps({"answer": "About 40 people.", "state": "answered"})
        c.request("POST", "/api/w/main/answer/ask/q-001", body, {"X-Crewkit-Token": "tok", "Content-Type": "application/json"})
        r = c.getresponse()
        self.assertEqual((r.status, json.loads(r.read())["questions"][0]["state"]), (200, "answered"))
        c.request("POST", "/api/w/main/answer/ask/q-001", "not json", {"X-Crewkit-Token": "tok"})
        r = c.getresponse()
        self.assertEqual((r.status, json.loads(r.read())), (400, {"error": "the request body is not JSON"}))
        c.close()

    def test_the_workspace_list_and_an_unknown_one(self):
        status, body, _ = self.request("GET", "/api/workspaces", {"X-Crewkit-Token": "tok"})
        self.assertEqual((status, [w["slug"] for w in json.loads(body)]), (200, ["main"]))
        self.assertEqual(self.request("GET", "/api/w/other/ui", {"X-Crewkit-Token": "tok"})[0], 404)
        self.assertEqual(self.request("GET", "/api/ui", {"X-Crewkit-Token": "tok"})[0], 404)

    def test_errors_come_back_as_json_with_their_status(self):
        status, body, _ = self.request("GET", "/api/w/main/view/broken", {"X-Crewkit-Token": "tok"})
        self.assertEqual((status, json.loads(body)), (502, {"error": "provider `broken` exited 3: boom"}))
        self.assertEqual(self.request("GET", "/api/w/main/nope", {"X-Crewkit-Token": "tok"})[0], 404)

    def test_the_event_stream_names_a_view_whose_file_changed(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/api/w/main/events?t=tok")
        r = c.getresponse()
        self.assertEqual(r.getheader("Content-Type"), "text/event-stream")
        self.assertEqual(r.fp.readline(), b": open\n")
        r.fp.readline()
        time.sleep(0.2)
        (self.ws / "state" / "state.md").write_text("# State\n\nBusy.\n")
        lines = [r.fp.readline() for _ in range(2)]
        self.assertEqual(lines, [b"event: changed\n", b'data: ["state"]\n'])
        c.close()


class Ports(Fixture):
    def test_the_default_is_3000_and_a_taken_port_moves_to_the_next(self):
        servers = []
        try:
            first = console.bind(self.console, None)
            servers.append(first)
            if first.server_address[1] != console.PORT:
                self.skipTest(f"port {console.PORT} is in use on this machine")
            second = console.bind(self.console, None)
            servers.append(second)
            self.assertEqual(second.server_address[1], console.PORT + 1)
            with self.assertRaises(OSError):
                console.bind(self.console, console.PORT)  # a port asked for by name is that port or nothing
        finally:
            for s in servers:
                s.server_close()

    def test_when_every_port_is_taken_it_says_so(self):
        with mock.patch.object(console, "serve", side_effect=OSError("in use")):
            with self.assertRaises(console.ConsoleError) as e:
                console.bind(self.console, None)
        self.assertEqual(str(e.exception), "ports 3000 to 3019 are all taken; pass --port")


class Registry(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.path = self.tmp / "console.yaml"
        patcher = mock.patch.dict("os.environ", {console.REGISTRY_ENV: str(self.path)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_workspace_is_one_entry_however_often_it_is_added_and_names_make_unique_slugs(self):
        data = console.read_registry()
        console.register(data, "Pat", "employmentcrew", self.tmp, "employmentcrew", self.tmp / "a")
        console.register(data, "Pat", "employmentcrew", self.tmp, "employmentcrew", self.tmp / "b")
        console.register(data, "Pat Doe", "employmentcrew", self.tmp, "employmentcrew", self.tmp / "a")
        self.assertEqual([w["name"] for w in data["workspaces"]], ["Pat Doe", "Pat"])
        console.register(data, "", "developercrew", self.tmp, "developercrew", self.tmp / "c")
        self.assertEqual(console.slugs(data), ["pat-doe", "pat", "c"])

    def test_the_file_is_the_owners_alone_and_keeps_its_token(self):
        data = console.read_registry()
        token = console.token_of(data)
        console.write_registry(data)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(console.token_of(console.read_registry()), token)

    def test_a_workspace_that_cannot_load_stays_listed_with_why(self):
        data = {"workspaces": [{"name": "Gone", "crew": "nocrew", "root": str(self.tmp / "nowhere"), "ws": str(self.tmp)}]}
        hub = console.hub_of(data)
        self.assertEqual([(w["slug"], bool(w["error"])) for w in hub.describe()], [("gone", True)])
        with self.assertRaises(console.ConsoleError) as e:
            hub.get("gone")
        self.assertEqual(e.exception.status, 503)


class Main(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        patcher = mock.patch.dict("os.environ", {console.REGISTRY_ENV: str(Path(d.name) / "console.yaml")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def crew(self, tmp: Path, ui: dict | None) -> Path:
        root = tmp / "democrew"
        cfg = root / "src" / "democrew" / "config"
        cfg.mkdir(parents=True)
        (root / "pyproject.toml").write_text('[project]\nname = "democrew"\n\n[tool.crewkit]\nname = "democrew"\nskills = ["demo"]\n\n'
                                         '[tool.crewkit.flows]\ntools = "src/democrew/config/tools.yaml"\ncrew = "src/democrew/config/crew.yaml"\n'
                                         'path = "skills/demo/flows/{flow}.md"\n')
        (cfg / "crew.yaml").write_text("roles: {}\n")
        (cfg / "layout.yaml").write_text(yaml.safe_dump({"paths": PATHS}))
        if ui is not None:
            (cfg / "ui.yaml").write_text(yaml.safe_dump(ui))
        return root

    def main(self, *argv, root, runner=("python",)):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = console.main(list(argv), root=root, prog="democrew", runner=list(runner))
        return code, out.getvalue(), err.getvalue()

    def test_check_finds_the_workspace_from_inside_it(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            root = self.crew(tmp, UI)
            (tmp / "ws" / "state").mkdir(parents=True)
            (tmp / "ws" / "facts.yaml").write_text("x: 1\n")
            code, out, err = self.main("--check", "--ws", str(tmp / "ws" / "state"), root=root)
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(out, f"console: 6 views, 4 actions over {(tmp / 'ws').resolve()}\n")
            code, _, err = self.main("--check", "--ws", str(tmp), root=root)
            self.assertEqual(code, 1)
            self.assertIn("no workspace at or above", err)

    def test_a_crew_without_ui_yaml_or_with_a_broken_one_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            code, _, err = self.main("--check", root=self.crew(Path(d), None))
            self.assertEqual(code, 1)
            self.assertIn("declares no console (config/ui.yaml)", err)
        with tempfile.TemporaryDirectory() as d:
            code, _, err = self.main("--check", root=self.crew(Path(d), {**UI, "views": [{"id": "v", "kind": "chart"}]}))
            self.assertEqual(code, 1)
            self.assertIn("views.v.kind: `chart` is not one of", err)

    def test_add_list_and_remove_change_the_list_and_never_the_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            root = self.crew(tmp, UI)
            (tmp / "ws").mkdir()
            (tmp / "ws" / "facts.yaml").write_text("x: 1\n")
            code, out, _ = self.main("add", "--ws", str(tmp / "ws"), "--name", "Pat", root=root)
            self.assertEqual((code, out), (0, f"console: Pat ({(tmp / 'ws').resolve()}) is on the list; `crewkit console` serves it\n"))
            code, out, _ = self.main("list", root=root)
            self.assertTrue(out.startswith(f"pat: Pat (democrew) {(tmp / 'ws').resolve()}\n1 workspace(s) in "))
            self.assertEqual(self.main("remove", "nobody", root=root)[0], 1)
            self.assertEqual(self.main("remove", "pat", root=root)[0], 0)
            self.assertEqual(console.read_registry()["workspaces"], [])
            self.assertTrue((tmp / "ws" / "facts.yaml").is_file())

    def test_check_registers_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            root = self.crew(tmp, UI)
            (tmp / "facts.yaml").write_text("x: 1\n")
            self.assertEqual(self.main("--check", "--ws", str(tmp), root=root)[0], 0)
            self.assertFalse(console.registry_path().exists())

    def test_crewkit_console_with_an_empty_list_says_how_to_add_one(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(console.main_all([]), 1)
        self.assertIn("no workspaces yet; run `<crew> console --ws <folder>`", err.getvalue())

    def test_a_crew_console_script_routes_the_console_word_with_its_root(self):
        with mock.patch("crewkit.console.main", return_value=5) as main:
            self.assertEqual(app.main("democrew", Path("/crew"), {}, ["console", "--open"]), 5)
        main.assert_called_once_with(["--open"], root=Path("/crew"), prog="democrew")


if __name__ == "__main__":
    unittest.main()
