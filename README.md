# crewkit

crewkit builds, installs and runs agent crews. You drive it through your coding agent, and it's also the Python
library the crews are built on. A crew is one kind of work (a job search, say, or open-source maintenance) with its
roles, flows, capabilities and outputs. Everything else a crew would otherwise write for itself comes from crewkit. That's
the renderer that turns a crew's config into agent files and role briefs, the guard hook that checks each role's
tools on every call, the workspace layout, the installer, the schema `lint` holds a crew to, and the agent SDLC. So a
crew carries only what's particular to its work, and `crewkit new` writes a working one in a second.

Under that sits a gated model runtime. `crewkit.agent_sdk.connect` yields a Claude Agent SDK client only once the
Claude Code CLI has reported which account it's about to bill, and only if that account matches the backend you asked
for (an Anthropic API key, `api`, or your own Claude sign-in, `plan`). On a mismatch it raises before any prompt is
sent. Where requests go is a route in `crewkit.routes`, either `direct` or a provider gateway (Databricks is the
first).

## Quickstart

You need macOS or Linux, git, and a coding agent (Claude Code, Codex, Cursor, opencode or Gemini CLI). These
examples use Claude Code's `/crewkit`; in Codex it's `$crewkit`, in opencode `@crewkit`, and in Gemini CLI "use the
crewkit skill" ([Agents](#agents)).

### 1. Install crewkit

```sh
curl -fsSL https://raw.githubusercontent.com/deliciousmonster/crewkit/main/install.sh | sh
```

