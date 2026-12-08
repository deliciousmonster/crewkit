# Knowledge sources

A crew learns most facts from its owner's answers. A crew pointed at a product whose `docs/` folder already says most
of what an interview would ask, or at an integration whose vendor's documentation site is the reference everyone
works from, needs those too. crewkit declares such sources, fetches them, keeps them current, and turns them into
notes with citations, at two levels kept apart:

- **Domain knowledge** belongs to a crew. Because its repository declares Acme's documentation, an acmecrew knows
  Acme, and every workspace that crew serves reads it.
- **Project knowledge** belongs to a workspace. When an acmecrew is deployed to one project, that project's
  requirements, ADRs and docs are its own, and they never reach the crew's repository.

## Sources` is prose that nothing reads. None of these declares an outside source,
fetches it, or keeps it up to date.

## Sources

Each level keeps a `knowledge/sources.yaml` beside its notes. Every source in it is one of three kinds, and a
crew's file and a workspace's have the same shape:

```yaml
sources:
  - name: acme-docs              # the folder name under knowledge/sources/, and what a citation names
    kind: git
    url: https://github.com/acme/documentation
    track: main                  # the branch `knowledge sync` follows
    paths: [docs/]               # optional: read only these
    commit: 3f2c9e1              # written by sync: what was last fetched
    ingested: 3f2c9e1            # written by ingest: what the notes were last drawn from
  - name: vendor-docs
    kind: web
    url: https://docs.example.com/
    scope: https://docs.example.com/   # only pages under this prefix are crawled
    limit: 500                         # pages, at most
    fetched: 2026-12-07
    refresh: 7d                        # optional: `workspace resolve` names it as stale once it is this old
  - name: project-docs
    kind: dir
    path: ../docs                # read in place, relative to the workspace (or the crew's clone)
```

- **`git`** checks out as a submodule at `knowledge/sources/<name>/` when the crew repository or the workspace is a git repository, pinned to `commit`, so what the crew read is reproducible from the repository alone. Otherwise it's cloned into `~/.cache/crewkit/sources/` instead. In a workspace kept inside a project (`record: project`), the submodule sits in the project's own repository at `agents/knowledge/sources/<name>/`. The clone is one commit deep with blobs fetched on demand, checked out sparse to `paths`, and `.gitmodules` marks it `shallow`: a multi-gigabyte repository read for its `docs/` is a few megabytes (measured 15 MB against a 2.6 GB full clone).
- **`web`** is crawled into `~/.cache/crewkit/sources/<name>/`, one markdown file a page, and that cache is never committed. Docs sites are big and usually copyrighted, and a committed copy would republish them the first time the repository is pushed. Only the notes drawn from the pages are kept.
- **`dir`** is read where it is. Nothing is copied, which suits a project's own `docs/`, ADRs or requirements. In a git checkout it reads the tracked files only, so `node_modules/` and build output never reach a reader; it takes `paths` like a git source, and never reads the workspace's own record. Declaring the project's own repository (its `origin`) makes a `dir` source of the checkout, never a submodule of itself, and reads its documentation (its README files and folders like `docs/` and `adr/`) unless `paths` names more; its code is the work, not reference. An outline indexes documents only: prose files and top-level names like `LICENSE`, never a dotfile.

A source's default name is a repository's name (`my.lib` is `mylib`) or a site's brand and what it holds (`https://example.com/docs` is `example-docs`), in lowercase letters, digits and dashes. A site's default scope is its URL, so `https://example.com/docs` crawls `/docs` and what's under it, and never `/blog`. A crew spec's `knowledge:` takes either a bare target or a mapping with the fields above (`{url, paths, limit, refresh}`).

Some pages can't be crawled. A profile page on a social site sits behind a sign-in, and its robots.txt usually forbids crawling it anyway. When a crew already reads such a page in the owner's browser it declares it as a `web` source with `via` (the flow that reads
it) and `copy` (the file that flow saves), and crewkit reads that file instead of crawling:

```yaml
  - name: profile
    kind: web
    url: https://social.example.com/in/<someone>/
    via: profile-sync              # the crew's flow that reads it, in the owner's Chrome
    copy: profile/profile.live.md
```

Sources are listed in priority order, with the primary one first (`knowledge add --first` puts a source there), so
where two sources disagree the earlier one wins, and `knowledge list` and `knowledge/sources.md` mark it.

