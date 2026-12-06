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

## The crew contract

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
`<crew> console` serves (views, buttons that run the crew's commands, config files). `docs/console.md` has the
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
`docs/extraction.md` records how the harness was drawn out of the two crews.

## Getting started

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
bill (see [Models and billing](#models-and-billing)). In Claude Code, `! crewkit` runs it too, but the agent acts on
it only after your next message. Restart the agent so the skill loads.

These examples use Claude Code's `/crewkit`; in Codex it is `$crewkit`, in opencode `@crewkit`, and in Gemini CLI
"use the crewkit skill" ([Agents](#agents)).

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

### Managing crews

| You type | What happens |
|---|---|
| `/crewkit list` | The crews you have, the release each is at, and whether it is installed |
| `/crewkit upgrade <crew>` | The crew's next release: its commits and any change to its hooks or permissions, installed on your yes, rolled back if its tests fail |
| `/crewkit uninstall <crew>` | Removes what install added (skill, agents, hooks, permissions) and keeps the folder; `remove <crew>` is the same |

Nothing crewkit does changes your agent's configuration, runs a crew's code, creates a repository or sends
anything without your yes. Each crew is pinned to a release tag, and you see an upgrade before it moves.

## Your crewkit home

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

## Worktrees

A worktree lives beside its repository, never inside it:

```
~/src/app/                    the repository
~/src/app.worktrees/fix-42/   its worktrees, one per branch
```

Inside the repository (`.claude/worktrees/`, Claude Code's default) a worktree is a second copy of the code that
linters, test runners and editor indexers read, that Node resolves packages through, and that deleting the
repository deletes with it. One folder shared by every repository avoids that but loses which repository and session
each worktree belongs to, so nobody can clean it up without checking each one.

- On Claude Code, `crewkit setup` installs a `WorktreeCreate` and `WorktreeRemove` hook, so the worktrees Claude
  Code makes itself (a subagent's `isolation: "worktree"`, `claude --worktree`, `EnterWorktree`) go beside the
  repository on a branch `worktree-<name>`. The remove hook takes a worktree away only when it holds no
  uncommitted or unpushed work, and never forces.
- `crewkit worktree add <repo> <name>` makes one there by hand; `list` shows each worktree of a repository and
  what removing it would lose; `prune` removes those that lose nothing and their merged branches; `move` brings
  worktrees made inside the repository beside it. `prune` and `move` show their plan and act on `--yes`.
- Each crew's subagent rules carry the same rule, for the agents and repositories crewkit's hook doesn't reach.
- With Claude Code's sandbox on, sandboxed commands write only inside the working folder, so a worktree beside it
  needs the parent in `sandbox.filesystem.allowWrite`. Worktrees the hook makes are created by the hook, outside
  the sandbox.

## Agents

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

## Models and billing

Every role in a crew has a model, and any flow can run on a different one. You choose them when you design the crew,
and change them in its spec. You name a model by a reference:

| Reference | Means |
|---|---|
| `deep`, `standard`, `light` | A tier at the crew's default provider. Anthropic's are built in: Opus, Sonnet, Haiku. |
| `openai:standard` | A tier at a named provider. The crew's `models.yaml` says which model that tier means there. |
| `openai/<model id>`, `anthropic/claude-opus-5-5` | One exact model. |

A flow's reference wins over its role's, and a role's over its tier. One spec might put the researcher on `light`, its
summarizing flow on `standard`, and the reviewer on another provider for a second opinion:

```yaml
roles:
  reviewer: {tier: deep, model: "openai:deep", ...}
flows:
  summarize: {model: standard, ...}
models:
  providers:
    openai: {deep: <model id>, standard: <model id>, light: <model id>}
```

`crewkit model show <crew>` lists every role's and flow's model. It also says whether each provider can bill on
this machine.

**How a role runs on its model.** In Claude Code, a role on a Claude model runs as a subagent on that model. Put a
role on another provider's model and it still runs as a Claude subagent, on its tier's Claude model. That way the
guard keeps checking every tool call it makes. Its brief tells it to do the reading and file work itself and hand each step that drafts,
decides or judges to its model: `crewkit model run openai/<model id> < prompt`. That model sees only the prompt. It
doesn't make tool calls. On other agents (Codex, Cursor, opencode, Gemini CLI) the Lead runs every role in the session's
own model and makes the same `crewkit model run` calls for roles assigned elsewhere.

**Who pays.** Each provider bills one of two ways, and crewkit's interview asks which you have:

| Provider | `plan`: a subscription, through its own CLI | `api`: per token, through its key |
|---|---|---|
| Anthropic | `claude -p`, your Claude sign-in (Pro, Max, Team, Enterprise) | `ANTHROPIC_API_KEY` |
| OpenAI | `codex exec`, the ChatGPT sign-in Codex holds | `OPENAI_API_KEY` |
| Google | `gemini`, though its consumer sign-in ended on 2026-06-18, so expect a key | `GEMINI_API_KEY` |

Whatever backend you pick in `crewkit setup` applies to every provider: `plan`, `api`, or `auto`, which takes a
provider's key when it's set and its plan otherwise. `CREW_LLM_BACKEND` overrides it for one run, and
`CREW_LLM_BACKEND_OPENAI` (and so on, per provider) for one provider. Adding a provider is one
`crewkit.models.register(Provider(...))`: its key variable, its CLI's read-only call, and LiteLLM's prefix for it.

Interactive work in Claude Code bills the session's own sign-in, and Claude-model roles bill with it. Headless runs
(the Agent SDK path, CrewAI where a crew ships it) bill the backend: `crewkit.agent_sdk.connect` checks which account
the Claude CLI is about to bill before the first prompt and stops on a mismatch, so a run meant for your plan never
quietly bills a key. Where Claude requests go is a route (`crewkit.routes`): `direct`, or a Databricks model-serving
gateway (`plan` only, with `CREW_DATABRICKS_PROFILE` and `CREW_DATABRICKS_SERVICE`). Each crew reports a cycle's
tokens and their price at API list rates (`<crew> usage`), so you can see what a plan run would have cost on a key.

Tested here: model resolution, crew generation, rendering and the guard, on Claude Code with the Anthropic models.
The OpenAI and Google calls are built from those CLIs' documented flags and LiteLLM's model prefixes; they haven't
run against a live account yet.

## Install as a library

A crew depends on crewkit from its git tag; it is not on PyPI.

```sh
uv add "crewkit[agent-sdk] @ git+https://github.com/deliciousmonster/crewkit@v0.43.0"
# or
pip install "crewkit[agent-sdk] @ git+https://github.com/deliciousmonster/crewkit@v0.43.0"
```

Python 3.11 or newer, on macOS or Linux. The `agent-sdk` extra pins `claude-agent-sdk==0.2.183`,
which bundles Claude Code 2.1.326; add `databricks` for the gateway route and `run` for the CrewAI
path.

## Quickstart: one gated call

```python
import anyio
from claude_agent_sdk import ClaudeAgentOptions, ResultMessage

from crewkit.agent_sdk import AgentSdkError, connect

options = ClaudeAgentOptions(
    tools=[],                   # no built-in tools
    setting_sources=[],         # no user, project or local settings
    strict_mcp_config=True,
    permission_mode="dontAsk",
    max_budget_usd=0.10,        # required under the api backend
)


async def main() -> None:
    try:
        async with connect(options, backend="api") as (client, verdict):
            print(verdict.backend, verdict.route, verdict.cli_version)
            await client.query("Name one prime number.")
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    print(message.result)
    except AgentSdkError as err:
        print("not run:", err.reason)


anyio.run(main)
```

Export `ANTHROPIC_API_KEY` first, or pass `key_file=Path(...)` to `connect`. The key goes to the
Claude Code child alone and leaves this process's environment once the gate passes. The block above
is run by `tests/test_readme.py` against a stand-in CLI, so a change to `connect` that breaks it
fails the suite.

`connect` raises `Refused` when policy stops the run and `Unavailable` when the CLI doesn't answer,
both subclasses of `AgentSdkError` whose text is a reason code and nothing else:

| Reason | Raised when |
|---|---|
| `backend_invalid`, `plan_not_pinned` | `CREW_LLM_BACKEND` is unknown, or `auto` would fall to the plan |
| `route_invalid`, `route_needs_backend`, `route_not_built:api`, `databricks_gateway_unconfigured` | `CREW_LLM_ROUTE` can't be taken as set |
| `options_unsafe:<field>` | an option would bring back built-in tools, settings or another route |
| `keep_env_forbidden:<name>` | `keep_env` names a credential, provider, proxy or Node variable |
| `no_key`, `empty_key`, `key_unreadable:<errno>` | `api` has no usable key |
| `account_missing`, `account_shape`, `provider:<name>`, `api_key_present`, `token_present`, `not_subscription`, `subscription_in_api_mode`, `cli_version_unknown` | the CLI's account report doesn't match the backend |
| `connect_timeout`, `cli_failed:<error>` | `Unavailable`: the CLI didn't start or answer within `timeout_s` |
| `databricks_gateway_*` | `DatabricksGatewayUnavailable`, before any child starts (see below) |

What `connect` does not do: bound a turn (it bounds only the start, `timeout_s`), fall back from
the gateway to the direct route, or stop Claude Code from reading managed settings or an Anthropic
profile under the `HOME` it keeps. While the SDK starts the child, `os.environ` holds only the
allowlist, for every thread in the process; call `connect` before starting threads that read or
write the environment.

The rest of this page documents each module.

## Modules


| Module | What it does |
|---|---|
| `crewkit.llm` | `llm(models, tier, key_file)`: the model for a tier from `models.yaml`, on the backend `CREW_LLM_BACKEND` picks |
| `crewkit.plan_llm` | `ClaudePlanLLM`, a CrewAI LLM that answers through `claude -p`, so a run bills the signed-in plan |
| `crewkit.agent_sdk` | `connect(options, ...)`: a Claude Agent SDK client, yielded only once the CLI's account report matches the backend (see "The Agent SDK path") |
| `crewkit.databricks_gateway` | `preflight(gw)`: the Databricks token and relayed-service checks for `CREW_LLM_ROUTE=databricks-gateway` |
| `crewkit.agents` | Claude Code's side of a crew: the model a tier names, the tools a role's capabilities bind, an agent file's frontmatter (with no `tools:` allowlist when given None, so a role's tools come from the policy the guard reads each call) followed by the primary edicts, `PRIMARY_EDICTS` and `edicts()` (the owner's rules above every crew's own, first in every prompt), `policy()`, the role policy a guard hook reads, for delegation `label(flow, target)`, `target_of(report)`, `LEAD_DELEGATION` and `SUBAGENT_TARGET` (see "Agent labels"), and `BACKGROUND` and `LEAD_WAKE` (see "Background work and wake-ups") |
| `crewkit.guard` | Standard library only, for guard hooks: `rule_matches` (a settings.json permission rule against a tool call), `in_workspace`, `held`, `denial` (work that can outlive a Bash call, read from `raw=` when a crew rewrote the command (`background`); Claude attribution in any command that writes a commit, tag, PR, issue, release or comment, from any agent anywhere (`attribution`); the never-list in a workspace, a role's subagent spawn unless it is parallel and spawns its own role, then any tool outside a role's own, then the consequential rules a role's capabilities lack) and `deny` (the hook's JSON) |
| `crewkit.detached` | Standard library only: `detached(words)`, why a command starts work that outlives the call by a flag of its own (`docker run -d`, `docker compose up -d`, `podman run -d`, `screen -dm`, `tmux new -d`), for `guard.background` |
| `crewkit.wake` | Standard library only: `stop <crew>`, the Stop hook that blocks a turn's end while background work is in flight and no wake cron is armed, and `check --session ID`, the rows a wake acts on (see "Background work and wake-ups") |
| `crewkit.config` | `CrewConfig`: a crew's `agents.yaml`, `tasks.yaml`, `crew.yaml`, `models.yaml` and `tools.yaml`, and each role's knowledge |
| `crewkit.builder` | `build_crew(cfg, task_names, inputs)`: one agent per role and tier, the manager from `crew.yaml` holding only delegation with the run's inputs filled in, a task whose context is not in the run reading the earlier outputs, tools from `tools.yaml`, each class once per agent |
| `crewkit.cli` | `main(cfg)`: `[--dry-run] <inputs in crew.yaml order> <task> ...` |
| `crewkit.workspace` | A crew's workspace, `<workdir>/agents/<crew>/`: `init` copies the crew's `templates/workspace/` without overwriting (filling `{{vcs}}`), `vcs_of` tells git, a synced drive or none, `policy` reads `workspace.yaml`'s `vcs` block, `SETTINGS` fixes the shape of its `vcs` (kind git, drive or none; commit and push yes, no or ask; merge direct or pr; base, remote, decided), `account` (github, git_author, decided) and `roles` blocks, and `settings_problems` names a value outside it (`<crew> workspace verify` fails on one), `find_records` lists older agent records under a folder |
| `crewkit.commands` | `dispatch(commands, argv, prog)`: one console script per crew, each tool a subcommand run as its module's `__main__`, so an agent writes `examplecrew reports run ...` literally every call |
| `crewkit.lint` | `aliases(text)` and `check_skills(root)`: the skill lines that name a command alias, keep a multi-word command in a variable, or run a variable as a command (zsh does not word-split one), for a crew's tests; `flow_tools(text)`, `check_flow_tools(tools, flows, roles)` and `flows_of(crew, path, root)`: each tool a role's flows declare on a `**Tools:**` line that the role does not hold (see "Flow tool declarations") |
| `crewkit.install` | `crewkit install | uninstall | doctor | update | lint | new`: link a crew's skills from its clone into Claude Code, driven by the crew's `[tool.crewkit]` table; `lint` checks the crew's `config/` against `crewkit.schema` and its flows' declared tools |
| `crewkit.spec` | `load_spec(root)` reads the `[tool.crewkit]` table into a `Spec`; `find_root`, `resolve_crew_path` and `doctor` find the clone and check the box |
| `crewkit.migrate` | `plan(folder, Layout(ws, template, marker?, sdlc?), sources)` (`<crew> workspace migrate` runs it with the layout's settings file as the marker) and `apply(plan)`: gather records kept elsewhere into the workspace (`--from`), add missing template files, move `evidence-<date>/` under `evidence/<date>/` with links, normalize knowledge frontmatter, and with `sdlc` scaffold the deliverables; commits nothing. With the workspace's settings file in place, a rerun only gathers; a move or format between two spellings of one file (INDEX.md and index.md on a case-insensitive volume) renames it through a free name and never writes one over the other |
| `crewkit.sdlc` | The agent SDLC every crew follows (see "The agent SDLC"): `projects`, `status`, `next_gate`, `scaffold`, `approve`, `change`, `retire`, `line`, `guide`, and `crewkit.sdlc.lint.lint`; templates in `crewkit/templates/sdlc/`. `workspace.init(..., sdlc=True)` and `Layout(sdlc=True, sdlc_sources=...)` scaffold the deliverables a workspace lacks and move nothing |
| `crewkit.render` | What every crew's renderer shares: `notice`, `opening`, `capabilities_section`, `pointer` (the thin agent file), `role_policy` (`.claude/roles.json`), `sync` (write or `--check`), and `standard(config, ...)`, every file a crew renders when it composes nothing of its own |
| `crewkit.hook` | The PreToolUse guard every crew runs: `pre(event, policy, checks)` (workspace overrides, the shell reader, the never-lists, the role's tools, then the crew's own checks), `gate_stop` for a SubagentStop gate, and `main(roles, argv, checks, stop)`, which fails open |
| `crewkit.shell` | Standard library only: `commands(text)`, every simple command a Bash line runs, through wrappers, `sh -c`, substitutions and heredocs, with short flags split, for the guard |
| `crewkit.layout` | `WorkspaceLayout`: a crew's `layout.yaml` read over `BASE` (the map file, state, settings, decisions, journal, evidence, knowledge, archive and the SDLC deliverables' paths; the build-output junk rules; the rules for `design/`, `archive/`, the deliverables and `state/onboard*.yaml`), as paths, the map its workspace `AGENTS.md` carries (`map: {path: {holds, load_when?}}`, the one form), `place` (the record's folder, state and settings) and `record(cwd)`; `crewkit lint` names a crew entry that repeats `BASE`, a map in any other form and a key no crewkit module reads. A file the machine's global gitignore matches (Finder's, an editor's) is never read, copied or written (`crewkit.workspace.machine_ignores`) |
| `crewkit.app` | `main(prog, root, commands, argv, default)`: a crew's console script, crewkit's installer words and its commands (`sdlc`, `wake`, `console`, `workspace`, `flow`, `upload`, `usage`, `questions`, `mail`) under crewkit's names, then the crew's own command table |
| `crewkit.schema` | `load(config_dir)` and `check(config)`: the crew contract, each file's shape and how they agree (roles, tiers, providers, permission rules) |
| `crewkit.new` | `crewkit new <name> [--spec crew.spec.yaml]`: a crew on crewkit from a spec and `templates/crew/`, a new git repository, rendered and passing its own tests; `--guide` prints the spec format |
| `crewkit.routes` | The `Route` protocol and `REGISTRY`: where a request goes; `direct` and `databricks-gateway` built in, `register()` for more |
| `crewkit.manage` | crewkit's own commands: `setup` (bare `crewkit`), `install <owner/repo>` with the plan shown before `--yes`, `list`, `upgrade`, `remove`; each prints `next:` lines for the agent running it |
| `crewkit.hosts` | The coding agents a crew installs into: `Host` (`detect`, `plan`, `install`, `uninstall`, `enforcement`, `headless`), with Claude Code, Codex and the Agent Skills folder built in |
| `crewkit.worktrees` | Worktrees beside their repository, in `<repo>.worktrees/`: add, list (what removing each would lose), prune, move, and Claude Code's `WorktreeCreate`/`WorktreeRemove` hooks |
| `crewkit.models` | Model references (tier, provider:tier, provider/model) per role and task, the providers and how each bills (`plan` through its CLI, `api` through its key), and `crewkit model run` and `show` |
| `crewkit.home` | Where crewkit and its crews live, the owner's saved choices (`~/.config/crewkit/config.json`: crews folder, agent, backend), and the home repository: `init`, `sync` (each crew a pinned submodule) and `restore` |
| `crewkit.crewspec` | The compact crew spec the `/crewkit new` interview writes: `check(spec)`, `config(spec)` and `files(spec)`, the config, skill and flows it generates |
| `crewkit.generate` | The version-2 crew spec, a crew's one source: `extract(root)` from a crew's config (comments kept), `files(text)` and `generate(root, check)`, the config, `main.py`, guard entry, install tables and contract test |
| `crewkit.interview` | An interview as data: questions whose options, default or answer are a literal, a registered function or an inference (`crewkit model run`), each answer checked and recorded with its source; `run` (a terminal), `next`/`answer` (JSON, for an agent), `Replay` for recorded inference |
| `crewkit.rebuild` | A workspace rebuilt from what made it: the layout's `generate:` (functions returning derived files; `map` is crewkit's) and `files:` (glob, kind source, template or junk, and who writes it). `build`, `verify` (two builds in a scratch folder, sources linked; a fixed point passes), `apply` (refresh derived files in place), `restart` (the onboarding round trip), `describe` and `init` (a workspace is the folder holding the layout's settings file, found from inside it or from the folder that holds it; the layout's `workspace:` `resolve` fields and `describe` hook), `upgrade` (the layout's `upgrades:` steps newer than the release that built it), `migrate` (crewkit.migrate on the workspace: `--from`, `--sdlc`, `--apply`), a crew's own words from `workspace.commands`, `crew_main` for `<crew> workspace resolve|init|files|verify|rebuild|apply|upgrade|migrate|interview|onboard|extract` |
| `crewkit.onboard` | Onboarding answers to and from a workspace's YAML, comments kept: `set_text(text, dotted, value)`, `apply(ws, layout, answers)` through the layout's `onboard.writes` (a field `.` the whole file, `{dotted}` path parts from the answers), `after` (the layout's `onboard.after` steps), `extract(ws, layout)`; `crewkit onboard add` (a question, its `writes` row and the template's field) |
| `crewkit.tool` | `crewkit tool add` (the tool interview's answers to a module, its test, the spec's `cli:` entry, the teaching paragraph and the layout rule) and `crewkit tool check` (every command taught, every taught command real, and no `cli.commands` entry that runs crewkit's code: crewkit's commands run under crewkit's names in every crew) |
| `crewkit.flow` | `<crew> flow <name> [<words>]` (a flow's head and sections, or `rules`) and `crewkit flow add` (a flow's frame, given to a role in the spec) |
| `crewkit.questions` | `<crew> questions`: what the crew wants to know, kept in a workspace YAML store's `questions:` block beside what each answer fills, filed to dated archives; the layout's `questions:` names the store and the places, and its `commands:` a crew's own words |
| `crewkit.mail` | `<crew> mail`: the owner's mail over IMAP, read-only, the app password in the macOS Keychain (`<crew>-mail`) and never in a file or the session; the layout's `mail.commands` add a crew's own words over the mailbox |
| `crewkit.upload` | `<crew> upload stage|clear`: a file staged outside synced folders for a browser upload |
| `crewkit.denylist` | `check(root)`, `assert_clean(test, root)` and `crewkit denylist [--dir]`: a repository's tracked files against a private-terms list kept outside it, plus a structural check for home-directory paths and real email addresses (see "Private terms") |

`CREW_LLM_BACKEND` is `api` (CrewAI's Anthropic provider and `ANTHROPIC_API_KEY`), `plan` (`claude -p`,
with the key removed from the child's environment) or `auto`, the default, which takes the key when
one is set or filed and the plan otherwise.

On the plan backend, a reply in Claude's own tool-call markup (`<invoke name=...>`) is rewritten as the
`Action:` lines CrewAI parses, and a worker holding tools that gives a final answer before any tool
result is asked once to call a tool first. `CREW_PLAN_DEBUG=<file>` appends one JSON line per
`claude -p` call: the agent, the model, `session` (`new`, `reused`, `retry` or `oneshot`), `sent` (the
characters sent), the wall time and the CLI's own `duration_ms` and `duration_api_ms`, so process
startup can be told from model time, then what was sent and the reply. A reused process reports
`duration_api_ms` summed over its life.

Each conversation keeps one `claude -p` process in stream-json mode, and a call sends it only what
CrewAI added since its last reply, usually the tool's `Observation:`. That saves a process start
per call: on a three-lookup CrewAI task on 2026-10-27, startup overhead fell from 1.24 s to 0.14 s a
call and later calls sent the process a few hundred characters instead of the whole history. A
process is reused only while the reply it remembers is the one CrewAI kept; a reply that wrote past a
stop word, or was rewritten from tool-call markup, starts a new process with the full history. At
most eight idle processes are kept, and all close when the run exits. `CREW_PLAN_PERSIST=0` restores
one process per call.

## The agent SDLC

Every crew delivers a project through five documents in its workspace: `brief.md` (what to
deliver, in the owner's words), `interview.md` (the agent's questions and the owner's quoted
answers), `requirements.md` (`REQ-n` entries with success and acceptance, signed by the owner),
`design/` (an index, one doc per component, and review rounds in `feedback.md`) and
`development.md` (`TASK-n` rows tracked to done, and acceptance per requirement). The crew keeps its
own roles and tasks; crewkit owns the documents, the three owner gates and the lint.

```sh
crewkit sdlc init            # write the deliverables the workspace lacks; never overwrites
crewkit sdlc status          # the stage, each gate and what is next
crewkit sdlc lint --strict   # every check; warnings fail too
```

The stage is computed from the files: brief, interview, requirements, design, development,
acceptance, done. `crewkit sdlc approve <requirements|design|acceptance> --by owner --words "..."`
records a gate as a row in the document's `## Sign-off` table with a hash of what was approved, and
`lint` reports an edit made after it. A change after sign-off goes through `crewkit sdlc change`
and `crewkit sdlc approve CR-<n>`, which bumps the requirements' `rev`. `crewkit sdlc retire <path>`
moves a superseded plan to `archive/pre-sdlc/` and rewrites references to it outside `journal/`,
`evidence/` and `archive/`. A `requirements.md` shared by several builds marks each entry
`- Applies: <values>`, and each build's `development.md` names the values it covers with `applies:`;
a requirement that does not apply is left out of the must checks. `crewkit sdlc guide` prints the
whole process in one page.

Every command reads only the deliverables, at the workspace root or under `projects/<slug>/`; a test
runs `status` and `lint` beside 30,000 files in `evidence/` and checks that none is opened. Exit
codes are 0 clean, 1 findings or a refusal, 2 usage. Every crew built on `crewkit.app` answers `<crew> sdlc ...`;
after `init`, it renders the workspace's map afresh through the crew's layout, so the deliverables it wrote are
mapped. A crew on its own dispatch table adds `"sdlc": "crewkit.sdlc"` to it.

crewkit cannot tell an owner's words from an agent's claim. A crew lets only its Lead run `approve`,
after the owner has answered; the hash makes a later silent edit visible, not a forged approval
impossible.

## Private terms

A public repository should hold no private name, path or address. `crewkit denylist` scans the
files `git ls-files` lists, except `uv.lock`, against a list kept outside the repository:
`$CREWKIT_PRIVATE_TERMS`, or `~/.config/crewkit/private-terms`, with one case-insensitive regex per
line and `#` comments. A hit prints as `path:line: term N`, where N is the term's line in the list;
the term itself is never printed, so a failing log doesn't leak it. With no list installed the term
scan is skipped and the reason printed.

A structural check runs with or without a list: a `/Users/<name>/` or `/home/<name>/` path, or an
email address outside `example.com`, `example.org`, `example.net` and `users.noreply.github.com`,
is a hit, as is any other address apart from a `noreply` or `no-reply` one. A repository allows the
public addresses and paths its own mechanism names in `.crewkit-allow` at its root, one regex per line
searched in each address or path found; it never allows a private term, and an entry that allows
nothing prints as a note. Exit codes are 0 clean, 1 hits, 2 an unreadable list or a bad regex.

A crew's test is three lines:

```python
class PrivateTerms(unittest.TestCase):
    def test_clean(self):
        denylist.assert_clean(self, ROOT)
```

It fails on a hit and skips, with the reason, when the structural check passes and no list is
installed. To stop a hit before it is committed, run it as a pre-commit hook:

```yaml
# .pre-commit-config.yaml
repos:
  - repo: local
    hooks:
      - id: private-terms
        name: private terms
        entry: uv run crewkit denylist
        language: system
        pass_filenames: false
```

crewkit's CI runs the term scan only when the repository secret `PRIVATE_TERMS` is set: the step
writes it to a temporary file and points `CREWKIT_PRIVATE_TERMS` at it. Without the secret, and on
forks, the step skips.

## The `run` extra

The core needs only `pyyaml`: `import crewkit`, `crewkit.workspace`, `crewkit.migrate`, `crewkit.sdlc`, `crewkit.denylist`, `crewkit.spec` and `crewkit.install` never import CrewAI. CrewAI and crewai-tools (pinned, Python below 3.14) are the extra `crewkit[run]`, needed for `crewkit.builder`, `crewkit.cli` and `crewkit.plan_llm`, the headless path. `crewkit.agent_sdk` needs `crewkit[agent-sdk]` and `crewkit.databricks_gateway` `crewkit[databricks]`; both import their SDK only when called. A crew depends on plain `crewkit` and offers its own extra, for example `examplecrew[run] = ["crewkit[run]"]`.

## The Agent SDK path

`crewkit.agent_sdk.connect(options)` is an async context manager over `claude_agent_sdk.ClaudeSDKClient`,
in the extra `crewkit[agent-sdk]`, which pins `claude-agent-sdk==0.2.183` (Claude Code 2.1.326). It
resolves the backend, runs the Claude Code child with only `HOME`, `USER`, `LOGNAME`, `PATH`,
`TMPDIR`, `LANG`, `TZ` and the names in `keep_env` inherited, hands an API key to that child alone, and
asks it which account it is about to bill before yielding `(client, verdict)`. A report that doesn't
match the backend, in either direction, raises `Refused` with a reason code, and no prompt is sent;
a CLI that doesn't answer raises `Unavailable`. Both are ordinary exceptions whose text is the code.
The options must name `tools` as a list, `setting_sources=[]`, `strict_mcp_config=True` and
`permission_mode="dontAsk"`, carry no `settings` or `extra_args`, and in `api` set `max_budget_usd`.
`os.environ` is reduced only while the SDK starts the child, so call `connect` before starting threads
that read or write the environment. An exported `ANTHROPIC_API_KEY` stays removed once `connect` has
yielded; a refusal or an `Unavailable` before then puts it back, so the call can be retried. The one
`CLAUDE` name `options.env` and `keep_env` may carry is `CLAUDE_CODE_MAX_RETRIES`, which sets how many
times the CLI retries a failed API request inside your turn.

crewkit runs the Agent SDK on one of two credentials. `CREW_LLM_BACKEND=api` uses an Anthropic API
key, the authentication the Agent SDK documents for anything you deploy, and `auto` (the default)
means `api` on this path: with no key, it refuses rather than fall back. `CREW_LLM_BACKEND=plan`, set
by name, uses the Claude subscription Claude Code is signed in to, for your own use on your own
machine and nothing you offer to others. Anthropic's Agent SDK overview says: "Unless previously
approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for
their products, including agents built on the Claude Agent SDK. Use the API key authentication
methods described in the Quickstart instead." Either way, crewkit checks which account the CLI
reports before sending a prompt, and refuses on a mismatch.

`CREW_LLM_ROUTE=databricks-gateway`, with `CREW_LLM_BACKEND=plan`, sends that same sign-in through a
Databricks Unity AI Gateway model provider service in relayed mode, so each call is logged in the
workspace's `system.ai_gateway.usage`. It doesn't change what the sign-in is for: your own use on your
own machine, under the note above. Set `CREW_DATABRICKS_PROFILE` to a `~/.databrickscfg` profile and
`CREW_DATABRICKS_SERVICE` to the service's full name, and install `crewkit[agent-sdk,databricks]`.
Before each session crewkit fetches a Databricks token through that profile, checks the service is
relayed (so it can't bill an API key behind your back) and serves models, and hands the token to the
Claude Code child alone, where other processes of your user can read it for the child's life. If any
of that fails, `connect` raises `DatabricksGatewayUnavailable` before anything is sent (a service name
other than `<catalog>.<schema>.<name>` of letters, digits, `_` and `-` is
`databricks_gateway_service_invalid`, and a redirect from the workspace is
`databricks_gateway_unreachable`, never followed with the token); going direct
is your program's choice, with `connect(..., route="direct")`. Databricks documents this mode for
`ug claude` run by a developer; crewkit's SDK route is tested against it but is not that documented
client. The route applies to `crewkit.agent_sdk` only; the CrewAI path ignores it.

The account report is undocumented in part (`apiProvider`), so the gate matches the exact key set
Claude Code 2.1.326 reported on each route, recorded under `tests/fixtures/accounts/2.1.326/`; a CLI
that adds or drops a key refuses until its shapes are recorded. `CREWKIT_LIVE=1` runs
`tests/test_agent_sdk_live.py` against the real CLI with no prompt sent.

## Installing a crew's skills from a clone

A user with access to the crew's repo clones it anywhere, tells their Claude Code agent "install the skill", then runs `/<skill> <target dir>`. The mechanics live here; the crew declares what it ships in its own `pyproject.toml`.

A crew with a spec writes these tables from it. When the spec's `install:` is a mapping, `crewkit spec generate`
writes what every crew installs (`[tool.crewkit]` from the name, skill and command; `[tool.crewkit.flows]`; the guard
on `PreToolUse` with one matcher for every crew, and on `SubagentStop` when `guard:` has a `stop`; the stopline; the
wake check, scoped to the layout's settings file), and the mapping names only what is the crew's own:

```yaml
install:
  repo: owner/examplecrew                 # optional
  hook: uv run --project {crew_path} examplecrew memory state   # optional SessionStart command
  permissions: ["Bash(examplecrew *)"]    # optional
  hooks: [{event: Notification, command: "..."}]                  # optional, after crewkit's
  prerequisites: [{name: poppler, level: soft, binaries: [pdftotext], hint: brew install poppler}]
```

The tables it writes:

```toml
[tool.crewkit]
skills = ["example"]           # required: folders under skills_dir, each holding a SKILL.md
name = "examplecrew"           # default: [project] name; names ~/.config/<name>/ and <NAME>_HOME
skills_dir = "skills"          # default
repo = "owner/examplecrew"     # named in install errors, so a missing GitHub access is clear
agents_dir = "agents-claude"   # optional: *.md copied to .claude/agents/, {crew_path} substituted
hook = "uv run --project {crew_path} python -m crew status"  # optional SessionStart command; in a hook,
                                 # {crew_path} goes in shell-quoted, so the template leaves it unquoted

permissions = ["Bash(uv run *)"]  # optional settings.json permissions.allow entries, {crew_path} substituted
bin = ["<console script>"]        # optional: a launcher in ~/.local/bin (or $CREWKIT_BIN) running
                                 # `uv run --quiet --project <clone> <script> "$@"`; doctor warns when it is off PATH;
                                 # the first is the command every hint names (without one, `uv run --directory <clone> crewkit`)
[tool.crewkit.flows]             # what `crewkit lint` and `<crew> flow` read; every crew's flows are in skills/<skill>/flows/
tools = "src/<crew>/config/tools.yaml"   # the capabilities, as crewkit.agents reads them
crew = "src/<crew>/config/crew.yaml"     # roles.<role>.claude_code.flows names each role's flows
path = "skills/<skill>/flows/{flow}.md"  # where a flow's file is, {flow} its name

[[tool.crewkit.hooks]]           # optional, any number: any Claude Code hook event, with an optional matcher
event = "PreToolUse"
matcher = "Bash"
command = "python3 {crew_path}/guard.py pre"

[[tool.crewkit.hooks]]           # the cycle's usage line after every reply (crewkit 0.15.0 or later)
event = "Stop"
command = "{crew_path}/.venv/bin/python -I -m crewkit.stopline <skill> || true"

[[tool.crewkit.prerequisites]]   # optional; level is "hard" (fails doctor) or "soft" (warns)
name = "poppler"
binaries = ["pdftotext", "pdfinfo"]   # any one on PATH satisfies it; omit for a manual note
level = "soft"
hint = "brew install poppler"
```

```
crewkit install   [--root CLONE] [--scope user|project] [--target DIR] [--force]
crewkit uninstall [--root CLONE]
crewkit doctor    [--root CLONE]
crewkit update    [--root CLONE] [--force]
crewkit lint      [--root CLONE]
```

`lint` checks each role's flows against the tools the role holds (see "Flow tool declarations"), prints one `[FAIL]` row per problem and exits 1 on any. It reads the `[tool.crewkit.flows]` table `crewkit spec generate` writes.

`update` reports, and changes nothing: whether the crew's clone is current, ahead, behind or diverged from its upstream (`git ls-remote`, no fetch, so when the remote's tip is a commit the clone hasn't fetched it can't tell behind from diverged, and says the remote has moved on since the last fetch and names the fetch that tells which), and whether the crewkit tag the crew's `[tool.uv.sources]` pins is older than crewkit's newest tag; a pin that is not an x.y.z tag, or a remote with none, reads `not checked`, since there is nothing to compare. The first line is `update: something is behind`, `update: up to date`, or, when part of the check could not run, what it did and did not look at (`update: the crewkit pin not behind; the clone not checked`), and a later line names the step to take where there is one to name (a diverged clone is the owner's to reconcile); moving the pin stays a crew change (bump, `uv lock`, tests, `install`). The answer is kept in `~/.config/<crew>/update-check.json` for the rest of the day while the clone's commit and the pin are the ones it checked, so a pull or a new pin asks again (`--force` asks again too); a check that can't reach the remote says `not checked` and is not kept. A kept answer that is JSON but not an object, today's answer without a list of lines, one that can't be read, and a remote that no longer has the branch the clone tracks each stop with one line and exit 1, writing nothing (`--force` replaces a kept answer); text that is not JSON at all, such as a write cut short, is asked again and replaced, like an answer from an earlier day, another clone, another commit or another pin. An answer that can't be written is noted under the report. A crew's skill runs it first thing in a session.

Run from the clone, `--root` is found by walking up to the nearest `pyproject.toml` with `[tool.crewkit]`. A crew exposes the same through its own CLI with `sys.exit(crewkit.install.main(argv, root=CREW_ROOT))`, where `CREW_ROOT` comes from the crew package's real path (`Path(__file__).resolve()`), never from skill text.

`install` runs `doctor` (hard: uv, git, Python 3.11 or newer; soft: what the crew declares, and, when a hook runs `crewkit.stopline`, that the crew's `.venv` imports it, ``[warn] stopline hook - run `uv sync` in <clone>`` when not; exit non-zero only on a hard miss), writes `~/.config/<crew>/crew-path`, and symlinks `<crew>/skills/<name>` into `~/.claude/skills/` (`--scope user`, the default) or `<target>/.claude/skills/` (`--scope project`). A link already pointing at the clone is left alone; any other existing path stops the install unless `--force`, which moves it aside as `<name>.bak-<timestamp>`. Every link, agent file and launcher (a link to nothing counts as one that is not ours) is checked, and `agents_dir` with them, before the first one is made: each that conflicts is listed in one `conflicts found, nothing installed:` message in the doctor's `[FAIL]` form, and a file where a folder must be made (which `--force` does not move) is listed with them. Agents, hooks and permissions apply only when declared; `settings.json` is merged after a timestamped backup. When the crew declares hooks or permissions, or an earlier install recorded settings entries, `install` and `uninstall` read `settings.json` and every other installed crew's `install.json` before they change anything; a `settings.json` that is a link to nothing or not a JSON object stops either one with nothing installed or nothing removed, and so does one that holds the wrong type where the crew reads or writes it (`hooks` not an object, a hook event the crew declares or recorded not a list, `permissions` not an object, `permissions.allow` not a list), listed as `[FAIL]` rows under `conflicts found, nothing installed:` or `nothing removed:`; a part the crew never touches is not checked. The crew's own `install.json` is read first, every time, and a link to nothing, text that is not a JSON object, or a list there in a shape `install` never writes (`links: null` after a hand edit) stops either one the same way. Another crew's `install.json` is read as far as it parses: a missing or null list counts as empty, a hook record with no group protects nothing, and the output names what it skipped. `~/.config/<crew>/install.json` records each link with its target, each agent file with a hash of the text written, and only the hooks (each with its event) and permissions the install added. A later `install` removes a recorded hook group or permission the crew no longer declares, so a changed matcher replaces its group instead of joining it; an entry the user had stays, and so does one another installed crew's `install.json` still records (a crew that declares an entry already present records it too, so the other dropping it leaves it). `uninstall` removes a link only while it still points at the clone, an agent file only while its text is unchanged, and only the settings entries recorded; an entry the user already had stays. It names what it leaves, including any path `--force` moved aside; it also leaves the stop line's state under `~/.cache/crewkit/stopline/`. Only the hook prunes that folder, so once the last crew declaring it is uninstalled nothing does; remove it by hand with `rm -r ~/.cache/crewkit/stopline` (under `$XDG_CACHE_HOME` when that is set). A second run changes nothing. macOS and Linux only; Windows is unsupported.

A crew's repository may be private. Without access, `uv run` fails while fetching it, before crewkit starts, so the access message comes from uv and git; each crew's Quickstart says so before the first command.

A skill finds the crew in this order: `$<CREW>_HOME` (name upper-cased, `-` as `_`), then `~/.config/<crew>/crew-path`, then two levels up from the real path of the skill's own directory. `crewkit.install.resolve_crew_path(crew, skill_dir)` implements it.

A crew depends on it by tag:

```toml
[tool.uv.sources]
crewkit = { git = "https://github.com/deliciousmonster/crewkit", tag = "v0.43.0" }
```

## Flow tool declarations

A flow is a Markdown file a role's subagent follows, named in `crew.yaml` under
`roles.<role>.claude_code.flows`. Each flow says what tools it asks of the role that runs it, on a
`**Tools:**` line with every tool name in backticks, as `tools.yaml` binds them:

```markdown
**Tools:** `Read`, `Grep`, `Glob`, `Edit`, `Write`, `Bash`
**Tools (lead):** `WebSearch`, `WebFetch`, `mcp__claude-in-chrome__navigate`
```

An unscoped line binds every role that runs the flow. `**Tools (<role>, ...):**` binds only the roles it
names, for the steps a flow gives one of them, such as the Lead's steps in a flow a subagent also reads.
`**Tools:** none.` declares that the flow needs no tool. A declaration runs on until a blank line, a list
item, a heading or the next `**...:**` line, so it may wrap. A name ending in `*` held by the role covers any
tool it prefixes.

`crewkit.lint.check_flow_tools` fails on each tool a role's flows ask for that the role's capabilities do not
bind, naming the role, the flow file and the tool, and on a flow that is missing, declares nothing, lists names
without backticks, or scopes a line to a role the crew does not have. It reads only the declaration, never the
prose, so it is deterministic; it cannot tell that a step's prose asks for a tool the declaration leaves out,
which is the flow author's to keep in step. A crew's renderer calls it beside rendering, so `render --check`
fails with it, and `crewkit lint` (or `<crew> lint`, through `crewkit.install.main`) runs it alone:

```python
from crewkit import lint
problems = lint.check_flow_tools(tools, lint.flows_of(crew, "skills/example/flows/{flow}.md", ROOT), list(crew["roles"]))
```

This came from a crew whose writer role followed its flow's instruction to search the web, and the
guard denied WebSearch, which the role does not hold.

## Agent labels

Claude Code labels each notification from a background agent with the description the Agent tool was given
when it was spawned, and keeps that label for the agent's life. A SendMessage that continues the agent for a
different target changes nothing crewkit or a hook can reach: on 2026-10-29 an agent spawned as "Apply: Netflix
Agent Platform SEM" was continued for Asurion and then Parallax, and every notification still read Netflix.
crewkit cannot relabel an agent. What it gives a crew to render:

- `LEAD_DELEGATION`, rules for the Lead's skill: one agent per target, spawned with `label(flow, target)`
  (`Apply: Asurion - Staff SEM`, one line, at most 60 characters); SendMessage only to continue an agent on the
  target it was spawned for, opening with `Target: <target>` and with `summary` set to the same; and a
  report's first line, not the notification's title, as the truth about which target it covers.
- `SUBAGENT_TARGET`, a rule for every role's brief: each report opens with `Target: <target>`, and a
  continuation for a different target says so on its second line.
- `target_of(report)`, the target a report's first line names, for a Lead's tooling or a crew's tests.

The title of a notification can still be stale when a Lead breaks the rule; the first line of its body is not.

Two task keys beside CrewAI's schema change how a task builds. `runtime: claude_code` marks a task
that needs a signed-in browser or the owner's approval; the builder skips it and says so. `gate: <name>`
names a guardrail factory the crew passes to `main(cfg, gates={...})`: it takes the run's inputs and
returns the CrewAI guardrail, so a failed check sends the task back to its agent. A role's
`inline_sections` in `crew.yaml` keeps only the named `## ` sections of a knowledge file.

Tests: `uv run python -m unittest discover -s tests` runs the core and skips the CrewAI tests; `uv run --extra run --python 3.13 python -m unittest discover -s tests` runs all of them.

## Token use and API price

`crewkit.usage` reads Claude Code's transcripts for a folder and reports what a run used: each API call
once (Claude Code writes one row per content block, each with the whole call's usage), its context, its
tokens and its price at API list rates by model (`PRICES`: input, 5-minute and 1-hour cache writes,
cache reads, output; fast mode doubled). `report(session, turn, command=, budgets=)` covers the last
turn, every turn, or the cycle since a command such as `/example`; `line(rep)` is the cycle's closing
line, `Tokens this cycle: 54.1k · API price: $0.02`; `by_key([rep, ...])` totals the subagents whose
label names a key, a Linear ticket by default (`Build: ABC-123`). The price is what the calls would
cost on the API, not what a Claude plan bills. Through a crew's command, `<crew> usage` prints the last turn, the
cycle (`--line`), every key's row and the total (`--keys`, or a bare call when the spec's `usage.default` is `keys`)
or one key's line (`--ticket ABC-123`).

A report selects every agent its window spawned at any depth: one named by an `Agent` call or result in
the window, and one whose `parentAgentId` names a selected agent. One set of call ids spans the whole
report, the Lead's window and every selected agent, so a call a fork replays from its parent counts once,
where it is first visited; under `"all"` that set spans the session. A call is keyed by its message id,
`requestId` or `uuid`, else by its file and byte offset, and rows split on newlines only, since JSON
leaves U+2028 unescaped. Each call is priced in integer nano-dollars, `nanos` beside every `usd`
(the Lead, each agent, the total and each `by_key` row), and `usd` is `cycle_usd(nanos)`, so a ticket's
figure and the cycle's line over the same calls print the same cents. Against 0.14.1, totals rise on
sessions with depth-2 agents, and a per-agent or per-ticket figure can fall where a fork's replayed
calls now count in the window that first visits them. `session_path(id)` returns the one transcript
named by a session id, so a crew's command can take `--session` instead of guessing by mtime.

`python -I -m crewkit.stopline <skill>` is that line as a Claude Code `Stop` hook: after each reply in a
cycle started by typing `/<skill>`, it prints `{"systemMessage": "Tokens this cycle: …"}`, counted by
the rule above over the Lead and every selected agent. It reads only the bytes appended since its last
run, keeping its place, its call ids and its sums in `~/.cache/crewkit/stopline/<session>-<skill>.json`
(`$XDG_CACHE_HOME` when set; mode 0600, no prompt or reply text), and recounts from the start when the
transcript was replaced or rewritten. It prints nothing before a typed `/<skill>`, after another
installed crew's skill was typed later, when the reply's last call is not yet in the transcript after
three tries 100 ms apart, or past its 1.5 s budget (a 3 s alarm ends it outright); it never fails the
hook. The command names the crew's own interpreter with `-I`, so the folder Claude Code runs it in
can't shadow `crewkit`, and `|| true` keeps a crew without a `.venv` silent. A crew pinned below 0.15.0
has no hook; `crewkit doctor` warns when the crew's `.venv` can't import it. Through the crew's own
launcher `uv run` syncs `.venv` first, so the row reads `[warn]` mainly from `crewkit doctor --root <clone>`.

## Background work and wake-ups

On 2026-11-30 a Lead sat silent for 5h13m: a soak agent started a memory sampler with `( while true; ... ) &`
and the docker run with `nohup ... &`, stopped with that work still running, and nothing was armed to wake
the Lead. Three rules close that class, and crewkit enforces the first two.

1. A background command ends with its work. `guard.background`, the first check in `guard.denial`, refuses
   for every agent in every folder a Bash call that detaches (`nohup`, `setsid`, `disown`, `coproc`, `at`,
   or a `&` with no later `wait`), that holds an unbounded wait (`while true`, `while :`, `until false`,
   `sleep infinity`, `tail -f`, or `yes` unless piped into `head`), or that starts a container or session
   detached (`docker run -d`, `docker exec -d`, `docker compose up -d` or `--wait`, `podman run -d`,
   `screen -dm`, `tmux new -d`, `tmux new-window`, `tmux split-window`). Docker work belongs to the soak
   procedure, which runs a container in the foreground with `--rm` or stops it by name before its deadline,
   and the refusal says so. A call with `run_in_background` must start with `timeout <duration>`, at most
   24h, and so must every command in its top-level list: each side of `;`, `&&`, `||`, `&` and `|`, each
   subshell, and each `$(...)` or backtick body, since a substitution runs before the head it sits in. A
   `timeout` head bounds only its own command, so `timeout 45m sleep 9; sleep 99999` is refused. A bare
   `wait` needs no head, since it waits only on bounded children. The one shape that always passes is the
   whole call wrapped as `timeout <duration> sh -c '...'`. It reads `sh -c`, `eval`, `$(...)` and backtick bodies, and the
   script a shell reads from a here-document, a here-string or an `echo`, `printf` or `cat` piped into it,
   past `env`, `nice`, `sudo`, `caffeinate`, `xargs`, `time` and like wrappers with their options. A quoted
   `&`, one in `$((...))` and one in a comment are not operators. Monitor is exempt, since its `timeout_ms`
   bounds it. Every refusal ends with `BACKGROUND_SHAPE`; a command that does not parse (an unclosed quote
   or substitution) is told to fix that instead:

   > Run it as one bounded call instead: `timeout <2x expected> sh -c '<work> > run.log 2>&1 & W=$!; while kill -0 $W 2>/dev/null; do <sample>; sleep 20; done; wait $W'`, so the sampler ends with the work and the deadline ends both.

   The guard reads the command as the agent wrote it. A crew that rewrites the command before `denial()`
   (peeling `timeout`, dropping loop keywords, splitting on `&`) passes the event it was given as
   `raw=`, so the background check reads the original while the never-list reads the rewrite.
2. The Lead never ends a turn with background work in flight and no wake armed. In flight means an Agent,
   Task, Bash or Workflow launched in the background, or an agent resumed by SendMessage, with no final
   task-notification or TaskStop. A notification whose summary or note says the agent is waiting on its own
   background work is not final; in the incident every notification after the launch said exactly that.
   The agent's own report in `<result>` is not read for it. The wake is one recurring
   CronCreate, cron `4,19,34,49 * * * *`, whose prompt is `<crew> wake check --session <id>`.
3. At each wake the Lead acts on every row `wake check` flags: a SendMessage asking for status to an agent
   whose transcript has had no write for 30 minutes, and a TaskStop to a shell past its `timeout` deadline
   (plus 60 s), each reported to the owner.

`agents.BACKGROUND` (rule 1, for every role's rules) and `agents.LEAD_WAKE` (rules 2 and 3, for the Lead)
give every crew one wording to render.

`python -I -m crewkit.wake stop <crew>` is rule 2 as a Claude Code `Stop` hook, declared beside the stopline
hook:

```toml
[[tool.crewkit.hooks]]
event = "Stop"
command = "{crew_path}/.venv/bin/python -I -m crewkit.wake stop <crew> || true"
```

`<crew>` is the console command that runs the crew, since the hook writes it into the cron prompt. Every
crew's hook goes into the one user settings file, so all of them run at each Stop of every session. A crew
scopes its hook with `--workspace <rel>`, repeatable: the hook then speaks only when the session's cwd, or a
folder above it, holds `<rel>`. The cwd is the Stop event's `cwd` (present in `claude -p` 2.1.333,
measured on 2026-11-30), else the last `cwd` a transcript row recorded; a session with neither is not the
crew's. `<rel>` is a path relative to the workspace root, with no `..`. The hook
reads the session's transcript forward once. With work in flight and no live wake cron, it prints
`{"decision": "block", "reason": ...}`, naming up to five tasks (each label cut to 60 characters) and the
exact CronCreate. A live wake cron is one whose prompt names this session's id and `wake check`, whichever
crew's command runs it, so one cron serves every crew's hook; it is created and not deleted, inside the expiry Claude Code gave it, and not a one-shot that has fired. Claude Code writes a
`cost-state` row as it exits (seen on 2026-11-17 before a resume), and at that row every task and every
session-only cron ends, since both died with the process. With nothing in flight and a wake cron alive, it
prints a `systemMessage` naming the CronDelete. It prints nothing under `stop_hook_active`, on any error, and
past its 3 s alarm. Claude Code continues a session a Stop hook blocks and sets `stop_hook_active` on the next
stop, so the hook blocks once per turn: measured with `claude -p` 2.1.332 on 2026-11-30
(`tests/fixtures/wake/probe.jsonl`). Claude Code may fire a recurring job late, by up to half its period.

`wake check --session <id> [--quiet-after 30m] [--json]` prints one row per task in flight (id, label, kind,
age, last write, deadline, flag) and exits 1 while any row is `silent` or `overdue`. A shell whose command
`guard.deadline` bounds is judged by that deadline alone: `ok` before it and `overdue` 60 s past it, however
long its output file goes unwritten, since a bounded shell that redirects its work to its own log writes the
output file only at the end. A shell with no parsed deadline, and every agent, is `silent` once its file has
had no write for the quiet period. An agent whose last notification was interim ("waiting on its own
background work") is closed once its own work is done: its `agent-<id>.meta.json` says `"finished": true`,
was written no earlier than its transcript, and one scan of that transcript finds nothing in flight. A
missing or unreadable meta file or transcript keeps the row, and that scan follows no agent of its own. A
SendMessage resume tracks the agent again. Every crew built on `crewkit.app` answers `<crew> wake`; a crew on its own
dispatch table maps `wake` to `crewkit.wake` in it. `crewkit doctor` warns when neither `timeout` nor
`gtimeout` is on PATH.

Not covered, each a choice of where the line sits:

- `tail -f` is refused even when a pipe would bound it; a stream belongs in Monitor. `x & fg` is refused,
  since a shell without job control has no `fg`.
- The list rule is per simple command, so a bounded pipe needs a head on each side
  (`timeout 1h make | timeout 1h tail -5`) or one `sh -c` around both, even where the reader would end at
  EOF. A `$(...)` in an unquoted here-document body runs outside the head and is not read.
- Detached work is matched by flag on `docker`, `podman`, `docker-compose`, `podman-compose`, `screen` and
  `tmux`. An option of `docker run` the guard does not know is read as taking a value, which can shift the
  image and read a container's own `-d` as the run's. `docker start`, `tmux -c` and `tmux run-shell -b`
  are not read.
- The `wait` test is positional: `x & false && wait`, and a `wait` inside a function never called, pass.
  A script a shell reads from a file (`sh run.sh`, `cat f | sh`, `curl ... | sh`) is not read.
- A `task_status` attachment that says `completed` is not final. On 2026-11-03 an agent went from a waiting
  notification through a `completed` snapshot to a final notification nine minutes later, with no resume
  between, so an agent whose children end with no later notification stays in flight until its meta file
  and own transcript show it settled, or a status SendMessage resumes it.
- Two crews whose markers both sit at or above one cwd each block, each naming its own cron; arming either
  silences both.
- A Monitor is neither a task in flight nor a wake. Its result (`taskId`, `timeoutMs`, `persistent`) carries
  no launch status, so the hook asks for the cron even while a Monitor would wake the Lead.
- A Claude Code process that dies without its `cost-state` row (a crash or a kill) leaves its session
  crons counted live until their expiry.
- An agent's silence is judged by its transcript's mtime, so an agent blocked inside one long tool call
  reads as silent.
