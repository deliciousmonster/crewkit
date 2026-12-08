"""crewkit.knowledge: declaring, fetching and syncing a crew's or a workspace's knowledge sources (docs/knowledge.md)."""
import contextlib
import io
import os
import subprocess
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import yaml

from crewkit import interview, knowledge, onboard, standard

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@localhost", "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@localhost"}


def git(*args, cwd):
    subprocess.run(["git", "-c", "protocol.file.allow=always", *args], cwd=cwd, check=True, capture_output=True,
                   env=ENV)


def upstream(root: Path) -> Path:
    """A repository with docs/ and src/, on main, one commit."""
    up = root / "upstream"
    (up / "docs").mkdir(parents=True)
    (up / "src").mkdir()
    (up / "docs" / "a.md").write_text("# A\n")
    (up / "src" / "x.py").write_text("x = 1\n")
    git("init", "-q", "-b", "main", cwd=up)
    git("add", "-A", cwd=up)
    git("commit", "-q", "-m", "one", cwd=up)
    return up


def run(*argv) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = knowledge.main(list(argv))
    return code, out.getvalue() + err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.ws = self.root / "ws"
        self.ws.mkdir()
        env = mock.patch.dict(os.environ, {"CREWKIT_CACHE": str(self.root / "cache")})
        env.start()
        self.addCleanup(env.stop)
        for k in [k for k in os.environ if k.startswith("GIT_")]:
            p = mock.patch.dict(os.environ)
            p.start()
            self.addCleanup(p.stop)
            del os.environ[k]

    def sources(self):
        return knowledge.load(self.ws / "knowledge")


class Kinds(Base):
    def test_the_kind_comes_from_the_target(self):
        (self.ws / "docs").mkdir()
        self.assertEqual(knowledge.kind_of("docs", self.ws), "dir")
        self.assertEqual(knowledge.kind_of("https://github.com/HarperFast/documentation", self.ws), "git")
        self.assertEqual(knowledge.kind_of("git@github.com:o/r.git", self.ws), "git")
        self.assertEqual(knowledge.kind_of("https://example.com/r.git", self.ws), "git")
        self.assertEqual(knowledge.kind_of("https://docs.example.com/", self.ws), "web")
        self.assertEqual(knowledge.kind_of("https://github.com/o/r/tree/main/docs", self.ws), "web")
        with self.assertRaises(knowledge.Refused):
            knowledge.kind_of("nowhere", self.ws)

    def test_names(self):
        self.assertEqual(knowledge.name_of("https://github.com/HarperFast/documentation.git"), "documentation")
        self.assertEqual(knowledge.name_of("https://docs.example.com/"), "example-docs")
        self.assertEqual(knowledge.name_of("../docs"), "docs")


class Dir(Base):
    def test_a_folder_is_read_in_place_and_its_path_kept_relative(self):
        (self.root / "docs").mkdir()
        code, out = run("--ws", str(self.ws), "add", str(self.root / "docs"))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sources(), [{"name": "docs", "kind": "dir", "path": "../docs"}])
        self.assertEqual(knowledge.problems(self.ws), [])
        code, out = run("--ws", str(self.ws), "list")
        self.assertIn("read in place", out)

    def test_a_folder_beside_the_workspace_resolves_from_the_working_folder(self):
        (self.root / "docs").mkdir()  # a project's docs/, its workspace in ws/ (developercrew's agents/)
        s = knowledge.declare(self.ws, self.ws / "knowledge", "docs")
        self.assertEqual(s["path"], "../docs")

    def test_a_name_twice_is_refused(self):
        (self.ws / "docs").mkdir()
        run("--ws", str(self.ws), "add", "docs", "--name", "d")
        code, out = run("--ws", str(self.ws), "add", "docs", "--name", "d")
        self.assertEqual(code, 1)
        self.assertIn("already a source", out)

    def test_a_name_that_would_share_a_folder_with_other_notes_is_refused(self):
        (self.ws / "docs").mkdir()
        (self.ws / "knowledge" / "roles").mkdir(parents=True)
        for name in ("roles", "sources"):
            with self.assertRaises(knowledge.Refused):
                knowledge.declare(self.ws, self.ws / "knowledge", "docs", name=name)

    def test_a_missing_folder_is_a_problem(self):
        knowledge.save(self.ws / "knowledge", [{"name": "gone", "kind": "dir", "path": "gone"}])
        self.assertIn("not a folder", "\n".join(knowledge.problems(self.ws)))
        self.assertTrue(standard.workspace_problems(self.ws))


