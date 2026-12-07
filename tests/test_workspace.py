import os
import subprocess
import unittest
from pathlib import Path

import yaml

from crewkit import migrate, sdlc, workspace
from crewkit.migrate import Layout
from installcase import scratch


def put(root: Path, rel: str, text: str):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text)


def git(d: Path, *args: str):
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def snapshot(d: Path) -> dict:
    """Every path under d with its bytes (a link's target), so two runs can be compared exactly."""
    return {str(p.relative_to(d)): os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None
            for p in sorted(d.rglob("*")) if ".git" not in p.relative_to(d).parts}


def case_insensitive(d: Path) -> bool:
    probe = d / "CaseProbe"
    probe.write_text("")
    try:
        return (d / "caseprobe").exists()
    finally:
        probe.unlink()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = scratch(self)
        self.template = self.tmp / "template"
        for rel, text in {"README.md": "r\n", "state.md": "# State\n", "workspace.yaml": "vcs:\n  kind: {{vcs}}\n", "journal/README.md": "j\n"}.items():
            put(self.template, rel, text)
        self.layout = Layout("agents/dev", self.template)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")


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

    def test_find_records_names_older_layouts(self):
        put(self.repo, "agents/old/state.md", "s")
        put(self.repo, "notes/x/AGENTS.md", "a")
        put(self.repo, "notes/x/INTAKE.md", "i")
        put(self.repo, "node_modules/y/state.md", "s")
        self.assertEqual(workspace.find_records(self.repo, "agents/dev"), ["agents/old", "notes/x"])

    def test_find_records_skips_in_project_worktrees(self):
        put(self.repo, "agents/old/state.md", "s")
        put(self.repo, ".claude/worktrees/lane/state.md", "s")
        self.assertEqual(workspace.find_records(self.repo, "agents/dev"), ["agents/old"])


