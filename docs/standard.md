# The crewkit standard

One shape for crewkit's repository, every crew's repository and every workspace a crew keeps, so a person or an agent
who has opened one knows where everything is in the next. `crewkit.standard` holds the rules below as data;
`crewkit lint` checks a crew against them, `<crew> workspace verify` checks a workspace, and crewkit's own tests check
crewkit and `examples/examplecrew`. Nothing here is a convention a reviewer has to remember.

## Repositories

Each repository has two front doors: `README.md` for people and `AGENTS.md` for agents. `CLAUDE.md` holds exactly
`@AGENTS.md`, so Claude Code loads the same brief every other agent reads, and nothing is said twice.

| Entry | In | What it holds |
|---|---|---|
| `README.md` | every repository | What it is and how to use it, in the sections below |
| `AGENTS.md` | every repository | The brief an agent reads on opening the clone, in the sections below |
| `CLAUDE.md` | every repository | `@AGENTS.md` and nothing else |
| `CHANGELOG.md` | every repository | One `## X.Y.Z` entry per release, newest first, the current version's included |
| `LICENSE` | every repository | The license |
| `pyproject.toml`, `.gitignore` | every repository | The package and what git keeps out |
| `src/`, `tests/` | every repository | The code and its tests |
| `uv.lock`, `.github/`, `scripts/`, `docs/` | when it has them | The lock, CI, maintainer scripts, longer documents |
| `crew.spec.yaml` | every crew | The one source: roles, capabilities, flows, the workspace layout |
| `skills/`, `templates/`, `.claude/` | every crew | The skill and its flows, the workspace template, the rendered agents and policy |
| `interviews/`, `knowledge/`, `.crewkit-allow`, `.gitmodules` | a crew that has them | Onboarding interviews, the crew's general knowledge, the denylist's exceptions, the submodules its git sources check out as |
| `examples/`, `skills/`, `install.sh` | crewkit | The example crew, the `/crewkit` skill, the installer |

Anything else at the top fails `lint`. A maintainer's notes are the rules in `AGENTS.md` and the steps in the
README's Development section (crewkit's: in `AGENTS.md`), not a third file.

`README.md` opens with a `# ` title and a paragraph that says what the repository is for, then has these sections,
in this order; others may sit between them:

1. **Quickstart**: the fewest commands from nothing to a first run.
2. **Usage**: what a user runs, and what each command does.
3. **How it works**: the parts and how they meet.
4. **Workspace**: the folder the crew works in, and where its layout is declared.
5. **Development**: tests, checks and how a release is made.
6. **License**.

crewkit's own `README.md` is a user's path through it instead: **Install**, **Create a New Crew**, **Import an
Existing Crew**, **Deploy New Crew Workspace**, **Add Crew to Existing Workspace**, **Full Crewkit CLI** and
**License**, in that order. How it works is in `docs/`, and how to work on it in `AGENTS.md`.

`AGENTS.md` opens with a `# ` title, then **What this is**, **Install**, **Layout** and **Rules for working here**,
in that order. A crew that renders an index of its knowledge and config puts it after those.

A crew states only what is its own. What crewkit does for every crew (models and billing, the guard, the private
terms check, the SDLC) is linked to crewkit's docs, not restated. The rules crewkit writes for agents
(`crewkit.agents`: `BACKGROUND`, `LEAD_WAKE`, `LEAD_DELEGATION` and the rest) reach a crew's prompts through its
renderer, never pasted into its knowledge or skill files, so they move with the crewkit pin.

## Workspaces

A workspace's top level is its map and its folders:

- `AGENTS.md`, the map: what each folder and file holds, rendered from the crew's layout between its `<!-- map -->`
  markers, and `CLAUDE.md`, which holds `@AGENTS.md`.
- crewkit's folders, the same in every workspace: `state/`, `journal/`, `evidence/`, `knowledge/`, `archive/` and
  `sdlc/` (the SDLC deliverables). `knowledge/sources.yaml` declares the project's knowledge sources and
  `knowledge/sources/` holds each git source's checkout ([knowledge sources](knowledge.md)); a crew repository's
  `knowledge/` holds its domain sources the same way.
- the crew's own folders, each a row of the map.
- `.claude/` and `.gitignore` when the owner keeps them.

Every file rule in a crew's layout sits under one of those; a rule for a top-level pattern (`*.md`) or a folder the
map does not name fails `lint`. A file no rule names fails `workspace verify`, so a stray at the top of a workspace
is caught the first time it is checked. When a crew keeps its record inside a folder that belongs to something
else, as developercrew does inside a repository, the layout's `root` (`agents/`) holds the workspace, and the
same rules apply inside it.

## Changing the standard

Change `crewkit.standard` and this page in the same commit, release crewkit, and bring every crew and workspace
into line in that pass: there is no deprecation window and no reader for an old shape.
