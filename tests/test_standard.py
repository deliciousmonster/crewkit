"""crewkit.standard: crewkit and the example crew hold it, and each rule catches what it names."""
import shutil
import tempfile
import unittest
from pathlib import Path

from crewkit import standard

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "examplecrew"


class Holds(unittest.TestCase):
    def test_crewkit_holds_the_standard(self):
        self.assertEqual(standard.repo_problems(ROOT, "crewkit"), [])

    def test_the_example_crew_holds_the_standard(self):
        self.assertEqual(standard.repo_problems(EXAMPLE, "crew"), [])

    def test_the_docs_page_names_every_required_entry_and_section(self):
        page = (ROOT / "docs" / "standard.md").read_text()
        for name in (*standard.REPO_REQUIRED, *standard.README_SECTIONS, *standard.AGENTS_SECTIONS):
            self.assertIn(name.rstrip("/"), page)


class Catches(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()) / "crew"
        self.addCleanup(shutil.rmtree, self.d.parent)
        shutil.copytree(EXAMPLE, self.d)

    def problems(self):
        return standard.repo_problems(self.d, "crew")

    def test_a_stray_file_at_the_top(self):
        (self.d / "MAINTAINING.md").write_text("# notes\n")
        self.assertEqual([p.split(":")[0] for p in self.problems()], ["MAINTAINING.md"])

    def test_a_missing_file(self):
        (self.d / "CHANGELOG.md").unlink()
        self.assertEqual(self.problems(), ["CHANGELOG.md: missing at the top of the repository"])

    def test_claude_md_that_says_more_than_the_pointer(self):
        (self.d / "CLAUDE.md").write_text("@AGENTS.md\nAlso: be nice.\n")
        self.assertIn("CLAUDE.md: holds anything but `@AGENTS.md`; what it says belongs in AGENTS.md", self.problems())

    def test_readme_sections_missing_or_out_of_order(self):
        readme = self.d / "README.md"
        text = readme.read_text()
        readme.write_text(text.replace("## Usage", "## Use"))
        self.assertIn("README.md: no `## Usage`", self.problems())
        readme.write_text(text.replace("## Quickstart", "## Q").replace("## License", "## Quickstart\n\nx\n\n## License"))
        self.assertIn("README.md: its sections are not in the order " + ", ".join(standard.README_SECTIONS),
                      self.problems())

    def test_a_changelog_without_the_current_version(self):
        (self.d / "CHANGELOG.md").write_text("# Changelog\n\n## 0.0.9\n")
        self.assertIn("CHANGELOG.md: no `## 0.1.0` entry for the version pyproject.toml names", self.problems())

    def test_a_workspace_template_without_its_pointer(self):
        (self.d / "templates/workspace/CLAUDE.md").unlink()
        self.assertIn("templates/workspace/CLAUDE.md: missing; it holds `@AGENTS.md`", self.problems())


class Layouts(unittest.TestCase):
    MAP = {"state/state.md": {"holds": "x"}, "briefs/": {"holds": "x"}}

    def check(self, *paths):
        return standard.layout_problems({"map": self.MAP, "files": [{"path": p, "kind": "source", "by": "x"} for p in paths]})

    def test_mapped_folders_crewkits_own_and_any_depth_pass(self):
        self.assertEqual(self.check("briefs/", "state/", "archive/", "sdlc/", "**/.gitignore", ".claude/"), [])

    def test_a_top_level_pattern_and_an_unmapped_folder_fail(self):
        self.assertEqual(self.check("*.md", "deck/"), [
            "files: *.md: a pattern at the top of the workspace; name the folder or file",
            "files: deck/: deck/ is not in the map; map it or drop the rule"])


if __name__ == "__main__":
    unittest.main()
