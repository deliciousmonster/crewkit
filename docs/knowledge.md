# Knowledge sources

> Approved by the owner on 2026-12-07. Release one (sources) shipped in crewkit 0.46.0; release two (ingest)
> follows, and the Notes and Ingest sections describe it.

Every project starts with an interview, and the facts a crew learns come from the owner's answers. That's enough for a
job search, where the owner is the source. It isn't enough for a crew pointed at a product whose `docs/` folder
already says most of what an interview would ask, or at an integration project, where the vendor's documentation
site is the reference everyone works from. This page proposes one way to declare those sources, fetch them, keep them current, and
turn them into knowledge with citations, at two levels kept apart:

- **Domain knowledge** belongs to a crew. Because its repository declares Harper's documentation, a harpercrew knows Harper, and every workspace that crew serves reads it.
- **Project knowledge** belongs to a workspace. When a harpercrew is deployed to one project, that project's requirements, ADRs and docs are its own, and they never reach the crew's repository.

## What exists today

`<crew>/knowledge/` is optional in the [standard](standard.md), written by hand, and inlined into role prompts;
`crewkit new` doesn't ask for any. `<ws>/knowledge/` holds the notes a crew writes as it works, and employmentcrew's
`context/` holds background the owner asked to keep. developercrew's `import <dir>` folds another crew's records into
a workspace. In the SDLC brief, `## Sources` is prose that nothing reads. None of these declares an outside source,
fetches it, or keeps it up to date.

## Sources

Each level keeps a `knowledge/sources.yaml` beside its notes. Every source in it is one of three kinds, and a
crew's file and a workspace's have the same shape:

```yaml
sources:
  - name: harper-docs            # the folder name under knowledge/sources/, and what a citation names
    kind: git
    url: https://github.com/HarperFast/documentation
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
    refresh: 7d                        # optional: the wake offers a sync once the source is this old
  - name: project-docs
    kind: dir
    path: ../docs                # read in place, relative to the workspace (or the crew's clone)
```

- **`git`** checks out as a submodule at `knowledge/sources/<name>/` when the crew repository or the workspace is a git repository, pinned to `commit`, so what the crew read is reproducible from the repository alone. Otherwise it's cloned into `~/.cache/crewkit/sources/` instead. In developercrew's case the submodule sits in the project's own repository at `agents/knowledge/sources/<name>/`.
- **`web`** is crawled into `~/.cache/crewkit/sources/<name>/`, one markdown file a page, and that cache is never committed. Docs sites are big and usually copyrighted, and a committed copy would republish them the first time the repository is pushed. Only the notes drawn from the pages are kept.
- **`dir`** is read where it is. Nothing is copied, which suits a project's own `docs/`, ADRs or requirements.

## Notes

Sources are reference; the knowledge base is the notes drawn from them. Each note is a file in
`knowledge/<source>/<topic>.md`, with the frontmatter developercrew's knowledge already uses and a citation for each
claim:

```markdown
---
summary: How Harper replicates a table between nodes, and what a write waits for.
load_when: designing anything that writes on more than one node
sources:
  - {source: harper-docs, path: docs/replication/overview.md, commit: 3f2c9e1}
---
```

`knowledge/index.md` is derived: one line a note, from that frontmatter, rewritten by `knowledge index` the way a
workspace's map is. Each role's prompt names the index, and a role reads a note only when its `load_when` applies.
When the project index and the domain index both speak to one point, the project note wins, since a project's own
decision overrides what its platform does by default.

## Commands

All of them are crewkit's. Every crew carries them under its own name, as it does `sdlc`. `--crew <clone>` works
on a crew's domain knowledge and `--ws <ws>` on a workspace's; with neither, the workspace holding the current folder.

