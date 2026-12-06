"""crewkit.tool: `tool add` writes a tool that the crew's own contract accepts, and `tool check` holds the commands
and the narrative to each other."""
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit import generate, tool

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "examplecrew"
ANSWERS = {"name": "digest", "purpose": "Writes a weekly digest of the briefs.", "flow": "skills/example/SKILL.md",
           "usage": "`examplecrew digest --ws <ws>` writes the week's digest.", "writes": "digests/*.md"}


class Tool(unittest.TestCase):
    def setUp(self):
        self.crew = Path(self.enterContext(tempfile.TemporaryDirectory())) / "examplecrew"
        shutil.copytree(EXAMPLE, self.crew, ignore=shutil.ignore_patterns(".venv", "uv.lock"))

    def test_the_example_crew_is_linked(self):
        self.assertEqual(tool.check(EXAMPLE), [])

    def test_add_writes_a_tool_the_crew_accepts(self):
        tool.add(self.crew, ANSWERS)
        spec = yaml.safe_load((self.crew / "crew.spec.yaml").read_text())
        self.assertEqual(spec["cli"]["commands"]["digest"], "examplecrew.tools.digest")
        self.assertIn('"digest": "examplecrew.tools.digest"', (self.crew / "src/examplecrew/main.py").read_text())
        self.assertTrue((self.crew / "src/examplecrew/tools/digest.py").is_file())
        self.assertTrue((self.crew / "tests/test_digest.py").is_file())
        self.assertIn("## `examplecrew digest`", (self.crew / "skills/example/SKILL.md").read_text())
        layout = yaml.safe_load((self.crew / "src/examplecrew/config/layout.yaml").read_text())
        rules = [r["path"] for r in layout["files"]]
        self.assertLess(rules.index("digests/*.md"), rules.index("briefs/"))
        self.assertEqual(rules[0], "digests/*.md")  # the junk rules are crewkit's (layout.BASE), matched first anyway
        self.assertEqual(generate.generate(self.crew, check=True)[0], 0)
        self.assertEqual(tool.check(self.crew), [])

    def test_add_checks_before_it_writes(self):
        before = (self.crew / "crew.spec.yaml").read_text()
        with self.assertRaisesRegex(ValueError, "already a command"):
            tool.add(self.crew, ANSWERS | {"name": "render"})
        with self.assertRaises(FileNotFoundError):
            tool.add(self.crew, ANSWERS | {"flow": "skills/example/nope.md"})
        self.assertEqual((self.crew / "crew.spec.yaml").read_text(), before)
        self.assertFalse((self.crew / "src/examplecrew/tools").exists())
        self.assertEqual(len(tool.add(self.crew, ANSWERS, check=True)), 5)
        self.assertFalse((self.crew / "src/examplecrew/tools").exists())

    def test_check_names_an_untaught_command_and_a_taught_word_that_is_none(self):
        spec = (self.crew / "crew.spec.yaml").read_text()
        (self.crew / "crew.spec.yaml").write_text(tool.spec_text(spec, "ghost", "examplecrew.tools.ghost"))
        (self.crew / "skills/example/SKILL.md").write_text(
            (self.crew / "skills/example/SKILL.md").read_text() + "\nRun `examplecrew phantom --ws <ws>`.\n")
        problems = tool.check(self.crew)
        self.assertTrue(any("`examplecrew ghost` is a command no file" in p for p in problems), problems)
        self.assertTrue(any("`examplecrew phantom` is taught" in p for p in problems), problems)

    def test_check_names_a_command_that_runs_crewkits_code(self):
        spec = (self.crew / "crew.spec.yaml").read_text()
        spec = tool.spec_text(tool.spec_text(spec, "usage", "crewkit.usage"), "facts", "crewkit.questions")
        (self.crew / "crew.spec.yaml").write_text(spec)
        problems = tool.check(self.crew)
        why = "runs crewkit's code; every crew has crewkit's commands under crewkit's names, so take it out of the spec"
        self.assertEqual([p for p in problems if "crewkit's code" in p],
                         [f"cli.commands.usage: {why}", f"cli.commands.facts: {why}"])
        self.assertFalse(any("`examplecrew usage`" in p or "`examplecrew facts`" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
