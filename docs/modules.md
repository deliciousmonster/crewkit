# Modules

crewkit's source is in `src/crewkit/`, one folder per job. Each table lists that folder's modules.

## The entry points

At the top of `src/crewkit/`, beside the folders.

| Module | What it does |
|---|---|
| `crewkit.app` | The command words: `main(prog, root, commands, argv, default)`, a crew's console script (crewkit's installer words, then its commands under crewkit's names: `sdlc`, `wake`, `console`, `workspace`, `flow`, `upload`, `usage`, `questions`, `mail`, `knowledge`, `credentials`, `browser`, then the crew's own), `run` (one target: a module run as `__main__`, a `module:attr`, or crewkit's own `crew_main`), and `CLONELESS`, the words `crewkit` answers with no crew clone |
| `crewkit.git` | `git(*args, cwd, check, timeout)`: the one way crewkit runs git, with a deadline on every call and a `GitError` naming the command and git's last line |

## machine/: crewkit on this machine

Installing crews into Claude Code, the crews folder and its home repository, and `crewkit new`.

| Module | What it does |
|---|---|
| `crewkit.machine.denylist` | `report(root)`, `assert_clean(test, root)` and `crewkit denylist [--dir]`: a repository's tracked files against a private-terms list kept outside it, plus a structural check for home-directory paths and real email addresses (see [private terms](private-terms.md)) |
| `crewkit.machine.home` | Where the crews live, the owner's saved choices (`~/.config/crewkit/config.json`: crews folder, default `~/crews`, and backend), and the home repository: `init`, `sync` (each crew a pinned submodule) and `restore` |
| `crewkit.machine.install` | `crewkit install | uninstall | doctor | update | lint | new`: link a crew's skills from its clone into Claude Code, driven by the crew's `[tool.crewkit]` table; `lint` checks the crew's `config/` against `crewkit.crew.schema`, its flows' declared tools, and its repository and workspace layout against `crewkit.crew.standard` |
| `crewkit.machine.manage` | crewkit's own commands: `setup` (bare `crewkit`), `install <owner/repo>` with the plan shown before `--yes`, `list`, `upgrade`, `remove`; each prints `next:` lines for the agent running it |
| `crewkit.machine.new` | `crewkit new <name> [--spec crew.spec.yaml]`: a crew on crewkit from a spec and `templates/crew/`, a new git repository, rendered and passing its own tests; `--guide` prints the spec format |
| `crewkit.machine.spec` | `load_spec(root)` reads the `[tool.crewkit]` table into a `Spec`; `find_root`, `resolve_crew_path` and `doctor` find the clone and check the box; `cache_dir` is where what can be remade is kept (`$XDG_CACHE_HOME`, else `~/.cache`) |
| `crewkit.machine.update` | `<crew> update`: whether the crew's clone is behind its remote and its crewkit pin behind crewkit's newest tag, checked at most once a day; it changes nothing |
| `crewkit.machine.worktrees` | Worktrees beside their repository, in `<repo>.worktrees/`: add, list (what removing each would lose), prune, move, and Claude Code's `WorktreeCreate`/`WorktreeRemove` hooks |

## crew/: a crew's definition

The crew spec, the config generated from it, and the checks that hold a crew to the standard.

| Module | What it does |
|---|---|
| `crewkit.crew.agents` | Claude Code's side of a crew: the model a tier names, the tools a role's capabilities bind, an agent file's frontmatter (with no `tools:` allowlist when given None, so a role's tools come from the policy the guard reads each call) followed by the primary edicts, `PRIMARY_EDICTS` and `edicts()` (the owner's rules above every crew's own, first in every prompt), `policy()`, the role policy a guard hook reads, for delegation `label(flow, target)`, `LEAD_DELEGATION` and `SUBAGENT_TARGET` (see [agent labels](flows.md#agent-labels)), and `BACKGROUND` and `LEAD_WAKE` (see [background work](background.md)) |
| `crewkit.crew.config` | `CrewConfig`: a crew's `agents.yaml`, `tasks.yaml`, `crew.yaml`, `models.yaml` and `tools.yaml`, and each role's knowledge |
| `crewkit.crew.crewspec` | The compact crew spec the `/crewkit new` interview writes: `check(spec)`, `config(spec)` (the six config files) and `skill_files(spec)` (the skill and its flows), with `default_skill(name)` and `package(name)` |
| `crewkit.crew.flow` | `<crew> flow <name> [<words>]` (a flow's head and sections, or `rules`) |
| `crewkit.crew.generate` | The crew spec, a crew's one source (`crew.spec.yaml`, with its `config:`): `files(text)`, `generate(root, check)`, the config, `main.py`, guard entry, install tables and contract test; `from_compact(spec)` turns the interview's compact spec into one; `crewkit spec generate|check` |
| `crewkit.crew.layout` | `WorkspaceLayout`: a crew's `layout.yaml` read over `BASE` (the map file, state, settings, decisions, journal, evidence, knowledge, archive and `sdlc/` paths; the build-output junk rules; the rules for `sdlc/`, `archive/` and `state/onboard*.yaml`), as paths, the map its workspace `AGENTS.md` carries (`map: {path: {holds, load_when?}}`, the one form), `place` (the record's folder, state and settings) and `record(cwd)`; `crewkit lint` names a crew entry that repeats `BASE`, a map in any other form and a key no crewkit module reads. A file the machine's global gitignore matches (Finder's, an editor's) is never read, copied or written (`crewkit.workspace.workspace.machine_ignores`) |
| `crewkit.crew.lint` | `aliases(text)` and `check_skills(root)`: the skill lines that name a command alias, keep a multi-word command in a variable, or run a variable as a command (zsh does not word-split one), for a crew's tests; `flow_tools(text)`, `check_flow_tools(tools, flows, roles)` and `flows_of(crew, path, root)`: each tool a role's flows declare on a `**Tools:**` line that the role does not hold (see [flow tool declarations](flows.md#flow-tool-declarations)) |
| `crewkit.crew.render` | What every crew's renderer shares: `notice`, `opening`, `capabilities_section`, `pointer` (the thin agent file), `role_policy` (`.claude/roles.json`), `sync` (write or `--check`), and `standard(config, ...)`, every file a crew renders when it composes nothing of its own |
| `crewkit.crew.schema` | `load(config_dir)` and `check(config)`: the crew contract, each file's shape and how they agree (roles, tiers, providers, permission rules) |
| `crewkit.crew.standard` | The standard every repository and workspace holds (see [the standard](standard.md)): `repo_problems(root, kind)`, `layout_problems(layout)`, `workspace_problems(ws)`, and the README and AGENTS.md sections |
| `crewkit.crew.tool` | `crewkit tool check` (every command taught, every taught command real, and no `cli.commands` entry that runs crewkit's code: crewkit's commands run under crewkit's names in every crew) |

## interview/: asking the owner

Interviews as data, the functions they call, open questions, and onboarding.

| Module | What it does |
|---|---|
| `crewkit.interview.functions` | The functions crewkit's own interviews name (`found_sources`, `vcs_default`, `from_file`, `answer_of`, `default_skill`, ...): what this machine has, what an earlier answer implies, and the checks a block of a spec must pass |
| `crewkit.interview.interview` | An interview as data: questions whose options, default or answer are a literal, a registered function or an inference (`crewkit model run`), each answer checked and recorded with its source; `run` (a terminal), `next`/`answer` (JSON, for an agent), `Replay` for recorded inference |
| `crewkit.interview.onboard` | Onboarding answers to and from a workspace's YAML, comments kept: `set_text(text, dotted, value)`, `apply(ws, layout, answers)` through the layout's `onboard.writes` (a field `.` the whole file, `{dotted}` path parts from the answers), `after` (the layout's `onboard.after` steps), `extract(ws, layout)` |
| `crewkit.interview.questions` | `<crew> questions`: what the crew wants to know, kept in a workspace YAML store's `questions:` block beside what each answer fills, filed to dated archives; the layout's `questions:` names the store and the places, and its `commands:` a crew's own words |

## workspace/: a crew's working folder

Workspaces, their rebuild, knowledge sources, credentials, mail, browser uploads and the console.

| Module | What it does |
|---|---|
| `crewkit.workspace.browser` | The browser a crew drives (see [the browser](browser.md)): `recorded`, `agent_of` (the same from a parsed file, for the guard), `record` (the `browser:` block of workspace.yaml), `summary` (the `browser` field of `workspace resolve`, with the Lead's check), `problems`, `onboarded`, and `<crew> browser --ws <ws> status \| set claude-in-chrome\|none` |
| `crewkit.workspace.console` | The console (see [the console](console.md)): `Console` (one crew's `ui.yaml` over one workspace: its views, tool actions, questions and their answers), `Hub` (every registered workspace behind one token), `serve` and `bind` on 127.0.0.1, `<crew> console [add \| remove \| list]` and `crewkit console` |
| `crewkit.workspace.credentials` | Where a workspace keeps keys (see [credentials](credentials.md)): `locations`, `add`, `remove`, `problems` (the `credentials:` of workspace.yaml, for `workspace verify`), `touched` and `reason` (the guard's deny, from `crewkit.hooks.hook`), `questions` (what the Lead asks), `onboarded`, and `<crew> credentials --ws <ws> list \| add \| remove \| ask` |
| `crewkit.workspace.gather` | `plan(ws, sources)`, `apply(plan)` and `summary(plan)`: `<crew> workspace import <ws> --from <dir>[=<into>] [--apply]` folds a record kept elsewhere into the workspace, a journal day appended, any other collision kept beside the original as `<name>.from-<source>`; commits nothing |
| `crewkit.workspace.knowledge` | Knowledge sources (see [knowledge sources](knowledge.md)): `declare`, `sync_one`, `crawl` (a site within its scope, robots.txt honored, into crewkit's cache as markdown, by `to_markdown` on Python's own HTML parser), `problems` (sources.yaml's shape and every note's citations, for `lint` and `workspace verify`), `plan` and `done` (what the ingest flow reads, and marking it read), `outline` (every folder of a source indexed as `outline-<folder>.md`, each page and section linked to the original by `link_of`), `write_index` (`knowledge/sources.md`), `summary` (the `knowledge` field of `workspace resolve`), `onboarded` (the onboarding interview's `sources` answer, declared), `guide` (the ingest flow), and `<crew> knowledge --ws <ws> \| --crew <clone> add \| list \| sync \| outline \| plan \| done \| credential \| check \| index \| guide` |
| `crewkit.workspace.mail` | `<crew> mail`: the owner's mail over IMAP from a Gmail mailbox, read-only, the app password in the macOS Keychain (`<crew>-mail`, a `Box` naming the crew and its settings file) and never in a file or the session; the layout's `mail.commands` add a crew's own words over the mailbox |
| `crewkit.workspace.rebuild` | A workspace rebuilt from what made it: the layout's `generate:` (functions returning derived files; `map` is crewkit's) and `files:` (glob, kind source, template or junk, and who writes it). `build`, `verify` (two builds in a scratch folder, sources linked; a fixed point passes), `apply` (refresh derived files in place), `restart` (the onboarding round trip), `describe` and `init` (a workspace is the folder holding the layout's settings file, found from inside it or from the folder that holds it; the layout's `workspace:` `resolve` fields and `describe` hook), `import` (crewkit.workspace.gather on the workspace: `--from`, `--apply`), a crew's own words from `workspace.commands`, `crew_main` for `<crew> workspace resolve|init|files|verify|rebuild|apply|import|interview|onboard|extract` |
| `crewkit.workspace.upload` | `<crew> upload stage|clear`: a file staged outside synced folders for a browser upload |
| `crewkit.workspace.workspace` | A crew's workspace (the folder holding its settings file, `agents/` inside a working folder for a crew with a `root`): `init` copies the crew's `templates/workspace/` without overwriting (filling `{{vcs}}`), `vcs_of` tells git, a synced drive or none, `policy` reads `workspace.yaml`'s `vcs` block, `SETTINGS` fixes the shape of its `vcs` (kind git, drive or none; commit and push yes, no or ask; merge direct or pr; base, remote, decided), `account` (github, git_author, decided) and `roles` blocks, and `settings_problems` names a value outside it (`<crew> workspace verify` fails on one); `read_yaml` and `set_block` (one top-level block of `workspace.yaml` rewritten in place, every other line kept) |

## inference/: model calls

Which model a role runs on, who pays, and the clients that call it.

| Module | What it does |
|---|---|
| `crewkit.inference.agent_sdk` | `connect(options, ...)`: a Claude Agent SDK client, yielded only once the CLI's account report matches the backend (see [the Agent SDK path](library.md#the-agent-sdk-path)) |
| `crewkit.inference.builder` | `build_crew(cfg, task_names, inputs)`: one agent per role and tier, the manager from `crew.yaml` holding only delegation with the run's inputs filled in, a task whose context is not in the run reading the earlier outputs, tools from `tools.yaml`, each class once per agent |
| `crewkit.inference.cli` | `main(cfg)`: `[--dry-run] <inputs in crew.yaml order> <task> ...` |
| `crewkit.inference.llm` | `llm(models, tier, key_file)`: the model for a tier from `models.yaml`, on the backend `CREW_LLM_BACKEND` picks |
| `crewkit.inference.models` | Model references (tier, provider:tier, provider/model) per role and task, the providers and how each bills (`plan` through its CLI, `api` through its key), and `crewkit model run` and `show` |
| `crewkit.inference.plan_llm` | `ClaudePlanLLM`, a CrewAI LLM that answers through `claude -p`, so a run bills the signed-in plan |
| `crewkit.inference.routes` | The `Route` protocol and `REGISTRY`: where a request goes; `direct` built in, `register()` for more |

## hooks/: Claude Code hooks

What runs on every tool call or reply; standard library only where it says so.

| Module | What it does |
|---|---|
| `crewkit.hooks.detached` | Standard library only: `detached(words)`, why a command starts work that outlives the call by a flag of its own (`docker run -d`, `docker compose up -d`, `podman run -d`, `screen -dm`, `tmux new -d`), for `guard.background` |
| `crewkit.hooks.guard` | Standard library only, for guard hooks: `rule_matches` (a settings.json permission rule against a tool call), `above` (the folders at or above a path holding a marker: how crewkit finds a workspace or record), `held`, `denial` (work that can outlive a Bash call, read from `raw=` when a crew rewrote the command (`background`); Claude attribution in any command that writes a commit, tag, PR, issue, release or comment, from any agent anywhere (`attribution`); the never-list in a workspace, a role's subagent spawn unless it is parallel and spawns its own role, then any tool outside a role's own, then the consequential rules a role's capabilities lack) and `deny` (the hook's JSON) |
| `crewkit.hooks.hook` | The PreToolUse guard every crew runs: `pre(event, policy, checks)` (workspace overrides, the shell reader, `unmet` (a capability's `requires:` against the workspace record), the never-lists, the role's tools, then the crew's own checks), `gate_stop` for a SubagentStop gate, and `main(roles, argv, checks, stop)`, which fails open |
| `crewkit.hooks.shell` | Standard library only, the one shell reader: `parse` (a line's simple commands, their redirects and here-documents, and the scripts its substitutions run), `walk` (through substitutions, `sh -c`, `eval` and a piped-in shell), `peel` (wrappers, assignments and `timeout`), `deadline`, and `commands(text)`, each command as permission rules match it; the guard, the hook and `credentials.touched` all read Bash through it |
| `crewkit.hooks.stopline` | Standard library only: the Stop hook that prints the current cycle's tokens and API price after every reply, reading the transcript incrementally from saved state under `cache_dir()/crewkit/stopline` |
| `crewkit.hooks.survey` | Standard library only: `stop`, the Stop hook that blocks a turn's end once when its last reply leaves the owner a call in prose (`signal_of`, the signals in one place) and the turn made no AskUserQuestion call (see [background work](background.md#the-survey-check)) |
| `crewkit.hooks.usage` | `<crew> usage`: what a run used and would cost at API list prices, read from Claude Code's transcripts (`rows`, `tally`, `price`, `report`, `starts_cycle`, `by_key`), each call counted once by its message id (see [usage](usage.md)) |
| `crewkit.hooks.wake` | Standard library only: `stop <crew>`, the Stop hook that blocks a turn's end while background work is in flight and no wake cron is armed, and `check --session ID`, the rows a wake acts on (see [background work](background.md)) |

## sdlc/: the agent SDLC

The deliverables every project keeps, their gates and their lint.

| Module | What it does |
|---|---|
| `crewkit.sdlc` | The agent SDLC every crew follows (see [the agent SDLC](sdlc.md)): `projects`, `status`, `next_gate`, `scaffold`, `approve`, `change`, `retire`, `line`, `guide`, `crewkit.sdlc.doc` (one deliverable read: front matter, sections, id entries, tables and section hashes) and `crewkit.sdlc.lint.lint`; templates in `crewkit/templates/sdlc/`. `workspace.init(..., sdlc=True)` scaffolds the deliverables a workspace lacks and moves nothing |
