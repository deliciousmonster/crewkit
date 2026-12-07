"""The factory's last phases on a generated crew: crewkit's generic tools answer through the crew's own command, a
workspace starts, onboards from recorded answers to the same bytes and upgrades across releases, and the crew grows
by `crewkit flow add` and `crewkit onboard add` without a hand edit."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import yaml

from crewkit import app, flow, generate, interview, onboard, rebuild, tool, upload

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "examplecrew"


class Crew(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.crew = base / "examplecrew"
        shutil.copytree(EXAMPLE, self.crew, ignore=shutil.ignore_patterns(".venv", "__pycache__", "uv.lock"))
        self.ws = base / "ws"
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(base / "home")}))

    def run_crew(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = app.main("examplecrew", self.crew, {}, list(argv))
        return code, out.getvalue()

    def answer(self, qid, value=None):
        code, out = self.run_crew("workspace", "interview", str(self.ws), "answer", qid, *([value] if value is not None else []))
        self.assertEqual(code, 0, out)
        return json.loads(out)


def own_word(argv, ws_of) -> int:
    """A crew's own word on one of crewkit's commands, as a layout's `commands:` names it."""
    print("own", *argv, ws_of(argv[-1]) if argv else "")
    return 3


OWN_MAIL = (lambda p: p.add_argument("--n", type=int), lambda m, ws, a: print("mailed", a.n) or 0)


