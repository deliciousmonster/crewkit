"""What makes generating a crew and a workspace declarative (crewkit 0.53.0): source names and scopes, shallow sparse
git sources, a project as its own source, launchers in rules, keys given to a command, `spec check`, and a
workspace started from a spec."""
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import yaml

from crewkit import credentials, crewspec, guard, knowledge, new
from tests.test_factory import Crew

GIT = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env=GIT, check=True, capture_output=True, text=True).stdout


def repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    for rel in ("docs/a.md", "docs/b.md", "src/x.py", "README.md"):
        (path / rel).parent.mkdir(parents=True, exist_ok=True)
        (path / rel).write_text(f"# {rel}\n\n## Part\n")
    git(path, "add", "-A")
    git(path, "-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "one")
    return path


class Names(unittest.TestCase):
    def test_a_default_name_is_the_brand_and_what_it_holds(self):
        self.assertEqual([knowledge.name_of(u) for u in (
            "https://example.com/docs", "https://docs.example.org/en/", "https://github.com/a/my.lib",
            "https://example.com/blog", "../docs")], ["example-docs", "example-docs", "mylib", "example-blog", "docs"])

    def test_a_name_has_no_dots(self):
        self.assertIsNone(knowledge.NAME.match("my.lib"))

    def test_the_scope_is_the_url_itself_unless_it_names_a_file(self):
        self.assertEqual(knowledge._scope("https://example.com/docs"), "https://example.com/docs")
        self.assertEqual(knowledge._scope("https://example.com/docs/index.html"), "https://example.com/docs/")
        self.assertTrue(knowledge.in_scope("https://example.com/docs/a", "https://example.com/docs"))
        self.assertTrue(knowledge.in_scope("https://example.com/docs", "https://example.com/docs"))
        self.assertFalse(knowledge.in_scope("https://example.com/docsearch", "https://example.com/docs"))


class GitSources(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.up = repo(self.tmp / "up")
        self.enterContext(mock.patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": "file"}))

    def test_a_git_source_is_one_commit_and_only_its_paths(self):
        home = repo(self.tmp / "home")
        s = knowledge.declare(home, home / "knowledge", f"file://{self.up}", paths=["docs/"])
        knowledge.sync_one(home, home / "knowledge", s)
        dest = home / "knowledge" / knowledge.FOLDER / s["name"]
        self.assertEqual(git(dest, "rev-list", "--count", "HEAD").strip(), "1")
        self.assertTrue((dest / "docs/a.md").is_file())
        self.assertFalse((dest / "src/x.py").exists())
        mods = (home / ".gitmodules").read_text()
        self.assertIn("shallow = true", mods)

    def test_the_projects_own_repository_is_a_folder_source(self):
        home = repo(self.tmp / "proj")
        git(home, "remote", "add", "origin", "https://github.com/someone/proj.git")
        ws = home / "agents"
        (ws / "notes.md").parent.mkdir()
        (ws / "notes.md").write_text("mine\n")
        (home / "node_modules").mkdir()
        (home / "node_modules/x.js").write_text("x")
        s = knowledge.declare(ws, ws / "knowledge", "git@github.com:someone/proj.git")
        self.assertEqual((s["kind"], s["paths"]), ("dir", ["README.md", "docs"]))  # its documentation, not its code
        files = knowledge.dir_files(ws, knowledge.where(ws, ws / "knowledge", s), s)
        self.assertEqual(files, ["README.md", "docs/a.md", "docs/b.md"])

    def test_a_folder_source_in_a_checkout_skips_what_git_ignores_and_the_record(self):
        home = repo(self.tmp / "proj")
        (home / ".gitignore").write_text("node_modules/\n")
        (home / "node_modules").mkdir()
        (home / "node_modules/x.js").write_text("x")
        ws = home / "agents"
        ws.mkdir()
        (ws / "a.md").write_text("a")
        git(home, "add", "-A")
        files = knowledge.dir_files(ws, home, {"kind": "dir", "path": ".."})
        self.assertNotIn("node_modules/x.js", files)
        self.assertFalse(any(f.startswith("agents/") for f in files))
        self.assertIn("src/x.py", files)

    def test_a_spec_source_may_be_a_mapping(self):
        home = self.tmp / "crew"
        home.mkdir()
        s = knowledge.declare_entry(home, home / "knowledge",
                                    {"url": "https://example.com/docs", "limit": 50, "refresh": "30d"})
        self.assertEqual((s["name"], s["limit"], s["refresh"]), ("example-docs", 50, "30d"))
        with self.assertRaises(knowledge.Refused):
            knowledge.declare_entry(home, home / "knowledge", {"url": "https://x.test/", "colour": 1})


class Outline(unittest.TestCase):
    def test_an_outline_indexes_documents_and_never_a_dotfile(self):
        self.assertEqual([f for f in (".gitignore", "README.md", "docs/a.mdx", "LICENSE", "src/x.ts")
                          if knowledge.is_doc(f)], ["README.md", "docs/a.mdx", "LICENSE"])


class Launchers(unittest.TestCase):
    def test_a_rule_holds_whatever_launches_the_command(self):
        rule = "Bash(acme deploy --prod *)"
        for c in ("acme deploy --prod", "npx acme deploy --prod", "npm exec -- acme deploy --prod",
                  "pnpm dlx acme deploy --prod", "bunx acme deploy --prod",
                  "examplecrew credentials --ws ~/w exec -- acme deploy --prod"):
            self.assertTrue(guard.rule_matches(rule, "Bash", c), c)
        self.assertFalse(guard.rule_matches(rule, "Bash", "npx acme deploy"))


class Exec(unittest.TestCase):
    def setUp(self):
        self.ws = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.ws / "state").mkdir()
        self.key = self.ws / "key"
        self.key.write_text("k-1\n")
        self.settings = self.ws / "state/workspace.yaml"

    def test_a_key_is_given_to_the_command_as_its_variable(self):
        credentials.add(self.settings, str(self.key), "a test key", "DEMO_TOKEN")
        self.assertEqual(credentials.environment(self.settings, self.ws), {"DEMO_TOKEN": "k-1"})
        self.assertEqual(credentials.run(self.settings, self.ws, ["sh", "-c", 'test "$DEMO_TOKEN" = k-1']), 0)

    def test_a_command_that_would_print_the_keys_is_refused(self):
        for c in ("x credentials exec -- printenv", 'x credentials exec -- sh -c "echo $DEMO_TOKEN"'):
            self.assertIsNotNone(credentials.touched({"tool_name": "Bash", "tool_input": {"command": c}}, [self.key],
                                                     self.ws), c)
        self.assertIsNone(credentials.touched(
            {"tool_name": "Bash", "tool_input": {"command": "x credentials exec -- acme ls"}}, [self.key], self.ws))

    def test_onboarding_names_a_location_with_what_it_holds(self):
        credentials.onboarded(self.ws, {"credentials": [{"path": str(self.key), "holds": "deploy key", "env": "K"}]},
                              self.settings)
        self.assertEqual(credentials.locations(self.settings),
                         [{"path": str(self.key), "holds": "deploy key", "env": "K"}])


class Spec(unittest.TestCase):
    def test_outputs_never_name_a_folder_every_workspace_keeps(self):
        spec = new.example() | {"outputs": {"knowledge/": "notes", "briefs/": "the briefs"}}
        self.assertTrue(any(p.startswith("outputs.knowledge/") for p in crewspec.check(spec)))

    def test_a_project_crew_keeps_its_record_in_agents(self):
        spec = new.example() | {"record": "project"}
        self.assertEqual(crewspec.check(spec), [])
        self.assertEqual(crewspec.config(spec)["layout"]["root"], "agents")
        files = new.plan(spec)
        self.assertIn("found_sources, args: {up: true}", files["interviews/onboard.yaml"])
        self.assertNotIn("__", files["interviews/onboard.yaml"])
        self.assertNotIn("<crew>", files["interviews/onboard.yaml"])


class Drafts(unittest.TestCase):
    """What a model's draft can't drop: a writing connection's own never list, and folders a flow names."""

    def spec(self, **conn) -> dict:
        return new.example() | {"never": [], "connections": {"acme_deploy": {
            "kind": "cli", "command": "acme", "rules": ["Bash(acme deploy)"], "summary": "Deploy a preview.",
            "writes": True, **conn}}}

    def test_a_writing_connection_says_what_it_never_runs(self):
        self.assertTrue(any("acme_deploy" in p and "never" in p for p in crewspec.check(self.spec())))
        spec = self.spec(never=["Bash(acme deploy --prod *)", "Bash(acme * --prod *)"])
        self.assertFalse(any("never" in p for p in crewspec.check(spec)))
        deny = crewspec.config(spec)["tools"]["never"]["claude_code"]["deny"]
        for c in ("acme deploy --prod", "npx acme deploy --yes --prod", "git push origin main --force"):
            self.assertTrue(any(guard.rule_matches(r, "Bash", c) for r in deny), c)
        self.assertFalse(any(guard.rule_matches(r, "Bash", "acme deploy") for r in deny))

    def test_the_record_is_never_an_output(self):
        spec = new.example() | {"record": "project", "outputs": {"agents/": "agent apps"}}
        self.assertTrue(any(p.startswith("outputs.agents/") for p in crewspec.check(spec)))

    def test_a_flow_names_only_folders_that_something_writes(self):
        spec = new.example()
        flow = next(iter(spec["flows"]))
        spec["flows"][flow] = dict(spec["flows"][flow], starts="The owner picks the latest plans/ entry.")
        self.assertTrue(any("names plans/" in p for p in crewspec.check(spec)))
        spec["flows"][flow]["starts"] = "The owner names a file under the project's app/ folder, or a docs/ page."
        self.assertFalse(any("names" in p for p in crewspec.check(spec)))
        spec["flows"][flow]["starts"] = "A lane branches from origin/dev and pushes lane/x; the notes in plans/a.md."
        self.assertEqual([p for p in crewspec.check(spec) if "names" in p],
                         [f"flows.{flow}: names plans/, which no flow writes; add it to a flow's outputs, or name what holds it"])


class Record(Crew):
    def test_the_map_names_every_folder_a_workspace_keeps(self):
        spec = new.example()
        mapped = crewspec.config(spec)["layout"]["map"]
        for path in ("state/workspace.yaml", "state/decisions.md", "knowledge/", "archive/"):
            self.assertIn(path, mapped)
        self.assertIn("templates/workspace/state/decisions.md", new.plan(spec))

    def test_the_vcs_defaults_keep_what_the_workspace_records(self):
        from crewkit import interview_functions as f

        state = self.ws / "state"
        state.mkdir(parents=True, exist_ok=True)
        ctx = type("Ctx", (), {"folder": state})()
        git(self.ws, "init", "-q", "-b", "trunk")
        self.assertEqual((f.vcs_base_default(ctx), f.vcs_merge_default(ctx)), ("trunk", "direct"))
        (state / "workspace.yaml").write_text("vcs: {base: origin/dev, merge: pr}\n")
        self.assertEqual((f.vcs_base_default(ctx), f.vcs_merge_default(ctx)), ("origin/dev", "pr"))

    def test_onboarding_records_how_the_folder_is_versioned(self):
        git(self.ws.parent, "init", "-q", "-b", "trunk")
        spec = self.ws.parent / "ws.spec.yaml"
        spec.write_text(yaml.safe_dump({"owner": {"name": "Pat"}, "goal": "Briefs.", "sources": [],
                                        "credentials": [], "browser": "none", "vcs": "commit"}))
        code, out = self.run_crew("workspace", "init", str(self.ws), "--spec", str(spec))
        self.assertEqual(code, 3, out)  # the base and the merge rule are asked, each with a default from git
        self.assertIn('"default": "trunk"', out)
        spec.write_text(yaml.safe_dump({"owner": {"name": "Pat"}, "goal": "Briefs.", "sources": [],
                                        "credentials": [], "browser": "none", "vcs": "commit",
                                        "vcs_base": "trunk", "vcs_merge": "direct",
                                        "account_github": "acme-bot", "account_git_author": "Acme Bot <bot@example.com>"}))
        self.assertEqual(self.run_crew("workspace", "init", str(self.ws), "--spec", str(spec))[0], 0)
        vcs = yaml.safe_load((self.ws / "state/workspace.yaml").read_text())["vcs"]
        self.assertEqual({k: vcs[k] for k in ("kind", "base", "merge")},
                         {"kind": "git", "base": "trunk", "merge": "direct"})
        self.assertEqual((vcs["commit"], vcs["push"]), (True, False))  # yes and no, as YAML reads them
        settings = yaml.safe_load((self.ws / "state/workspace.yaml").read_text())
        self.assertEqual(settings["account"], {"github": "acme-bot", "git_author": "Acme Bot <bot@example.com>"})
        self.assertEqual(self.run_crew("workspace", "verify", str(self.ws))[0], 0)


class Standing(unittest.TestCase):
    def spec(self, **conn):
        spec = new.example()
        name = next(n for n, c in spec["connections"].items() if c.get("writes"))
        spec["connections"][name].update(conn)
        role = next(r for r in spec["roles"])
        spec["roles"][role].setdefault("capabilities", []).append(name)
        return spec, name, role

    def test_a_role_holds_a_writing_connection_only_by_a_standing_approval(self):
        spec, name, role = self.spec()
        self.assertTrue(any(p.startswith(f"connections.{name}: {role} holds") for p in crewspec.check(spec)))
        spec["connections"][name]["standing"] = "Yes for its own branches, while the gate passes."
        spec["approvals"] = {}
        self.assertEqual([p for p in crewspec.check(spec) if name in p], [])
        caps = crewspec.config(spec)["tools"]["capabilities"]
        self.assertIn(role, caps[name]["roles"])
        self.assertNotIn(f"approve_{name}", caps)
        self.assertIn("while the gate passes", crewspec.skill_file(spec))

    def test_a_standing_approval_is_not_also_asked_and_needs_words(self):
        spec, name, _ = self.spec(standing="Yes.")
        self.assertIn(f"approvals.send: {name} has a standing approval; it is not also asked each time",
                      crewspec.check(spec))
        spec, name, _ = self.spec(standing=" ")
        spec["approvals"] = {}
        self.assertTrue(any(p.startswith(f"connections.{name}.standing:") for p in crewspec.check(spec)))


class FromSpec(Crew):
    def test_a_workspace_starts_from_its_spec(self):
        spec = self.ws.parent / "ws.spec.yaml"
        spec.write_text(yaml.safe_dump({"owner": {"name": "Pat"}, "goal": "Briefs.", "sources": [],
                                        "credentials": [], "browser": "none", "vcs": "none",
                                        "vcs_base": "", "vcs_merge": "direct",
                                        "account_github": "", "account_git_author": ""}))
        code, out = self.run_crew("workspace", "init", str(self.ws), "--spec", str(spec))
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(self.run_crew("workspace", "resolve", str(self.ws))[1])["owner"], "Pat")

    def test_a_question_the_spec_leaves_out_is_asked(self):
        spec = self.ws.parent / "ws.spec.yaml"
        spec.write_text(yaml.safe_dump({"owner": {"name": "Pat"}}))
        code, out = self.run_crew("workspace", "init", str(self.ws), "--spec", str(spec))
        self.assertEqual(code, 3, out)
        self.assertIn('"id": "goal"', out)
        spec.write_text(yaml.safe_dump({"owner": {"name": "Pat"}, "goal": "Briefs.", "sources": [],
                                        "credentials": [], "browser": "none", "vcs": "none",
                                        "vcs_base": "", "vcs_merge": "direct",
                                        "account_github": "", "account_git_author": ""}))
        code, out = self.run_crew("workspace", "init", str(self.ws), "--spec", str(spec))  # picks up where it stopped
        self.assertEqual(code, 0, out)
        spec.write_text(yaml.safe_dump({"owner": {"name": "Sam"}}))
        self.assertEqual(self.run_crew("workspace", "init", str(self.ws), "--spec", str(spec))[0], 2)


if __name__ == "__main__":
    unittest.main()