class Git(Base):
    def test_outside_git_it_clones_into_the_cache_and_sync_lists_only_what_changed(self):
        up = upstream(self.root)
        code, out = run("--ws", str(self.ws), "add", f"file://{up}", "--name", "up", "--path", "docs")
        self.assertEqual(code, 0, out)
        s = self.sources()[0]
        self.assertEqual((s["kind"], s["track"]), ("git", "main"))
        self.assertIn("1 files changed", out)
        self.assertIn("docs/a.md", out)
        self.assertNotIn("src/x.py", out)
        self.assertTrue((self.root / "cache" / "sources").is_dir())
        self.assertFalse((self.ws / "knowledge" / "sources").exists())
        (up / "docs" / "b.md").write_text("# B\n")
        (up / "src" / "x.py").write_text("x = 2\n")
        git("add", "-A", cwd=up)
        git("commit", "-q", "-m", "two", cwd=up)
        code, out = run("--ws", str(self.ws), "sync")
        self.assertEqual(code, 0, out)
        self.assertIn("docs/b.md", out)
        self.assertNotIn("x.py", out)
        self.assertNotEqual(self.sources()[0]["commit"], s["commit"])
        code, out = run("--ws", str(self.ws), "sync")
        self.assertIn("nothing changed", out)

    def test_inside_git_it_is_a_submodule_pinned_in_the_home(self):
        up = upstream(self.root)
        git("init", "-q", "-b", "main", cwd=self.ws)
        code, out = run("--ws", str(self.ws), "add", f"file://{up}", "--name", "up")
        self.assertEqual(code, 0, out)
        sub = self.ws / "knowledge" / "sources" / "up"
        self.assertTrue((sub / "docs" / "a.md").is_file())
        self.assertIn("knowledge/sources/up", (self.ws / ".gitmodules").read_text())
        code, out = run("--ws", str(self.ws), "list")
        self.assertIn("knowledge/sources/up", out)
        self.assertIn("no notes yet", out)


