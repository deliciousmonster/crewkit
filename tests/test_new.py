import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from crewkit import new, schema

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "examplecrew"


def tree(d: Path) -> dict:
    return {str(p.relative_to(d)): p.read_text() for p in sorted(d.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts}


class New(unittest.TestCase):
    def make(self, name="notescrew", *args):
        d = Path(self.enterContext(tempfile.TemporaryDirectory())) / name
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(new.main([str(d), *args]), 0)
        return d

    def test_a_new_crew_holds_the_schema_and_passes_its_own_tests(self):
        d = self.make()
        self.assertEqual(schema.check(schema.load(d / "src" / "notescrew" / "config")), [])
        self.assertTrue((d / ".claude" / "agents" / "notes-writer.md").is_file())
        self.assertIn("/notes", (d / "skills" / "notes" / "SKILL.md").read_text())
        env = os.environ | {"PYTHONPATH": str(d / "src")}
        run = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=d, env=env,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Ran 3 tests", run.stderr)

    def test_names_and_a_non_empty_folder_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(new.main([str(Path(tempfile.gettempdir()) / "x"), "--name", "Bad Name"]), 2)
        d = self.make()
        with self.assertRaises(SystemExit):
            new.create(d, "notescrew", "notes")

    def test_the_example_crew_is_exactly_what_crewkit_new_writes(self):
        d = self.make("examplecrew")
        self.assertEqual(tree(d), tree(EXAMPLE), "examples/examplecrew drifted: rerun `crewkit new` into it")
