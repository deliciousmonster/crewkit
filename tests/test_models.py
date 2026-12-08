import os
import subprocess
import unittest
from unittest import mock

from crewkit.crew import crewspec, schema
from crewkit.inference import models
from crewkit.machine import new

CFG = {"tiers": {"deep": "", "standard": "", "light": ""},
       "providers": {"anthropic": {"deep": "claude-opus-5-5", "standard": "claude-sonnet-5-5", "light": "claude-haiku-5-5"},
                     "openai": {"standard": "gpt-x", "light": "gpt-x-mini"}},
       "runtimes": {"claude_code": {"provider": "anthropic", "aliases": {"deep": "opus", "standard": "sonnet", "light": "haiku"}}}}


class References(unittest.TestCase):
    def test_a_reference_is_a_tier_a_provider_tier_or_an_exact_model(self):
        self.assertEqual(models.resolve(CFG, "deep").text, "anthropic/claude-opus-5-5")
        self.assertEqual(models.resolve(CFG, "openai:light").text, "openai/gpt-x-mini")
        self.assertEqual(models.resolve(CFG, "openai/o9").text, "openai/o9")
        self.assertEqual(models.resolve(CFG, "light", "openai").text, "openai/gpt-x-mini")

    def test_what_does_not_resolve_says_why(self):
        with self.assertRaisesRegex(ValueError, "no provider `acme`"):
            models.resolve(CFG, "acme:deep")
        with self.assertRaisesRegex(ValueError, "openai has no deep model"):
            models.resolve(CFG, "openai:deep")

    def test_a_task_wins_over_its_role_and_a_task_tier_stays_at_the_roles_provider(self):
        agents = {"writer": {"tier": "standard", "model": "openai:standard"}, "lead": {"tier": "deep"}}
        tasks = {"draft": {"agent": "writer"}, "quick": {"agent": "writer", "tier": "light"},
                 "check": {"agent": "writer", "model": "anthropic:deep"}}
        self.assertEqual(models.for_role(CFG, agents, "writer").text, "openai/gpt-x")
        self.assertEqual(models.for_task(CFG, agents, tasks, "draft").text, "openai/gpt-x")
        self.assertEqual(models.for_task(CFG, agents, tasks, "quick").text, "openai/gpt-x-mini")
        self.assertEqual(models.for_task(CFG, agents, tasks, "check").text, "anthropic/claude-opus-5-5")

    def test_claude_code_gets_an_alias_for_a_claude_tier_and_nothing_for_another_provider(self):
        self.assertEqual(models.claude_code(CFG, models.resolve(CFG, "light")), "haiku")
        self.assertEqual(models.claude_code(CFG, models.resolve(CFG, "anthropic/claude-x")), "claude-x")
        self.assertIsNone(models.claude_code(CFG, models.resolve(CFG, "openai:standard")))


