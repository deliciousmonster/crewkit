# Generated from crew.spec.yaml by `crewkit spec generate`; edit the spec, then generate.
"""The crew holds crewkit's contract: its spec generates its files, its config holds crewkit's schema, its
rendered files are current, its guard denies its never-list, its skills teach every command it has, and a
workspace it starts rebuilds to a fixed point (crewkit.workspace.rebuild)."""

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from crewkit import app
from crewkit.crew import generate, schema, tool
from crewkit.workspace import rebuild, workspace

from examplecrew.main import COMMANDS

ROOT = Path(__file__).resolve().parents[1]


class Contract(unittest.TestCase):
    def test_the_spec_generates_the_crew(self):
        code, lines = generate.generate(ROOT, check=True)
        self.assertEqual(code, 0, "\n".join(lines))

    def test_the_config_holds_crewkits_schema(self):
        self.assertEqual(schema.check(schema.load(ROOT / "src" / "examplecrew" / "config")), [])

    def test_the_rendered_files_are_current(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = app.run("examplecrew", "render", COMMANDS["render"], ['--check'])
        self.assertEqual(code, 0, out.getvalue())

    def test_the_guard_denies_every_rule_on_the_never_list(self):
        from examplecrew import guard

        policy = json.loads(guard.ROLES.read_text())
        agent = next(iter(policy["agents"]))
        deny = (schema.load(ROOT / "src" / "examplecrew" / "config")["tools"].get("never") or {}).get("claude_code") or {}
        for rule in deny.get("deny") or []:
            if re.search(r"\bgit (-C|-c|--git-dir|--work-tree) \*", rule):
                continue  # settings.json's form: the guard reads past `git -C <dir>` and matches the plain rule
            if rule.startswith("Bash("):
                event = {"tool_name": "Bash", "tool_input": {"command": rule[5:-1].replace("*", "x")}}
            else:
                event = {"tool_name": rule, "tool_input": {}}
            self.assertIsNotNone(guard.pre(event | {"agent_type": agent}, policy), rule)

    def test_every_command_is_taught_and_every_taught_command_exists(self):
        self.assertEqual(tool.check(ROOT), [])

    def test_a_fresh_workspace_rebuilds_to_a_fixed_point(self):
        spec = rebuild.crew_spec(ROOT)
        with tempfile.TemporaryDirectory() as t:
            for rel, text in workspace.skeleton(spec.template, "none").items():
                (Path(t) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(t) / rel).write_text(text)
            first, second = rebuild.verify(Path(t), spec)
        self.assertEqual([p for p, (s, _) in first.items() if s == "unclassified"], [])
        self.assertEqual({p: s for p, (s, _) in second.items() if s not in rebuild.KEEP}, {})


if __name__ == "__main__":
    unittest.main()
