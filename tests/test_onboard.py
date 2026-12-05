"""crewkit.onboard: answers written into a workspace's YAML keep its comments, read back the same, and a missing key
is added under its parent."""
import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit import onboard

SETTINGS = """# How the folder is kept.
vcs:
  kind: git
  commit: ask        # yes, no or ask
  push: ask

# Mail.
mail:

person:
  name:              # as on the resume
  languages: []
"""
LAYOUT = {"onboard": {"writes": {"state/workspace.yaml": {"vcs.commit": "vcs.commit", "mail": "mail",
                                                           "person.name": "owner.name", "person.languages": "owner.languages",
                                                           "clone_root": "clone_root"}}}}


class SetText(unittest.TestCase):
    def test_a_scalar_keeps_its_comment_and_column(self):
        out = onboard.set_text(SETTINGS, "vcs.commit", "yes")
        self.assertIn("  commit: 'yes'      # yes, no or ask\n", out)
        self.assertIn("# How the folder is kept.", out)

    def test_a_mapping_is_written_as_a_block(self):
        out = onboard.set_text(SETTINGS, "mail", {"source": "imap", "address": "pat@example.com"})
        self.assertEqual(yaml.safe_load(out)["mail"], {"source": "imap", "address": "pat@example.com"})
        self.assertIn("\n\nperson:", out, "the blank line before the next key stays")

    def test_a_list_and_a_missing_key(self):
        out = onboard.set_text(SETTINGS, "person.languages", ["en", "es"])
        out = onboard.set_text(out, "clone_root", "~/src")
        out = onboard.set_text(out, "vcs.base", "origin/dev")
        doc = yaml.safe_load(out)
        self.assertEqual(doc["person"]["languages"], ["en", "es"])
        self.assertEqual(doc["clone_root"], "~/src")
        self.assertEqual(doc["vcs"]["base"], "origin/dev")
        self.assertEqual(doc["vcs"]["push"], "ask")

    def test_values_that_need_quoting_survive(self):
        for value in ["yes", "a: b", "# not a comment", "Denver, CO", True, 60, "it's"]:
            out = onboard.set_text(SETTINGS, "person.name", value)
            self.assertEqual(yaml.safe_load(out)["person"]["name"], value, value)


class ApplyExtract(unittest.TestCase):
    def test_apply_then_extract_is_the_answers(self):
        answers = {"vcs": {"commit": "yes"}, "mail": {"source": "imap", "address": "pat@example.com"},
                   "owner": {"name": "Pat Doe", "languages": ["en"]}, "clone_root": "~/src"}
        with tempfile.TemporaryDirectory() as t:
            f = Path(t, "state/workspace.yaml")
            f.parent.mkdir()
            f.write_text(SETTINGS)
            self.assertEqual(onboard.apply(Path(t), LAYOUT, answers), ["state/workspace.yaml"])
            self.assertEqual(onboard.extract(Path(t), LAYOUT), answers)
            self.assertEqual(onboard.apply(Path(t), LAYOUT, answers), [], "the same answers change nothing")
            self.assertIn("# as on the resume", f.read_text())


if __name__ == "__main__":
    unittest.main()
