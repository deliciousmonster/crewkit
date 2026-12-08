import io
import json
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import yaml

from crewkit.interview import interview as iv


def fn_flavors(ctx):
    return ["vanilla", "chocolate", {"value": "mint", "label": "Mint", "description": "green"}]


def fn_upper_name(ctx):
    return str(ctx.doc.get("name", "")).upper()


def fn_no_x(ctx):
    return ["no x allowed"] if "x" in str(ctx.value) else []


iv.function("test_flavors")(fn_flavors)
iv.function("test_upper_name")(fn_upper_name)
iv.function("test_no_x")(fn_no_x)

BASIC = """
interview: basic
questions:
  - id: name
    fills: name
    ask: What is it called?
    check: {fn: test_no_x}
  - id: shout
    fills: meta.shout
    needs: [name]
    answer: {fn: test_upper_name}
  - id: flavor
    fills: flavor
    type: choice
    ask: Which flavor for {name}?
    options: {fn: test_flavors}
    default: chocolate
  - id: extras
    fills: extras
    type: multi
    options: [nuts, sprinkles, fudge]
    ask: Toppings?
    default: [nuts]
  - id: cone
    fills: cone
    type: bool
    ask: A cone?
  - id: cone_kind
    fills: cone_kind
    ask: Which cone?
    when: {equals: [cone, true]}
  - id: tagline
    fills: tagline
    needs: [name, flavor]
    answer: {infer: light, prompt: "A tagline for {name}, a {flavor} ice cream."}
    confirm: true
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.calls = []

    def interview(self, text=BASIC, replies=None, **kw):
        path = self.tmp / "q.yaml"
        path.write_text(textwrap.dedent(text))
        replies = list(replies or ["Cold and good."])

        def infer(ref, prompt):
            self.calls.append((ref, prompt))
            return replies.pop(0) if replies else "again"
        kw.setdefault("today", "2026-12-04")
        return iv.Interview(path, self.tmp / "out.yaml", infer=infer, **kw)


class Check(unittest.TestCase):
    def test_a_good_interview_has_no_problems(self):
        self.assertEqual(iv.check(yaml.safe_load(BASIC)), [])

    def test_problems_are_named_by_question(self):
        spec = {"questions": [{"id": "a", "fills": "a", "ask": "?", "needs": ["b"], "bogus": 1},
                              {"id": "a", "type": "nope", "ask": "?"},
                              {"id": "c", "fills": "c", "answer": {"fn": "missing_fn"}},
                              {"id": "d", "fills": "d", "type": "choice", "ask": "?"},
                              {"id": "e", "fills": "e"}]}
        found = iv.check(spec)
        for want in ("a.bogus: not a question parameter", "a.needs: `b` is not an earlier question",
                     "a: id used twice", "a.fills: the path", "a.type: one of", "c.answer: no function `missing_fn`",
                     "d: a choice needs `options`", "e: needs `ask`"):
            self.assertTrue(any(f.startswith(want) for f in found), (want, found))

    def test_the_crew_interview_crewkit_ships_holds_up(self):
        path = iv.find("crew")
        self.assertEqual(iv.check(iv.load(path), path.parent), [])


class Parse(unittest.TestCase):
    def test_types(self):
        opts = iv.options_of(["a", "b"])
        self.assertEqual(iv.parse({"type": "choice"}, "b", opts), ("b", []))
        self.assertEqual(iv.parse({"type": "choice"}, "z", opts)[1], ["one of: a, b"])
        self.assertEqual(iv.parse({"type": "choice", "other": True}, "z", opts), ("z", []))
        self.assertEqual(iv.parse({"type": "multi"}, "a, b", opts), (["a", "b"], []))
        self.assertEqual(iv.parse({"type": "multi"}, "[a, c]", opts)[1], ["not an option: c"])
        self.assertEqual(iv.parse({"type": "list"}, "none"), ([], []))  # the question says "none is fine"
        self.assertEqual(iv.parse({"type": "bool"}, "Yes"), (True, []))
        self.assertEqual(iv.parse({"type": "number"}, "12"), (12, []))
        self.assertEqual(iv.parse({"type": "cron"}, "0 9 * * 1"), ("0 9 * * 1", []))
        self.assertEqual(iv.parse({"type": "cron"}, "daily")[1], ["five fields: minute hour day month weekday"])
        self.assertEqual(iv.parse({"type": "yaml"}, "```yaml\na: 1\n```"), ({"a": 1}, []))
        self.assertEqual(iv.parse({"type": "text"}, "  ")[1], ["an answer is needed"])


class Engine(Base):
    def test_asks_in_order_derives_what_it_can_and_records_where_each_answer_came_from(self):
        it = self.interview()
        v = it.step()
        self.assertEqual((v["id"], v["kind"], v["progress"]), ("name", "ask", "1 of 6"))
        self.assertEqual(it.answer("name", "box")["errors"], ["no x allowed"])
        v = it.answer("name", "Polar")["next"]
        self.assertEqual(v["id"], "flavor")  # shout was derived without asking
        self.assertEqual(v["ask"], "Which flavor for Polar?")
        self.assertEqual([o["value"] for o in v["options"]], ["vanilla", "chocolate", "mint"])
        self.assertEqual(v["default"], "chocolate")
        v = it.answer("flavor")["next"]  # the default
        v = it.answer("extras", ["nuts", "fudge"])["next"]
        v = it.answer("cone", "no")["next"]
        self.assertEqual((v["id"], v["kind"], v["draft"]), ("tagline", "confirm", "Cold and good."))
        self.assertIn("A tagline for Polar, a chocolate ice cream.", self.calls[0][1])
        self.assertIsNone(it.answer("tagline", accept=True)["next"])
        out = yaml.safe_load((self.tmp / "out.yaml").read_text())
        self.assertEqual(out, {"name": "Polar", "meta": {"shout": "POLAR"}, "flavor": "chocolate",
                               "extras": ["nuts", "fudge"], "cone": False, "tagline": "Cold and good."})
        rec = yaml.safe_load((self.tmp / "out.answers.yaml").read_text())["answers"]
        self.assertEqual(rec["name"]["source"], "answered")
        self.assertEqual((rec["shout"]["source"], rec["shout"]["fn"]), ("derived", "test_upper_name"))
        self.assertEqual(rec["flavor"]["source"], "default")
        self.assertEqual((rec["tagline"]["source"], rec["tagline"]["model"]), ("inferred", "light"))
        self.assertNotIn("cone_kind", rec)

    def test_when_asks_a_question_only_when_it_holds(self):
        it = self.interview()
        for qid, val in (("name", "P"), ("flavor", "mint"), ("extras", []), ("cone", "yes")):
            it.answer(qid, val)
        self.assertEqual(it.step()["id"], "cone_kind")

    def test_resumes_from_its_record_and_a_seed_skips_what_it_holds(self):
        it = self.interview()
        it.answer("name", "Polar")
        again = self.interview()
        self.assertEqual(again.step()["id"], "flavor")
        seeded = iv.Interview(self.tmp / "q.yaml", self.tmp / "s.yaml", seed={"flavor": "mint", "extras": ["nuts"]},
                              infer=lambda r, p: "x")
        seeded.answer("name", "Polar")
        self.assertEqual(seeded.step()["id"], "cone")

    def test_only_the_open_question_can_be_answered(self):
        it = self.interview()
        self.assertEqual(it.answer("flavor", "mint")["errors"], ["the open question is `name`, not `flavor`"])

    def test_a_draft_can_be_edited_or_redone_with_a_note(self):
        it = self.interview(replies=["First.", "Second, shorter."])
        for qid, val in (("name", "P"), ("flavor", "mint"), ("extras", []), ("cone", "no")):
            it.answer(qid, val)
        v = it.answer("tagline", redo="shorter")["next"]
        self.assertEqual(v["draft"], "Second, shorter.")
        self.assertIn("## Correction\n\nshorter", self.calls[-1][1])
        it.answer("tagline", "My own words.")
        rec = yaml.safe_load((self.tmp / "out.answers.yaml").read_text())["answers"]
        self.assertEqual((rec["tagline"]["value"], rec["tagline"]["source"]), ("My own words.", "inferred+edited"))

    def test_an_inference_that_fails_its_check_is_retried_once_then_asked(self):
        text = """
        interview: t
        questions:
          - id: word
            fills: word
            answer: {infer: light, prompt: "A word."}
            check: {fn: test_no_x}
        """
        it = self.interview(text, replies=["xylophone", "xenon"])
        v = it.step()
        self.assertEqual(len(self.calls), 2)
        self.assertIn("Your last reply had these problems", self.calls[1][1])
        self.assertEqual((v["kind"], v["errors"], v["default"]), ("ask", ["no x allowed"], "xenon"))
        self.assertIsNone(it.answer("word", "neon")["next"])

    def test_an_inference_that_passes_without_confirm_is_settled_without_asking(self):
        text = """
        interview: t
        questions:
          - id: n
            fills: n
            type: number
            answer: {infer: light, prompt: "A number."}
        """
        it = self.interview(text, replies=["```\n42\n```"])
        self.assertIsNone(it.step())
        self.assertEqual(yaml.safe_load((self.tmp / "out.yaml").read_text()), {"n": 42})

    def test_agent_mode_hands_the_inference_to_the_caller_and_still_checks_it(self):
        it = self.interview(agent=True)
        for qid, val in (("name", "P"), ("flavor", "mint"), ("extras", []), ("cone", "no")):
            it.answer(qid, val)
        v = it.step()
        self.assertEqual((v["kind"], v["model"]), ("draft", "light"))
        self.assertIn("A tagline for P, a mint ice cream.", v["prompt"])
        self.assertEqual(self.calls, [])
        v = it.answer("tagline", "Agent words.")["next"]  # confirm: the owner sees it next
        self.assertEqual((v["kind"], v["draft"]), ("confirm", "Agent words."))
        it.answer("tagline", accept=True)
        rec = yaml.safe_load((self.tmp / "out.answers.yaml").read_text())["answers"]
        self.assertEqual(rec["tagline"]["source"], "agent")

    def test_inputs_are_read_into_the_prompt_from_the_output_folder(self):
        (self.tmp / "notes.md").write_text("Did things.")
        text = """
        interview: t
        questions:
          - id: s
            fills: s
            inputs: [notes.md]
            answer: {infer: deep, prompt: "Summarize."}
        """
        self.interview(text, replies=["Did."]).step()
        self.assertIn("## Input: notes.md\n\nDid things.", self.calls[0][1])


class Determinism(Base):
    def drive(self, folder, infer):
        path = self.tmp / "q.yaml"
        path.write_text(textwrap.dedent(BASIC))
        it = iv.Interview(path, folder / "out.yaml", infer=infer, today="2026-12-04")
        for qid, val in (("name", "Polar"), ("flavor", "mint"), ("extras", ["fudge"]), ("cone", "no")):
            it.answer(qid, val)
        it.answer("tagline", accept=True)
        return (folder / "out.yaml").read_bytes(), (folder / "out.answers.yaml").read_bytes()

    def test_the_same_answers_and_recorded_replies_give_the_same_bytes(self):
        replies = self.tmp / "replies.yaml"
        first = self.drive(self.tmp / "a", iv.Replay(replies, lambda r, p: "Fresh."))
        (self.tmp / "b").mkdir()
        again = self.drive(self.tmp / "b", iv.Replay(replies, strict=True))
        self.assertEqual(first, again)

    def test_a_strict_replay_refuses_a_prompt_it_has_not_seen(self):
        with self.assertRaises(iv.InterviewError):
            iv.Replay(self.tmp / "none.yaml", strict=True)("light", "new prompt")


class Channels(Base):
    def test_the_terminal_numbers_options_marks_the_recommended_and_takes_enter_as_the_default(self):
        it = self.interview()
        said = []
        script = iter(["Polar", "", "1 3", "n", "a"])
        iv.run(it, read=lambda prompt: next(script), say=said.append)
        out = yaml.safe_load((self.tmp / "out.yaml").read_text())
        self.assertEqual((out["flavor"], out["extras"], out["cone"]), ("chocolate", ["nuts", "fudge"], False))
        self.assertIn("  2. chocolate (Recommended)", said)
        self.assertIn("  3. Mint: green", said)

    def test_next_and_answer_speak_json(self):
        path = self.tmp / "q.yaml"
        path.write_text(textwrap.dedent(BASIC))
        out = self.tmp / "o.yaml"

        def cli(*args):
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = iv.main(list(args))
            return code, json.loads(buf.getvalue())
        self.assertEqual(cli("next", str(path), "--out", str(out))[1]["id"], "name")
        code, body = cli("answer", str(path), "--out", str(out), "name", "box")
        self.assertEqual((code, body), (1, {"errors": ["no x allowed"]}))
        code, body = cli("answer", str(path), "--out", str(out), "name", "Polar")
        self.assertEqual((code, body["id"]), (0, "flavor"))
        self.assertEqual(cli("status", str(path), "--out", str(out))[1]["answered"], ["name", "shout"])


if __name__ == "__main__":
    unittest.main()


class CrewInterview(Base):
    """crewkit's crew interview, with a stub model answering from the example spec, gives a spec crewkit new takes."""

    def test_it_writes_a_spec_that_generates_a_crew(self):
        from crewkit.crew import crewspec
        from crewkit.machine import new

        example = new.example("deskcrew", "desk")

        def infer(ref, prompt):
            self.calls.append((ref, prompt))
            if prompt.startswith("A short lowercase name"):
                return "deskcrew"
            for key in ("flows", "connections", "roles"):
                if f"designing the {key}" in prompt or f"assigning the {key}" in prompt or (
                        key == "connections" and "connects to" in prompt):
                    return yaml.safe_dump(example[key])
            raise AssertionError(prompt[:80])
        it = iv.Interview(iv.find("crew"), self.tmp / "crew.spec.yaml", infer=infer, today="2026-12-04")
        v = it.answer("purpose", example["purpose"])["next"]
        self.assertEqual((v["id"], v["default"]), ("record", "folder"))
        v = it.answer("record")["next"]
        self.assertEqual((v["id"], v["default"]), ("knowledge", []))
        v = it.answer("knowledge")["next"]
        self.assertEqual((v["id"], v["default"]), ("name", "deskcrew"))
        v = it.answer("name")["next"]
        self.assertEqual((v["id"], v["default"]), ("skill", "desk"))
        v = it.answer("skill")["next"]
        self.assertEqual((v["id"], v["kind"]), ("flows", "confirm"))
        v = it.answer("flows", accept=True)["next"]
        self.assertEqual(v["id"], "connections")
        self.assertIn("## Input: what this machine has", self.calls[-1][1])
        v = it.answer("connections", accept=True)["next"]
        v = it.answer("roles", accept=True)["next"]
        self.assertEqual((v["id"], v["draft"]), ("approvals", {"mail": {
            "description": "Leave the brief as a draft email in the owner's mail. (asked each time)",
            "rules": ["mcp__claude_ai_Gmail__create_draft"]}}))
        v = it.answer("approvals", accept=True)["next"]
        v = it.answer("never", ["mcp__claude_ai_Gmail__send_message"])["next"]
        self.assertEqual((v["id"], set(v["draft"])), ("outputs", {"briefs/"}))
        v = it.answer("outputs", accept=True)["next"]
        self.assertEqual(it.answer("schedules", example["schedules"])["next"], None)
        spec = crewspec.load(self.tmp / "crew.spec.yaml")
        self.assertEqual(crewspec.check(spec), [])
        self.assertIn("skills/desk/flows/research.md", crewspec.skill_files(spec))
        for key in ("flows", "roles", "connections", "capabilities", "never", "schedules"):
            self.assertEqual(spec[key], example[key], key)

    def test_through_an_agent_it_writes_the_same_spec_as_from_a_terminal(self):
        """The factory's Project 1 acceptance: the agent writes each draft the terminal's model would, and the spec
        comes out byte for byte the same."""
        from crewkit.machine import new

        example = new.example("deskcrew", "desk")

        def model(prompt):
            if prompt.startswith("A short lowercase name"):
                return "deskcrew"
            for key in ("flows", "connections", "roles"):
                if f"designing the {key}" in prompt or f"assigning the {key}" in prompt or (
                        key == "connections" and "connects to" in prompt):
                    return yaml.safe_dump(example[key])
            raise AssertionError(prompt[:80])

        given = {"purpose": example["purpose"], "never": ["mcp__claude_ai_Gmail__send_message"],
                 "schedules": example["schedules"]}

        def run(folder: Path, agent: bool) -> bytes:
            folder.mkdir()
            it = iv.Interview(iv.find("crew"), folder / "crew.spec.yaml", agent=agent, today="2026-12-04",
                              infer=None if agent else (lambda ref, prompt: model(prompt)))
            v = it.step()
            while v is not None:
                if v.get("kind") == "draft":  # the agent's turn: it writes what the prompt asks
                    v = it.answer(v["id"], yaml.safe_load(model(v["prompt"])) if v.get("type") == "yaml" else model(v["prompt"]).strip())["next"]
                elif v.get("kind") == "confirm":
                    v = it.answer(v["id"], accept=True)["next"]
                elif "default_prompt" in v and v["id"] not in given:  # the agent proposes the default the terminal's model would, and the owner takes it
                    got = it.answer(v["id"], model(v["default_prompt"]))
                    v = got["next"]
                else:
                    got = it.answer(v["id"], given[v["id"]]) if v["id"] in given else it.answer(v["id"])
                    self.assertIn("next", got, (v["id"], got))
                    v = got["next"]
            return (folder / "crew.spec.yaml").read_bytes()

        self.assertEqual(run(self.tmp / "agent", True), run(self.tmp / "terminal", False))

    def test_a_flows_draft_that_breaks_crewspec_is_refused(self):
        def infer(ref, prompt):
            return "deskcrew" if prompt.startswith("A short") else "research: {title: R}"
        it = iv.Interview(iv.find("crew"), self.tmp / "crew.spec.yaml", infer=infer)
        it.answer("purpose", "A desk.")
        it.answer("record")
        it.answer("knowledge")
        it.answer("name")
        v = it.answer("skill")["next"]
        self.assertEqual(v["kind"], "ask")
        self.assertTrue(any("missing `description`" in e for e in v["errors"]), v["errors"])
