import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit import crewspec, generate, new

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "examplecrew"


class Generate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.crew = self.tmp / "examplecrew"
        shutil.copytree(EXAMPLE, self.crew, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
        (self.crew / "crew.spec.yaml").unlink()
        cfg = self.crew / "src" / "examplecrew" / "config"
        for f in cfg.glob("*.yaml"):  # as a crew written by hand has them: no generated header
            f.write_text(f.read_text().removeprefix(generate.HEADER))
        (cfg / "agents.yaml").write_text("# The agents.\n# Two lines of comment.\n\n"
                                         + (cfg / "agents.yaml").read_text() + "\n\n")
        self.before = {p.name: p.read_text() for p in cfg.glob("*.yaml")}

    def test_extract_keeps_every_comment_and_generate_writes_the_same_config_back(self):
        text = generate.extract(self.crew)
        self.assertIn("version: 2\nname: examplecrew\nskill: example\n", text)
        self.assertIn("config:\n  agents:\n    # The agents.\n    # Two lines of comment.\n\n    lead:", text)
        (self.crew / "crew.spec.yaml").write_text(text)
        self.assertEqual(generate.generate(self.crew)[0], 0)
        cfg = self.crew / "src" / "examplecrew" / "config"
        for name, before in self.before.items():
            after = (cfg / name).read_text()
            self.assertTrue(after.startswith(generate.HEADER))
            self.assertEqual(after[len(generate.HEADER):], before.rstrip("\n") + "\n", name)
        self.assertEqual(generate.generate(self.crew, check=True), (0, ["spec: 11 files current"]))
        self.assertEqual(generate.extract(self.crew), text)  # a fixed point: extracting again changes nothing

    def test_check_names_each_file_that_drifted_from_the_spec(self):
        (self.crew / "crew.spec.yaml").write_text(generate.extract(self.crew))
        generate.generate(self.crew)
        tools = self.crew / "src" / "examplecrew" / "config" / "tools.yaml"
        tools.write_text(tools.read_text() + "# a hand edit\n")
        self.assertEqual(generate.generate(self.crew, check=True),
                         (1, ["differs from the spec: src/examplecrew/config/tools.yaml"]))

    def test_a_section_whose_text_and_data_disagree_is_refused(self):
        text = generate.extract(self.crew).replace("\n    lead:\n", "\n   lead:\n", 1)
        with self.assertRaises((generate.SpecError, yaml.YAMLError)):
            generate.check_text(text)

    def test_a_version_1_spec_generates_the_config_crewspec_makes(self):
        spec = new.example("deskcrew", "desk")
        out = generate.files(yaml.safe_dump(spec, sort_keys=False))
        self.assertEqual(sorted(out), sorted([*(f"src/deskcrew/config/{f}.yaml" for f in
                                                ("agents", "tasks", "crew", "tools", "models", "layout")),
                                              "src/deskcrew/main.py", "src/deskcrew/guard.py", "src/deskcrew/render.py",
                                              "tests/test_contract.py"]))
        for name, data in crewspec.config(spec).items():
            body = out[f"src/deskcrew/config/{name}.yaml"]
            self.assertEqual(yaml.safe_load(body), data)

    def test_the_install_tables_round_trip_through_the_spec(self):
        before = (self.crew / "pyproject.toml").read_text()
        text = generate.extract(self.crew)
        self.assertIn("\ninstall: {}\n", text)  # the tables are every crew's, so the mapping names nothing
        self.assertEqual(generate.files(text, self.crew)["pyproject.toml"], before)

    def test_a_hand_kept_table_extracts_as_the_install_mapping(self):
        kit = {"name": "x", "repo": "someone/x", "permissions": ["Bash(x *)"],
               "flows": {"path": "skills/x/modes/{flow}.md"},
               "hooks": [{"event": "PreToolUse", "matcher": "Bash", "command": "py {crew_path}/src/x/guard.py pre"},
                         {"event": "Stop", "command": "py -I -m crewkit.stopline x || true"},
                         {"event": "SessionStart", "command": "x memory"}],
               "prerequisites": [{"name": "git", "level": "required"}]}
        self.assertEqual(generate.install_mapping(kit, "x"), {
            "repo": "someone/x", "permissions": ["Bash(x *)"], "flows": "skills/x/modes/{flow}.md",
            "hooks": [{"event": "SessionStart", "command": "x memory"}], "prerequisites": [{"name": "git", "level": "required"}]})
        self.assertEqual(generate.install_mapping({"flows": {"path": "skills/x/flows/{flow}.md"}}, "x"), {})

    def test_the_frame_is_python_that_compiles_and_names_the_spec_s_functions(self):
        text = generate.extract(self.crew).replace("version: 2\n", "version: 2\ncli:\n  commands: {report: examplecrew.tools.report}\n"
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

    def test_an_install_mapping_writes_every_crews_tables_then_the_crews_own(self):
        import tomllib

        text = (EXAMPLE / "crew.spec.yaml").read_text().replace("install: {}\n", """install:
  repo: someone/examplecrew
  hook: uv run --project {crew_path} examplecrew memory
  permissions: ["Bash(example *)"]
  flows: skills/example/modes/{flow}.md
  hooks:
  - {event: SessionStart, command: echo hi}
  prerequisites:
  - {name: gh, level: soft, binaries: [gh], hint: "brew install gh; it says \\"hi\\""}
guard: {stop: examplecrew.checks:gate}
command: example
""", 1)
        pyproject = (EXAMPLE / "pyproject.toml").read_text()
        out = generate.files(text, pyproject=pyproject)["pyproject.toml"]
        kit = tomllib.loads(out)["tool"]["crewkit"]
        self.assertEqual((kit["name"], kit["skills"], kit["bin"], kit["repo"], kit["agents_dir"]),
                         ("examplecrew", ["example"], ["example"], "someone/examplecrew", ".claude/agents"))
        self.assertEqual(kit["hook"], "uv run --project {crew_path} examplecrew memory")
        self.assertEqual(kit["flows"]["path"], "skills/example/modes/{flow}.md")
        self.assertEqual(kit["permissions"], ["Bash(example *)"])
        py = "{crew_path}/.venv/bin/python"
        self.assertEqual([(h["event"], h["command"]) for h in kit["hooks"]], [
            ("PreToolUse", f"{py} {{crew_path}}/src/examplecrew/guard.py pre"),
            ("SubagentStop", f"{py} {{crew_path}}/src/examplecrew/guard.py stop"),
            ("Stop", f"{py} -I -m crewkit.stopline example || true"),
            ("Stop", f"{py} -I -m crewkit.wake stop example --workspace state/workspace.yaml || true"),
            ("SessionStart", "echo hi")])
        self.assertEqual(kit["hooks"][0]["matcher"], generate.MATCHER)
        self.assertEqual(kit["prerequisites"], [{"name": "gh", "level": "soft", "binaries": ["gh"],
                                                 "hint": 'brew install gh; it says "hi"'}])
        self.assertEqual(generate.files(text, pyproject=out)["pyproject.toml"], out)  # a fixed point
        self.assertEqual(out[:out.index("[tool.crewkit]")], pyproject[:pyproject.index("[tool.crewkit]")])

    def test_an_install_mapping_refuses_a_key_it_does_not_know(self):
        text = (EXAMPLE / "crew.spec.yaml").read_text().replace("install: {}\n", "install: {bin: [x]}\n", 1)
        with self.assertRaisesRegex(generate.SpecError, "install: bin: not one of"):
            generate.files(text, pyproject=(EXAMPLE / "pyproject.toml").read_text())

    def test_the_wake_hook_finds_a_workspace_by_its_marker_under_the_layouts_root(self):
        lay = {"root": "agents", "paths": {"state": "state/state.md", "facts": "facts/facts.yaml"}}
        self.assertEqual(generate.workspace_marker({"config": {"layout": lay}}), "agents/state/state.md")
        lay = {"paths": {"facts": "facts/facts.yaml"}, "workspace": {"marker": "facts"}}
        self.assertEqual(generate.workspace_marker({"config": {"layout": lay}}), "facts/facts.yaml")

    def test_the_same_spec_gives_the_same_bytes(self):
        text = generate.extract(self.crew)
        self.assertEqual(generate.files(text), generate.files(text))


if __name__ == "__main__":
    unittest.main()
