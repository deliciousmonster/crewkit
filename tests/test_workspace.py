import subprocess
import unittest
from pathlib import Path

import yaml
from installcase import git, scratch

from crewkit import sdlc
from crewkit.workspace import gather, workspace


def put(root: Path, rel: str, text: str):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text)



class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = scratch(self)
        self.template = self.tmp / "template"
        for rel, text in {"README.md": "r\n", "state.md": "# State\n", "workspace.yaml": "vcs:\n  kind: {{vcs}}\n", "journal/README.md": "j\n"}.items():
            put(self.template, rel, text)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git("init", "-q", cwd=self.repo)


class Workspace(Base):
    def test_init_copies_the_template_once_and_fills_the_vcs(self):
        ws = self.repo / "agents/dev"
        self.assertIn("workspace.yaml", workspace.init(self.repo, ws, self.template))
        self.assertIn("kind: git", (ws / "workspace.yaml").read_text())
        (ws / "state.md").write_text("mine")
        self.assertEqual(workspace.init(self.repo, ws, self.template), [])
        self.assertEqual((ws / "state.md").read_text(), "mine")
        self.assertEqual(workspace.policy(self.repo, ws)["commit"], "ask")

    def test_init_with_sdlc_writes_the_six_deliverables_and_overwrites_none(self):
        put(self.template, "sdlc/brief.md", "the crew's own brief\n")
        ws = self.repo / "agents/dev"
        put(ws, "sdlc/development.md", "mine\n")
        written = workspace.init(self.repo, ws, self.template, sdlc=True)
        self.assertEqual(sorted(w for w in written if w.startswith("sdlc/")),
                         ["sdlc/brief.md", "sdlc/design/feedback.md", "sdlc/design/index.md", "sdlc/interview.md",
                          "sdlc/requirements.md"])
        self.assertEqual((ws / "sdlc/brief.md").read_text(), "the crew's own brief\n")
        self.assertEqual((ws / "sdlc/development.md").read_text(), "mine\n")
        self.assertEqual(workspace.init(self.repo, ws, self.template, sdlc=True), [])

    def test_init_without_sdlc_writes_no_deliverable(self):
        ws = self.repo / "agents/dev"
        workspace.init(self.repo, ws, self.template)
        self.assertFalse((ws / sdlc.FOLDER).exists())

    def test_vcs_and_workdir(self):
        self.assertEqual(workspace.vcs_of(self.tmp / "template"), "none")
        (self.repo / "agents/dev/journal").mkdir(parents=True)
        self.assertEqual(workspace.workdir_of(self.repo / "agents/dev/journal", ["agents/dev"]), self.repo)

    def test_a_path_the_global_gitignore_matches_is_ignored_as_git_would(self):
        pats = [".DS_Store", "**/.claude/settings.local.json", "/top.txt", "build/", "a/b.md", "Icon?", "*.egg-info/"]
        for rel, is_dir, want in [(".DS_Store", False, True), ("a/b/.DS_Store", False, True),
                                  (".claude/settings.local.json", False, True), ("x/.claude/settings.local.json", False, True),
                                  (".claude/settings.json", False, False), ("top.txt", False, True), ("x/top.txt", False, False),
                                  ("build", True, True), ("build", False, False), ("x/build/f.o", False, True),
                                  ("a/b.md", False, True), ("z/a/b.md", False, False), ("k/Icon\r", False, True),
                                  ("Icon", False, False), ("p.egg-info/PKG", False, True), ("state/state.md", False, False)]:
            self.assertEqual(workspace.ignored(rel, is_dir, pats), want, rel)
        put(self.tmp / "t", "keep.md", "k\n")
        put(self.tmp / "t", "sub/.DS_Store", "\0")
        self.assertEqual(workspace.files_under(self.tmp / "t", pats), [self.tmp / "t/keep.md"])

    def test_settings_hold_crewkits_shape_and_name_each_free_text_value(self):
        good = {"vcs": {"kind": "git", "commit": "yes", "push": "ask", "merge": "pr", "base": "origin/dev",
                        "remote": None, "decided": "2026-12-06, the owner"},
                "account": {"github": "someone", "git_author": None, "decided": None},
                "roles": {"never": ["git push --force"], "gate": {"hold": "held"}},
                "clone_root": "~/src", "inbox": {"rules": []}}
        self.assertEqual(workspace.settings_problems(good), [])
        self.assertEqual(workspace.settings_problems(yaml.safe_load("vcs: {commit: yes, push: no}")), [])
        put(self.tmp / "ws", "workspace.yaml", "vcs:\n  commit: yes\n  push: no\n")
        got = workspace.policy(self.tmp / "template", self.tmp / "ws")
        self.assertEqual((got["kind"], got["commit"], got["push"]), ("none", "yes", "no"))
        self.assertEqual(workspace.settings_problems({}), [])
        bad = {"vcs": {"kind": "svn", "commit": "local", "push": "origin", "merge": "squash", "branch": "dev"},
               "account": "someone", "roles": {"never": "git push"}}
        self.assertEqual(workspace.settings_problems(bad), [
            "vcs.kind: `svn` is not one of git, drive, none", "vcs.commit: `local` is not one of yes, no, ask",
            "vcs.push: `origin` is not one of yes, no, ask", "vcs.merge: `squash` is not one of direct, pr",
            "vcs.branch: not one of kind, commit, push, merge, base, remote, decided", "account: expected a mapping",
            "roles.never: expected list"])
        self.assertEqual(workspace.settings_problems(["x"]), ["workspace.yaml: expected a mapping"])

    def test_a_record_at_the_agents_root_names_its_workdir_only_when_it_holds_the_marker(self):
        put(self.repo, "agents/state/state.md", "# State\n")
        put(self.repo, "src/agents/tool.py", "")
        self.assertEqual(workspace.workdir_of(self.repo / "agents/state", ["agents"], "state/state.md"), self.repo)
        self.assertEqual(workspace.workdir_of(self.repo / "agents/journal/x.md", ["agents"], "state/state.md"), self.repo)
        self.assertEqual(workspace.workdir_of(self.repo / "src/agents", ["agents"], "state/state.md"), self.repo / "src/agents")
        self.assertEqual(workspace.policy(self.repo, self.repo / "agents/state")["kind"], "git")


