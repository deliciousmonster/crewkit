"""crewkit.workspace.rebuild over the example crew: rules classify, the rebuild is a fixed point, sources copy byte for byte,
derived files regenerate, junk drops, an unclassified file stops a rebuild, and `apply` refreshes in place."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crewkit.workspace import rebuild, workspace

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "examplecrew"


def fresh(spec, t: Path) -> Path:
    ws = t / "ws"
    for rel, text in workspace.skeleton(spec.template, "none").items():
        (ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (ws / rel).write_text(text)
    return ws


class Globs(unittest.TestCase):
    def test_glob_semantics(self):
        rx = rebuild.glob_rx
        self.assertTrue(rx("journal/").match("journal/2026-01-01.md"))
        self.assertTrue(rx("**/__pycache__/").match("__pycache__/m.pyc"))
        self.assertTrue(rx("**/__pycache__/").match("a/b/__pycache__/m.pyc"))
        self.assertTrue(rx("applications/*/").match("applications/2026 Acme/x/y.md"))
        self.assertFalse(rx("*.md").match("a/b.md"))
        self.assertFalse(rx("state/*.yaml").match("state/x/y.yaml"))


class Rebuild(unittest.TestCase):
    def setUp(self):
        self.spec = rebuild.crew_spec(EXAMPLE, "examplecrew")
        self.t = Path(self.enterContext(tempfile.TemporaryDirectory()))
        # this machine's global gitignore, as the test sets it: Finder's file and a folder icon
        (self.t / "ignore").write_text("# the OS's own\n.DS_Store\nIcon?\n")
        (self.t / "gitconfig").write_text(f"[core]\n\texcludesFile = {self.t / 'ignore'}\n")
        self.enterContext(mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(self.t / "gitconfig")}))

    def test_the_template_has_rules_and_a_rule_for_each_output(self):
        self.assertEqual(self.spec.generate, ["map"])
        self.assertEqual(self.spec.classify("briefs/2026-01-01-x.md").kind, "source")
        self.assertEqual(self.spec.classify("AGENTS.md").kind, "template")
        self.assertEqual(self.spec.classify("x/__pycache__/m.pyc").kind, "junk")
        self.assertIsNone(self.spec.classify("stray.bin"))

    def test_a_lived_in_workspace_is_a_fixed_point_with_sources_kept(self):
        ws = fresh(self.spec, self.t)
        (ws / "journal").mkdir()
        (ws / "journal/2026-01-01.md").write_text("ran\n")
        (ws / "briefs").mkdir()
        (ws / "briefs/b.md").write_bytes(b"\xff\x00binary-ish")
        (ws / ".DS_Store").write_bytes(b"\0")
        (ws / "journal/Icon\r").write_bytes(b"")
        (ws / "__pycache__").mkdir()
        (ws / "__pycache__/m.pyc").write_bytes(b"\0")
        (ws / "AGENTS.md").write_text((ws / "AGENTS.md").read_text().replace("What is true now", "What was true"))
        first, second = rebuild.verify(ws, self.spec)
        self.assertEqual(first["AGENTS.md"][0], "refreshed")
        self.assertEqual(first["__pycache__/m.pyc"][0], "dropped")
        self.assertNotIn(".DS_Store", first, "the machine's global gitignore: never read")
        self.assertNotIn("journal/Icon\r", first)
        self.assertEqual(first["state/build.yaml"][0], "added")
        self.assertEqual({p: s for p, (s, _) in second.items() if s not in rebuild.KEEP}, {})
        a, b = self.t / "a", self.t / "b"
        rebuild.build(ws, a, self.spec)
        rebuild.build(a, b, self.spec)
        self.assertEqual(rebuild.digest(a), rebuild.digest(b))
        self.assertEqual((a / "briefs/b.md").read_bytes(), b"\xff\x00binary-ish")
        self.assertFalse((a / ".DS_Store").exists())
        self.assertFalse((a / "journal/Icon\r").exists())
        self.assertTrue((ws / ".DS_Store").exists(), "and never deleted from the owner's folder")
        self.assertIn("What is true now", (a / "AGENTS.md").read_text())
        self.assertIn("What was true", (ws / "AGENTS.md").read_text(), "a verify never writes through to the owner")

    def test_an_unclassified_file_stops_a_rebuild_and_fails_verify(self):
        ws = fresh(self.spec, self.t)
        (ws / "stray.bin").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "stray.bin"):
            rebuild.build(ws, self.t / "out", self.spec)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rebuild.main(["verify", str(ws)], self.spec), 1)
        self.assertIn("unclassified stray.bin", out.getvalue())

    def test_verify_names_a_settings_value_outside_crewkits_shape(self):
        ws = fresh(self.spec, self.t)
        settings = ws / self.spec.path("settings")
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text("vcs:\n  commit: local\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rebuild.main(["verify", str(ws)], self.spec), 1)
        self.assertIn("vcs.commit: `local` is not one of yes, no, ask", out.getvalue())
        settings.write_text("vcs:\n  commit: yes\n")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rebuild.main(["verify", str(ws)], self.spec), 0)

    def test_apply_refreshes_derived_files_and_leaves_sources(self):
        ws = fresh(self.spec, self.t)
        (ws / "journal").mkdir()
        (ws / "journal/j.md").write_text("mine\n")
        done = rebuild.apply(ws, self.spec)
        self.assertIn("added state/build.yaml", done)
        self.assertEqual((ws / "journal/j.md").read_text(), "mine\n")
        self.assertEqual(rebuild.apply(ws, self.spec), [])
        record = (ws / "state/build.yaml").read_text()
        self.assertIn("crew: examplecrew", record)

    def test_a_crew_without_a_workspace_command_gets_crewkits(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rebuild.crew_main(["init", str(self.t / "new")], EXAMPLE, "examplecrew"), 0)
            self.assertEqual(rebuild.crew_main(["verify", str(self.t / "new")], EXAMPLE, "examplecrew"), 0)
        self.assertIn("fixed point", out.getvalue())

    def test_init_and_import_work_on_the_layouts_root_in_the_folder_named(self):
        """With a root, a folder names its root/: init starts it there, resolve finds it from inside, and import
        folds a record kept elsewhere into it."""
        import json
        from dataclasses import replace

        spec = rebuild.Spec(replace(self.spec.layout, data={**self.spec.layout.data, "root": "agents"}),
                            self.spec.template, "examplecrew", "1.0.0")
        d = (self.t / "project").resolve()
        (d / "notes/journal").mkdir(parents=True)
        (d / "notes/journal/2026-01-01.md").write_text("ran\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rebuild.main(["init", str(d)], spec), 0)
        self.assertTrue((d / "agents" / spec.marker).is_file(), out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rebuild.main(["resolve", str(d / "agents/state")], spec), 0)
        found = json.loads(out.getvalue())
        self.assertEqual((found["ws"], found["workdir"], found["exists"]), (str(d / "agents"), str(d), True))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rebuild.main(["import", str(d / "agents"), "--from", str(d / "notes"), "--apply"], spec), 0)
        self.assertEqual((d / "agents/journal/2026-01-01.md").read_text(), "ran\n", out.getvalue())
        self.assertIn("nothing committed", out.getvalue())


if __name__ == "__main__":
    unittest.main()