| Command | What it does |
|---|---|
| `knowledge add <dir \| url> [--name n]` | Adds a source (kind from the argument: a folder, a git URL, or any other URL as `web`) and fetches it |
| `knowledge list` | Each source, its kind, what was fetched and when, and whether its notes are behind it |
| `knowledge sync [name]` | Pulls each git source and moves `commit`; recrawls a web source past its age; lists what changed |
| `knowledge plan [name]` | The files changed since `ingested`, for the ingest flow to read (release two) |
| `knowledge check` | sources.yaml's shape (release one); then every note's frontmatter and citations (release two) |
| `knowledge index` | Rewrites `knowledge/index.md` (release two) |

## The interviews

- **`crewkit new`** asks, after the work's purpose, where knowledge of the domain lives: folders, repositories or sites, as many as the owner names. Each becomes a source in the new crew's `knowledge/sources.yaml`, fetched and ingested before the crew's first release, so a harpercrew ships knowing Harper.
- **Every crew's onboarding** asks where the project's own knowledge lives, after its purpose and language. Its default is what the folder already holds: `docs/`, `adr/`, a README. Each answer becomes a workspace source, and the brief's `## Sources` section lists them by name.

## Ingest

Ingest is a flow every crew inherits from crewkit, as it inherits the SDLC. First the Lead runs `knowledge plan`, then
spawns readers for the changed files, split by folder so the copies do about the same work. Each reader writes or
updates notes with citations, the Lead runs `knowledge check` and `knowledge index`, and `ingested` moves to the
commit read. For a big source the first ingest is expensive, and I'd expect the Harper docs to take a few hundred
thousand tokens (an estimate, not measured). After that, a sync that moves a few files costs a few files.
Live sources stay live through the wake hook: when a crew's sources are older than their `refresh` (say, `7d`), its
next wake gets a `knowledge sync` row, and the owner decides whether to ingest what moved.

## Requirements

| Id | Requirement | Accepted when |
|---|---|---|
| REQ-1 | A crew and a workspace each declare any number of sources of three kinds | `knowledge add` writes each kind, and `list` shows it |
| REQ-2 | Domain and project knowledge never mix | A workspace's sources and notes never land in the crew repository; the denylist test still passes |
| REQ-3 | A git source is reproducible | A submodule pinned to `commit` where the home is git; the commit recorded either way |
| REQ-4 | A web source is never committed | Its pages live only in the cache; `workspace verify` and `lint` fail on a cached page in the repository |
| REQ-5 | Every note cites what it came from | `knowledge check` fails on a note without frontmatter or with a citation that doesn't resolve |
| REQ-6 | A live source can be brought current, and only what changed is re-read | `sync` moves the pin; `plan` lists only the changed files |
| REQ-7 | The interviews ask for sources | `crewkit new` and every onboarding template ask, and each answer becomes a source |
| REQ-8 | One form | `knowledge/` holds notes, `knowledge/sources.yaml` and `knowledge/sources/`; nothing else is a second home for outside knowledge |

## Delivery

It ships as two crewkit releases, each followed by both crews. The first is useful on its own, since a declared
source is already something a role can read:

1. **Sources.** `sources.yaml`, `add`, `list`, `sync`, the layout's rules for `knowledge/sources/` and the cache, the standard and its checks, and both interview questions. After it, sources can be declared and fetched, though nothing is ingested yet.
2. **Ingest.** The notes' frontmatter and citations, `plan`, `check`, `index`, the ingest flow, and the wake row for stale sources.

## Decisions

The owner settled the open questions on 2026-12-07.

- **employmentcrew's `context/`** stays a folder and becomes a `dir` source in each workspace's `sources.yaml`, so its files gain notes with citations like any other source.
- **Web sources are crawled by crewkit itself**, with stdlib HTTP, robots.txt honored, a scope prefix and a page limit, pages converted to markdown in the cache by Python's own HTML parser, so it adds no dependency. WebFetch was the other option, but its pages arrive summarized and each fetch costs tokens.
- **One source list per workspace.** A deployed crew keeps no state outside its workspace, and a developercrew workspace working on several repositories declares their docs as sources in its one `knowledge/sources.yaml`. A list per `targets/<repo>/` can come later if one workspace's list gets crowded.
