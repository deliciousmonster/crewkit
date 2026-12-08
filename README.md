# crewkit

Describe a kind of work once, and crewkit generates a tested agent crew for it: roles, flows, a guard on every tool
call, and a workspace any coding agent can pick up.

[![CI](https://github.com/deliciousmonster/crewkit/actions/workflows/ci.yml/badge.svg)](https://github.com/deliciousmonster/crewkit/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/tag/deliciousmonster/crewkit?label=release&sort=semver)](https://github.com/deliciousmonster/crewkit/tags)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

## Install

You need:

- macOS or Linux
- git
- [uv](https://docs.astral.sh/uv/) (the installer offers to install it)
- a coding agent: Claude Code (where the guard is enforced), Codex, Cursor, opencode or Gemini CLI

```sh
curl -fsSL https://raw.githubusercontent.com/deliciousmonster/crewkit/main/install.sh | sh
```

It clones crewkit into `~/crewkit/crewkit` at its newest release, writes one launcher, `~/.local/bin/crewkit`, and
makes `~/crewkit` a git repository of your own with crewkit pinned in it; it edits no shell profile. Open your agent anywhere and run `crewkit`; it installs the `/crewkit` skill and asks where
crews live. Restart the agent so the skill loads.

## Create a New Crew

An interview turns what you tell it about the work into a `crew.spec.yaml`, and `crewkit new` generates the crew
from that file as a git repository whose tests pass.

```sh
crewkit interview run crew --out crew.spec.yaml   # the interview, in the terminal (or /crewkit new in your agent)
crewkit spec check crew.spec.yaml                 # what a reviewer would refuse, before anything is written
crewkit new researchcrew --spec crew.spec.yaml    # the crew, in your crews folder
crewkit list                                      # every crew, its release, and whether it's installed
```

The interview asks for the purpose, the flows and roles, what each connects to, the acts that wait for your yes and
what the crew writes. It drafts the long answers for you to accept, edit or redo. `crewkit new --guide` prints the
spec format with a worked example.

## Import an Existing Crew

Any crew on GitHub installs by its `owner/repo`: crewkit clones it, lints it without running its code, shows you every
skill, hook and permission it would add, and installs on your yes once its tests pass.

```sh
crewkit install acme/researchcrew          # newest release
crewkit install acme/researchcrew@v0.3.0   # a given release
crewkit list
```

## Deploy New Crew Workspace

A workspace is the folder a crew works in, and its own command starts one and walks you through onboarding.

```sh
researchcrew workspace init ~/work/briefs
researchcrew workspace interview ~/work/briefs run
researchcrew workspace onboard ~/work/briefs
```

In your agent, `/research ~/work/briefs` does all three. Onboarding asks:

| Question | Default |
|---|---|
| Your name, and what the workspace is for | none |
| Where the project's own knowledge lives (folders, repositories, doc sites) | documentation found in the folder |
| Where you keep keys the crew may use but never read | none |
| The browser the crew drives | Claude in Chrome |
| Whether the crew commits and pushes its changes | what the folder's git shows |
| The branch changes reach, and whether by pull request | origin's default branch; a PR when there's an origin |
| The GitHub account and commit author it acts as | the `gh` login and git's `user.name <user.email>` |

```
briefs/
  AGENTS.md            the map: what each folder holds
  CLAUDE.md            points at AGENTS.md
  state/               state.md (now and next), workspace.yaml (your answers), decisions.md
  journal/             one file a day: what ran and what it showed
  evidence/            what each run read
  knowledge/           sources.yaml, and the notes drawn from them
  archive/             retired copies, never deleted
  sdlc/                brief, interview, requirements, design, development
  briefs/              what the crew's flows write (one folder per output)
```

## Add Crew to Existing Workspace

A crew whose spec says `record: project` keeps its record in `agents/` inside a project you already have, beside your
code.

```sh
cd ~/src/app
appcrew workspace init .
appcrew workspace interview . run
appcrew workspace onboard .
```

The same questions come up, but here crewkit infers most answers from the project: the knowledge sources from its
`README.md`, `docs/` and ADRs, the base branch and merge rule from its git remote, and the account from `gh` and your
git config. You confirm or change each one.

```
app/
  src/ ...             your project, untouched
  agents/
    AGENTS.md
    CLAUDE.md
    state/  journal/  evidence/  knowledge/  archive/  sdlc/
    <outputs>/         what the crew's flows write
```

## Full Crewkit CLI

`crewkit` manages crews on this machine and builds new ones; each crew's own command (`<crew>`) manages its
workspaces.

| Command | Flags and params | What it does |
|---|---|---|
| `crewkit` | `--crews <dir>` `--host <agent>` `--backend plan\|api\|auto` | Setup: the skill, prerequisites, where crews live, how headless runs bill |
| `crewkit list` | | Every crew, its release, and whether it's installed |
| `crewkit install <owner/repo[@tag]>` | `--yes` `--host` `--force` | Clone, lint, test and install a crew |
| `crewkit upgrade <crew>` | `--yes` `--now` `--host` | Move a crew to its newest release, rolled back if its tests fail |
| `crewkit remove <crew>` | `--host` | Remove what install added; the folder stays |
| `crewkit home init\|sync` | | Keep the crews folder as your git repository, each crew pinned |
| `crewkit interview run\|next\|answer\|status\|check <name>` | `--out <file>` `--seed <file>` `--agent` | Run an interview into a document |
| `crewkit new [dir]` | `--spec <file>` `--name` `--skill` `--guide` `--no-git` | Generate a crew from a spec |
| `crewkit spec check\|generate` | `--check` | Check a crew's spec, or regenerate the crew from it |
| `crewkit tool add\|check`, `crewkit flow add`, `crewkit onboard add` | | Grow a crew: a tool, a flow, an onboarding question |
| `crewkit lint` | `--root <crew>` | Hold a crew to the schema and the standard |
| `crewkit knowledge <action>` | `--ws <ws>` or `--crew <crew>` | Knowledge sources: `add`, `list`, `sync`, `check`, `guide` |
| `crewkit credentials <action>` | `--ws <ws>` | Where keys live: `list`, `add`, `exec -- <cmd>`, `remove` |
| `crewkit sdlc <action>` | `--ws <ws>` `--project <slug>` | The five deliverables: `status`, `next`, `approve`, `lint` |
| `crewkit browser status\|set` | `--ws <ws>` | The browser the crew drives |
| `crewkit model run\|show` | | Models per role, and one call to any |
| `crewkit worktree add\|list\|prune\|move` | | Worktrees beside their repository |
| `crewkit console` | `--port` `--open` | A local web console over your workspaces |
| `crewkit denylist` | `--dir <repo>` | Private names and paths in tracked files |
| `<crew> workspace init\|interview\|onboard <ws>` | `--spec <file>` (init) | Start a workspace and onboard it |
| `<crew> workspace verify\|apply\|rebuild\|resolve <ws>` | | Check it, bring it to the crew's release, rebuild its derived files |

```sh
crewkit list                                                # what's here
crewkit upgrade researchcrew                                # newest release, after you see the change
crewkit knowledge --ws ~/work/briefs sync                   # refresh what the workspace reads
crewkit credentials --ws ~/work/briefs exec -- ./deploy.sh  # use a key without an agent reading it
researchcrew workspace verify ~/work/briefs                 # every file accounted for
```

Two files rebuild everything, so a crew and its workspace come back the same on any machine:

```sh
crewkit new researchcrew --spec crew.spec.yaml
researchcrew workspace init ~/work/briefs --spec workspace.spec.yaml
```

```yaml
# workspace.spec.yaml: every onboarding answer; a question it leaves out is asked
owner:
  name: Pat Example
goal: A weekly brief on each competitor's releases.
sources:
  - path: ~/src/app
    paths: [README.md, docs/]
  - url: https://docs.example.com
credentials:
  - ~/.config/acme/token
browser: claude-in-chrome
vcs: commit            # commit, commit-push, ask or none
vcs_base: origin/main
vcs_merge: pr          # pr or direct
account_github: pat-example
account_git_author: Pat Example <pat@example.com>
```

The `crew.spec.yaml` format is what `crewkit new --guide` prints. Everything else, from the guard and the workspace
standard to models and billing, is in [docs/](docs/).

## License

MIT; see [LICENSE](LICENSE). `crewkit new` gives a new crew the same license, which you can change.