`install.sh` is short; read it first if you'd rather (`curl -fsSL <url> -o install.sh`). It checks for git and
[uv](https://docs.astral.sh/uv/), offering uv's own installer if it's missing. Then it clones crewkit at its newest
release into `~/crewkit/crewkit`, builds its environment, writes one launcher, `~/.local/bin/crewkit`, and makes
`~/crewkit` your crewkit home (below). It doesn't edit a shell profile, touch an agent or push anything. `--home <folder>` puts it
elsewhere.

Then open your coding agent in any folder and paste in the line the installer prints. It reads "Run `crewkit` and
follow the `next:` lines it prints." Since every agent can run a command, this first step reads the same everywhere. `crewkit`
writes its report for the agent, with what it found and then `next:` lines saying what to ask you and what to run on
your answer. It installs the
`/crewkit` skill for that agent, checks prerequisites, and asks you where crews live and how a crew's headless runs
bill (see [models and billing](docs/models.md)). In Claude Code, `! crewkit` runs it too, but the agent acts on
it only after your next message. Restart the agent so the skill loads.

### 2. Install a crew someone already built

Any crew on GitHub installs by its `owner/repo`, optionally at a tag:

```
/crewkit install deliciousmonster/employmentcrew        # /employ: a job search
/crewkit install deliciousmonster/developercrew         # /developer: open-source and product engineering
/crewkit install deliciousmonster/developercrew@v0.3.0  # a given release
```

crewkit clones the crew into the crews folder at its newest release, builds its environment and lints its config,
without running any of the crew's code. Then it shows you every skill, agent, hook and permission the crew would add,
and installs only on your yes, once the crew's tests pass. Restart the agent and start the crew with its own command
in the folder it should work in (`/employ ~/JobSearch`, `/developer ~/src/app`).

### 3. Build a new crew

```
/crewkit new
```

The agent interviews you in rounds. It covers the work and what a good week of it produces, the repeatable flows and
the roles (and how careful each must be). Then the model each runs on, what each connects to (web, files, mail, an MCP
server, a CLI), the acts that need your approval, what it writes, and what runs on a schedule. It asks in the order the
answers depend on each other, checks each one, and drafts the flows, connections and roles for you to accept, edit or
redo. Your answers become a `crew.spec.yaml` you review in plain terms. On your approval crewkit generates the crew as
a new git repository in the crews folder that passes its own tests, and offers to install it. It offers separately to
create a private GitHub repository, and once that exists, anyone can install the crew the way step 2 does.

## Usage

| You type | What happens |
|---|---|
| `/crewkit list` | The crews you have, the release each is at, and whether it is installed |
| `/crewkit upgrade <crew>` | The crew's next release: its commits and any change to its hooks or permissions, installed on your yes, rolled back if its tests fail |
| `/crewkit uninstall <crew>` | Removes what install added (skill, agents, hooks, permissions) and keeps the folder; `remove <crew>` is the same |

crewkit doesn't change your agent's configuration, run a crew's code, create a repository or send anything without
your yes. Each crew is pinned to a release tag, and you see an upgrade before it moves.

### Your crewkit home

`~/crewkit` is your own git repository, with crewkit and each crew in it as git submodules pinned at the release
each runs. Installing, upgrading or adding a crew commits there, and nothing ever pushes it.

```
~/crewkit/                 your repository
  crewkit/                 submodule, pinned at its release
  employmentcrew/          submodule, pinned at v0.3.0
  deskcrew/                a crew you built; it joins once it has a GitHub repository
```

Push it somewhere private, and another machine is `git clone --recursive <it> ~/crewkit` away. There, run
`~/crewkit/crewkit/install.sh --home ~/crewkit` (which keeps crewkit at the pinned commit), then `crewkit` in the
agent, which offers to install each crew it finds.

Each crew's `.venv` holds its Python dependencies, made by `uv sync` and never committed. It belongs to the crew,
not to a session or a working folder, so two `/employ` sessions in two folders run from the same
`employmentcrew/.venv` at once, each reading and writing only its own folder. `crewkit upgrade` rebuilds a crew's environment, so it holds off while a process of that crew is running and
asks you first.

### Agents

| Agent | You start a skill with | Skill | Role agents | Guard |
|---|---|---|---|---|
| Claude Code | `/crewkit` | `~/.claude/skills` | `~/.claude/agents` | enforced: a PreToolUse hook denies each call a role may not make |
| Codex | `$crewkit` | `~/.agents/skills` | `~/.codex/agents/*.toml` | advisory, for now |
| Cursor | `/crewkit` | `~/.agents/skills` | the Lead runs each role | advisory |
| opencode | `@crewkit` | `~/.agents/skills` | the Lead runs each role | advisory |
| Gemini CLI, Grok | "use the crewkit skill" | `~/.agents/skills` | the Lead runs each role | advisory |

"Advisory" means the role rules reach the model as instructions; no hook stops a call that breaks them. Codex's
hooks take the same JSON as Claude Code's. The guard goes there once its tool names are checked against a real Codex
install, since it denies a tool it doesn't know. Claude Code and Gemini CLI are recognized from the variables they
set. For another agent, setup asks which one it is. Claude Code is where the crews are developed and tested; on the others, expect the
Lead to need more steering.

### Worktrees

A worktree lives beside its repository, in `<repo>.worktrees/<name>/`, never inside it. On Claude Code,
`crewkit setup` installs hooks so the worktrees Claude Code makes go there too. `crewkit worktree add | list | prune |
move` manages them by hand, and [docs/worktrees.md](docs/worktrees.md) says why.

## How it works

A crew is a Python package with a `[tool.crewkit]` table in its `pyproject.toml` and six files in its
`config/`, which `crewkit.schema` defines and `crewkit lint` checks:

| File | What it holds |
|---|---|
| `agents.yaml` | Each role: its title, goal, backstory and model tier |
| `tasks.yaml` | The CrewAI tasks, for the headless path |
| `crew.yaml` | The process and manager, and per role its knowledge and its Claude Code agent: description, flows, how far it may run in parallel |
| `tools.yaml` | Capabilities (the tools and permission rules each binds, and which roles hold it) and the never-list, with the acts the guard holds for the owner |
| `models.yaml` | The model each tier names, per provider and runtime |
| `layout.yaml` | The workspace: named paths and the map its `AGENTS.md` carries |

An optional seventh, `ui.yaml`, declares the crew's console, a local web page over one workspace that
`<crew> console` serves ([docs/console.md](docs/console.md)). From those files crewkit supplies the rest, and a crew's
own module for each is a few lines over it.

| crewkit | What a crew writes |
|---|---|
| `crewkit.render` | Its brief's body, or nothing: `render.standard` renders every role from config alone |
| `crewkit.hook` | Its own checks, as `(event, policy) -> reason or None` |
| `crewkit.layout` | Nothing: `WorkspaceLayout.load(layout.yaml)` |
| `crewkit.app` | Its command table, `{"render": "mycrew.render:main", ...}` |
| `crewkit.schema` | Nothing; `lint` runs it |
| `crewkit.routes` | Nothing, unless it adds a provider route |

Every crew has one source, `crew.spec.yaml`. `crewkit spec generate` writes the crew's config, `main.py`, guard
entry, `[tool.crewkit]` tables and contract test from it, the same bytes every time. `--check` fails when one drifts,
and `crewkit spec extract <crew>` writes the spec for a crew built by hand; `crewkit spec check <file>` checks one
without writing anything. From the config, a crew's renderer writes each role's brief, the Claude Code agents and
`.claude/roles.json`, which is the policy the guard hook reads on every tool call, and `spec generate` runs it in
the same step. A workspace has a spec too: `<crew> workspace init <ws> --spec <file>` answers the onboarding
interview from a file in the shape of `state/onboard.yaml`, asks whatever it leaves out, and onboards. Two crews run on it so far, [employmentcrew](https://github.com/deliciousmonster/employmentcrew) for
a job search and [developercrew](https://github.com/deliciousmonster/developercrew) for open-source and product
work. I'd start with the standard page if you're writing a crew of your own, since it's what lint holds you to.

| Page | What it covers |
|---|---|
| [docs/standard.md](docs/standard.md) | The one shape every repository and workspace holds, and what checks it |
| [docs/models.md](docs/models.md) | Which model each role and flow runs on, and who pays for it |
| [docs/install.md](docs/install.md) | What `crewkit install` adds to an agent, and the `[tool.crewkit]` tables behind it |
| [docs/flows.md](docs/flows.md) | A flow's `**Tools:**` line, and how the Lead labels the agents it spawns |
| [docs/sdlc.md](docs/sdlc.md) | The five deliverables, the three owner gates and the lint |
| [docs/knowledge.md](docs/knowledge.md) | Knowledge sources: the folders, repositories and sites a crew or a workspace reads, kept current |
| [docs/browser.md](docs/browser.md) | Whether the owner has Claude in Chrome, asked once and checked at every session start |
| [docs/credentials.md](docs/credentials.md) | Where a workspace keeps keys: named so a source can connect with one, and never read by an agent |
| [docs/usage.md](docs/usage.md) | Tokens and API price per cycle and per ticket |
| [docs/background.md](docs/background.md) | Background work, the guard's rules for it, and the wake hook |
| [docs/console.md](docs/console.md) | A crew's local web console over one workspace |
| [docs/library.md](docs/library.md) | crewkit as a Python library: the gated Agent SDK call and the CrewAI path |
| [docs/modules.md](docs/modules.md) | Every module, one row each |
| [docs/private-terms.md](docs/private-terms.md) | Keeping private names and paths out of a public repository |
| [docs/extraction.md](docs/extraction.md), [docs/factory.md](docs/factory.md) | How crewkit was drawn out of two crews, and how it came to generate them |

## Workspace

Every crew works in a folder of the same shape. At its top sit `AGENTS.md` (the map of what each folder holds),
`CLAUDE.md` pointing at it, crewkit's folders (`state/`, `journal/`, `evidence/`, `knowledge/`, `archive/` and
`sdlc/`), and the folders the crew's `layout.yaml` declares, with nothing else. `crewkit lint` checks the layout, and
`<crew> workspace verify` fails on any file no rule names ([docs/standard.md](docs/standard.md)).

In `sdlc/`, every crew delivers a project through the same five documents: the brief, the interview, the
requirements the owner signs, the design and the development plan. `<crew> sdlc status` says where a project stands and what's next ([docs/sdlc.md](docs/sdlc.md)).

A crew knows its domain and a workspace knows its project from the sources each declares in
`knowledge/sources.yaml`: folders, git repositories and documentation sites, which `<crew> knowledge sync` keeps
current. An ingest flow every crew carries (`<crew> knowledge guide`) draws notes from them, each citing the file
it came from. `crewkit new` and every crew's onboarding ask for them ([docs/knowledge.md](docs/knowledge.md)). A
source behind a login names the key it connects with, from the files the workspace says hold keys; crewkit reads the
key, and the guard refuses any agent that would ([docs/credentials.md](docs/credentials.md)).

## Development

```sh
uv run python -m unittest discover -s tests                                   # the core; skips the CrewAI tests
uv run --extra run --python 3.13 python -m unittest discover -s tests         # all of them
uv run ruff check src tests && uv run mypy src                                # lint and types
```

Since a test holds `examples/examplecrew` byte for byte to what `crewkit new` writes from the example spec, a change
to the crew template regenerates it in the same commit. A release bumps `version` in `pyproject.toml`, adds its
`CHANGELOG.md` entry with a Consumers line saying what moving a pin to it changes, and is an annotated tag, `vX.Y.Z`,
which crews pin. `crewkit denylist` keeps private names and paths out of the repository
([docs/private-terms.md](docs/private-terms.md)), and [docs/extraction.md](docs/extraction.md) records how the
harness was drawn out of the two crews.

## License

MIT; see `LICENSE`. `crewkit new` gives a new crew the same license, which you can change.