class Import(Base):
    def test_records_elsewhere_are_aggregated_appended_and_collisions_kept(self):
        ws = self.repo / "agents/dev"
        put(ws, "state.md", "# State\n")
        put(ws, "journal/2026-10-01.md", "# 2026-10-01\n\nhere\n")
        old = self.tmp / "local-thing"
        for rel, text in {"AGENTS.md": "# old\n", "CLAUDE.md": "@AGENTS.md\n", "state.md": "# Old state\n",
                          "journal/2026-10-01.md": "# 2026-10-01\n\nthere\n"}.items():
            put(old, rel, text)
        planned = gather.plan(ws, [str(old)])
        self.assertTrue(any("state.from-local-thing.md" in r for r in planned["review"]))
        self.assertFalse((ws / "AGENTS.md").exists(), "a plan changes nothing")
        gather.apply(planned)
        self.assertEqual((ws / "AGENTS.md").read_text(), "# old\n")
        self.assertFalse((ws / "CLAUDE.md").exists())
        self.assertEqual((ws / "state.from-local-thing.md").read_text(), "# Old state\n")
        self.assertTrue((ws / "journal/2026-10-01.md").read_text().endswith("here\n\n## From local-thing\n\nthere\n"))

    def test_another_repositorys_record_lands_under_targets(self):
        old = self.tmp / "widget"
        put(old, "INTAKE.md", "# intake\n")
        ws = self.tmp / "ws"
        gather.apply(gather.plan(ws, [f"{old}=targets/widget"]))
        self.assertTrue((ws / "targets/widget/INTAKE.md").exists())
        self.assertIn("no such folder", gather.summary(gather.plan(ws, [str(self.tmp / "gone")])))


class Retire(Base):
    def test_retire_moves_a_draft_source_to_the_archive_and_rewrites_its_references(self):
        ws = self.repo / "agents"
        put(ws, "state.md", "# State\n\nThe plan: targets/demo/PLAN.md.\n")
        put(ws, "targets/demo/PLAN.md", "# Plan\n")
        put(ws, "journal/2026-10-01.md", "Wrote targets/demo/PLAN.md.\n")
        git("add", ".", cwd=self.repo)
        git("commit", "-qm", "init", cwd=self.repo)
        sdlc.retire(ws, ["targets/demo/PLAN.md"])
        self.assertTrue((ws / "archive/pre-sdlc/targets/demo/PLAN.md").is_file())
        self.assertIn("archive/pre-sdlc/targets/demo/PLAN.md", (ws / "state.md").read_text())
        self.assertIn("Wrote targets/demo/PLAN.md.", (ws / "journal/2026-10-01.md").read_text())
        files = subprocess.run(["git", "-C", str(self.repo), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertIn("agents/archive/pre-sdlc/targets/demo/PLAN.md", files)


if __name__ == "__main__":
    unittest.main()