class Migrate(Base):
    def record(self):
        """A record kept in the workspace but not yet in its shape: loose evidence and unformatted knowledge."""
        put(self.repo, "agents/dev/state.md", "# State\n")
        put(self.repo, "agents/dev/journal/2026-10-01.md", "# 2026-10-01\n\nhere\n")
        put(self.repo, "agents/dev/evidence-2026-10-01/run.log", "ok\n")
        put(self.repo, "agents/dev/soak-2026-10-02.log", "soak\n")
        put(self.repo, "agents/dev/knowledge/OldFact.md", '---\nname: OldFact\ndescription: "a fact"\nmetadata:\n  node_type: memory\n  modified: 2026-09-01\n---\nbody\n')
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "init")

    def test_kebab_and_frontmatter(self):
        self.assertEqual(migrate.kebab("OldFact.md"), "old-fact")
        slug, text, missing = migrate.normalize_knowledge("---\nname: OldFact\nmetadata:\n  node_type: memory\n---\nLoad when: testing\n", "OldFact.md")
        self.assertEqual((slug, missing), ("old-fact", False))
        self.assertTrue(text.startswith('---\nname: old-fact\ndescription: "Load when: testing"\nmetadata:\n  type: memory\n---\n\nLoad when'))

    def test_a_record_is_organized_formatted_and_linked(self):
        self.record()
        planned = migrate.plan(self.repo, self.layout)
        self.assertTrue((self.repo / "agents/dev/soak-2026-10-02.log").exists(), "a plan changes nothing")
        migrate.apply(planned)
        ws = self.repo / "agents/dev"
        self.assertTrue((ws / "evidence-2026-10-01").is_symlink())
        self.assertEqual((ws / "evidence-2026-10-01/run.log").read_text(), "ok\n")
        self.assertTrue((ws / "evidence/2026-10-02/soak-2026-10-02.log").exists())
        self.assertIn("kind: git", (ws / "workspace.yaml").read_text())
        fact = (ws / "knowledge/old-fact.md").read_text()
        self.assertTrue(fact.startswith('---\nname: old-fact\ndescription: "a fact"\nmetadata:\n  type: memory\n  modified: 2026-09-01\n---\n\nbody'))
        self.assertFalse((ws / "knowledge/OldFact.md").exists())
        status = subprocess.run(["git", "-C", str(self.repo), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertIn("RM agents/dev/knowledge/OldFact.md -> agents/dev/knowledge/old-fact.md", status)
        self.assertEqual(migrate.plan(self.repo, self.layout)["steps"], [], "a second run plans nothing")

    def test_a_case_only_rename_keeps_the_file(self):
        """knowledge/INDEX.md formats to index.md. On a case-insensitive volume the two names are one file, so writing
        index.md and unlinking INDEX.md deleted it; now it is renamed through a free name. Same result on either volume."""
        ws = self.repo / "agents/dev"
        put(ws, "state.md", "# State\n")
        put(ws, "knowledge/INDEX.md", "# Index\n\nLoad when: always\n")
        for tracked in (False, True):
            with self.subTest(tracked=tracked):
                if tracked:
                    put(ws, "knowledge/INDEX.md", "# Index\n\nLoad when: always\n")
                    git(self.repo, "add", ".")
                    git(self.repo, "commit", "-qm", "index")
                planned = migrate.plan(self.repo, Layout("agents/dev", self.template))
                step = next(s for s in planned["steps"] if s["kind"] == "format")
                self.assertEqual((step["from"].name, step["to"].name), ("INDEX.md", "index.md"))
                if case_insensitive(ws):
                    self.assertTrue(migrate.same(step["from"], step["to"]), "this volume folds case, so the rename is the hazard")
                migrate.apply(planned)
                self.assertEqual([p.name for p in (ws / "knowledge").iterdir()], ["index.md"])
                self.assertIn("Load when: always", (ws / "knowledge/index.md").read_text())
                self.assertTrue((ws / "knowledge/index.md").read_text().startswith("---\nname: index\n"))
                if tracked:
                    files = subprocess.run(["git", "-C", str(self.repo), "ls-files", "agents/dev/knowledge"], capture_output=True, text=True).stdout
                    self.assertEqual(files.split(), ["agents/dev/knowledge/index.md"], "the index follows the rename")
                (ws / "knowledge/index.md").unlink()

    def test_a_move_onto_the_same_file_renames_it(self):
        """A move whose two paths samefile() calls one file renames it, and never copies onto it and deletes the source."""
        ws = self.repo / "agents/dev"
        put(ws, "Soak.log", "soak\n")
        migrate.apply({"folder": self.repo, "steps": [{"kind": "organize", "from": ws / "Soak.log", "to": ws / "soak.log", "how": "rename"}]})
        self.assertEqual([p.name for p in ws.iterdir()], ["soak.log"])
        self.assertEqual((ws / "soak.log").read_text(), "soak\n")

    def test_records_elsewhere_are_aggregated_appended_and_collisions_kept(self):
        self.record()
        old = self.tmp / "local-thing"
        for rel, text in {"AGENTS.md": "# old\n", "CLAUDE.md": "@AGENTS.md\n", "state.md": "# Old state\n", "journal/2026-10-01.md": "# 2026-10-01\n\nthere\n"}.items():
            put(old, rel, text)
        planned = migrate.plan(self.repo, self.layout, [str(old)])
        self.assertTrue(any("state.from-local-thing.md" in r for r in planned["review"]))
        migrate.apply(planned)
        ws = self.repo / "agents/dev"
        self.assertEqual((ws / "AGENTS.md").read_text(), "# old\n")
        self.assertFalse((ws / "CLAUDE.md").exists())
        self.assertEqual((ws / "state.from-local-thing.md").read_text(), "# Old state\n")
        self.assertTrue((ws / "journal/2026-10-01.md").read_text().endswith("here\n\n## From local-thing\n\nthere\n"))

    def test_another_repositorys_record_lands_under_targets(self):
        old = self.tmp / "widget"
        put(old, "INTAKE.md", "# intake\n")
        migrate.apply(migrate.plan(self.tmp / "template", self.layout, [f"{old}=targets/widget"]))
        self.assertTrue((self.tmp / "template/agents/dev/targets/widget/INTAKE.md").exists())


class SdlcMigrate(Base):
    """A workspace with a PLAN.md and a hybrid brief.md: scaffold only, then retire, then a clean rerun."""

    def test_scaffold_only_then_retire_then_nothing(self):
        ws = self.repo / "agents"
        hybrid = "# Brief\n\nThe mission.\n\n## Questions and answers\n\n| Q | A |\n"
        put(ws, "state.md", "# State\n\nThe plan: targets/demo/PLAN.md.\n")
        put(ws, "sdlc/brief.md", hybrid)
        put(ws, "targets/demo/PLAN.md", "# Plan\n")
        put(ws, "journal/2026-10-01.md", "Wrote targets/demo/PLAN.md.\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "init")
        layout = Layout("agents", self.template, marker="state.md", sdlc=True,
                        sdlc_sources={"**/PLAN.md": "sdlc/design/index.md", "**/plan-*.md": "sdlc/development.md"})
        before = snapshot(ws)
        planned = migrate.plan(self.repo, layout)
        self.assertEqual(sorted(str(s["to"].relative_to(ws)) for s in planned["steps"]),
                         ["sdlc/design/feedback.md", "sdlc/design/index.md", "sdlc/development.md", "sdlc/interview.md",
                          "sdlc/requirements.md"])
        self.assertEqual({s["kind"] for s in planned["steps"]}, {"scaffold"})
        self.assertIn("targets/demo/PLAN.md: draft source for sdlc/design/index.md; `sdlc retire targets/demo/PLAN.md` once drafted",
                      planned["review"])
        self.assertIn("scaffold: 5", migrate.summary(planned))
        migrate.apply(planned)
        after = snapshot(ws)
        self.assertEqual({k: v for k, v in after.items() if k in before}, before)  # nothing existing moved or changed
        sdlc.retire(ws, ["targets/demo/PLAN.md"])
        self.assertIn("archive/pre-sdlc/targets/demo/PLAN.md", (ws / "state.md").read_text())
        self.assertIn("Wrote targets/demo/PLAN.md.", (ws / "journal/2026-10-01.md").read_text())
        self.assertEqual((ws / "sdlc/brief.md").read_text(), hybrid)
        rerun = migrate.plan(self.repo, layout)
        self.assertEqual(rerun["steps"], [])
        self.assertEqual([r for r in rerun["review"] if "draft source" in r], [])

    def test_a_layout_without_sdlc_plans_no_scaffold(self):
        put(self.repo, "agents/state.md", "# State\n")
        planned = migrate.plan(self.repo, Layout("agents", self.template, marker="state.md"))
        self.assertEqual(planned["steps"], [])


if __name__ == "__main__":
    unittest.main()
