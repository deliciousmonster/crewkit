import tempfile
import unittest
from pathlib import Path

from crewkit.layout import MAP_CLOSE, WorkspaceLayout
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

    def test_a_list_map_renders_as_a_table(self):
        lay = WorkspaceLayout({"paths": {"agents": "AGENTS.md"}, "map": [{"path": "facts/", "holds": "The bank."}]},
                              style="table", map_key="agents")
        self.assertIn("| Path | What it holds |\n|---|---|\n| `facts/` | The bank. |", lay.render_map())
        self.assertNotIn("load_when", lay.map["brief.md"])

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
