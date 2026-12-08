import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from crewkit.crew import schema
from crewkit.machine import new

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "examplecrew"


def tree(d: Path) -> dict:
    return {str(p.relative_to(d)): p.read_text() for p in sorted(d.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts}


class New(unittest.TestCase):
    def make(self, name="notescrew", *args):
        d = Path(self.enterContext(tempfile.TemporaryDirectory())) / name
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(new.main([str(d), "--no-git", *args]), 0)
        return d

    def test_a_new_crew_holds_the_schema_and_passes_its_own_tests(self):
        d = self.make()
        self.assertEqual(schema.check(schema.load(d / "src" / "notescrew" / "config")), [])
        self.assertTrue((d / ".claude" / "agents" / "notes-researcher.md").is_file())
        self.assertIn("/notes", (d / "skills" / "notes" / "SKILL.md").read_text())
        env = os.environ | {"PYTHONPATH": str(d / "src")}
        run = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=d, env=env,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Ran 6 tests", run.stderr)

    def test_names_and_a_non_empty_folder_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(new.main([str(Path(tempfile.gettempdir()) / "x"), "--name", "Bad Name"]), 2)
        d = self.make()
        with self.assertRaises(SystemExit):
            new.create(d, new.example("notescrew"))

    def test_an_incomplete_spec_is_refused_with_every_problem(self):
        spec = new.example("notescrew") | {"flows": {}}
        with self.assertRaises(SystemExit) as e:
            new.create(Path(self.enterContext(tempfile.TemporaryDirectory())) / "x", spec)
        self.assertIn("flows: a crew needs at least one flow", str(e.exception))

    def test_a_crew_from_a_spec_file_is_a_git_repository_with_one_commit(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        spec_file = base / "crew.spec.yaml"
        spec_file.write_text(yaml.safe_dump(new.example("deskcrew", "desk")))
        # No git identity anywhere, as on a CI runner or a new laptop: the first commit still happens.
        bare = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "EMAIL"))}
        bare |= {"HOME": str(base), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.useConfigOnly", "GIT_CONFIG_VALUE_0": "true"}
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.dict(os.environ, bare, clear=True):
            self.assertEqual(new.main([str(base / "deskcrew"), "--spec", str(spec_file)]), 0)
        log = subprocess.run(["git", "log", "--oneline"], cwd=base / "deskcrew", capture_output=True, text=True).stdout
        self.assertEqual(len(log.splitlines()), 1)
        self.assertTrue((base / "deskcrew" / "skills" / "desk" / "SKILL.md").is_file())

    def test_the_example_crew_is_exactly_what_crewkit_new_writes(self):
        d = self.make("examplecrew")
        self.assertEqual(tree(d), tree(EXAMPLE), "examples/examplecrew drifted: rerun `crewkit new` into it")
