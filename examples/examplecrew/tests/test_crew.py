# The crew holds crewkit's contract: its config passes the schema, its rendered files are current, its spec still
# generates its config, and its guard denies what its never-list names.
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from crewkit import crewspec, schema

from examplecrew import guard, render

ROOT = Path(__file__).resolve().parents[1]


class Crew(unittest.TestCase):
    def test_the_config_holds_crewkits_schema(self):
        self.assertEqual(schema.check(schema.load(render.CONFIG)), [])

    def test_the_rendered_files_are_current(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(render.main(["--check"]), 0, out.getvalue())

    def test_the_spec_still_generates_the_config(self):
        spec = crewspec.load(ROOT / "crew.spec.yaml")
        self.assertEqual(crewspec.check(spec), [])
        for path, text in crewspec.files(spec).items():
            if path.startswith("src/"):
                self.assertEqual((ROOT / path).read_text(), text, f"{path} differs from crew.spec.yaml")

    def test_the_guard_denies_the_never_list(self):
        agent = next(a for a in json.loads(guard.ROLES.read_text())["agents"])
        event = {"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}, "agent_type": agent}
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(event))), redirect_stdout(out):
            guard.main()
        self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