class Page(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class Web(Base):
    def setUp(self):
        super().setUp()
        site = self.root / "site"
        (site / "docs" / "guide").mkdir(parents=True)
        (site / "robots.txt").write_text("User-agent: *\nDisallow: /docs/private\n")
        (site / "docs" / "index.html").write_text(
            "<html><head><title>Docs</title></head><body><nav><a href='/elsewhere'>Away</a></nav><main>"
            "<h1>Welcome</h1><p>Read the <a href='guide/start.html'>guide</a> and <b>then</b> <code>run</code>.</p>"
            "<ul><li>one</li><li>two</li></ul><pre>x = 1\n</pre><a href='private.html'>p</a>"
            "<a href='/outside.html'>o</a></main><script>var x</script></body></html>")
        (site / "docs" / "guide" / "start.html").write_text("<html><body><article><h2>Start</h2></article></body></html>")
        (site / "docs" / "private.html").write_text("<html><body>secret</body></html>")
        (site / "outside.html").write_text("<html><body>out</body></html>")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(Page, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.site, self.url = site, f"http://127.0.0.1:{srv.server_port}/docs/index.html"

    def test_markdown(self):
        md, links = knowledge.to_markdown((self.site / "docs" / "index.html").read_text(), self.url)
        self.assertIn("# Welcome", md)
        self.assertIn("**then** `run`", md)
        self.assertIn("- one\n- two", md)
        self.assertIn("```\nx = 1\n```", md)
        self.assertNotIn("Away", md)
        self.assertNotIn("var x", md)
        self.assertIn(self.url.replace("index.html", "guide/start.html"), links)

    def test_it_crawls_the_scope_honoring_robots_and_keeps_pages_only_in_the_cache(self):
        with mock.patch.object(knowledge.time, "sleep"):
            code, out = run("--ws", str(self.ws), "add", self.url, "--name", "site")
        self.assertEqual(code, 0, out)
        s = self.sources()[0]
        self.assertEqual(s["scope"], self.url.rsplit("/", 1)[0] + "/")
        pages = knowledge.cached(s)
        self.assertEqual(sorted(p.relative_to(pages).as_posix() for p in pages.rglob("*.md")),
                         ["guide/start.md", "index.md"])
        self.assertIn("2 files changed", out)
        with mock.patch.object(knowledge.time, "sleep"):
            code, out = run("--ws", str(self.ws), "sync", "--force")
        self.assertIn("nothing changed", out)
        (self.site / "docs" / "guide" / "start.html").write_text("<html><body><h2>Begin</h2></body></html>")
        with mock.patch.object(knowledge.time, "sleep"):
            code, out = run("--ws", str(self.ws), "sync", "--force")
        self.assertIn("guide/start.md", out)
        self.assertEqual(knowledge.problems(self.ws), [])
        (self.ws / "knowledge" / "sources" / "site").mkdir(parents=True)
        self.assertIn("stay in the cache", "\n".join(knowledge.problems(self.ws)))

    def test_sync_leaves_a_fresh_site_alone_until_it_is_older_than_its_refresh(self):
        s = {"name": "s", "kind": "web", "url": self.url, "refresh": "7d", "fetched": "2026-12-01"}
        import datetime as dt
        self.assertFalse(knowledge.stale(s, dt.date(2026, 12, 7)))
        self.assertTrue(knowledge.stale(s, dt.date(2026, 12, 8)))
        self.assertFalse(knowledge.stale({"name": "s", "fetched": "2020-01-01"}))


NOTE = """---
name: a
description: "What A says; read about A"
metadata:
  type: reference
sources:
  - {source: up, path: docs/a.md}
---
# A
"""


class Notes(Base):
    def setUp(self):
        super().setUp()
        self.up = upstream(self.root)
        code, out = run("--ws", str(self.ws), "add", f"file://{self.up}", "--name", "up", "--path", "docs")
        self.assertEqual(code, 0, out)
        self.kdir = self.ws / "knowledge"

    def plan(self):
        return knowledge.plan(self.ws, self.kdir, self.sources()[0])

    def test_plan_lists_every_file_until_done_then_only_what_changed(self):
        self.assertEqual(self.plan(), ["docs/a.md"])
        code, out = run("--ws", str(self.ws), "done", "up")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.plan(), [])
        (self.up / "docs" / "b.md").write_text("# B\n")
        (self.up / "docs" / "logo.png").write_bytes(b"x")
        git("rm", "-q", "docs/a.md", cwd=self.up)
        git("add", "-A", cwd=self.up)
        git("commit", "-q", "-m", "two", cwd=self.up)
        run("--ws", str(self.ws), "sync")
        self.assertEqual(self.plan(), ["docs/a.md (gone)", "docs/b.md"])
        code, out = run("--ws", str(self.ws), "list")
        self.assertIn("notes behind", out)

    def test_check_holds_each_note_to_its_frontmatter_and_citations_and_index_writes_the_list(self):
        notes = self.kdir / "up"
        notes.mkdir(exist_ok=True)
        (notes / "a.md").write_text(NOTE)
        (notes / "bare.md").write_text("# no frontmatter\n")
        (notes / "wrong.md").write_text(NOTE.replace("docs/a.md", "docs/nope.md").replace("name: a", "name: wrong"))
        (notes / "other.md").write_text(NOTE.replace("source: up", "source: elsewhere").replace("name: a", "name: other"))
        (notes / "typed.md").write_text(NOTE.replace("type: reference", "type: project").replace("name: a", "name: misnamed"))
        code, out = run("--ws", str(self.ws), "check")
        self.assertEqual(code, 1)
        self.assertIn("bare.md: opens with no frontmatter", out)
        self.assertIn("cites up:docs/nope.md, which is not in it", out)
        self.assertIn("cites 'elsewhere', which is not a source here", out)
        self.assertIn("sources.md: not current", out)
        self.assertIn("typed.md: its `name` is not its file's name", out)
        self.assertIn("typed.md: `metadata.type` is not `reference`", out)
        for f in ("bare.md", "wrong.md", "other.md", "typed.md"):
            (notes / f).unlink()
        self.assertEqual(run("--ws", str(self.ws), "index")[0], 0)
        index = (self.kdir / "sources.md").read_text()
        self.assertIn("## up", index)
        self.assertIn("- `up/a.md`: What A says; read about A", index)
        code, out = run("--ws", str(self.ws), "check")
        self.assertEqual(code, 0, out)
        (notes / "a.md").write_text(NOTE.replace("What A says;", "What A says now;"))
        self.assertIn("not current", "\n".join(knowledge.problems(self.ws)))

    def test_resolve_says_which_sources_are_behind_or_stale(self):
        self.assertEqual(knowledge.summary(self.ws, self.kdir), {"sources": 1, "stale": [], "behind": ["up"]})
        run("--ws", str(self.ws), "done", "up")
        self.assertEqual(knowledge.summary(self.ws, self.kdir)["behind"], [])
        self.assertIsNone(knowledge.summary(self.root, self.root / "knowledge"))

    def test_a_folder_is_behind_by_what_changed_since_done(self):
        (self.ws / "ctx").mkdir()
        (self.ws / "ctx" / "a.md").write_text("a")
        run("--ws", str(self.ws), "add", "ctx")
        s = next(s for s in self.sources() if s["name"] == "ctx")
        self.assertEqual(knowledge.plan(self.ws, self.kdir, s), ["a.md"])
        run("--ws", str(self.ws), "done", "ctx")
        s = next(s for s in self.sources() if s["name"] == "ctx")
        self.assertEqual(knowledge.plan(self.ws, self.kdir, s), [])
        os.utime(self.ws / "ctx" / "a.md", (2_000_000_000, 2_000_000_000))
        self.assertEqual(knowledge.plan(self.ws, self.kdir, s), ["a.md"])

    def test_the_guide_is_the_ingest_flow(self):
        code, out = run("guide")
        self.assertEqual(code, 0)
        self.assertIn("# Ingest", out)
        self.assertIn("knowledge --ws <ws> done <name>", out)


class Flow(Base):
    def test_a_page_behind_a_sign_in_is_read_from_the_copy_its_flow_saves_and_can_be_made_primary(self):
        (self.ws / "context").mkdir()
        run("--ws", str(self.ws), "add", "context")
        code, out = run("--ws", str(self.ws), "add", "https://www.linkedin.com/in/someone/", "--name", "linkedin",
                        "--via", "profile-sync", "--copy", "profile/linkedin.live.md", "--first")
        self.assertEqual(code, 0, out)
        self.assertEqual([s["name"] for s in self.sources()], ["linkedin", "context"])
        code, out = run("--ws", str(self.ws), "sync", "linkedin")
        self.assertEqual(code, 1)
        self.assertIn("`profile-sync` flow", out)
        (self.ws / "profile").mkdir()
        (self.ws / "profile" / "linkedin.live.md").write_text("# Someone\n")
        (self.ws / "profile" / "linkedin.md").write_text("derived\n")
        code, out = run("--ws", str(self.ws), "sync", "linkedin")
        self.assertEqual(code, 0, out)
        s = self.sources()[0]
        self.assertEqual(knowledge.plan(self.ws, self.ws / "knowledge", s), ["linkedin.live.md"])
        run("--ws", str(self.ws), "done", "linkedin")
        self.assertEqual(knowledge.plan(self.ws, self.ws / "knowledge", self.sources()[0]), [])
        code, out = run("--ws", str(self.ws), "list")
        self.assertIn("(primary)", out.splitlines()[0])
        self.assertIn("saved by the `profile-sync` flow", out)
        with self.assertRaises(knowledge.Refused):
            knowledge.declare(self.ws, self.ws / "knowledge", "https://x.example/", via="f")


class Interviews(Base):
    def test_onboarding_declares_the_sources_answer(self):
        (self.root / "docs").mkdir()
        lines = onboard.after(self.ws, {}, {"sources": ["docs", "https://docs.example.com/"]})
        self.assertEqual([s["name"] for s in self.sources()], ["docs", "example-docs"])
        self.assertEqual(len(lines), 2)
        onboard.after(self.ws, {}, {"sources": ["docs"]})
        self.assertEqual(len(self.sources()), 2)

    def test_the_onboarding_default_is_the_knowledge_folders_already_here(self):
        from crewkit import interview_functions as fns
        from crewkit.interview import Ctx

        (self.ws / "state").mkdir()
        (self.ws / "context").mkdir()
        (self.root / "docs").mkdir()
        (self.root / "src").mkdir()
        ctx = Ctx({}, {}, mock.Mock(out=self.ws / "state" / "onboard.yaml"))
        self.assertIs(interview.FUNCTIONS["found_sources"], fns.found_sources)
        self.assertEqual(fns.found_sources(ctx), ["context"])
        self.assertEqual(fns.found_sources(ctx, up=True), ["context", "../docs"])

    def test_a_new_crew_declares_the_spec_s_domain_sources(self):
        from crewkit import crewspec, new

        spec = crewspec.load(crewspec.EXAMPLE) | {"knowledge": ["https://github.com/HarperFast/documentation"]}
        self.assertEqual(crewspec.check(spec), [])
        written = new.create(self.root / "examplecrew", spec)
        self.assertIn("knowledge/sources.yaml", written)
        data = yaml.safe_load((self.root / "examplecrew" / "knowledge" / "sources.yaml").read_text())
        self.assertEqual(data["sources"], [{"name": "documentation", "kind": "git",
                                            "url": "https://github.com/HarperFast/documentation"}])
        self.assertNotIn("knowledge", yaml.safe_load((self.root / "examplecrew" / "crew.spec.yaml").read_text()))
        self.assertIn("knowledge: a list", "\n".join(crewspec.check(spec | {"knowledge": "x"})))



class Outline(unittest.TestCase):
    def test_every_page_is_indexed_with_links_to_the_original(self):
        home = Path(tempfile.mkdtemp())
        kdir = home / "knowledge"
        docs = home / "docs"
        (docs / "guide").mkdir(parents=True)
        (docs / "guide" / "start.md").write_text("# Start | Docs\n\n## Install\n\n```\n# not a heading\n```\n### On macOS\n"
                                                 "## Install\n")
        (docs / "top.md").write_text("no heading here\n")
        knowledge.save(kdir, [{"name": "local", "kind": "dir", "path": "docs"}])
        written = knowledge.outline(home, kdir, knowledge.load(kdir)[0])
        self.assertEqual(sorted(w.name for w in written), ["outline-guide.md", "outline-top.md"])
        text = (kdir / "local" / "outline-guide.md").read_text()
        self.assertIn("- [Start](../../docs/guide/start.md) `guide/start.md`", text)
        self.assertIn("  - [Install](../../docs/guide/start.md#install)", text)
        self.assertIn("    - [On macOS](../../docs/guide/start.md#on-macos)", text)
        self.assertNotIn("not a heading", text)
        self.assertIn("  - [Install](../../docs/guide/start.md#install-1)", text)
        self.assertIn("1 page (Start)", text)
        self.assertIn("- [top](../../docs/top.md)", (kdir / "local" / "outline-top.md").read_text())
        (docs / "guide" / "start.md").unlink()
        (docs / "guide").rmdir()
        knowledge.outline(home, kdir, knowledge.load(kdir)[0])
        self.assertFalse((kdir / "local" / "outline-guide.md").exists())  # its folder is gone
        knowledge.write_index(home, kdir)
        self.assertEqual(knowledge.problems(home, kdir), [])

    def test_a_big_folder_splits_by_subfolder(self):
        files = [f"connectors/{c}/p{i}.md" for c in ("a", "b") for i in range(80)] + ["connectors/c/x.md", "x.md"]
        got = knowledge.groups(files)
        self.assertEqual(sorted(got), ["connectors-a", "connectors-b", "connectors-more", "top"])

    def test_web_links_are_the_pages_own(self):
        src = {"name": "w", "kind": "web", "url": "https://d.example/"}
        self.assertEqual(knowledge.link_of(src, "a.md", Path("/r"), Path("/k"), {"a.md": {"url": "https://d.example/a"}}),
                         "https://d.example/a")
        git = {"name": "g", "kind": "git", "url": "https://github.com/o/r.git", "commit": "abc"}
        self.assertEqual(knowledge.link_of(git, "d/x.md", Path("/r"), Path("/k"), {}),
                         "https://github.com/o/r/blob/abc/d/x.md")


if __name__ == "__main__":
    unittest.main()
