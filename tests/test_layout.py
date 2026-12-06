import tempfile
import unittest
from pathlib import Path

from crewkit.layout import BASE, MAP_CLOSE, WorkspaceLayout, based
from crewkit.sdlc import SDLC_MAP

ROWS = {"root": "agents", "paths": {"map": "AGENTS.md", "state": "state/state.md", "settings": "state/workspace.yaml"},
        "map": {"state/": {"holds": "What is true now.", "load_when": "always"}},
        "sdlc": {"load_when": "at a gate"},
        "legacy": {"root": "agents/old", "moves": {"state.md": "state/state.md", "workspace.yaml": "state/workspace.yaml"}}}


class Layout(unittest.TestCase):
    def test_the_map_is_the_crews_rows_then_the_sdlc_deliverables(self):
        lay = WorkspaceLayout(ROWS, by="x workspace init")
        self.assertEqual(list(lay.map), ["state/", *SDLC_MAP])
        self.assertEqual(lay.map["brief.md"]["load_when"], "at a gate")
        text = lay.render_map()
        self.assertTrue(text.startswith("<!-- map: the crew's config/layout.yaml; rewritten by x workspace init -->\n"
                                        "- `state/`: What is true now.\n"))
        self.assertTrue(text.endswith(MAP_CLOSE))

    def test_a_list_map_is_still_read_as_the_one_form(self):
        lay = WorkspaceLayout({"map": [{"path": "facts/", "holds": "The bank."}]})
        self.assertEqual(lay.map["facts/"], {"holds": "The bank."})
        self.assertIn("- `facts/`: The bank.", lay.render_map())
        self.assertNotIn("load_when", lay.map["brief.md"])

    def test_a_crews_layout_is_read_over_crewkits_base(self):
        lay = WorkspaceLayout({"paths": {"state": "now.md", "facts": "facts.yaml"},
                               "files": [{"path": "design/", "kind": "source", "by": "the crew"}]})
        self.assertEqual((lay.paths["state"], lay.paths["facts"], lay.paths["journal"], lay.paths["map"]),
                         (Path("now.md"), Path("facts.yaml"), Path("journal"), Path("AGENTS.md")))
        rules = [r["path"] for r in lay.data["files"]]
        self.assertEqual(rules[0], "design/")  # the crew's rule first, and BASE's for that path left out
        self.assertEqual(rules.count("design/"), 1)
        self.assertIn("**/.DS_Store", rules)
        self.assertEqual(based(lay.data), lay.data)  # reading it again changes nothing

    def test_the_schema_names_what_repeats_the_base_and_the_old_map_form(self):
        from crewkit import schema

        layout = {"paths": {"state": "state/state.md", "facts": "facts.yaml"}, "map": [{"path": "x/", "holds": "X."}],
                  "files": [BASE["files"][0], {"path": "x/", "kind": "source", "by": "the crew"}]}
        found = [f for f in schema.check({"agents": {}, "tasks": {}, "crew": {}, "tools": {}, "models": {},
                                          "layout": layout}) if f.startswith("layout.yaml")]
        self.assertEqual(found, [
            "layout.yaml: paths.state: crewkit's own (layout.BASE); take it out of the crew's layout",
            "layout.yaml: map: write it as {path: {holds, load_when?}}, one form for every crew",
            "layout.yaml: files: `**/.DS_Store` repeats crewkit's own rule (layout.BASE); take it out of the crew's layout"])

    def test_write_map_rewrites_between_the_markers_only(self):
        lay = WorkspaceLayout(ROWS)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "AGENTS.md"
            self.assertFalse(lay.write_map(Path(d)))
            f.write_text("# Ours\n\n" + lay.map_open + "\n- old\n" + MAP_CLOSE + "\n\ntail\n")
            self.assertTrue(lay.write_map(Path(d)))
            self.assertEqual(f.read_text(), "# Ours\n\n" + lay.render_map() + "\n\ntail\n")
            self.assertFalse(lay.write_map(Path(d)))
            f.write_text("no markers\n")
            self.assertFalse(lay.write_map(Path(d)))

    def test_a_record_is_found_in_this_layout_or_the_legacy_one(self):
        lay = WorkspaceLayout(ROWS)
        self.assertEqual(lay.layouts(), [
            {"workspace": "agents", "state": "agents/state/state.md", "settings": "agents/state/workspace.yaml"},
            {"workspace": "agents/old", "state": "agents/old/state.md", "settings": "agents/old/workspace.yaml"}])
        self.assertIs(lay.layouts(), lay.layouts())
        with tempfile.TemporaryDirectory() as d:
            deep = Path(d) / "src" / "pkg"
            deep.mkdir(parents=True)
            self.assertIsNone(lay.record(deep))
            (Path(d) / "agents" / "old").mkdir(parents=True)
            (Path(d) / "agents" / "old" / "state.md").write_text("x")
            folder, found = lay.record(deep)
            self.assertEqual((folder, found), (Path(d), lay.layouts()[1]))

    def test_without_a_root_the_record_is_the_folder_itself(self):
        lay = WorkspaceLayout({"paths": {"state": "state/state.md", "settings": "state/workspace.yaml"}})
        self.assertEqual(lay.layouts(), [{"workspace": "", "state": "state/state.md", "settings": "state/workspace.yaml"}])