class Billing(unittest.TestCase):
    def test_plan_runs_the_providers_cli_read_only_with_the_prompt_on_stdin(self):
        done = subprocess.CompletedProcess([], 0, "the answer\n", "")
        with mock.patch("shutil.which", return_value="/bin/codex"), \
                mock.patch("subprocess.run", return_value=done) as run:
            self.assertEqual(models.run(models.resolve(CFG, "openai/gpt-x"), "the prompt", "plan"), "the answer")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ["codex", "exec"])
        self.assertIn("read-only", argv)
        self.assertEqual(run.call_args.kwargs["input"], "the prompt")

    def test_a_claude_call_on_the_plan_loads_no_tools_settings_or_key_and_runs_in_an_empty_folder(self):
        done = subprocess.CompletedProcess([], 0, "ok\n", "")
        with mock.patch("shutil.which", return_value="/bin/claude"), \
                mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), \
                mock.patch("subprocess.run", return_value=done) as run:
            models.run(models.resolve(CFG, "light"), "p", "plan")
        argv, kw = run.call_args.args[0], run.call_args.kwargs
        for flag in ("--tools", "--strict-mcp-config", "--setting-sources", "--no-session-persistence"):
            self.assertIn(flag, argv)
        self.assertNotIn("ANTHROPIC_API_KEY", kw["env"])
        self.assertEqual(os.listdir(kw["cwd"]) if os.path.isdir(kw["cwd"]) else [], [])

    def test_a_backend_that_is_not_ready_names_what_it_needs(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(RuntimeError, "OPENAI_API_KEY"):
            models.run(models.resolve(CFG, "openai/gpt-x"), "p", "api")

    def test_auto_takes_the_key_when_it_is_set(self):
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "k", "HOME": "/nonexistent"}, clear=True):
            self.assertEqual(models.backend_for("openai"), "api")
        with mock.patch.dict(os.environ, {"HOME": "/nonexistent"}, clear=True):
            self.assertEqual(models.backend_for("openai"), "plan")
        with mock.patch.dict(os.environ, {"CREW_LLM_BACKEND_OPENAI": "api", "HOME": "/nonexistent"}, clear=True):
            self.assertEqual(models.backend_for("openai"), "api")


class Design(unittest.TestCase):
    def spec(self):
        s = new.example("mixcrew", "mix")
        s["models"] = {"providers": {"openai": {"deep": "gpt-x", "standard": "gpt-x", "light": "gpt-x-mini"}}}
        s["roles"]["reviewer"]["model"] = "openai:deep"
        s["flows"]["research"]["model"] = "standard"
        return s

    def test_a_spec_assigns_models_per_role_and_flow_across_providers(self):
        s = self.spec()
        self.assertEqual(crewspec.check(s), [])
        roles, flows = crewspec.choices(s)
        self.assertEqual(roles["reviewer"].text, "openai/gpt-x")
        self.assertEqual(flows["research"].text, "anthropic/claude-sonnet-5-5")
        self.assertEqual(flows["draft"].text, "anthropic/claude-sonnet-5-5")
        cfg = crewspec.config(s)
        self.assertEqual(schema.check(cfg), [])
        self.assertEqual(cfg["agents"]["reviewer"]["model"], "openai:deep")
        self.assertEqual(cfg["tasks"]["research"]["model"], "standard")

    def test_only_the_roles_off_claude_may_call_another_model(self):
        caps = crewspec.config(self.spec())["tools"]["capabilities"]
        self.assertEqual(caps["model_calls"]["roles"], ["lead", "reviewer"])
        self.assertNotIn("model_calls", crewspec.config(new.example("plaincrew"))["tools"]["capabilities"])

    def test_the_skill_names_each_flows_model(self):
        skill = crewspec.skill_file(self.spec())
        self.assertIn("| Research | `mix-researcher` | `sonnet` |", skill)
        self.assertIn("`openai/gpt-x`, through `crewkit model run`", skill)

    def test_a_bad_reference_is_a_spec_problem(self):
        s = self.spec()
        s["roles"]["writer"]["model"] = "openai:huge"
        s["flows"]["review"]["model"] = "acme/x"
        problems = crewspec.check(s)
        self.assertTrue(any(p.startswith("roles.writer.model") for p in problems), problems)
        self.assertTrue(any(p.startswith("flows.review.model") for p in problems), problems)

    def test_a_role_off_claude_renders_on_its_tiers_claude_model_with_its_bridge(self):
        from crewkit.crew import render

        s = self.spec()
        out = render.standard(crewspec.config(s), prog="mixcrew", skill="mix", prefix="mix-",
                              sources="src/mixcrew/config/")
        self.assertIn("model: claude-opus-5-5", out[".claude/agents/mix-reviewer.md"])
        self.assertIn("crewkit model run openai/gpt-x", out["skills/mix/roles/reviewer.md"])
        self.assertNotIn("## Your model", out["skills/mix/roles/writer.md"])
