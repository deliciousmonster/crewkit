# `<crew> usage --keys|--ticket|--line` (crewkit.hooks.usage through a crew's command) on a synthetic transcript folder: tokens and price per ticket, one ticket's line, the
# cycle's line, and a session started in the repository found from its agents/.
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crewkit import app
from crewkit.hooks import usage as ck

ROOT = Path(__file__).resolve().parents[1] / "examples" / "examplecrew"
cli = None


def invoke(_cli, *args):
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        args = [str(a) for a in args]
        keys = [] if {"--line", "--ticket", "--key", "--since"} & set(args) else ["--keys"]  # examplecrew's default is the last turn
        code = app.run("examplecrew", "usage", "crewkit.hooks.usage", [*args, *keys], root=ROOT)
    return code, out.getvalue().splitlines()

MODEL = "claude-sonnet-4-6"  # $3 in, $15 out per million


def call(mid, inp, out):
    return {"type": "assistant", "message": {"id": mid, "model": MODEL, "content": [{"type": "text", "text": "x"}],
                                             "usage": {"input_tokens": inp, "output_tokens": out}}}


def spawn(tool_id):
    return {"type": "assistant", "message": {"id": f"m-{tool_id}", "model": MODEL,
                                             "content": [{"type": "tool_use", "id": tool_id, "name": "Agent", "input": {}}],
                                             "usage": {"input_tokens": 1000, "output_tokens": 0}}}


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


class Usage(unittest.TestCase):
    def setUp(self):
        self.home = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.home)
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.repo = self.home / "repo"
        (self.repo / "agents/state").mkdir(parents=True)
        pdir = ck.project_dir(self.repo)
        session = pdir / "s1.jsonl"
        write(session, [{"type": "user", "message": {"content": "/example"}},
                        spawn("t1"), spawn("t2"), spawn("t3"),
                        # one API call written as two rows, counted once
                        call("lead-1", 2000, 100), call("lead-1", 2000, 100)])
        agents = [("a1", "t1", "Build: ABC-1", 10_000, 1_000), ("a2", "t2", "Review: ABC-1", 5_000, 500),
                  ("a3", "t3", "Scout: ABC-22", 20_000, 0)]
        for aid, tool, label, inp, out in agents:
            base = session.with_suffix("") / "subagents" / f"agent-{aid}"
            write(base.with_suffix(".jsonl"), [call(f"{aid}-1", inp, out)])
            base.with_suffix(".meta.json").write_text(json.dumps({"toolUseId": tool, "description": label,
                                                                  "agentType": "developer-scout"}))

    def test_a_ticket_row_totals_every_agent_labelled_with_its_key(self):
        code, out = invoke(cli, "--dir", self.repo, "--json")
        self.assertEqual(code, 0, out)
        data = json.loads("\n".join(out))
        self.assertEqual(data["tickets"]["ABC-1"], {"tokens": 16_500, "usd": 0.0675, "nanos": 67_500_000, "agents": 2, "unpriced": 0})
        self.assertEqual(data["tickets"]["ABC-22"]["tokens"], 20_000)
        self.assertEqual(data["total"], {"tokens": 36_500, "nanos": 127_500_000, "usd": 0.1275, "agents": 3})
        self.assertEqual(data["all"]["tokens"], 36_500 + 3_000 + 2_100)

    def test_the_table_has_a_row_per_ticket_and_a_total(self):
        code, out = invoke(cli, "--dir", self.repo)
        self.assertEqual(code, 0, out)
        self.assertIn("| ABC-1 | 2 | 16.5k | $0.07 |", out)
        self.assertIn("| ABC-22 | 1 | 20.0k | $0.06 |", out)
        self.assertIn("| Total | 3 | 36.5k | $0.13 |", out)

    def test_a_closed_ticket_gets_its_own_line(self):
        self.assertEqual(invoke(cli, "--dir", self.repo, "--ticket", "ABC-22")[1],
                         ["ABC-22: 20.0k tokens · API price: $0.06"])
        self.assertEqual(invoke(cli, "--dir", self.repo, "--ticket", "ABC-9")[1],
                         ["ABC-9: 0.0k tokens · API price: $0.00"])

    def test_the_cycle_line_is_found_from_the_workspace_folder(self):
        code, out = invoke(cli, "--dir", self.repo / "agents/state", "--line")
        self.assertEqual(code, 0, out)
        self.assertEqual(out, ["Tokens this cycle: 41.6k · API price: $0.14"])

    def test_c3_session_names_an_older_session_over_the_newest(self):
        older = ck.project_dir(self.repo) / "s0.jsonl"
        write(older, [{"type": "user", "message": {"content": "/example"}}, call("old-1", 1_000_000, 0)])
        os.utime(older, (1, 1))
        self.assertEqual(invoke(cli, "--dir", self.repo, "--line")[1], ["Tokens this cycle: 41.6k · API price: $0.14"])
        code, out = invoke(cli, "--dir", self.repo, "--line", "--session", "s0")
        self.assertEqual((code, out), (0, ["Tokens this cycle: 1,000.0k · API price: $3.00"]))
        self.assertNotEqual(invoke(cli, "--dir", self.repo, "--line", "--session", "../s0")[0], 0)

    def test_key_narrows_the_tickets_to_one_team(self):
        _code, out = invoke(cli, "--dir", self.repo, "--key", r"ABC-\d{2}\b", "--json")
        self.assertEqual(list(json.loads("\n".join(out))["tickets"]), ["ABC-22"])

    def test_since_leaves_out_older_sessions(self):
        _code, out = invoke(cli, "--dir", self.repo, "--since", "2999-01-01", "--json")
        self.assertEqual(json.loads("\n".join(out))["tickets"], {})


if __name__ == "__main__":
    unittest.main()
