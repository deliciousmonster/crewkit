import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crewkit.hooks import hook
from crewkit.hooks.shell import commands

CAPS = {"push": {"roles": ["lead"], "tools": ["Bash"], "rules": ["Bash(git push *)"]},
        "gates": {"roles": ["engineer"], "tools": ["Bash"], "rules": []}}
AGENTS = {"x-engineer": {"role": "engineer", "deny": {"Bash(git push *)": "push"}, "tools": ["Bash"], "parallel": 0,
                         "gated": True}}
RECORD = {"workspace": "agents", "state": "agents/state/state.md", "settings": "agents/state/workspace.yaml"}
POLICY = {"record": RECORD, "never": ["Bash(rm -rf *)", "mcp__mail"], "bound": ["Bash"], "agents": AGENTS,
          "subagents_never": ["Bash(git commit *)"]}
GUARDED = {"repo-create": {"description": "Create a repository.", "rules": ["Bash(gh repo create *)"]}}


def bash(command, **kw):
    return {"tool_name": "Bash", "tool_input": {"command": command}, **kw}


class Shell(unittest.TestCase):
    def test_a_line_reads_as_the_commands_it_runs(self):
        self.assertEqual(commands("cd x && git push origin main"), ["cd x", "git push origin main"])
        self.assertEqual(commands("timeout 5 env A=1 git -C repo push"), ["git push"])
        self.assertIn("git push", commands('echo "$(git push)"'))
        self.assertEqual(commands("sh -c 'rm -rf /tmp/x'"), ["rm -r -f /tmp/x"])
        self.assertEqual(commands("cat <<EOF\ngit push\nEOF\n"), ["cat"])
        self.assertEqual(commands("echo 'a; git push'"), ["echo a\0\0git\0push"])
        self.assertEqual(commands("echo hi > out.txt"), ["> out.txt", "echo hi"])


class Pre(unittest.TestCase):
    def test_the_never_list_and_a_bare_mcp_server_rule(self):
        self.assertIn("never-list", hook.pre(bash("timeout 9 rm -rf build", agent_type="x-engineer"), POLICY))
        event = {"tool_name": "mcp__mail__send", "agent_type": "x-engineer"}
        self.assertIn("`mcp__mail__send` is on the crew's never-list", hook.pre(event, POLICY))

    def test_the_subagent_never_list_binds_only_inside_a_subagent(self):
        self.assertIn("subagent never-list", hook.pre(bash("git commit -m x", agent_id="a1"), POLICY))
        self.assertIsNone(hook.pre(bash("git commit -m x"), POLICY))

    def test_a_crews_checks_run_after_crewkits_find_nothing(self):
        seen = []
        check = lambda event, policy: seen.append(event["tool_name"]) or "the crew says no"
        self.assertIn("never-list", hook.pre(bash("rm -rf x", agent_type="x-engineer"), POLICY, [check]))
        self.assertEqual(seen, [])
        self.assertEqual(hook.pre(bash("ls"), POLICY, [check]), "the crew says no")

    def test_a_workspace_allow_lifts_a_guarded_act_for_the_lead_alone(self):
        policy = POLICY | {"guarded": GUARDED, "capabilities": CAPS}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "agents" / "state").mkdir(parents=True)
            settings = Path(d) / "agents" / "state" / "workspace.yaml"
            settings.write_text("roles: {}\n")
            self.assertIn("This workspace does not allow it", hook.pre(bash("gh repo create x", cwd=d), policy))
            settings.write_text("roles:\n  allow: [{acts: [repo-create], words: 'make it', date: 2026-12-04}]\n")
            self.assertIsNone(hook.pre(bash("gh repo create x", cwd=d), policy))
            self.assertIn("Only the Lead does it", hook.pre(bash("gh repo create x", cwd=d, agent_type="x-engineer",
                                                                   agent_id="a1"), policy))
            settings.write_text("roles:\n  grant: {engineer: [push]}\n")
            self.assertIsNone(hook.pre(bash("git push", cwd=d, agent_type="x-engineer"), policy))


CHROME = "mcp__claude-in-chrome__tabs_context_mcp"
BROWSING = POLICY | {"capabilities": CAPS | {
    "browser-read": {"roles": ["lead", "engineer"], "tools": [CHROME], "rules": [CHROME],
                     "requires": {"browser": "claude-in-chrome"}},
    "web-read": {"roles": ["lead", "engineer"], "tools": ["WebFetch"], "rules": []}}}
