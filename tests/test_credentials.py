import json
import tempfile
import unittest
from pathlib import Path

import yaml

from crewkit.hooks import hook
from crewkit.workspace import credentials, knowledge

RECORD = {"workspace": "agents", "state": "agents/state/state.md", "settings": "agents/state/workspace.yaml"}
POLICY = {"record": RECORD, "never": [], "bound": [], "agents": {}, "capabilities": {}}


class Locations(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.settings = self.tmp / "agents" / "state" / "workspace.yaml"
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("# kept\nvcs:\n  kind: git\n")

    def test_add_and_remove_keep_the_rest_of_the_file(self):
        self.assertTrue(credentials.add(self.settings, "~/.ssh/", "ssh keys"))
        self.assertFalse(credentials.add(self.settings, "~/.ssh/"))
        self.assertTrue(credentials.add(self.settings, "../.env", "tokens"))
        text = self.settings.read_text()
        self.assertIn("# kept\nvcs:\n  kind: git\n", text)
        self.assertEqual([c["path"] for c in credentials.locations(self.settings)], ["~/.ssh/", "../.env"])
        self.assertEqual(credentials.problems(yaml.safe_load(text)), [])
        self.assertTrue(credentials.remove(self.settings, "~/.ssh/"))
        self.assertEqual([c["path"] for c in credentials.locations(self.settings)], ["../.env"])
        self.assertIn("vcs:", self.settings.read_text())

    def test_shape(self):
        self.assertTrue(credentials.problems({"credentials": "x"}))
        self.assertIn("never written here", credentials.problems({"credentials": [{"path": "a", "key": "s"}]})[0])

    def test_the_guard_keeps_every_agent_out(self):
        credentials.add(self.settings, "../secrets", "keys")
        credentials.add(self.settings, "~/.ssh-crewkit-test/")
        cwd = str(self.tmp)
        secret = str(self.tmp / "secrets" / "token")

        def pre(tool, **given):
            return hook.pre({"tool_name": tool, "tool_input": given, "cwd": cwd}, POLICY)
        self.assertIn("holds credentials", pre("Read", file_path=secret))
        self.assertIn("holds credentials", pre("Grep", pattern="x", path=str(self.tmp / "secrets")))
        self.assertIn("holds credentials", pre("Bash", command="cat secrets/token"))
        self.assertIn("holds credentials", pre("Bash", command="ls ~/.ssh-crewkit-test/"))
        self.assertIn("holds credentials", pre("Bash", command=f"base64 < {secret}"))
        self.assertIsNone(pre("Read", file_path=str(self.tmp / "secretsfile.md")))
        self.assertIsNone(pre("Bash", command="cat secrets-notes.md"))
        self.assertIsNone(pre("Bash", command="developer credentials add ../secrets --holds keys"))
        self.assertIsNone(pre("Bash", command="uv run --project x developer credentials add ../secrets"))
        self.assertIn("holds credentials", pre("Bash", command="uv run --project x cat credentials secrets/token"))
        self.assertIsNone(hook.pre({"tool_name": "Read", "tool_input": {"file_path": secret}, "cwd": "/"}, POLICY))


class Sources(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.kdir = self.home / "knowledge"
        self.kdir.mkdir()
        self.settings = self.home / "state" / "workspace.yaml"
        (self.home / "docs").mkdir()
        knowledge.save(self.kdir, [{"name": "up", "kind": "git", "url": "git@example.com:o/r.git"},
                                   {"name": "site", "kind": "web", "url": "https://example.com/",
                                    "blocked": "the start page answered HTTP 401"},
                                   {"name": "local", "kind": "dir", "path": "docs"}])

    def test_ask_names_where_keys_live_then_each_source_that_needs_one(self):
        ids = [q["id"] for q in credentials.questions(self.kdir, self.settings)]
        self.assertEqual(ids, ["locations", "source:up", "source:site"])

    def test_a_credential_must_sit_under_a_named_location(self):
        with self.assertRaises(knowledge.Refused):
            knowledge.credential(self.home, self.kdir, self.settings, "up", "keys/deploy", "ssh-key")
        credentials.add(self.settings, "keys/")
        with self.assertRaises(knowledge.Refused):
            knowledge.credential(self.home, self.kdir, self.settings, "up", "keys/deploy", "cookies")
        s = knowledge.credential(self.home, self.kdir, self.settings, "site", "keys/site.txt", "token")
        self.assertNotIn("blocked", s)
        self.assertEqual(knowledge.problems(self.home, self.kdir), [])
        self.assertIn("take no credential", " ".join(knowledge.problems(self.home, self.kdir, crew=True)))
        with self.assertRaises(knowledge.Refused):
            knowledge.credential(self.home, self.kdir, None, "up", "keys/deploy", "ssh-key")
        credentials.remove(self.settings, "keys/")
        self.assertIn("under none", " ".join(knowledge.problems(self.home, self.kdir)))

    def test_crewkit_uses_the_file_and_nothing_prints_it(self):
        credentials.add(self.settings, "keys/")
        (self.home / "keys").mkdir()
        (self.home / "keys" / "t").write_text("s3cret\n")
        knowledge.credential(self.home, self.kdir, self.settings, "site", "keys/t", "token")
        site = next(s for s in knowledge.load(self.kdir) if s["name"] == "site")
        self.assertTrue(callable(knowledge.credential_get(self.home, site)))
        knowledge.credential(self.home, self.kdir, self.settings, "up", "keys/t", "token")
        up = next(s for s in knowledge.load(self.kdir) if s["name"] == "up")
        env = knowledge.credential_env(self.home, up)
        self.assertEqual(env["GIT_CONFIG_KEY_0"], "http.extraHeader")
        self.assertNotIn("s3cret", json.dumps(knowledge.load(self.kdir)))
        (self.home / "keys" / "t").unlink()
        with self.assertRaises(knowledge.Refused):
            knowledge.credential_env(self.home, up)


if __name__ == "__main__":
    unittest.main()
