"""crewkit.hooks.survey: a reply that leaves the owner a call in prose, with no AskUserQuestion in the turn, is blocked
once. Rows take the shape of tests/fixtures/wake/probe.jsonl; every reply here is written for the test."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from crewkit.hooks import survey

SID = "00000000-0000-4000-8000-00000000c0de"

# The incident's shape: a report that ends on a decision heading and an offer.
INCIDENT = """Gates pass on the branch: 412 tests, ruff and mypy clean.

**Decision for you:** the guard could also refuse prose decisions in subagent reports. That changes every crew's
SubagentStop gate. Say if you want that crewkit change."""

POSITIVE = {
    "decision for you": INCIDENT,
    "owner call:": "Built and gated.\n\n**Owner call:** keep the old flag for one release, or drop it now.\n\nNext I tag.",
    "your call": "Both designs pass the framing review. Your call: the smaller diff or the one that keeps the record.",
    "your call, trailing": "The soak shows no leak at either setting, so the default is your call.",
    "options list": "The pin is two releases behind.\n\nOptions:\n- bump to 0.60.1 now\n- wait for 0.61\n\nI hold.",
    "want me to": "The worktree is clean and the branch is rebased.\n\nWant me to open the pull request?",
    "do you want": "Three issues are drafted.\n\nDo you want them filed as one or kept separate.",
    "should I": "The fixture regenerates cleanly.\n\nShould I regenerate the other two as well?",
    "say if": "The release notes are drafted in notes.md. Say whether the announcement goes out today.",
    "let me know": "The lane is parked on disk space. Let me know which build output I can delete.",
    "which do you prefer": "Two names fit the module: survey or askguard. Which would you rather keep.",
    "question to the reader": "The run took 41 minutes against 38 on base.\n\nIs that within what you will accept?",
}

NEGATIVE = {
    "a plain report": "Gates pass: 412 tests, ruff and mypy clean. The branch is survey-guard at 1a2b3c4.",
    "a question in a code block": "The installer prompts as below and the flag answers it.\n\n```\nDo you want to "
                                  "continue? [y/N]\n```\n\nThe flag is in the docs.",
    "a quoted question": "> Should I keep the old flag?\n\nThe subagent asked that; the record already answers no.",
    "a question in quotation marks": 'The prompt reads "Which option do you prefer?" and is gone in this release.',
    "inline code": "The test is named `test_should_i_retry_which_do_you_prefer` and passes.",
    "a dated owner's decision": "Per the owner's decision of 2026-10-05, no fix goes upstream. The issue is filed.",
    "your call to a function": "Your call to `install()` returned 2 because the clone is dirty; it is clean now.",
    "a rhetorical question answered": "Why did it fail? The lock was stale. It passes after `uv lock`.",
    "calls for you in prose": "The plan answers their calls for you to show up on camera, which is out of scope.",
    "until you say so": "Live workspaces stay untouched until you say so. The branch is ready.",
    "tell me in narrative": "The check runs hourly. It will also tell me whether the API key changed.",
    "which in narrative": "The janitor matched a build, which writes to a folder I want gone. It is narrowed now.",
    "an offer mid-report": "Do you want the long form? It is in report.md.\n\nAll gates pass and the branch is ready.",
}


def row(kind: str, content) -> dict:
    return {"type": kind, "timestamp": "2026-12-10T10:00:00.000Z", "message": {"role": kind, "content": content}}


def reply(text: str) -> dict:
    return row("assistant", [{"type": "text", "text": text}])


def tool_use(name: str, tid: str) -> dict:
    return row("assistant", [{"type": "tool_use", "id": tid, "name": name, "input": {}}])


def result(tid: str) -> dict:
    return row("user", [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}])


class Signals(unittest.TestCase):
    def test_each_signal_fires_on_a_reply_that_leaves_a_call(self):
        for name, text in POSITIVE.items():
            with self.subTest(name):
                self.assertIsNotNone(survey.signal_of(text))

    def test_no_signal_fires_on_a_reply_that_leaves_none(self):
        for name, text in NEGATIVE.items():
            with self.subTest(name):
                self.assertIsNone(survey.signal_of(text))

    def test_every_pattern_has_a_positive_case_named_for_it(self):
        named = {*survey.ANYWHERE, *survey.LAST, "question to the reader"}
        self.assertEqual(named - {k.split(",")[0] for k in POSITIVE}, set())
        for name in named:
            with self.subTest(name):
                self.assertEqual(survey.signal_of(POSITIVE[name]), name)


class Hook(unittest.TestCase):
    def setUp(self):
        self.d = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.t = self.d / f"{SID}.jsonl"

    def write(self, *rows: dict) -> None:
        self.t.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def event(self, **kw) -> str:
        return json.dumps({"hook_event_name": "Stop", "session_id": SID, "transcript_path": str(self.t),
                           "cwd": str(self.d), "stop_hook_active": False} | kw)

    def test_the_incident_turn_is_blocked_with_the_rule_and_the_tool(self):
        self.write(row("user", "carry the issue to a filed issue"), tool_use("Bash", "t1"), result("t1"), reply(INCIDENT))
        out = json.loads(survey.stop(self.event()) or "{}")
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("AskUserQuestion", out["reason"])
        self.assertIn("(Recommended)", out["reason"])

    def test_the_last_assistant_message_is_read_before_the_transcript(self):
        self.write(row("user", "go"), reply("Done."))
        self.assertIsNotNone(survey.stop(self.event(last_assistant_message=INCIDENT)))
        self.write(row("user", "go"), reply(INCIDENT))
        self.assertIsNone(survey.stop(self.event(last_assistant_message="Done.")))

    def test_an_ask_anywhere_in_the_turn_lets_it_end(self):
        self.write(row("user", "go"), tool_use("AskUserQuestion", "q1"), result("q1"), reply(INCIDENT))
        self.assertIsNone(survey.stop(self.event()))

    def test_an_ask_in_an_earlier_turn_does_not_count(self):
        self.write(row("user", "go"), tool_use("AskUserQuestion", "q1"), result("q1"), reply("Noted."),
                   row("user", "<task-notification><status>completed</status></task-notification>"), reply(INCIDENT))
        self.assertIsNotNone(survey.stop(self.event()))

    def test_the_hooks_own_feedback_does_not_start_a_turn(self):
        self.write(row("user", "go"), tool_use("AskUserQuestion", "q1"), result("q1"),
                   row("user", "Stop hook feedback:\nsomething"), reply(INCIDENT))
        self.assertIsNone(survey.stop(self.event()))

    def test_it_blocks_at_most_once(self):
        self.write(row("user", "go"), reply(INCIDENT))
        self.assertIsNone(survey.stop(self.event(stop_hook_active=True)))

    def test_a_subagent_stop_is_never_read(self):
        self.write(row("user", "go"), reply(INCIDENT.replace("for you", "for the Lead")))
        self.assertIsNone(survey.stop(self.event(hook_event_name="SubagentStop")))

    def test_with_a_marker_it_speaks_only_inside_the_workspace(self):
        self.write(row("user", "go"), reply(INCIDENT))
        self.assertIsNone(survey.stop(self.event(), markers=("state/workspace.yaml",)))
        (self.d / "state").mkdir()
        (self.d / "state" / "workspace.yaml").write_text("{}\n", encoding="utf-8")
        self.assertIsNotNone(survey.stop(self.event(), markers=("state/workspace.yaml",)))

    def test_run_as_claude_code_runs_it(self):
        self.write(row("user", "go"), reply(INCIDENT))
        cmd = [sys.executable, "-I", "-m", "crewkit.hooks.survey", "stop"]
        r = subprocess.run(cmd, input=self.event(), capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((r.returncode, json.loads(r.stdout)["decision"]), (0, "block"))
        r = subprocess.run(cmd, input="not json", capture_output=True, text=True, timeout=30, check=False)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_a_bad_command_line_is_refused(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(survey.main(["stop", "--workspace", "/abs"]), 2)
            self.assertEqual(survey.main(["go"]), 2)


if __name__ == "__main__":
    unittest.main()