class Words(Crew):
    """A crew adds its own words to crewkit's `workspace`, `questions` and `mail` through the layout's `commands:`, so
    the command stays crewkit's and only the crew's own code is the crew's."""

    def setUp(self):
        super().setUp()
        text = (self.crew / "crew.spec.yaml").read_text()
        text = onboard.set_text(text, "config.layout.workspace.commands", {"own": "test_factory:own_word"})
        text = onboard.set_text(text, "config.layout.questions", {"store": "settings", "commands": {"own": "test_factory:own_word"}})
        text = onboard.set_text(text, "config.layout.mail", {"commands": {"own": "test_factory:OWN_MAIL"}})
        (self.crew / "crew.spec.yaml").write_text(text)
        self.assertEqual(generate.generate(self.crew)[0], 0)
        self.run_crew("workspace", "init", str(self.ws))

    def run_crew(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = app.main("examplecrew", self.crew, {"mail": "crewkit.mail"}, list(argv))  # mail is no default
        return code, out.getvalue()

    def test_the_layouts_words_run_beside_crewkits(self):
        code, out = self.run_crew("workspace", "own", str(self.ws))
        self.assertEqual((code, out.split()), (3, ["own", str(self.ws), str(self.ws)]))
        code, out = self.run_crew("questions", "own", "--ws", str(self.ws))
        self.assertEqual((code, out.split()[0]), (3, "own"))
        code, out = self.run_crew("questions", "list", "--ws", str(self.ws))  # --ws after the word, as flows write it
        self.assertEqual((code, json.loads(out)), (0, {"questions": []}))
        code, out = self.run_crew("mail", "--help")
        self.assertIn("own", out)
        self.assertEqual(self.run_crew("mail", "own", "--ws", str(self.ws), "--n", "2"), (1, ""))  # no account: refused


class Commands(Crew):
    def test_crewkits_tools_answer_through_the_crews_command(self):
        code, out = self.run_crew("flow", "research")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# "))
        code, out = self.run_crew("flow", "nope")
        self.assertNotEqual(code, 0)
        src = self.crew / "README.md"
        code, out = self.run_crew("upload", "stage", str(src), "2026-12-05 Acme - Writer")
        staged = Path(out.strip())
        self.assertEqual(staged, upload.cache_dir("examplecrew") / "2026-12-05 Acme - Writer" / "README.md")
        self.assertTrue(staged.is_file())
        self.assertEqual(self.run_crew("upload", "clear", "2026-12-05 Acme - Writer")[0], 0)
        self.assertFalse(staged.exists())
        for word in ("flow", "upload", "usage", "questions", "workspace", "mail"):
            self.assertIn(word, app.table({}))

    def test_crewkits_commands_run_under_crewkits_names_only(self):
        cmds = {"report": "examplecrew.tools.report"}
        self.assertEqual(app.table(cmds)["mail"], "crewkit.mail")
        self.assertIn("\n  questions ", app.usage("examplecrew", cmds))
        self.assertEqual(app.strays({"usage": "crewkit.usage", "facts": "crewkit.questions", "flow": "mine.flow",
                                     "mail": "crewkit.mail:main"}), ["usage", "facts", "mail"])

    def test_sdlc_init_maps_what_it_writes_through_the_crews_layout(self):
        self.assertEqual(self.run_crew("workspace", "init", str(self.ws))[0], 0)
        agents = self.ws / "AGENTS.md"
        mapped = agents.read_text()
        lay = rebuild.crew_spec(self.crew, "examplecrew").layout
        start, end = mapped.index("<!-- map"), mapped.index("<!-- /map -->")
        agents.write_text(mapped[:start] + lay.map_open + "\n| old |\n" + mapped[end:])
        code, out = self.run_crew("sdlc", "--ws", str(self.ws), "init")
        self.assertEqual(code, 0, out)
        self.assertIn(f"map: {agents} refreshed", out)
        self.assertEqual(agents.read_text(), mapped)
        self.assertTrue((self.ws / "sdlc/brief.md").is_file())
        self.assertEqual(self.run_crew("workspace", "verify", str(self.ws))[0], 0)

    def test_tool_check_still_holds_for_the_generated_crew(self):
        self.assertEqual(tool.check(self.crew), [])


class Workspace(Crew):
    def test_a_workspace_starts_onboards_and_resolves(self):
        code, out = self.run_crew("workspace", "resolve", str(self.ws.parent))
        self.assertFalse(json.loads(out)["exists"])
        code, out = self.run_crew("workspace", "init", str(self.ws))
        info = json.loads(out)
        self.assertTrue(info["exists"])
        self.assertEqual((info["crew"], info["built"], info["version"]), ("examplecrew", "0.1.0", "0.1.0"))
        q = json.loads(self.run_crew("workspace", "interview", str(self.ws), "next")[1])
        self.assertEqual(q["id"], "owner")
        self.answer("owner", "Pat Example")
        self.assertEqual(self.answer("goal", "Weekly briefs on battery chemistry.")["id"], "sources")
        self.assertEqual(self.answer("sources")["id"], "credentials")  # none is the default
        self.assertEqual(self.answer("credentials")["id"], "browser")  # asked: nothing is recorded yet
        self.assertEqual(self.answer("browser", "none")["id"], "vcs")
        self.assertEqual(self.answer("vcs")["id"], "vcs_base")  # a folder outside git: none
        self.assertEqual(self.answer("vcs_base")["id"], "vcs_merge")
        self.assertEqual(self.answer("vcs_merge")["id"], "account_github")
        self.answer("account_github", "")
        self.assertEqual(self.answer("account_git_author", "").get("done"), True)
        self.assertEqual(self.run_crew("workspace", "onboard", str(self.ws))[0], 0)
        info = json.loads(self.run_crew("workspace", "resolve", str(self.ws / "journal"))[1])
        self.assertEqual((info["ws"], info["owner"], info["goal"]),
                         (str(self.ws), "Pat Example", "Weekly briefs on battery chemistry."))
        code, out = self.run_crew("workspace", "verify", str(self.ws))
        self.assertEqual(code, 0, out)

    def test_the_same_recorded_answers_onboard_two_workspaces_to_the_same_bytes(self):
        self.run_crew("workspace", "init", str(self.ws))
        self.answer("owner", "Pat Example")
        self.answer("goal", "Weekly briefs.")
        self.answer("sources")
        self.answer("credentials")
        self.answer("browser", "none")
        self.answer("vcs")
        self.answer("vcs_base")
        self.answer("vcs_merge")
        self.answer("account_github", "")
        self.answer("account_git_author", "")
        self.run_crew("workspace", "onboard", str(self.ws))
        again = self.ws.parent / "again"
        self.run_crew("workspace", "init", str(again))
        for f in ("state/onboard.yaml", "state/onboard.answers.yaml"):  # the recorded answers, replayed
            (again / f).write_text((self.ws / f).read_text())
        self.assertEqual(json.loads(self.run_crew("workspace", "interview", str(again), "next")[1]).get("done"), True)
        self.run_crew("workspace", "onboard", str(again))
        self.assertEqual(rebuild.digest(again), rebuild.digest(self.ws))

    def test_upgrade_runs_each_newer_step_once_then_refreshes(self):
        spec = rebuild.crew_spec(self.crew, "examplecrew")
        rebuild.init(self.ws, spec)
        (self.ws / spec.record).write_text("crew: examplecrew\nversion: 0.0.9\n")
        ran = []
        spec.layout.data["upgrades"] = {"0.0.5": "x:old", "0.1.0": "x:new", "0.2.0": "x:future"}
        real = rebuild.resolve
        step = lambda ref: (lambda ws: ran.append(ref) or [f"{ref} ran"]) if ref.startswith("x:") else real(ref)
        with mock.patch.object(rebuild, "resolve", side_effect=step):
            lines = rebuild.upgrade(self.ws, spec)
        self.assertEqual(ran, ["x:new"])
        self.assertEqual(lines[0], "built by 0.0.9; now examplecrew 0.1.0")
        self.assertIn("refreshed state/build.yaml", lines)
        self.assertEqual(spec.built(self.ws), "0.1.0")
        self.assertEqual(rebuild.upgrade(self.ws, spec), ["built by 0.1.0; now examplecrew 0.1.0"])


class Grow(Crew):
    def test_onboard_add_asks_one_more_thing_and_writes_it_where_it_belongs(self):
        done = onboard.add(self.crew, {"id": "cadence", "ask": "How often should a brief go out?",
                                       "default": "weekly"}, "state/workspace.yaml", "brief.cadence")
        self.assertIn("interviews/onboard.yaml", done)
        self.assertEqual(generate.generate(self.crew, check=True)[0], 0)
        self.assertEqual(interview.check(interview.load(self.crew / "interviews/onboard.yaml")), [])
        self.assertIn("brief:\n  cadence:", (self.crew / "templates/workspace/state/workspace.yaml").read_text())
        with self.assertRaises(ValueError):
            onboard.add(self.crew, {"id": "cadence2", "ask": "?"}, "state/workspace.yaml", "brief.cadence")
        self.run_crew("workspace", "init", str(self.ws))
        self.answer("owner", "Pat")
        self.answer("goal", "Briefs.")
        self.answer("sources")
        self.answer("credentials")
        self.answer("browser", "none")
        self.answer("vcs")
        self.answer("vcs_base")
        self.answer("vcs_merge")
        self.answer("account_github", "")
        self.answer("account_git_author", "")
        self.assertTrue(self.answer("cadence").get("done"))  # no answer takes the default
        self.run_crew("workspace", "onboard", str(self.ws))
        settings = yaml.safe_load((self.ws / "state/workspace.yaml").read_text())
        self.assertEqual(settings["brief"]["cadence"], "weekly")
        self.assertEqual(self.run_crew("workspace", "verify", str(self.ws))[0], 0)

    def test_flow_add_writes_the_frame_and_gives_it_to_the_role(self):
        role = next(iter(yaml.safe_load((self.crew / "crew.spec.yaml").read_text())["config"]["crew"]["roles"]))
        done = flow.add(self.crew, "digest", "Digest", role, "Sums up the week's briefs", ["<ws>/journal/"], ["Read"])
        self.assertIn("skills/example/flows/digest.md", done)
        text = (self.crew / "skills/example/flows/digest.md").read_text()
        self.assertTrue(text.startswith("# Digest\n\n**Reads:** `<ws>/journal/`.\n**Tools:** `Read`.\n"))
        roles = yaml.safe_load((self.crew / "src/examplecrew/config/crew.yaml").read_text())["roles"]
        self.assertIn("digest", roles[role]["claude_code"]["flows"])
        self.assertEqual(generate.generate(self.crew, check=True)[0], 0)
        with self.assertRaises(FileExistsError):
            flow.add(self.crew, "digest", "Digest", role)
        with self.assertRaises(ValueError):
            flow.add(self.crew, "other", "Other", "nobody")


class Documents(unittest.TestCase):
    def test_files_at_and_text_of_read_the_resume_the_owner_picked(self):
        from crewkit import interview_functions as fns

        d = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (d / "state").mkdir()
        (d / "old.md").write_text("Old resume.")
        os.utime(d / "old.md", (1, 1))
        with zipfile.ZipFile(d / "new.docx", "w") as z:
            z.writestr("word/document.xml", '<w:document><w:body><w:p><w:r><w:t>Pat Example</w:t></w:r></w:p>'
                                            '<w:p><w:r><w:t>Engineer</w:t><w:tab/><w:t>2020</w:t></w:r></w:p></w:body></w:document>')
        (d / "notes.json").write_text("{}")
        iv = mock.Mock(out=d / "state" / "onboard.yaml")
        ctx = interview.Ctx({"resume": {"file": "new.docx"}}, {}, iv)
        self.assertEqual([o["value"] for o in fns.files_at(ctx)], ["new.docx", "old.md"])
        self.assertEqual(fns.text_of(ctx, "resume.file"), "Pat Example\nEngineer\t2020")


if __name__ == "__main__":
    unittest.main()
