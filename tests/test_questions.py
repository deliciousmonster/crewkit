import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import yaml

from crewkit.interview import questions as facts

BANK = """# The fact bank. A comment the owner's crew wrote, which must survive every change.

person:
  name: Pat Example   # as on the resume
  travel:

roles:
  - id: acme
    company: Acme Data
    facts:
      - id: acme-revenue
        text: Grew revenue 40%.
        source: profile-2026-12
  - id: globex
    company: Globex
    facts: []

retired: []
"""
DAY = date(2026, 12, 5)
# acmecrew's questions block, as its layout names it
LAYOUT = {"paths": {"facts": "facts/facts.yaml", "interviews": "interviews"},
          "questions": {"store": "facts", "archive": "interviews",
                        "places": {"person": "About you", "education": "Education", "target": "What you're looking for",
                                   "positioning": "How you describe yourself", "skills": "Skills",
                                   "publications": "Publications", "form_answers": "Application forms"},
                        "fields": ["person"], "items": {"list": "roles", "label": "company", "facts": "facts"}}}


class Questions(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.ws = Path(d.name)
        (self.ws / "facts").mkdir()
        (self.ws / "facts" / "facts.yaml").write_text(BANK)
        self.store = facts.Store.of(self.ws, LAYOUT)

    def bank(self) -> str:
        return (self.ws / "facts" / "facts.yaml").read_text()

    def test_asking_adds_a_block_at_the_end_and_changes_nothing_above_it(self):
        self.assertEqual(facts.ask(self.store, "acme", "How large was your team?", "Adds a team size.", today=DAY), "q-001")
        self.assertEqual(facts.ask(self.store, "person.travel", "How much travel is fine?", today=DAY), "q-002")
        text = self.bank()
        self.assertTrue(text.startswith(BANK))
        self.assertIn("questions:\n  - id: q-001\n    about: acme\n    asked: 2026-12-05 (lead)\n", text)
        self.assertEqual([q["id"] for q in yaml.safe_load(text)["questions"]], ["q-001", "q-002"])

    def test_a_question_must_point_at_something_in_the_bank_and_not_repeat(self):
        for about in ("nowhere", "education.school", "roles"):
            with self.subTest(about=about), self.assertRaises(facts.Refused):
                facts.ask(self.store, about, "x")
        facts.ask(self.store, "globex", "What did you sell?")
        with self.assertRaises(facts.Refused):
            facts.ask(self.store, "globex", "What did you sell?")

    def test_the_owners_words_are_kept_verbatim_and_a_block_between_keys_stays_put(self):
        (self.ws / "facts" / "facts.yaml").write_text(
            BANK.replace("retired: []\n", "questions: []\n\n# Claims the owner no longer makes.\nretired: []\n"))
        qid = facts.ask(self.store, "acme", "How large was your team?")
        words = 'About 40, "give or take".\n\nTwo of them managed teams.'
        facts.answer(self.store, qid, words, today=DAY)
        data = yaml.safe_load(self.bank())
        q = data["questions"][0]
        self.assertEqual((q["answer"], q["state"], q["answered"]), (words, "answered", "2026-12-05 (owner)"))
        self.assertEqual(data["retired"], [])
        self.assertTrue(self.bank().endswith("\n\n# Claims the owner no longer makes.\nretired: []\n"))

    def test_deferring_needs_no_words_and_answering_does(self):
        qid = facts.ask(self.store, "acme", "How large was your team?")
        with self.assertRaises(facts.Refused):
            facts.answer(self.store, qid, "   ")
        facts.answer(self.store, qid, "", state="deferred")
        self.assertEqual(yaml.safe_load(self.bank())["questions"][0]["state"], "deferred")
        self.assertNotIn("answered:", self.bank())

    def test_filing_moves_the_question_to_the_interview_history_with_the_facts_it_became(self):
        qid = facts.ask(self.store, "acme", "How large was your team?", "Adds a team size.", today=DAY)
        with self.assertRaises(facts.Refused):
            facts.file(self.store, qid, ["acme-revenue"])  # not answered yet
        facts.answer(self.store, qid, "About 40.", today=DAY)
        with self.assertRaises(facts.Refused):
            facts.file(self.store, qid, ["acme-team"])  # no such fact
        path = facts.file(self.store, qid, ["acme-revenue"], today=DAY)
        self.assertEqual(path, self.ws / "interviews" / "2026-12-05.md")
        self.assertIn('## q-001 acme\n- Asked: 2026-12-05 (lead)\n- Question: How large was your team?\n'
                      '- Why: Adds a team size.\n- Answer: "About 40."\n- Answered: 2026-12-05 (owner)\n'
                      '- Filed: 2026-12-05 as acme-revenue\n', path.read_text())
        self.assertEqual(yaml.safe_load(self.bank())["questions"], [])
        self.assertEqual(facts.ask(self.store, "acme", "What did you build?"), "q-002")  # ids never come back

    def test_withdrawing_keeps_the_question_in_the_history(self):
        qid = facts.ask(self.store, "globex", "What did you sell?")
        path = facts.withdraw(self.store, qid, "the profile read answered it", today=DAY)
        self.assertIn("- Withdrawn: 2026-12-05: the profile read answered it\n", path.read_text())
        self.assertEqual(facts.for_console(self.store), {"questions": []})

    def test_the_console_sees_where_each_answer_goes_and_what_it_adds(self):
        facts.ask(self.store, "acme", "How large was your team?", "Adds a team size.")
        facts.ask(self.store, "person.travel", "How much travel is fine?")
        out = facts.for_console(self.store)["questions"]
        self.assertEqual([(q["topic"], q["notes"], q["state"]) for q in out],
                         [("Acme Data", ["What it adds: Adds a team size."], "open"), ("About you", [], "open")])
        json.dumps(out)

    def test_the_cli_reads_the_answer_from_stdin(self):
        import contextlib
        import io
        import sys
        from unittest import mock

        qid = facts.ask(self.store, "acme", "How large was your team?")
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO("About 40.")), contextlib.redirect_stdout(out):
            self.assertEqual(facts.main(["--ws", str(self.ws), "answer", qid], lambda ws: facts.Store.of(Path(ws), LAYOUT)), 0)
        self.assertEqual(out.getvalue(), "q-001: answered\n")
        self.assertEqual(yaml.safe_load(self.bank())["questions"][0]["answer"], "About 40.")


if __name__ == "__main__":
    unittest.main()
