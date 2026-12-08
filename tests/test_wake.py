"""crewkit.hooks.wake on rows cut from real transcripts (tests/fixtures/wake/README.md says what was replaced)."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

from crewkit.hooks import wake

FIX = Path(__file__).resolve().parent / "fixtures" / "wake"
SESSION = "2368d77c-9699-497c-939a-d9d343cfbfb8"
AGENT = "ad422ef9654ab01c4"
OUTPUT_PATH = "/tmp/claude/project/2368d77c-9699-497c-939a-d9d343cfbfb8/tasks/bimm4xtq4.output"


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()


RESUMED = at("2026-11-30T15:41:00")  # the minute the Lead finally resumed the incident agent


def lines(name):
    return (FIX / name).read_text(encoding="utf-8").splitlines(keepends=True)


def armed(transcript, now):
    """The id of the last wake cron scheduled and not since deleted or expired, or None."""
    live = wake._live(wake._Scan(transcript).crons, now)
    return live[-1] if live else None


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.d, True)

    def transcript(self, *parts, session=SESSION):
        """A session's transcript from fixture files or (file, how many rows) pairs, with the incident's subagent."""
        path = self.d / ".claude" / "projects" / "project" / f"{session}.jsonl"
        shutil.copytree(FIX / "incident-lead", path.with_suffix(""), dirs_exist_ok=True)
        text = ""
        for part in parts:
            name, n = part if isinstance(part, tuple) else (part, None)
            rows = lines(name)
            text += "".join([rows[i] for i in n] if isinstance(n, list) else rows[:n])
        path.write_text(text, encoding="utf-8")
        return path

    def stop(self, path, now, active=False, session=SESSION):
        ev = {"hook_event_name": "Stop", "session_id": session, "transcript_path": str(path), "stop_hook_active": active}
        out = wake.stop(json.dumps(ev), "developer", now=now)
        return json.loads(out) if out else None

    def ids(self, path):
        return {r["id"]: r for r in wake.rows(path)}


class Stop(Case):
    def test_the_incident_lead_is_blocked_and_told_the_exact_cron(self):
        out = self.stop(self.transcript("incident-lead.jsonl"), RESUMED)
        self.assertEqual(out["decision"], "block")
        self.assertEqual(out["reason"], (
            "1 in flight (Docker: load runs, agent, 5h50m) and nothing will wake you: CronCreate cron "
            f"'4,19,34,49 * * * *', prompt 'developer wake check --session {SESSION}', then end the turn."))

    def test_an_interim_notification_keeps_the_agent_in_flight_and_a_final_one_ends_it(self):
        self.assertEqual(list(self.ids(self.transcript("incident-lead.jsonl"))), [AGENT])
        self.assertEqual(self.ids(self.transcript("incident-lead.jsonl", "resume.jsonl")), {})
        self.assertIsNone(self.stop(self.transcript("incident-lead.jsonl", "resume.jsonl"), RESUMED + 60))

    def test_a_cron_that_is_not_a_wake_does_not_count(self):
        self.assertEqual(self.stop(self.transcript("status-cron.jsonl", "incident-lead.jsonl"), RESUMED)["decision"],
                         "block")

    def test_a_live_cron_that_is_not_a_wake_is_never_named_for_deletion(self):
        path = self.transcript("status-cron.jsonl")
        self.assertIsNone(armed(path, at("2026-11-01T00:00:00")))
        self.assertIsNone(self.stop(path, at("2026-11-01T00:00:00")))

    def test_a_live_wake_cron_silences_the_hook(self):
        path = self.transcript("incident-lead.jsonl", "wake-cron.jsonl")
        self.assertIsNone(self.stop(path, at("2026-11-30T16:00:00")))
        self.assertEqual(armed(path, at("2026-11-30T16:00:00")), "3a983099")

    def test_stop_hook_active_is_silent_as_the_probe_recorded_it(self):
        probe = [json.loads(x) for x in lines("probe-stops.jsonl")]
        self.assertEqual([e["stop_hook_active"] for e in probe], [False, True])
        path = self.transcript("incident-lead.jsonl")
        self.assertIsNotNone(self.stop(path, RESUMED, active=probe[0]["stop_hook_active"]))
        self.assertIsNone(self.stop(path, RESUMED, active=probe[1]["stop_hook_active"]))
        self.assertIsNone(self.stop(self.transcript("probe.jsonl"), RESUMED))

    def test_nothing_in_flight_with_a_wake_cron_names_the_cron_delete(self):
        self.assertEqual(self.stop(self.transcript("wake-cron.jsonl"), at("2026-11-30T16:00:00")),
                         {"systemMessage": "nothing in flight: CronDelete 3a983099"})

    def test_a_deleted_wake_cron_is_gone(self):
        path = self.transcript("wake-cron-deleted.jsonl", session="bf3b94fb-6ca6-4983-9fad-db5eacd982c7")
        now = at("2026-11-12T23:40:00")
        self.assertIsNone(armed(path, now))
        self.assertIsNone(self.stop(path, now, session="bf3b94fb-6ca6-4983-9fad-db5eacd982c7"))

    def test_a_wake_cron_lapses_when_claude_code_expires_it(self):
        path = self.transcript(("wake-cron-deleted.jsonl", 2), session="bf3b94fb-6ca6-4983-9fad-db5eacd982c7")
        self.assertEqual(armed(path, at("2026-11-19T20:00:00")), "7a8b2238")
        self.assertIsNone(armed(path, at("2026-11-19T21:00:00")))  # created 11-12 20:54, 7 days

    def test_claude_code_exiting_ends_its_session_crons_and_its_tasks(self):
        path = self.transcript("incident-lead.jsonl", "wake-cron.jsonl", "exit.jsonl")
        now = at("2026-11-30T16:00:00")
        self.assertEqual(self.ids(path), {})
        self.assertIsNone(armed(path, now))
        self.assertIsNone(self.stop(path, now))
        resumed = self.transcript("wake-cron.jsonl", "exit.jsonl", "incident-lead.jsonl")
        self.assertEqual(self.stop(resumed, now)["decision"], "block")

    def test_a_durable_cron_outlives_the_process(self):
        path = self.transcript("wake-cron.jsonl", "exit.jsonl")
        path.write_text(path.read_text(encoding="utf-8").replace('"durable": false', '"durable": true'), encoding="utf-8")
        self.assertEqual(armed(path, at("2026-11-30T16:00:00")), "3a983099")

    def test_a_one_shot_wake_cron_is_spent_once_it_fires(self):
        path = self.transcript(("wake-cron-deleted.jsonl", 2), "cron-fire.jsonl",
                               session="bf3b94fb-6ca6-4983-9fad-db5eacd982c7")
        text = path.read_text(encoding="utf-8")
        now = at("2026-11-13T00:00:00")
        self.assertEqual(armed(path, now), "7a8b2238")
        path.write_text(text.replace('"recurring": true, "durable"', '"recurring": false, "durable"').replace("89f02c5f", "7a8b2238"),
                        encoding="utf-8")
        self.assertIsNone(armed(path, now))

    def test_a_wake_cron_for_another_session_does_not_arm_this_one(self):
        path = self.transcript("wake-cron.jsonl", session="bf3b94fb-6ca6-4983-9fad-db5eacd982c7")
        self.assertIsNone(armed(path, at("2026-11-30T16:00:00")))

    def test_the_reason_cuts_long_labels_and_lists_at_most_five_tasks(self):
        launch = json.loads(lines("killed.jsonl")[1])
        rows = []
        for n in range(91):
            launch["toolUseResult"] = dict(launch["toolUseResult"], agentId=f"a{n:016x}", description="x" * 300)
            rows.append(json.dumps(launch) + "\n")
        path = self.transcript()
        path.write_text("".join(rows), encoding="utf-8")
        reason = self.stop(path, at("2026-12-27T21:15:58"))["reason"]
        self.assertTrue(reason.startswith(f"91 in flight ({'x' * 57}..., agent, 27d22h; "), reason)
        self.assertIn("; and 86 more) and nothing will wake you", reason)
        self.assertLess(len(reason), 600)

    def test_a_bad_session_id_or_transcript_name_is_silent(self):
        path = self.transcript("incident-lead.jsonl")
        self.assertIsNone(self.stop(path, RESUMED, session="../../etc"))
        self.assertIsNone(self.stop(path.with_suffix(".txt"), RESUMED))


class TwoCrews(Case):
    """Two crews install a wake Stop hook into one settings file, so both run at every Stop of one session."""

    OTHER = "00000000-0000-4000-8000-00000000c0de"  # two-crews.jsonl's session; not a recorded id
    NOW = at("2026-11-30T16:00:00")
    HOOKS = (("developer", ("agents/state/state.md",)), ("acmecrew", ("facts/facts.yaml",)))

    def setUp(self):
        super().setUp()
        for marker in (self.d / "workspace/agents/state/state.md", self.d / "jobs/facts/facts.yaml"):
            marker.parent.mkdir(parents=True)
            marker.write_text("x", encoding="utf-8")

    def session(self, *parts, prompt=None):
        path = self.transcript(*parts, session=self.OTHER)
        text = path.read_text(encoding="utf-8").replace("/tmp/claude/project", str(self.d))
        if prompt:
            text = text.replace(f"acmecrew wake check --session {self.OTHER}", prompt)
        path.write_text(text, encoding="utf-8")
        return path

    def both(self, path, cwd=None, scoped=True):
        ev = {"hook_event_name": "Stop", "session_id": self.OTHER, "transcript_path": str(path),
              "stop_hook_active": False} | ({"cwd": str(cwd)} if cwd else {})
        outs = [wake.stop(json.dumps(ev), crew, now=self.NOW, markers=m if scoped else ()) for crew, m in self.HOOKS]
        return [json.loads(o) if o else None for o in outs]

    def test_in_one_crews_workspace_exactly_one_hook_blocks_naming_one_cron(self):
        dev, emp = self.both(self.session("incident-lead.jsonl", ("two-crews.jsonl", 1)))
        self.assertIsNone(emp)
        self.assertEqual(dev["decision"], "block")
        self.assertEqual(dev["reason"].count("CronCreate"), 1)
        self.assertIn(f"prompt 'developer wake check --session {self.OTHER}'", dev["reason"])
        self.assertNotIn("acmecrew", dev["reason"])

    def test_the_events_cwd_decides_over_the_transcripts(self):
        dev, emp = self.both(self.session("incident-lead.jsonl", ("two-crews.jsonl", 1)), cwd=self.d / "jobs")
        self.assertIsNone(dev)
        self.assertIn(f"prompt 'acmecrew wake check --session {self.OTHER}'", emp["reason"])

    def test_any_crews_wake_cron_for_the_session_silences_every_hook(self):
        path = self.session("incident-lead.jsonl", "two-crews.jsonl")
        self.assertEqual(self.both(path), [None, None])
        self.assertEqual(self.both(path, scoped=False), [None, None])
        self.assertEqual(armed(path, self.NOW), "3a983099")

    def test_a_cron_naming_the_session_and_wake_check_in_any_form_counts(self):
        path = self.session("incident-lead.jsonl", "two-crews.jsonl",
                            prompt=f"uv run python -I -m crewkit.hooks.wake check --session={self.OTHER} --json")
        self.assertEqual(self.both(path, scoped=False), [None, None])
        other = self.session("incident-lead.jsonl", "two-crews.jsonl", prompt=f"wake check --session {SESSION}")
        self.assertEqual([o["decision"] for o in self.both(other, scoped=False)], ["block", "block"])

    def test_a_scoped_hook_is_silent_where_the_cwd_is_unknown_or_outside_its_workspace(self):
        path = self.session("incident-lead.jsonl")
        self.assertEqual(self.both(path), [None, None])
        self.assertEqual(self.both(path, cwd=self.d), [None, None])
        self.assertEqual(self.both(path, cwd="workspace"), [None, None])
        self.assertEqual([o["decision"] for o in self.both(path, scoped=False)], ["block", "block"])

    def test_a_bad_workspace_flag_is_a_usage_error(self):
        for flags in (["--workspace", "/abs/state.md"], ["--workspace", "../state.md"], ["--workspace"],
                      ["--marker", "state.md"], ["--workspace", ""]):
            with contextlib.redirect_stderr(io.StringIO()), mock.patch("sys.stdin", io.StringIO("{}")), \
                    mock.patch.object(wake, "stop") as hook:
                self.assertEqual(wake.main(["stop", "developer", *flags]), 2, flags)
            hook.assert_not_called()
        with contextlib.redirect_stderr(io.StringIO()), mock.patch("sys.stdin", io.StringIO("{}")), \
                mock.patch.object(wake, "stop", return_value=None) as hook:
            self.assertEqual(wake.main(["stop", "developer", "--workspace", "a/b", "--workspace", "c"]), 0)
        hook.assert_called_once_with("{}", "developer", markers=("a/b", "c"))


class Rows(Case):
    def test_a_background_shell_takes_its_deadline_from_its_timeout_head(self):
        [row] = wake.rows(self.transcript(("shell.jsonl", 2)))
        started = at("2026-11-30T01:43:07.958")
        self.assertEqual((row["id"], row["kind"], row["started"], row["deadline"]),
                         ("bimm4xtq4", "shell", started, started + 7200))
        self.assertEqual(wake.flag(row, started + 7200 + 61, 1800), "overdue")
        self.assertEqual(wake.rows(self.transcript("shell.jsonl")), [])

    def test_a_killed_agent_queued_mid_turn_is_closed(self):
        self.assertEqual(list(self.ids(self.transcript(("killed.jsonl", 2)))), ["a22df4e756b1d0b60"])
        self.assertEqual(self.ids(self.transcript(("killed.jsonl", [0, 1, 4]))), {})

    def test_a_task_stop_closes_the_task_with_no_notification_after_it(self):
        self.assertEqual(list(self.ids(self.transcript(("stopped.jsonl", 2)))), ["wc4ufw0cy"])
        self.assertEqual(self.ids(self.transcript("stopped.jsonl")), {})
        self.assertEqual(self.ids(self.transcript(("killed.jsonl", 4))), {})

    def test_a_failed_task_stop_closes_nothing(self):
        path = self.transcript("stopped.jsonl")
        rows = path.read_text(encoding="utf-8").splitlines()
        failed = json.loads(rows[2])
        failed["message"]["content"][0]["is_error"] = True
        failed["toolUseResult"] = "Error: No task found with ID: wc4ufw0cy"
        path.write_text("\n".join([*rows[:2], json.dumps(failed)]) + "\n", encoding="utf-8")
        self.assertEqual(list(self.ids(path)), ["wc4ufw0cy"])

    def test_the_agents_own_report_never_makes_a_final_notification_interim(self):
        path = self.transcript("incident-lead.jsonl", "resume.jsonl")
        text = path.read_text(encoding="utf-8").replace(
            "<result><redacted></result>\\n<usage><subagent_tokens>89977",
            "<result>Its notifications say the agent is waiting on its own background work, which may be "
            "interim.</result>\\n<usage><subagent_tokens>89977")
        self.assertIn("which may be interim.</result>", text)
        path.write_text(text, encoding="utf-8")
        self.assertEqual(self.ids(path), {})

    def test_a_task_status_snapshot_is_not_final_since_an_agent_resumes_on_its_own(self):
        self.assertEqual(list(self.ids(self.transcript(("task-status.jsonl", 3)))), ["a207c83bd57b5fbe7"])
        self.assertEqual(self.ids(self.transcript("task-status.jsonl")), {})

    def test_a_monitor_is_neither_in_flight_nor_a_wake(self):
        path = self.transcript("monitor.jsonl")
        self.assertEqual(self.ids(path), {})
        self.assertIsNone(armed(path, at("2026-10-15T20:00:00")))

    def test_a_workflow_is_in_flight_until_it_completes(self):
        row = self.ids(self.transcript(("workflow.jsonl", 1)))["w4m3695e0"]
        self.assertEqual((row["kind"], row["label"]), ("workflow", "Design: background policy"))
        self.assertEqual(self.ids(self.transcript("workflow.jsonl")), {})

    def test_a_send_message_resume_reopens_the_agent(self):
        row = self.ids(self.transcript(("resume.jsonl", 2)))[AGENT]
        self.assertEqual((row["kind"], row["started"]), ("agent", at("2026-11-30T15:41:32.007")))


class Interim(Case):
    """An agent whose last notification was interim, closed once its own background work is done."""

    def settle(self, path, *, shell_done=True, finished=True):
        """The incident agent's own transcript, its shell closed or not, and a meta file written after it."""
        sub = path.with_suffix("") / "subagents" / f"agent-{AGENT}.jsonl"
        if shell_done:
            note = {"type": "user", "timestamp": "2026-11-30T10:30:00.000Z", "message": {"role": "user", "content": (
                "<task-notification>\n<task-id>bmr4u4qes</task-id>\n<status>completed</status>\n"
                "<summary>Background command completed (exit code 0)</summary>\n</task-notification>")}}
            sub.write_text(sub.read_text(encoding="utf-8") + json.dumps(note) + "\n", encoding="utf-8")
        meta = sub.with_suffix(".meta.json")
        meta.write_text(json.dumps({"agentType": "general-purpose", "finished": finished}), encoding="utf-8")
        then = time.time()
        os.utime(sub, (then - 1, then - 1))
        os.utime(meta, (then, then))
        return sub, meta

    def test_an_interim_agent_whose_own_shell_finished_is_closed(self):
        path = self.transcript("incident-lead.jsonl")
        self.settle(path)
        self.assertEqual(self.ids(path), {})
        self.assertIsNone(self.stop(path, RESUMED))

    def test_an_interim_agent_whose_own_shell_still_runs_stays_in_flight(self):
        path = self.transcript("incident-lead.jsonl")
        self.settle(path, shell_done=False)
        self.assertEqual(list(self.ids(path)), [AGENT])

    def test_an_interim_agent_resumed_by_send_message_is_tracked_again(self):
        path = self.transcript("incident-lead.jsonl", ("resume.jsonl", 2))
        self.settle(path)
        row = self.ids(path)[AGENT]
        self.assertEqual((row["kind"], row["started"]), ("agent", at("2026-11-30T15:41:32.007")))

    def test_an_unfinished_or_unknown_meta_keeps_the_interim_agent(self):
        path = self.transcript("incident-lead.jsonl")
        _sub, meta = self.settle(path, finished=False)
        self.assertEqual(list(self.ids(path)), [AGENT])
        meta.unlink()
        self.assertEqual(list(self.ids(path)), [AGENT])

    def test_a_transcript_written_after_its_meta_keeps_the_interim_agent(self):
        path = self.transcript("incident-lead.jsonl")
        sub, meta = self.settle(path)
        later = meta.stat().st_mtime + 1
        os.utime(sub, (later, later))
        self.assertEqual(list(self.ids(path)), [AGENT])


