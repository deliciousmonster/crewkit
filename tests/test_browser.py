import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit.workspace import browser


class Browser(unittest.TestCase):
    def setUp(self):
        self.settings = Path(tempfile.mkdtemp()) / "state" / "workspace.yaml"
        self.settings.parent.mkdir()
        self.settings.write_text("# kept\nvcs:\n  kind: git\n")

    def test_unasked_says_to_ask(self):
        s = browser.summary(self.settings, "examplecrew")
        self.assertIsNone(s["agent"])
        self.assertIn("Ask the owner whether the Claude in Chrome extension is installed", s["check"])
        self.assertIn("examplecrew browser --ws <ws> set", s["check"])

    def test_recorded_says_to_verify_each_session(self):
        browser.record(self.settings, "claude-in-chrome", "2026-12-07")
        browser.record(self.settings, "claude-in-chrome", "2026-12-08")
        doc = yaml.safe_load(self.settings.read_text())
        self.assertEqual(str(doc["browser"]["decided"]), "2026-12-08")
        self.assertIn("# kept", self.settings.read_text())
        self.assertIn(browser.PROBE, browser.summary(self.settings)["check"])
        self.assertEqual(browser.problems(doc), [])
        self.assertTrue(browser.problems({"browser": {"agent": "gemini"}}))

    def test_onboarding_records_the_answer(self):
        self.assertEqual(browser.onboarded(Path("."), {"browser": "none"}, self.settings), ["browser: none"])
        self.assertIn("No browser", browser.summary(self.settings)["check"])
        self.assertEqual(browser.onboarded(Path("."), {}, self.settings), [])


if __name__ == "__main__":
    unittest.main()
