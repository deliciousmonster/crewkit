"""crewkit.crew.tool: `tool check` holds the commands and the narrative to each other."""
import shutil
import tempfile
import unittest
from pathlib import Path

from crewkit.crew import tool
from crewkit.interview.onboard import set_text

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "examplecrew"


class Tool(unittest.TestCase):
    def setUp(self):
        self.crew = Path(self.enterContext(tempfile.TemporaryDirectory())) / "examplecrew"
        shutil.copytree(EXAMPLE, self.crew, ignore=shutil.ignore_patterns(".venv", "uv.lock"))

    def test_the_example_crew_is_linked(self):
        self.assertEqual(tool.check(EXAMPLE), [])

    def test_check_names_an_untaught_command_and_a_taught_word_that_is_none(self):
        spec = (self.crew / "crew.spec.yaml").read_text()
        (self.crew / "crew.spec.yaml").write_text(set_text(spec, "cli.commands.ghost", "examplecrew.tools.ghost"))
        (self.crew / "skills/example/SKILL.md").write_text(
            (self.crew / "skills/example/SKILL.md").read_text() + "\nRun `examplecrew phantom --ws <ws>`.\n")
        problems = tool.check(self.crew)
        self.assertTrue(any("`examplecrew ghost` is a command no file" in p for p in problems), problems)
        self.assertTrue(any("`examplecrew phantom` is taught" in p for p in problems), problems)

    def test_check_names_a_command_that_runs_crewkits_code(self):
        spec = (self.crew / "crew.spec.yaml").read_text()
        spec = set_text(set_text(spec, "cli.commands.usage", "crewkit.hooks.usage"), "cli.commands.facts", "crewkit.interview.questions")
        (self.crew / "crew.spec.yaml").write_text(spec)
        problems = tool.check(self.crew)
        why = "runs crewkit's code; every crew has crewkit's commands under crewkit's names, so take it out of the spec"
        self.assertEqual([p for p in problems if "crewkit's code" in p],
                         [f"cli.commands.usage: {why}", f"cli.commands.facts: {why}"])
        self.assertFalse(any("`examplecrew usage`" in p or "`examplecrew facts`" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
