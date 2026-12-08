"""crewkit.hooks.wake run as Claude Code runs its Stop hook: a subprocess fed a Stop event, through a crew's interpreter."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import usagecase as uc

from crewkit.hooks import wake

FIX = Path(__file__).resolve().parent / "fixtures" / "wake"
SESSION = "2368d77c-9699-497c-939a-d9d343cfbfb8"


class Proc(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"} | {"HOME": str(self.d)}
        self.crew = self.d / "crew"
        uc.wrapper(self.crew, sys.executable)

    def hook(self, stdin, timeout=10):
        cmd = wake.COMMAND.format(crew_path=self.crew, crew="developer")
        return subprocess.run(["sh", "-c", cmd], input=stdin, capture_output=True, text=True, env=self.env,
                              cwd=self.d, timeout=timeout, check=False)

    def event(self, path, session=SESSION):
        return json.dumps({"hook_event_name": "Stop", "session_id": session, "transcript_path": str(path),
                           "stop_hook_active": False})

    def assert_silent(self, r):
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_the_incident_prints_one_block_line(self):
        path = self.d / f"{SESSION}.jsonl"
        shutil.copy(FIX / "incident-lead.jsonl", path)
        r = self.hook(self.event(path))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.count("\n"), 1)
        self.assertEqual(json.loads(r.stdout)["decision"], "block")

    def test_a_scoped_hook_blocks_only_in_its_own_workspace(self):
        path = self.d / f"{SESSION}.jsonl"
        shutil.copy(FIX / "incident-lead.jsonl", path)
        (self.d / "ws/agents/state").mkdir(parents=True)
        (self.d / "ws/agents/state/state.md").write_text("x", encoding="utf-8")
        cmd = wake.COMMAND.format(crew_path=self.crew, crew="developer --workspace agents/state/state.md")
        for cwd, blocks in ((self.d / "ws", True), (self.d, False)):
            ev = json.dumps(json.loads(self.event(path)) | {"cwd": str(cwd)})
            r = subprocess.run(["sh", "-c", cmd], input=ev, capture_output=True, text=True, env=self.env,
                               cwd=self.d, timeout=10, check=False)
            self.assertEqual((r.returncode, r.stderr, bool(r.stdout)), (0, "", blocks), cwd)
            if blocks:
                self.assertEqual(json.loads(r.stdout)["decision"], "block")

    def test_bad_input_is_silent_with_exit_zero(self):
        fifo = self.d / "f.jsonl"
        os.mkfifo(fifo)
        for stdin in ("garbage", "{}", self.event(self.d / "missing.jsonl"), self.event(fifo),
                      self.event(FIX / "incident-lead.jsonl", session="bad id")):
            t = time.monotonic()
            self.assert_silent(self.hook(stdin))
            self.assertLess(time.monotonic() - t, 2.0, stdin)
            bare = subprocess.run([sys.executable, "-I", "-m", "crewkit.hooks.wake", "stop", "developer"], input=stdin,
                                  capture_output=True, text=True, env=self.env, timeout=10, check=False)
            self.assert_silent(bare)  # no `|| true` here: the module itself exits 0

    def test_check_runs_as_a_crew_command_module(self):
        path = self.d / ".claude" / "projects" / "project" / f"{SESSION}.jsonl"
        path.parent.mkdir(parents=True)
        shutil.copy(FIX / "probe.jsonl", path)
        code = ("import sys; from crewkit import app; "
                "sys.exit(app.run('developer', 'wake', 'crewkit.hooks.wake', sys.argv[2:]))")
        r = subprocess.run([sys.executable, "-I", "-c", code, "wake", "check", "--session", SESSION],
                           capture_output=True, text=True, env=self.env, timeout=10, check=False)
        self.assertEqual((r.returncode, r.stdout), (0, "nothing in flight\n"), r.stderr)

    def test_stdin_that_never_closes_ends_inside_the_alarm(self):
        t = time.monotonic()
        p = subprocess.Popen(["sh", "-c", wake.COMMAND.format(crew_path=self.crew, crew="developer")],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env)
        try:
            code = p.wait(timeout=10)  # stdin stays open: the hook is still reading when the alarm fires
        finally:
            p.stdin.close()
            if p.poll() is None:
                p.kill()
                p.wait()
        self.assertEqual((code, p.stdout.read(), p.stderr.read()), (0, b"", b""))
        p.stdout.close()
        p.stderr.close()
        self.assertLess(time.monotonic() - t, wake.ALARM + 0.5)
        self.assertGreater(time.monotonic() - t, wake.ALARM - 0.5)


if __name__ == "__main__":
    unittest.main()
