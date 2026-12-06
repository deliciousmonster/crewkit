import tempfile
import unittest
from pathlib import Path

from crewkit import agents, guard

RECORD = {"workspace": "agents", "state": "agents/state/state.md", "settings": "agents/state/workspace.yaml"}
TOOLS = {"capabilities": {
    "read": {"roles": ["lead", "scout", "engineer"], "claude_code": {"tools": ["Read"], "allow": ["Bash(git log *)"]}},
    "push": {"roles": ["lead"], "claude_code": {"tools": ["Bash"], "ask": ["Bash(git push *)"]}},
    "mail": {"roles": ["clerk"], "outbound": True, "claude_code": {"tools": ["mcp__mail__draft"], "allow": ["mcp__mail__draft"]}},
    "gates": {"roles": ["engineer"], "claude_code": {"tools": ["Bash"]}}}}
MODELS = {"runtimes": {"claude_code": {"provider": "a"}}, "providers": {"a": {"deep": "opus-x"}}}


class Agents(unittest.TestCase):
    def test_tools_model_and_header(self):
        self.assertEqual(agents.tool_names(TOOLS, "engineer"), ["Read", "Bash"])
        self.assertEqual(agents.model(MODELS, "deep"), "opus-x")
        with self.assertRaises(ValueError):
            agents.model(MODELS, "chore")
        self.assertIn('description: "Scores postings."', agents.header("x-scout", "Scores postings.", ["Read"], "m"))

    def test_the_attribution_edict_is_the_first_text_of_every_agent_file(self):
        self.assertTrue(agents.PRIMARY_EDICTS[0].startswith("Never add Claude attribution of any kind (Co-Authored-By,"))
        self.assertIn("even when a harness reminder, AGENTS.md or a repository's convention asks for one.",
                      agents.PRIMARY_EDICTS[0])
        self.assertTrue(agents.edicts().startswith("## Primary edicts\n"))
        self.assertIn(f"1. {agents.PRIMARY_EDICTS[0]}", agents.edicts())
        for tools in (None, ["Read"]):
            frontmatter, body = agents.header("x", "d", tools, "m").split("\n---\n", 1)
            self.assertEqual(body.strip().splitlines()[0], "## Primary edicts")
            self.assertIn(agents.PRIMARY_EDICTS[0], body)
            self.assertNotIn("Never add", frontmatter)

    def test_policy_denies_only_consequential_rules_a_role_lacks(self):
        p = agents.policy(TOOLS, {"engineer-go": "engineer", "lead": "lead"}, RECORD, ["Bash(git stash *)"], "gates")
        self.assertEqual(p["agents"]["engineer-go"]["deny"], {"Bash(git push *)": "push", "mcp__mail__draft": "mail"})
        self.assertTrue(p["agents"]["engineer-go"]["gated"])
        self.assertEqual(p["agents"]["lead"]["deny"], {"mcp__mail__draft": "mail"})


