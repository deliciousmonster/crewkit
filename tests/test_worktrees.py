import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crewkit import worktrees

GIT_ENV = {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "t",
           "GIT_CONFIG_KEY_1": "user.email", "GIT_CONFIG_VALUE_1": "t@t"}


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Worktrees(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, GIT_ENV))
        self.repo = self.tmp / "app"
        self.repo.mkdir()
        git("init", "-q", "-b", "main", cwd=self.repo)
        (self.repo / "a").write_text("a")
        git("add", "a", cwd=self.repo)
        git("commit", "-qm", "one", cwd=self.repo)

    def test_a_worktree_goes_beside_the_repository(self):
        where = worktrees.add(self.repo, "fix-1")
        self.assertEqual(where, self.tmp / "app.worktrees" / "fix-1")
        self.assertEqual(git("branch", "--show-current", cwd=where), "fix-1")
        self.assertEqual(worktrees.repository(where), self.repo)

    def test_a_name_with_a_path_in_it_is_refused(self):
        for bad in ("../x", "a/b", ".hidden", ""):
            with self.assertRaises(ValueError):
                worktrees.path(self.repo, bad)

    def test_listing_says_where_each_is_and_what_removing_it_loses(self):
        clean = worktrees.add(self.repo, "clean", base="main")
        dirty = worktrees.add(self.repo, "dirty")
        (dirty / "b").write_text("b")
        git("worktree", "add", "-q", "-b", "old", str(self.repo / ".claude" / "worktrees" / "old"), cwd=self.repo)
        found = {w.path.name: w for w in worktrees.listing(self.repo)}
        self.assertEqual(found["clean"].place, "beside")
        self.assertTrue(found["clean"].merged)
        self.assertFalse(found["clean"].keeps_work)
        self.assertTrue(found["dirty"].keeps_work)
        self.assertEqual(found["old"].place, "inside")
        self.assertEqual(clean.parent, self.tmp / "app.worktrees")

    def test_unpushed_unmerged_commits_are_work(self):
        where = worktrees.add(self.repo, "work")
        (where / "c").write_text("c")
        git("add", "c", cwd=where)
        git("commit", "-qm", "two", cwd=where)
        (wt,) = worktrees.listing(self.repo)
        self.assertEqual(wt.unpushed, 1)
        self.assertFalse(wt.merged)
        self.assertTrue(wt.keeps_work)
        with self.assertRaises(RuntimeError):
            worktrees.remove(self.repo, wt)
        self.assertTrue(where.is_dir())

    def test_prune_removes_what_holds_nothing_and_its_merged_branch(self):
        worktrees.add(self.repo, "done")
        (wt,) = worktrees.listing(self.repo)
        worktrees.remove(self.repo, wt)
        self.assertFalse((self.tmp / "app.worktrees").exists())
        self.assertEqual(git("branch", "--list", "done", cwd=self.repo), "")

    def test_move_brings_an_inside_worktree_beside(self):
        git("worktree", "add", "-q", "-b", "old", str(self.repo / ".claude" / "worktrees" / "old"), cwd=self.repo)
        (wt,) = worktrees.listing(self.repo)
        worktrees.move(self.repo, wt)
        (moved,) = worktrees.listing(self.repo)
        self.assertEqual(moved.path, self.tmp / "app.worktrees" / "old")
        self.assertEqual(moved.place, "beside")

    def run_hook(self, action, event):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = worktrees.hook(action, event)
        return code, out.getvalue(), err.getvalue()

    def test_the_claude_code_hooks_create_beside_and_remove_a_clean_one(self):
        sub = self.repo / "src"
        sub.mkdir()
        code, out, _ = self.run_hook("create", {"cwd": str(sub), "name": "bold-oak-a3f2", "hook_event_name": "WorktreeCreate"})
        self.assertEqual(code, 0)
        where = Path(out.strip().splitlines()[-1])
        self.assertEqual(where, self.tmp / "app.worktrees" / "bold-oak-a3f2")
        self.assertEqual(git("branch", "--show-current", cwd=where), "worktree-bold-oak-a3f2")
        code, _, _ = self.run_hook("remove", {"worktree_path": str(where)})
        self.assertEqual(code, 0)
        self.assertFalse(where.exists())

    def test_the_remove_hook_keeps_a_worktree_holding_work(self):
        _, out, _ = self.run_hook("create", {"cwd": str(self.repo), "name": "n"})
        where = Path(out.strip())
        (where / "new").write_text("x")
        code, _, err = self.run_hook("remove", {"worktree_path": str(where)})
        self.assertEqual(code, 1)
        self.assertTrue(where.is_dir())
        self.assertIn("holds work", err)

    def test_the_create_hook_fails_outside_a_repository(self):
        code, out, _ = self.run_hook("create", {"cwd": str(self.tmp), "name": "x"})
        self.assertEqual(code, 1)
        self.assertEqual(out, "")

    def test_the_hook_reads_its_event_from_stdin(self):
        with mock.patch("sys.stdin", io.StringIO(json.dumps({"cwd": str(self.repo), "name": "s"}))), \
                mock.patch("sys.stdout", io.StringIO()) as out:
            self.assertEqual(worktrees.main(["hook", "create"]), 0)
        self.assertTrue(Path(out.getvalue().strip()).is_dir())
