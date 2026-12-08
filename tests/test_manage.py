import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crewkit import home, install, llm, manage
from crewkit.spec import load_spec

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "examplecrew"


class Sandbox(unittest.TestCase):
    """A throwaway HOME, so nothing here reads or writes the machine's agent configuration."""

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(self.home), "CREWKIT_BIN": str(self.home / "bin")}))
        os.environ.pop("CREW_LLM_BACKEND", None)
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
        self.assertIn("a command-line tool you drive through Claude Code", out.splitlines()[0])
        self.assertIn("they start it with `/crewkit`", out)
        self.assertIn("next: ask the owner where crews should live", out)
        self.assertIn("next: ask the owner how a crew's headless runs should bill", out)
        self.assertEqual(home.load(), {})

    def test_saved_choices_stop_the_questions_and_the_backend_reaches_llm(self):
        crews = self.home / "crews"
        code, out, _ = self.crewkit("setup", "--crews", str(crews), "--backend", "plan")
        self.assertEqual(code, 0, out)
        self.assertNotIn("next: ask", out)
        self.assertEqual(home.crews_dir(), crews)
        self.assertEqual(llm.asked_backend(), "plan")
        with mock.patch.dict(os.environ, {"CREW_LLM_BACKEND": "api"}):
            self.assertEqual(llm.asked_backend(), "api")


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
        self.assertIn("install would add:", out)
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

    def test_remove_removes_what_install_added_and_keeps_the_folder(self):
        with mock.patch.object(manage, "tests", return_value=(True, "OK")):
            self.crewkit("install", str(self.crew), "--yes")
        code, out, _ = self.crewkit("remove", "examplecrew")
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


class Sources(unittest.TestCase):
    def test_owner_repo_urls_and_refs(self):
        url = "https://github.com/acme/betacrew"
        for text in ("acme/betacrew", "github.com/acme/betacrew",
                     f"{url}.git", "git@github.com:acme/betacrew.git"):
            self.assertEqual(home.parse_source(text), (url, "betacrew", None))
        self.assertEqual(home.parse_source("acme/betacrew@v1.2.0")[2], "v1.2.0")
        with self.assertRaises(ValueError):
            home.parse_source("not a source")