## Notes

Sources are reference; the knowledge base is the notes drawn from them. Each note is a file in
`knowledge/<source>/<topic>.md`. It opens with the frontmatter every workspace note already has (its name, a
description specific enough to decide whether to load it, and its type, `reference` for a note drawn from a
source), then the files it was drawn from:

```markdown
---
name: table-replication
description: "How Acme replicates a table between nodes and what a write waits for; read before designing a write path"
metadata:
  type: reference
sources:
  - {source: acme-docs, path: docs/replication/overview.md}
---
```

Two kinds of note sit in a source's folder. `knowledge outline` writes an index of the whole source, one
`outline-<folder>.md` for each of its folders, listing every page's title and sections. Each links to the live
page, to the file on GitHub at the pinned commit, or to the file itself for a folder. Readers write the rest: an
index of one topic with detail on its key points, each point linked to its place in the original. For a very large site
the outline alone is often enough at first (two 2,000-page vendor sites are about 12M tokens to read in full), with
topic notes written as the work reaches each area.

`knowledge/sources.md` is derived: one line a note, from that frontmatter, rewritten by `knowledge index` the way a
workspace's map is, and `knowledge check` fails while it is out of date. (It isn't `index.md` because a workspace
may already keep an `INDEX.md`, and macOS's disk doesn't tell the two apart.) A role reads the list first, then a
note only when its description fits the work. When a project note and a domain note both speak to one point, the project note wins, since a project's own
decision overrides what its platform does by default.

## Commands

All of them are crewkit's. Every crew carries them under its own name, as it does `sdlc`. `--crew <clone>` works
on a crew's domain knowledge and `--ws <ws>` on a workspace's; with neither, the workspace holding the current folder.

| Command | What it does |
|---|---|
| `knowledge add <dir \| url> [--name n]` | Adds a source (kind from the argument: a folder, a git URL, or any other URL as `web`) and fetches it |
| `knowledge list` | Each source, its kind, what was fetched and when, and whether its notes are behind it |
| `knowledge sync [name]` | Pulls each git source and moves `commit`; recrawls a web source past its age; lists what changed, rewrites the source's outline and `sources.md` |
| `knowledge outline [name]` | Writes `outline-<folder>.md` for every folder of a source: each page's title and sections, linked to the original. No reader, no tokens |
| `knowledge plan [name] [--json]` | The files changed since `ingested` (every file before the first ingest), for the ingest flow to read |
| `knowledge done <name>` | The notes are drawn: `ingested` moves to what was read |
| `knowledge credential <name> <path> --use <how>` | Names the key a workspace source connects with ([credentials](credentials.md)); `--clear` drops it |
| `knowledge check` | sources.yaml's shape, every note's frontmatter and citations, and whether the list is current |
| `knowledge index` | Rewrites `knowledge/sources.md` |
| `knowledge guide` | The ingest flow, for the Lead |

## The interviews

- **`crewkit new`** asks, after the work's purpose, where knowledge of the domain lives: folders, repositories or sites, as many as the owner names. Each becomes a source in the new crew's `knowledge/sources.yaml`, fetched and ingested before the crew's first release so an acmecrew ships knowing Acme.
- **Every crew's onboarding** asks where the project's own knowledge lives, after its purpose and language. Its default is what the folder already holds: `docs/`, `adr/`, a README. Each answer becomes a workspace source, and the brief's `## Sources` section lists them by name.

## Ingest

Ingest is a flow every crew inherits from crewkit, as it inherits the SDLC, and `<crew> knowledge guide` prints it.
First the Lead runs `knowledge plan`, then spawns readers for the changed files, split by folder so the copies do
about the same work. Each reader writes or updates notes with citations, the Lead runs `knowledge check` and
`knowledge index`, and `knowledge done` moves `ingested` to what was read. For a big source the first ingest is expensive, and a large documentation set can take a few hundred
thousand tokens (an estimate, not measured). After that, a sync that moves a few files costs a few files.
Live sources stay live through the start of each run. `workspace resolve`, which every Lead runs first, carries a
`knowledge` field naming the sources older than their `refresh` (say, `7d`) and those with files their notes
haven't been drawn from, so the Lead offers a sync or an ingest and the owner decides.