class Check(Case):
    def run_check(self, *argv):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"HOME": str(self.d)}), contextlib.redirect_stdout(out):
            code = wake.main(["check", "--session", SESSION, *argv])
        return code, out.getvalue()

    def incident(self, quiet_minutes):
        path = self.transcript("incident-lead.jsonl")
        sub = path.with_suffix("") / "subagents" / f"agent-{AGENT}.jsonl"
        then = time.time() - quiet_minutes * 60
        os.utime(sub, (then, then))
        return path

    def test_an_agent_silent_31_minutes_is_flagged_and_exits_1(self):
        self.incident(31)
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertRegex(out, rf"^{AGENT}  Docker: load runs  \(agent\)  age \S+  last write 31m ago  no deadline  silent$")
        self.assertEqual(self.run_check("--quiet-after", "45m")[0], 0)

    def test_an_agent_that_wrote_29_minutes_ago_is_not_flagged(self):
        self.incident(29)
        code, out = self.run_check("--json")
        self.assertEqual(code, 0)
        self.assertEqual([(r["id"], r["flag"]) for r in json.loads(out)], [(AGENT, "")])

    def shell(self, minutes, command="timeout 2h zsh gate.sh > gate.out 2>&1"):
        """`wake check` `minutes` after the fixture's shell started, its output file unwritten since the start."""
        out = self.d / "bimm4xtq4.output"
        out.touch()
        started = at("2026-11-30T01:43:07.958")
        os.utime(out, (started, started))
        text = "".join(lines("shell.jsonl")[:2]).replace("timeout 2h zsh gate.sh > gate.out 2>&1", command)
        path = self.transcript()
        path.write_text(text.replace(OUTPUT_PATH, str(out)), encoding="utf-8")
        with mock.patch.object(wake.time, "time", return_value=started + minutes * 60):
            code, out_json = self.run_check("--json")
        [row] = json.loads(out_json)
        return code, row["flag"]

    def test_a_shell_with_a_timeout_head_is_ok_before_its_deadline_however_old_its_output(self):
        self.assertEqual(self.shell(119), (0, ""))  # 2h deadline; the output file went 119 minutes unwritten

    def test_a_shell_with_a_timeout_head_is_overdue_past_its_deadline_and_grace(self):
        self.assertEqual(self.shell(122), (1, "overdue"))

    def test_a_shell_with_no_timeout_head_is_silent_once_its_output_goes_quiet(self):
        self.assertEqual(self.shell(31, command="zsh gate.sh > gate.out 2>&1"), (1, "silent"))
        self.assertEqual(self.shell(29, command="zsh gate.sh > gate.out 2>&1"), (0, ""))

    def test_nothing_in_flight_prints_so_and_exits_0(self):
        self.transcript("probe.jsonl")
        self.assertEqual(self.run_check(), (0, "nothing in flight\n"))


if __name__ == "__main__":
    unittest.main()
