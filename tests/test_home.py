import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from installcase import git

from crewkit.machine import home, manage

# Local repositories stand in for GitHub here; git refuses file:// submodules unless told to.
GIT_ENV = {"GIT_CONFIG_COUNT": "3", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always",
           "GIT_CONFIG_KEY_1": "user.name", "GIT_CONFIG_VALUE_1": "t", "GIT_CONFIG_KEY_2": "user.email",
           "GIT_CONFIG_VALUE_2": "t@t"}



class HomeRepo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home"), **GIT_ENV}))
        self.crews = self.tmp / "crews"
        home.save(crews=str(self.crews))
        self.crews.mkdir()

    def crew(self, name, remote=True):
        """A crew clone in the crews folder, at tag v1.0.0, cloned from a 'remote' repository when `remote`."""
        src = self.tmp / "remotes" / name
        src.mkdir(parents=True)
        (src / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n[tool.crewkit]\nskills = ["x"]\n')
        git("init", "-q", cwd=src)
        git("add", "-A", cwd=src)
        git("commit", "-qm", "one", cwd=src)
        git("tag", "v1.0.0", cwd=src)
        if remote:
            git("clone", "-q", str(src), str(self.crews / name), cwd=self.tmp)
        else:
            src.rename(self.crews / name)
        return self.crews / name

    def test_init_makes_the_crews_folder_a_repository_and_pins_each_crew(self):
        self.crew("alphacrew")
        said = home.init()
        self.assertTrue(home.is_repo(self.crews))
        self.assertIn("alphacrew added to the home repository as a submodule", said)
        self.assertIn("alphacrew", git("config", "--file", ".gitmodules", "--get-regexp", "path", cwd=self.crews))
        self.assertEqual(git("status", "--porcelain", cwd=self.crews), "")
        self.assertEqual(home.init(), [])

    def test_a_crew_with_no_remote_is_left_out_until_it_has_one(self):
        self.crew("localcrew", remote=False)
        said = home.init()
        self.assertIn("localcrew has no remote yet, so the home repository leaves it out until it has one", said)
        self.assertNotIn("localcrew", (self.crews / ".gitmodules").read_text() if (self.crews / ".gitmodules").exists()
                         else "")

    def test_sync_records_a_crew_moved_to_a_new_commit(self):
        folder = self.crew("alphacrew")
        home.init()
        (folder / "f").write_text("x")
        git("add", "f", cwd=folder)
        git("commit", "-qm", "two", cwd=folder)
        said = home.sync("upgrade alphacrew")
        self.assertTrue(any(s.startswith("home repository commit") for s in said))
        self.assertEqual(git("log", "-1", "--format=%s", cwd=self.crews), "upgrade alphacrew")

    def test_restore_checks_out_what_a_clone_without_recursive_lacks(self):
        self.crew("alphacrew")
        home.init()
        copy = self.tmp / "copy"
        git("clone", "-q", str(self.crews), str(copy), cwd=self.tmp)
        home.save(crews=str(copy))
        self.assertEqual(home.restore(), ["checked out alphacrew, as the home repository pins it"])
        self.assertTrue((copy / "alphacrew" / "pyproject.toml").is_file())
        self.assertEqual(home.restore(), [])

    def test_nothing_happens_outside_a_home_repository(self):
        self.crew("alphacrew")
        self.assertEqual(home.sync(), [])
        self.assertEqual(home.restore(), [])
        self.assertFalse(home.is_repo(self.crews))


class CrewsFolder(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(self.tmp), **GIT_ENV}))

    def test_the_crews_live_in_home_crews_until_the_owner_names_another_folder(self):
        self.assertEqual(home.crews_dir(), self.tmp / "crews")

    def test_home_init_saves_the_folder_install_sh_asked_for_and_makes_it_a_repository(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(manage.home_cmd(["init", "--crews", str(self.tmp / "work" / "crews")]), 0)
        self.assertEqual(home.crews_dir(), self.tmp / "work" / "crews")
        self.assertTrue(home.is_repo(self.tmp / "work" / "crews"))


class Upgrade(unittest.TestCase):
    def test_a_process_running_from_the_crews_environment_is_found(self):
        root = Path("/somewhere/acmecrew")
        ps = "123 /somewhere/acmecrew/.venv/bin/python guard.py\n456 /usr/bin/other\n"
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, ps, "")):
            self.assertEqual(manage.running(root), ["123 /somewhere/acmecrew/.venv/bin/python guard.py"])