BROWSING["agents"] = {"x-engineer": AGENTS["x-engineer"] | {"tools": ["Bash", CHROME, "WebFetch"]}}


class Requires(unittest.TestCase):
    """A capability's `requires: {browser: claude-in-chrome}` holds its tools to the workspace's record."""

    def setUp(self):
        self.d = self.enterContext(tempfile.TemporaryDirectory())
        (Path(self.d) / "agents" / "state").mkdir(parents=True)
        self.settings = Path(self.d) / "agents" / "state" / "workspace.yaml"

    def call(self, tool=CHROME, **kw):
        return hook.pre({"tool_name": tool, "tool_input": {}, "cwd": self.d, **kw}, BROWSING)

    def test_a_recorded_claude_in_chrome_allows_its_tools(self):
        self.settings.write_text("browser:\n  agent: claude-in-chrome\n  decided: 2026-12-10\n")
        self.assertIsNone(self.call())
        self.assertIsNone(self.call(agent_type="x-engineer", agent_id="a1"))

    def test_a_recorded_none_denies_them_to_the_lead_and_a_role(self):
        self.settings.write_text("browser:\n  agent: none\n  decided: 2026-12-10\n")
        for who in ({}, {"agent_type": "x-engineer", "agent_id": "a1"}):
            reason = self.call(**who) or ""
            self.assertIn("needs `browser: agent: claude-in-chrome`", reason)
            self.assertIn("it records `none`", reason)
            self.assertIn(str(self.settings), reason)

    def test_a_missing_record_denies_them(self):
        self.settings.write_text("roles: {}\n")
        self.assertIn("it records nothing", self.call() or "")
        self.settings.unlink()
        self.assertIsNone(self.call(), "outside any workspace the Lead's session is not the crew's")
        self.assertIn("it records nothing", self.call(agent_type="x-engineer", agent_id="a1") or "")

    def test_a_capability_without_requires_is_unaffected(self):
        self.settings.write_text("browser:\n  agent: none\n")
        self.assertIsNone(self.call("WebFetch"))
        self.assertIsNone(self.call("WebFetch", agent_type="x-engineer", agent_id="a1"))


class Stop(unittest.TestCase):
    def transcript(self, d, *calls):
        rows = []
        for i, (name, given, error) in enumerate(calls):
            rows.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{i}", "name": name, "input": given}]}})
            rows.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}", "is_error": error}]}})
        path = Path(d) / "t.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in rows))
        return str(path)

    def test_a_gated_role_goes_back_when_it_edited_after_its_last_passing_gate(self):
        edits = lambda name, given, policy: name == "Edit"
        with tempfile.TemporaryDirectory() as d:
            event = {"agent_type": "x-engineer", "agent_transcript_path": self.transcript(
                d, ("Bash", {"command": "x gates"}, False), ("Edit", {"file_path": "a.py"}, False))}
            self.assertIn("Run `x gates all`", hook.gate_stop(event, POLICY, edits, "x gates", hint="`x gates all`"))
            event["agent_transcript_path"] = self.transcript(
                d, ("Edit", {"file_path": "a.py"}, False), ("Bash", {"command": "x gates"}, False))
            self.assertIsNone(hook.gate_stop(event, POLICY, edits, "x gates"))
            self.assertIsNone(hook.gate_stop(event | {"stop_hook_active": True}, POLICY, edits, "x gates"))


class Main(unittest.TestCase):
    def test_main_prints_a_deny_and_fails_open(self):
        with tempfile.TemporaryDirectory() as d:
            roles = Path(d) / "roles.json"
            roles.write_text(json.dumps(POLICY))
            with mock.patch("sys.stdin", io.StringIO(json.dumps(bash("rm -rf x", agent_type="x-engineer")))), \
                    mock.patch("sys.stdout", new=io.StringIO()) as out:
                hook.main(roles, ["pre"])
            self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
            with mock.patch("sys.stdin", io.StringIO("nope")), mock.patch("sys.stdout", new=io.StringIO()) as out:
                self.assertEqual(hook.main(roles, ["pre"]), 0)
            self.assertEqual(out.getvalue(), "")
