import ast
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit.crew import crewspec, generate
from crewkit.machine import new

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "examplecrew"


class Generate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.crew = self.tmp / "examplecrew"
        shutil.copytree(EXAMPLE, self.crew, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
        self.spec = (self.crew / "crew.spec.yaml").read_text()

    def test_generate_writes_each_section_s_text_with_its_comments(self):
        text = self.spec.replace("config:\n  agents:\n", "config:\n  agents:\n    # The agents.\n    # Two lines.\n\n", 1)
        (self.crew / "crew.spec.yaml").write_text(text)
        self.assertEqual(generate.generate(self.crew)[0], 0)
        agents = (self.crew / "src" / "examplecrew" / "config" / "agents.yaml").read_text()
        self.assertTrue(agents.startswith(generate.HEADER + "# The agents.\n# Two lines.\n\n"))
        self.assertEqual(generate.generate(self.crew, check=True), (0, ["spec: 11 files current"]))

    def test_check_names_each_file_that_drifted_from_the_spec(self):
        tools = self.crew / "src" / "examplecrew" / "config" / "tools.yaml"
        tools.write_text(tools.read_text() + "# a hand edit\n")
        self.assertEqual(generate.generate(self.crew, check=True),
                         (1, ["differs from the spec: src/examplecrew/config/tools.yaml"]))

    def test_a_section_whose_text_and_data_disagree_is_refused(self):
        text = self.spec.replace("\n    lead:\n", "\n   lead:\n", 1)
        with self.assertRaises((generate.SpecError, yaml.YAMLError)):
            generate.check_text(text)

    def test_a_compact_spec_is_refused_and_from_compact_makes_its_crew_spec(self):
        spec = new.example("deskcrew", "desk")
        with self.assertRaisesRegex(generate.SpecError, "crewkit new --spec"):
            generate.files(yaml.safe_dump(spec, sort_keys=False))
        out = generate.files(generate.from_compact(spec))
        self.assertEqual(sorted(out), sorted([*(f"src/deskcrew/config/{f}.yaml" for f in
                                                ("agents", "tasks", "crew", "tools", "models", "layout")),
                                              "src/deskcrew/main.py", "src/deskcrew/guard.py", "src/deskcrew/render.py",
                                              "tests/test_contract.py"]))
        for name, data in crewspec.config(spec).items():
            self.assertEqual(yaml.safe_load(out[f"src/deskcrew/config/{name}.yaml"]), data)

    def test_the_install_tables_are_what_the_crew_holds(self):
        before = (self.crew / "pyproject.toml").read_text()
        self.assertEqual(generate.files(self.spec, self.crew)["pyproject.toml"], before)

    def test_the_frame_is_python_that_compiles_and_names_the_spec_s_functions(self):
        text = self.spec.replace("\nname: examplecrew\n", "\nname: examplecrew\ncli:\n  commands: {report: examplecrew.tools.report}\n"
                                                   "  run: examplecrew.run:kickoff\n  default: true\n"
                                                   "guard:\n  checks: [examplecrew.checks:no_x, examplecrew.checks:no_y]\n"
                                                   "  stop: examplecrew.checks:gate\n", 1)
        out = generate.files(text, self.crew)
        for rel, body in out.items():
            if rel.endswith(".py"):
                compile(body, rel, "exec")
        main = out["src/examplecrew/main.py"]
        self.assertIn('    "report": "examplecrew.tools.report",\n    "render": "examplecrew.render:main",\n', main)
        self.assertIn("from examplecrew.run import kickoff", main)
        self.assertIn("app.main(\"examplecrew\", ROOT, COMMANDS, argv, default=headless)", main)
        guard = out["src/examplecrew/guard.py"]
        self.assertIn("from examplecrew.checks import gate, no_x, no_y\n", guard)
        self.assertIn("CHECKS = (no_x, no_y)\n", guard)
        self.assertIn("checks=CHECKS, stop=gate)", guard)

    def test_each_python_file_opens_on_one_comment_line_then_its_docstring(self):
        # A crew's gates hold comments to two lines, so the description is the module docstring.
        for rel, body in generate.files(self.spec, self.crew).items():
            if rel.endswith(".py"):
                lines = body.split("\n")
                self.assertEqual(lines[0] + "\n", generate.HEADER, rel)
                self.assertTrue(lines[1].startswith('"""') and ast.get_docstring(ast.parse(body)), rel)

    def test_an_install_mapping_writes_every_crews_tables_then_the_crews_own(self):
        import tomllib

        text = (EXAMPLE / "crew.spec.yaml").read_text().replace("\nconfig:\n", """\ninstall:
  repo: someone/examplecrew
  permissions: ["Bash(example *)"]
  hooks:
  - {event: SessionStart, command: echo hi}
  prerequisites:
  - {name: gh, level: soft, binaries: [gh], hint: "brew install gh; it says \\"hi\\""}
guard: {stop: examplecrew.checks:gate}
command: example
config:
""", 1)
        pyproject = (EXAMPLE / "pyproject.toml").read_text()
        out = generate.files(text, pyproject=pyproject)["pyproject.toml"]
        kit = tomllib.loads(out)["tool"]["crewkit"]
        self.assertEqual((kit["name"], kit["skills"], kit["bin"], kit["repo"], kit["agents_dir"]),
                         ("examplecrew", ["example"], ["example"], "someone/examplecrew", ".claude/agents"))
        self.assertEqual(kit["flows"]["path"], "skills/example/flows/{flow}.md")
        with self.assertRaisesRegex(generate.SpecError, "flows: not one of"):
            generate.files(text.replace("command: example\n", "command: example\n", 1).replace(
                "  hooks:\n", "  flows: skills/example/modes/{flow}.md\n  hooks:\n", 1), pyproject=pyproject)
        self.assertEqual(kit["permissions"], ["Bash(example *)"])
        py = "{crew_path}/.venv/bin/python"
        self.assertEqual([(h["event"], h["command"]) for h in kit["hooks"]], [
            ("PreToolUse", f"{py} {{crew_path}}/src/examplecrew/guard.py pre"),
            ("SubagentStop", f"{py} {{crew_path}}/src/examplecrew/guard.py stop"),
            ("Stop", f"{py} -I -m crewkit.hooks.stopline example || true"),
            ("Stop", f"{py} -I -m crewkit.hooks.wake stop example --workspace state/workspace.yaml || true"),
            ("Stop", f"{py} -I -m crewkit.hooks.survey stop --workspace state/workspace.yaml || true"),
            ("SessionStart", "echo hi")])
        self.assertEqual(kit["hooks"][0]["matcher"], generate.MATCHER)
        self.assertEqual(kit["prerequisites"], [{"name": "gh", "level": "soft", "binaries": ["gh"],
                                                 "hint": 'brew install gh; it says "hi"'}])
        self.assertEqual(generate.files(text, pyproject=out)["pyproject.toml"], out)  # a fixed point
        self.assertEqual(out[:out.index("[tool.crewkit]")], pyproject[:pyproject.index("[tool.crewkit]")])

    def test_an_install_mapping_refuses_a_key_it_does_not_know(self):
        text = (EXAMPLE / "crew.spec.yaml").read_text().replace("\nconfig:\n", "\ninstall: {bin: [x]}\nconfig:\n", 1)
        with self.assertRaisesRegex(generate.SpecError, "install: bin: not one of"):
            generate.files(text, pyproject=(EXAMPLE / "pyproject.toml").read_text())

    def test_the_wake_hook_finds_a_workspace_by_its_settings_file_under_the_layouts_root(self):
        lay = {"root": "agents", "paths": {"facts": "facts/facts.yaml"}}
        self.assertEqual(generate.workspace_marker({"config": {"layout": lay}}), "agents/state/workspace.yaml")
        self.assertEqual(generate.workspace_marker({"config": {"layout": {}}}), "state/workspace.yaml")

    def test_the_same_spec_gives_the_same_bytes(self):
        self.assertEqual(generate.files(self.spec), generate.files(self.spec))


if __name__ == "__main__":
    unittest.main()
