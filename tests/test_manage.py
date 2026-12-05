import contextlib
import io
import os
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from crewkit import home, hosts, install, llm, manage
from crewkit.spec import load_spec

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "examplecrew"


class Sandbox(unittest.TestCase):
    """A throwaway HOME, so nothing here reads or writes the machine's agent configuration."""

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(self.home), "CREWKIT_BIN": str(self.home / "bin"),
                                                       "CLAUDECODE": "1"}))
        for k in ("CREW_LLM_BACKEND", "GEMINI_CLI", "CLAUDE_CODE_ENTRYPOINT", "CODEX_HOME", "CODEX_SANDBOX", "CODEX_MANAGED_BY_NPM"):
            os.environ.pop(k, None)
        # The crews folder defaults to the one beside the crewkit clone running the tests, the developer's own crewkit
        # home; an install here would commit to it (home.sync). The sandbox's is its own.
        self.enterContext(mock.patch.object(home, "default_crews", return_value=self.home / "crews"))

    def crewkit(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = install.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class Setup(Sandbox):
    def test_bare_crewkit_installs_its_skill_and_asks_for_what_is_unsaved(self):
        code, out, _ = self.crewkit()
        self.assertEqual(code, 0, out)
        self.assertTrue((self.home / ".claude" / "skills" / "crewkit" / "SKILL.md").is_file())
        self.assertIn("a command-line tool you drive through your coding agent", out.splitlines()[0])
        self.assertIn("they start it with `/crewkit`", out)
        self.assertIn("next: ask the owner where crews should live", out)
        self.assertIn("next: ask the owner how a crew's headless runs should bill", out)
        self.assertEqual(home.load(), {"host": "claude-code"})

    def test_saved_choices_stop_the_questions_and_the_backend_reaches_llm(self):
        crews = self.home / "crews"
        code, out, _ = self.crewkit("setup", "--crews", str(crews), "--backend", "plan")
        self.assertEqual(code, 0, out)
        self.assertNotIn("next: ask", out)
        self.assertEqual(home.crews_dir(), crews)
        self.assertEqual(llm.asked_backend(), "plan")
        with mock.patch.dict(os.environ, {"CREW_LLM_BACKEND": "api"}):
            self.assertEqual(llm.asked_backend(), "api")

    def test_outside_any_known_agent_it_has_the_agent_ask_which_one_this_is(self):
        os.environ.pop("CLAUDECODE")
        code, out, _ = self.crewkit()
        self.assertEqual(code, 2)
        self.assertIn("next: ask the owner which coding agent this is", out)
        self.assertFalse((self.home / ".claude").exists())
        code, out, _ = self.crewkit("setup", "--host", "codex")
        self.assertEqual(code, 0, out)
        self.assertIn("they start it with `$crewkit`", out)
        self.assertTrue((self.home / ".agents" / "skills" / "crewkit" / "SKILL.md").is_file())


class InstallFromSource(Sandbox):
    def setUp(self):
        super().setUp()
        self.crew = self.home / "crews" / "examplecrew"
        shutil.copytree(EXAMPLE, self.crew)
        checked = (load_spec(self.crew), ["[ok  ] checked"], True)
        self.enterContext(mock.patch.object(manage, "check", return_value=checked))

    def test_without_yes_it_shows_the_plan_and_installs_nothing(self):
        with mock.patch.object(manage, "tests") as tests:
            code, out, _ = self.crewkit("install", str(self.crew))
        self.assertEqual(code, 0, out)
        self.assertIn("install for Claude Code would add (guard enforced):", out)
        self.assertIn("skill /example", out)
        self.assertIn("3 role agents in ~/.claude/agents: example-researcher, example-reviewer, example-writer", out)
        self.assertIn("--yes", out.splitlines()[-1])
        self.assertFalse((self.home / ".claude" / "skills" / "example").exists())
        tests.assert_not_called()

    def test_with_yes_it_runs_the_tests_then_installs(self):
        with mock.patch.object(manage, "tests", return_value=(True, "OK")):
            code, out, _ = self.crewkit("install", str(self.crew), "--yes")
        self.assertEqual(code, 0, out)
        self.assertTrue((self.home / ".claude" / "skills" / "example").is_symlink())
        self.assertTrue((self.home / ".claude" / "agents" / "example-writer.md").is_file())

    def test_uninstall_with_a_name_removes_what_install_added_and_keeps_the_folder(self):
        with mock.patch.object(manage, "tests", return_value=(True, "OK")):
            self.crewkit("install", str(self.crew), "--yes")
        code, out, _ = self.crewkit("uninstall", "examplecrew")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.home / ".claude" / "skills" / "example").exists())
        self.assertFalse((self.home / ".claude" / "agents" / "example-writer.md").exists())
        self.assertTrue(self.crew.is_dir())
        self.assertIn("is uninstalled", out)

    def test_failing_tests_install_nothing(self):
        with mock.patch.object(manage, "tests", return_value=(False, "FAILED (failures=1)")):
            code, out, _ = self.crewkit("install", str(self.crew), "--yes")
        self.assertEqual(code, 1)
        self.assertIn("nothing was installed", out)
        self.assertFalse((self.home / ".claude" / "skills" / "example").exists())


class OtherHosts(Sandbox):
    def test_codex_gets_the_skill_and_each_role_as_a_toml_agent_and_no_hook(self):
        spec, codex = load_spec(EXAMPLE), hosts.HOSTS["codex"]
        self.assertEqual(codex.enforcement(), "advisory")
        said = codex.install(spec)
        self.assertTrue((self.home / ".agents" / "skills" / "example" / "SKILL.md").is_file())
        agent = tomllib.loads((self.home / ".codex" / "agents" / "example-writer.toml").read_text())
        self.assertEqual(agent["name"], "example-writer")
        self.assertIn(str(EXAMPLE / "skills" / "example" / "roles" / "writer.md"), agent["developer_instructions"])
        self.assertIn("no hooks", "\n".join(codex.plan(spec)))
        self.assertFalse((self.home / ".codex" / "hooks.json").exists())
        self.assertTrue(said)
        codex.uninstall(spec.name)
        self.assertFalse((self.home / ".agents" / "skills" / "example").exists())
        self.assertFalse((self.home / ".codex" / "agents" / "example-writer.toml").exists())

    def test_hosts_are_told_apart_by_what_they_set(self):
        self.assertEqual(hosts.detect({"CLAUDECODE": "1"}).name, "claude-code")
        self.assertEqual(hosts.detect({"CLAUDE_CODE_ENTRYPOINT": "cli"}).name, "claude-code")
        self.assertEqual(hosts.detect({"GEMINI_CLI": "1"}).name, "agents")
        self.assertIsNone(hosts.detect({}))


class Sources(unittest.TestCase):
    def test_owner_repo_urls_and_refs(self):
        url = "https://github.com/deliciousmonster/developercrew"
        for text in ("deliciousmonster/developercrew", "github.com/deliciousmonster/developercrew",
                     f"{url}.git", "git@github.com:deliciousmonster/developercrew.git"):
            self.assertEqual(home.parse_source(text), (url, "developercrew", None))
        self.assertEqual(home.parse_source("deliciousmonster/developercrew@v1.2.0")[2], "v1.2.0")
        with self.assertRaises(ValueError):
            home.parse_source("not a source")
