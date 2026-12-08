import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from crewkit import app


def run(*argv, commands=None, default=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = app.main("x", Path("."), commands or {}, list(argv), default=default)
    return code, out.getvalue(), err.getvalue()


class App(unittest.TestCase):
    def setUp(self):
        mod = types.ModuleType("x_tools")
        mod.echo = lambda args: print("echo", *args) or 3
        mod.fail = lambda args: sys.exit("bad input")
        sys.modules["x_tools"] = mod
        self.addCleanup(sys.modules.pop, "x_tools")

    def test_a_bare_call_or_help_prints_every_command_and_exits_0(self):
        code, _, err = run(commands={"echo": "x_tools:echo"})
        self.assertEqual(code, 0)
        self.assertTrue(err.startswith("usage: x <command> [args]\n  install "))
        for name in ("lint", "sdlc", "wake", "echo"):
            self.assertIn(f"  {name} ", err)
        self.assertEqual(run("--help")[0], 0)
        self.assertEqual(run("nosuch")[0], 2)

    def test_a_callable_target_gets_the_arguments_and_its_code_comes_back(self):
        self.assertEqual(run("echo", "a", "b", commands={"echo": "x_tools:echo"})[:2], (3, "echo a b\n"))
        self.assertEqual(run("fail", commands={"fail": "x_tools:fail"})[::2], (1, "bad input\n"))

    def test_a_module_target_runs_as_main(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x_script.py").write_text("import sys\nprint('ran', sys.argv[1:])\nsys.exit(4)\n")
            sys.path.insert(0, d)
            self.addCleanup(sys.path.remove, d)
            self.assertEqual(run("go", "z", commands={"go": "x_script"})[:2], (4, "ran ['z']\n"))

    def test_installer_words_go_to_crewkit_install_and_paths_to_the_default(self):
        with mock.patch("crewkit.machine.install.main", return_value=7) as install:
            self.assertEqual(run("doctor")[0], 7)
        self.assertEqual(install.call_args.args[0], ["doctor"])
        seen = []
        self.assertEqual(run("./ws", "task", default=lambda a: seen.append(a))[0], 0)
        self.assertEqual(seen, [["./ws", "task"]])
        self.assertEqual(run(default=lambda a: seen.append(a) or 5)[0], 5)
