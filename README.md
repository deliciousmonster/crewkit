# crewkit

crewkit is a command-line tool you drive through your coding agent, and the Python library its crews are built on.
It builds, installs and runs agent crews. A crew is a vertical: the roles, flows,
capabilities and outputs of one kind of work, such as a job search or open-source maintenance. crewkit is
everything a crew would otherwise write for itself: the renderer that turns a crew's config into agent files and
role briefs, the guard hook that enforces each role's tools on every call, the workspace layout, the console
script, the installer, the schema `lint` holds a crew to, and the agent SDLC. A crew carries only what is
particular to its work, and `crewkit new` writes a working one in a second.

Under that sits a gated model runtime. `crewkit.agent_sdk.connect` starts a Claude Agent SDK client and yields it
only after the Claude Code CLI has reported which account it is about to bill and that account matches the backend
you asked for: an Anthropic API key (`api`) or your own Claude sign-in (`plan`). On a mismatch it raises before any
prompt is sent. Where requests go is a route in `crewkit.routes`: `direct`, or a provider gateway (Databricks is the
first).

## Quickstart

crewkit lives at [github.com/deliciousmonster/crewkit](https://github.com/deliciousmonster/crewkit). You need macOS
or Linux, git, and a coding agent: Claude Code, Codex, Cursor, opencode or Gemini CLI.

### 1. Install crewkit

```sh
curl -fsSL https://raw.githubusercontent.com/deliciousmonster/crewkit/main/install.sh | sh
```

`install.sh` is short; read it first if you'd rather (`curl -fsSL <url> -o install.sh`). It checks for git and
[uv](https://docs.astral.sh/uv/) (offering uv's own installer if it's missing), clones crewkit at its newest release
into `~/crewkit/crewkit`, builds its environment, writes one launcher, `~/.local/bin/crewkit`, and makes `~/crewkit`
your crewkit home (below). It doesn't edit a shell profile, touch an agent or push anything. `--home <folder>` puts it
elsewhere.

Then open your coding agent in any folder and paste in the line the installer prints:

> Run `crewkit` and follow the `next:` lines it prints.

Every agent can run a command, so this first step reads the same everywhere. `crewkit` writes its report for the
agent: what it found, then `next:` lines saying what to ask you and what to run on your answer. It installs the
`/crewkit` skill for that agent, checks prerequisites, and asks you where crews live and how a crew's headless runs
bill (see [models and billing](docs/models.md)). In Claude Code, `! crewkit` runs it too, but the agent acts on
it only after your next message. Restart the agent so the skill loads.

These examples use Claude Code's `/crewkit`; in Codex it is `$crewkit`, in opencode `@crewkit`, and in Gemini CLI
"use the crewkit skill" ([below](#agents)).

### 2. Install a crew someone already built

Any crew on GitHub installs by its `owner/repo`, optionally at a tag:

```
/crewkit install deliciousmonster/employmentcrew        # /employ: a job search
/crewkit install deliciousmonster/developercrew         # /developer: open-source and product engineering
/crewkit install deliciousmonster/developercrew@v0.3.0  # a given release
```

crewkit clones the crew into the crews folder at its newest release, builds its environment and lints its config.
It doesn't run any of the crew's code. It shows you every skill, agent, hook and permission the crew would add. Its tests run and it
installs only on your yes. Restart the agent, then start the crew with its own command in the
folder it should work in: `/employ ~/JobSearch`, `/developer ~/src/app`.

### 3. Build a new crew

```
/crewkit new
```

The agent interviews you in rounds: the work and what a good week of it produces, the repeatable flows, the roles
(and how careful each must be), the model each role and flow runs on and at which provider, what each connects to
(web, files, mail, an MCP server, a CLI), the acts that need your approval, what it writes, and what runs on a
schedule. The interview is crewkit's own (`crewkit interview`): it asks in the order the answers depend on each other,
checks each one, and drafts the flows, connections and roles for you to accept, edit or redo. Your answers become a
`crew.spec.yaml` you review in plain terms. On your approval crewkit generates the crew as a new git repository in
the crews folder that passes its own tests, offers to install it, and separately offers to create a private GitHub
repository for it. Once that exists, anyone can install it the way step 2 does.

The crew's `crew.spec.yaml` stays its source: its config, `main.py`, guard entry, `[tool.crewkit]` tables and
contract test are generated from it by `crewkit spec generate`, the same bytes every time, and `--check` (and the
contract test) fail when a file drifts. `crewkit spec extract <crew>` writes the spec for a crew built by hand.

## Usage

| You type | What happens |
|---|---|
| `/crewkit list` | The crews you have, the release each is at, and whether it is installed |
| `/crewkit upgrade <crew>` | The crew's next release: its commits and any change to its hooks or permissions, installed on your yes, rolled back if its tests fail |
| `/crewkit uninstall <crew>` | Removes what install added (skill, agents, hooks, permissions) and keeps the folder; `remove <crew>` is the same |

Nothing crewkit does changes your agent's configuration, runs a crew's code, creates a repository or sends
anything without your yes. Each crew is pinned to a release tag, and you see an upgrade before it moves.

### Your crewkit home

`~/crewkit` is your own git repository. crewkit and each crew in it are git submodules, each pinned at the release
it runs; crewkit commits there when a crew is installed, upgraded or added, and never pushes it.

```
~/crewkit/                 your repository
  crewkit/                 submodule, pinned at its release
  employmentcrew/          submodule, pinned at v0.3.0
  deskcrew/                a crew you built; it joins once it has a GitHub repository
```

Push it somewhere private and another machine is `git clone --recursive <it> ~/crewkit`, then
`~/crewkit/crewkit/install.sh --home ~/crewkit` (which keeps crewkit at the pinned commit), then `crewkit` in the
agent, which offers to install each crew it finds.

Each crew's `.venv` is its built environment: its Python dependencies, made by `uv sync` and never committed. It
belongs to the crew, not to a session or a working folder: two `/employ` sessions in two folders run from the same
`employmentcrew/.venv` at once, each reading and writing only its own folder. Your working folders hold only your
work. `crewkit upgrade` rebuilds a crew's environment, so it holds off while a process of that crew is running and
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
hooks take the same JSON as Claude Code's; crewkit will install the guard there once its tool names are checked
against a real Codex install, since the guard denies a tool it doesn't know. crewkit recognizes Claude Code and
Gemini CLI from the variables they set; for another agent, setup asks you which one it is and the agent runs
`crewkit setup --host <name>`. Claude Code is where the crews are developed and tested; on the others, expect the
Lead to need more steering.

### Worktrees

A worktree lives beside its repository, in `<repo>.worktrees/<name>/`, never inside it. On Claude Code,
`crewkit setup` installs hooks so the worktrees Claude Code makes go there too, and `crewkit worktree add | list |
prune | move` manages them by hand; [docs/worktrees.md](docs/worktrees.md) says why and how.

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

A seventh file, `ui.yaml`, is optional: it declares the crew's console, a local web page over one workspace that
`<crew> console` serves (views, buttons that run the crew's commands, config files). [docs/console.md](docs/console.md) has the
design and the format.

From those, crewkit supplies the rest, and a crew's own module for each is a few lines over it:

| crewkit | What a crew writes |
|---|---|
| `crewkit.render` | Its brief's body, or nothing: `render.standard` renders every role from config alone |
| `crewkit.hook` | Its own checks, as `(event, policy) -> reason or None` |
| `crewkit.layout` | Nothing: `WorkspaceLayout.load(layout.yaml)` |
| `crewkit.app` | Its command table, `{"render": "mycrew.render:main", ...}` |
| `crewkit.schema` | Nothing; `lint` runs it |
| `crewkit.routes` | Nothing, unless it adds a provider route |

Two crews run on it: [employmentcrew](https://github.com/deliciousmonster/employmentcrew), a job search, and
[developercrew](https://github.com/deliciousmonster/developercrew), open-source maintenance and product work.
`examples/examplecrew` is what `crewkit new` writes from the example spec, held to it byte for byte by a test.
[docs/extraction.md](docs/extraction.md) records how the harness was drawn out of the two crews.

Every crew has one source, `crew.spec.yaml`. `crewkit spec generate` writes the crew's config, its `main.py`, its
guard entry, its `[tool.crewkit]` tables and its contract test from it, the same bytes every time, and `--check` fails
when a generated file drifts. A crew's renderer turns the config into each role's brief, the Claude Code agents and
`.claude/roles.json`, the policy the guard hook reads on every tool call.

Each piece has its own page:

| Page | What it covers |
|---|---|
| [docs/standard.md](docs/standard.md) | The one shape every repository and workspace holds, and what checks it |
| [docs/models.md](docs/models.md) | Which model each role and flow runs on, and who pays for it |
| [docs/install.md](docs/install.md) | What `crewkit install` adds to an agent, and the `[tool.crewkit]` tables behind it |
| [docs/flows.md](docs/flows.md) | A flow's `**Tools:**` line, and how the Lead labels the agents it spawns |
| [docs/sdlc.md](docs/sdlc.md) | The five deliverables, the three owner gates and the lint |
| [docs/usage.md](docs/usage.md) | Tokens and API price per cycle and per ticket |
| [docs/background.md](docs/background.md) | Background work, the guard's rules for it, and the wake hook |
| [docs/console.md](docs/console.md) | A crew's local web console over one workspace |
| [docs/library.md](docs/library.md) | crewkit as a Python library: the gated Agent SDK call and the CrewAI path |
| [docs/modules.md](docs/modules.md) | Every module, one row each |
| [docs/private-terms.md](docs/private-terms.md) | Keeping private names and paths out of a public repository |
| [docs/extraction.md](docs/extraction.md), [docs/factory.md](docs/factory.md) | How crewkit was drawn out of two crews, and how it came to generate them |

## Workspace

A workspace is the folder a crew works in, the same shape in every crew: `AGENTS.md`, the map of what each folder
holds, `CLAUDE.md`, which points at it, crewkit's folders (`state/`, `journal/`, `evidence/`, `knowledge/`,
`archive/` and `sdlc/`), and the crew's own. The crew's `layout.yaml` declares its folders, and nothing else may sit
at the top: `crewkit lint` checks the layout, and `<crew> workspace verify` fails on a file no rule names.
[docs/standard.md](docs/standard.md) has the whole rule.

Every crew delivers a project through the same five documents in `sdlc/`: the brief, the interview, the
requirements the owner signs, the design and the development plan. `<crew> sdlc status` says where a project stands
and what is next; [docs/sdlc.md](docs/sdlc.md) has the process.

## Development

```sh
uv run python -m unittest discover -s tests                                   # the core; skips the CrewAI tests
uv run --extra run --python 3.13 python -m unittest discover -s tests         # all of them
uv run ruff check src tests && uv run mypy src                                # lint and types
```

`examples/examplecrew` is what `crewkit new` writes from the example spec, and a test holds it to that byte for
byte, so a change to the crew template regenerates it in the same commit. A release bumps `version` in
`pyproject.toml`, adds its `CHANGELOG.md` entry with a Consumers line saying what moving a pin to it changes, and is
an annotated tag, `vX.Y.Z`; crews pin that tag. `crewkit denylist` keeps private names and paths out of the
repository ([docs/private-terms.md](docs/private-terms.md)).

## License

MIT; see `LICENSE`.