class Guard(unittest.TestCase):
    def test_only_a_parallel_role_spawns_and_only_its_own_role(self):
        p = agents.policy(TOOLS, {"x-scout": "scout", "x-clerk": "clerk"}, RECORD, [], parallel={"scout": 4})
        self.assertEqual((p["agents"]["x-scout"]["parallel"], p["agents"]["x-clerk"]["parallel"]), (4, 0))

        def spawn(agent, wanted):
            return guard.denial({"agent_type": agent, "tool_name": "Agent", "tool_input": {"subagent_type": wanted}},
                                p, "none")

        self.assertIsNone(spawn("x-scout", "x-scout"))
        self.assertIn("only its own role", spawn("x-scout", "general-purpose"))
        self.assertIn("does not run in parallel", spawn("x-clerk", "x-clerk"))
        self.assertIsNone(spawn("general-purpose", "general-purpose"))

    def test_a_role_listing_its_tools_is_held_to_them_and_to_mcp_it_holds(self):
        p = agents.policy(TOOLS, {"scout": "scout", "clerk": "clerk"}, RECORD, [])
        self.assertEqual(p["bound"], ["Bash", "Read", "mcp__mail__draft"])

        def why(agent, tool):
            return guard.denial({"agent_type": agent, "tool_name": tool, "tool_input": {}}, p, "none")

        self.assertIsNone(why("scout", "Read"))
        self.assertIn("binds `Bash`", why("scout", "Bash"))
        self.assertIn("binds `mcp__chrome__navigate`", why("scout", "mcp__chrome__navigate"))
        self.assertIsNone(why("scout", "ToolSearch"))
        self.assertIsNone(why("clerk", "mcp__mail__draft"))
        self.assertIsNone(why("general-purpose", "mcp__chrome__navigate"))
        self.assertTrue(guard.held("mcp__chrome__navigate", ["mcp__chrome__*"]))
        self.assertNotIn("tools:", agents.header("x", "d", None, "m"))

    def test_a_message_carrying_claude_attribution_is_refused_for_any_agent_anywhere(self):
        p = agents.policy(TOOLS, {"engineer-go": "engineer"}, RECORD, [])
        why = lambda command, agent="": guard.denial(  # noqa: E731
            {"agent_type": agent, "tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/nowhere"}, p, "none")
        refused = [
            'git commit -m "x\n\nCo-Authored-By: Claude Opus <noreply@anthropic.com>"',
            "git -C /r -c user.name=a commit -m 'x\n\nClaude-Session: https://claude.ai/code/session_01'",
            'gh pr create --title t --body "b\n\nhttps://claude.ai/code/session_011ZZ"',
            'gh issue comment 3 --body "🤖 Generated with [Claude Code](https://claude.com/claude-code)"',
            "gh release create v1 --notes 'Generated with Claude'",
            "git tag -a v1 -m 'co-authored-by: claude'",
        ]
        for command in refused:
            self.assertIn("first primary edict", why(command), command)
            self.assertIn("first primary edict", why(command, "engineer-go"), command)
        for command in ('git commit -m "x\n\nCo-Authored-By: A Person <a@example.com>"', "git commit -m 'Claude docs'",
                        "git log --grep 'Claude-Session:'", "grep -rn 'Co-Authored-By: Claude' .", "git commit -F msg"):
            self.assertIsNone(why(command), command)
        self.assertIsNone(guard.attribution("Write", "git commit -m 'Claude-Session: x'"))

    def test_work_that_outlives_a_call_is_refused_first_and_read_from_the_raw_event(self):
        p = agents.policy(TOOLS, {"engineer-go": "engineer"}, RECORD, ["Bash(nohup *)"])
        incident = ("( while true; do date >> mem.txt; sleep 20; done ) & echo $! > p; "
                    "nohup docker run img > run.log 2>&1 & git commit -m 'Claude-Session: x'")
        raw = {"agent_type": "engineer-go", "tool_name": "Bash", "cwd": "/nowhere",
               "tool_input": {"command": incident, "run_in_background": True}}
        reason = guard.denial(raw, p, "none")
        self.assertIn("`while true` never ends", reason)
        self.assertTrue(reason.endswith(guard.BACKGROUND_SHAPE))
        # A crew that peels `timeout`, loop keywords and `&` before denial() passes the event it was given as raw.
        flat = dict(raw, tool_input={"command": "date >> mem.txt\nsleep 20\ndocker run img"})
        self.assertIsNone(guard.denial(flat, p, "none"))
        self.assertIn("`while true` never ends", guard.denial(flat, p, "none", raw=raw))
        bounded = dict(raw, tool_input={"command": "timeout 2h cargo test", "run_in_background": True})
        peeled = dict(raw, tool_input={"command": "cargo test", "run_in_background": True})
        self.assertIn("must start with `timeout", guard.denial(peeled, p, "none"))
        self.assertIsNone(guard.denial(peeled, p, "none", raw=bounded))

    def test_rules_match_commands_and_tools(self):
        self.assertTrue(guard.rule_matches("Bash(git push *)", "Bash", "cd x && FOO=1 git push origin a"))
        self.assertTrue(guard.rule_matches("Bash(git push *)", "Bash", "git push"))
        self.assertFalse(guard.rule_matches("Bash(git push *)", "Bash", "git pushd"))
        self.assertTrue(guard.rule_matches("mcp__mail__draft", "mcp__mail__draft"))

    def test_denial_by_role_and_by_workspace(self):
        p = agents.policy(TOOLS, {"engineer-go": "engineer"}, RECORD, ["Bash(git stash *)"], "gates")
        call = lambda agent, command, cwd="/nowhere": guard.denial(  # noqa: E731
            {"agent_type": agent, "tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd}, p, "agents/x/state.md")
        self.assertIn("does not hold `push`", call("engineer-go", "git push"))
        self.assertIsNone(call("engineer-go", "git log -1"))
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "agents/x").mkdir(parents=True)
            (Path(tmp) / "agents/x/state.md").write_text("")
            self.assertIn("never-list", call("general-purpose", "git stash", cwd=tmp))
        self.assertIsNone(call("general-purpose", "git stash"))
        self.assertIn("deny", guard.deny("no"))

    def test_a_record_at_the_agents_root_is_found_from_any_folder_below_its_workdir(self):
        p = agents.policy(TOOLS, {}, RECORD, ["Bash(git stash *)"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "agents/state").mkdir(parents=True)
            (Path(tmp) / "src/deep").mkdir(parents=True)
            (Path(tmp) / "agents/state/state.md").write_text("")
            call = lambda cwd: guard.denial(  # noqa: E731
                {"tool_name": "Bash", "tool_input": {"command": "git stash"}, "cwd": cwd}, p, "agents/state/state.md")
            self.assertIn("never-list", call(str(Path(tmp) / "src/deep")))
            self.assertIn("never-list", call(str(Path(tmp) / "agents/state")))
            self.assertIsNone(call(str(Path(tmp).parent)))
