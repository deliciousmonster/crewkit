# The crew holds crewkit's contract: its config passes the schema, its rendered files are current, and its guard
# denies what its never-list names.
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

from crewkit import schema

from examplecrew import guard, render


class Crew(unittest.TestCase):
    def test_the_config_holds_crewkits_schema(self):
        self.assertEqual(schema.check(schema.load(render.CONFIG)), [])

    def test_the_rendered_files_are_current(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(render.main(["--check"]), 0, out.getvalue())

    def test_the_guard_denies_the_never_list(self):
        event = {"tool_name": "Bash", "tool_input": {"command": "rm -rf build"}, "agent_type": "example-writer"}
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(event))), redirect_stdout(out):
            guard.main()
        self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
