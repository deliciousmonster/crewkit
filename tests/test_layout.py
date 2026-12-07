import tempfile
import unittest
from pathlib import Path

from crewkit.layout import BASE, MAP_CLOSE, WorkspaceLayout, based
from crewkit.sdlc import SDLC_MAP

ROWS = {"root": "agents", "paths": {"map": "AGENTS.md", "state": "state/state.md", "settings": "state/workspace.yaml"},
        "map": {"state/": {"holds": "What is true now.", "load_when": "always"}},
        "sdlc": {"load_when": "at a gate"}}


class Layout(unittest.TestCase):
    def test_the_map_is_the_crews_rows_then_the_sdlc_deliverables(self):
        lay = WorkspaceLayout(ROWS, by="x workspace init")
        self.assertEqual(list(lay.map), ["state/", *SDLC_MAP])
        self.assertEqual(lay.map["sdlc/brief.md"]["load_when"], "at a gate")
        text = lay.render_map()
        self.assertTrue(text.startswith("<!-- map: the crew's config/layout.yaml; rewritten by x workspace init -->\n"
                                        "- `state/`: What is true now.\n"))
        self.assertTrue(text.endswith(MAP_CLOSE))

    def test_a_crews_layout_is_read_over_crewkits_base(self):
        lay = WorkspaceLayout({"paths": {"state": "now.md", "facts": "facts.yaml"},
                               "files": [{"path": "sdlc/", "kind": "source", "by": "the crew"}]})
        self.assertEqual((lay.paths["state"], lay.paths["facts"], lay.paths["journal"], lay.paths["map"]),
                         (Path("now.md"), Path("facts.yaml"), Path("journal"), Path("AGENTS.md")))
        self.assertEqual((lay.paths["sdlc"], lay.paths["interview"]), (Path("sdlc"), Path("sdlc/interview.md")))
        rules = [r["path"] for r in lay.data["files"]]
        self.assertEqual(rules[0], "sdlc/")  # the crew's rule first, and BASE's for that path left out
        self.assertEqual(rules.count("sdlc/"), 1)
        self.assertIn("**/__pycache__/", rules)
        self.assertFalse(any("DS_Store" in r or r.startswith("**/Icon") for r in rules), "no OS's own files")
        self.assertEqual(based(lay.data), lay.data)  # reading it again changes nothing

    def test_the_schema_names_what_repeats_the_base_a_list_map_and_an_unknown_key(self):
        from crewkit import schema

        layout = {"paths": {"state": "state/state.md", "facts": "facts.yaml"}, "map": [{"path": "x/", "holds": "X."}],
                  "files": [BASE["files"][0], {"path": "x/", "kind": "source", "by": "the crew"}],
                  "legacy": {"root": "agents/old"}}
        found = [f for f in schema.check({"agents": {}, "tasks": {}, "crew": {}, "tools": {}, "models": {},
                                          "layout": layout}) if f.startswith("layout.yaml")]
        self.assertEqual(found, [
            "layout.yaml: paths.state: crewkit's own (layout.BASE); take it out of the crew's layout",
            "layout.yaml: map: expected a mapping",
            "layout.yaml: legacy: not a layout key (root, paths, map, sdlc, files, generate, workspace, upgrades, "
            "onboard, questions, mail)",
            "layout.yaml: files: `**/__pycache__/` repeats crewkit's own rule (layout.BASE); take it out of the crew's "
            "layout"])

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

    def test_a_record_is_found_at_or_above_a_folder(self):
        lay = WorkspaceLayout(ROWS)
        self.assertEqual(lay.place, {"workspace": "agents", "state": "agents/state/state.md",
                                     "settings": "agents/state/workspace.yaml"})
        with tempfile.TemporaryDirectory() as d:
            deep = Path(d) / "src" / "pkg"
            deep.mkdir(parents=True)
            self.assertIsNone(lay.record(deep))
            (Path(d) / "agents" / "state").mkdir(parents=True)
            (Path(d) / "agents" / "state" / "state.md").write_text("x")
            self.assertIsNone(lay.record(deep), "a record is found by its settings file alone")
            (Path(d) / "agents" / "state" / "workspace.yaml").write_text("x")
            self.assertEqual(lay.record(deep), Path(d))

    def test_a_path_names_its_workspace_from_inside_it_or_from_the_folder_that_holds_it(self):
        lay = WorkspaceLayout(ROWS)
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            (d / "src").mkdir()
            self.assertEqual(lay.workspace_of(d), d / "agents", "a folder with no record names its root/")
            self.assertEqual(lay.workspace_of(d / "agents"), d / "agents")
            (d / "agents/state").mkdir(parents=True)
            (d / "agents/state/workspace.yaml").write_text("x")
            for where in (d, d / "src", d / "agents", d / "agents/state", d / "agents/state/workspace.yaml"):
                self.assertEqual(lay.workspace_of(where), d / "agents", where)
            self.assertEqual(lay.workdir_of(d / "agents"), d)

    def test_without_a_root_the_record_is_the_folder_itself(self):
        lay = WorkspaceLayout({})
        self.assertEqual(lay.place, {"workspace": "", "state": "state/state.md", "settings": "state/workspace.yaml"})
        with tempfile.TemporaryDirectory() as t:
            d = Path(t).resolve()
            (d / "state").mkdir()
            (d / "state/workspace.yaml").write_text("x")
            (d / "facts").mkdir()
            self.assertEqual((lay.workspace_of(d / "facts"), lay.workdir_of(d)), (d, d))
