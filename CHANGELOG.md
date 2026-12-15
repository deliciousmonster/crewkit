# Changelog

Each release is an annotated git tag, `vX.Y.Z`; a consumer pins it in `[tool.uv.sources]`. The
"Consumers" line says what moving a pin to that release changes. crewkit is pre-release: the current
version is the only version, and the history before it is in the tags.

## 0.61.1 (2026-12-14)

- `crewkit spec generate` opens each Python file it writes (main.py, guard.py, render.py, tests/test_contract.py)
  on the one "Generated from crew.spec.yaml" comment line and carries the file's description as its module
  docstring. The description had been a three- or four-line comment, which a crew's comment gate (two lines at most)
  failed on clean HEAD.

Consumers: run `crewkit spec generate` after moving the pin; it rewrites those files' heads and nothing else.

## 0.61.0 (2026-12-10)

- `crewkit.hooks.survey`: a Stop hook every crew installs, scoped to its workspace like the wake check. When a
  turn's last reply leaves the owner a call in prose (a "Decision for you" heading, `Owner call:`, an offer such as
  "want me to", a final question to the reader) and the turn made no AskUserQuestion call, it blocks the stop once
  and tells the Lead to survey, preferred option first, ending "(Recommended)". `crewkit.hooks.wake.markers` parses
  `--workspace` for both hooks.
- A capability may carry `requires: {browser: claude-in-chrome}` in `tools.yaml` or a crew spec. The render copies it
  into `.claude/roles.json`, and the guard denies that capability's tools, the Lead's calls included, while the
  nearest workspace's `browser: agent:` records anything else or nothing (`crewkit.hooks.hook.unmet`, reading it
  through the new `crewkit.workspace.browser.agent_of`). `crewkit lint` checks the key. Capabilities without it are
  unchanged.

Consumers: run `crewkit spec generate` after moving the pin, which adds the survey hook to `[tool.crewkit.hooks]`, then
reinstall the crew so `~/.claude/settings.json` runs it. A crew without a spec adds the `[[tool.crewkit.hooks]]`
table `docs/background.md` shows. A crew that binds `mcp__claude-in-chrome__*` adds `requires: {browser:
claude-in-chrome}` to those capabilities and renders; a workspace that hasn't recorded `browser: agent:
claude-in-chrome` then loses those tools until the Lead records it.

## 0.60.1 (2026-12-08)

- `crewkit install` lints a crew again: the lint it runs in the crew's environment imported `crewkit.install`, which
  0.60.0 moved to `crewkit.machine.install`, so every install stopped at `[FAIL] crewkit lint`.

Consumers: nothing changes in a crew; move the pin to install crews again.

## 0.60.0 (2026-12-08)

- `src/crewkit/` is one folder per job: `machine/` (install, setup, home, new), `crew/` (the spec and what it
  generates), `interview/`, `workspace/`, `inference/` (models and their clients), `hooks/` (what Claude Code runs on
  every tool call or reply) and `sdlc/`. `crewkit.app` and `crewkit.git` stay at the top. `docs/modules.md` is grouped
  the same way.
- Every module's import path changes to its folder's: `crewkit.usage` is `crewkit.hooks.usage`, `crewkit.interview` is
  `crewkit.interview.interview`, and `crewkit.interview_functions` is `crewkit.interview.functions`. No old path stays.

Consumers: rewrite each `crewkit.<module>` import, string and `cli.commands` entry to its new path, then run
`crewkit spec generate`; it regenerates `main.py`, `guard.py`, the contract test and the hook commands
(`-m crewkit.hooks.stopline`, `-m crewkit.hooks.wake`). Reinstall the crew so `~/.claude/settings.json` runs the new
paths, and rerun `crewkit setup` for crewkit's own worktree hooks.

## 0.59.0 (2026-12-08)

- crewkit lives apart from the crews. `install.sh` asks where the crews should live (`--crews <folder>` answers it,
  default `~/crews`), clones crewkit into `~/.local/share/crewkit`, and saves the folder; `--home` and
  `$CREWKIT_HOME` are gone. `crewkit home init --crews <folder>` saves the folder and makes it the home repository.
- The home repository pins the crews only, not crewkit, and the crews folder defaults to `~/crews` rather than the
  folder crewkit's clone sits in.

Consumers: nothing a crew imports changes. A home repository that pins crewkit as a submodule keeps it until the
owner removes it (`git rm crewkit`); crewkit no longer records it.

## 0.58.0 (2026-12-08)

- crewkit runs under Claude Code alone: `crewkit.hosts` (Codex and the Agent Skills folder) is gone, and so is
  `--host` on `setup`, `install`, `upgrade` and `remove`. `install.plan` says what an install would add.
- `crewkit tool add`, `flow add`, `onboard add`, the tool interview and `generate.grow` are gone; a crew grows by
  editing `crew.spec.yaml` and running `crewkit spec generate`. `crewkit tool check` stays.
- A list question answered `none` records an empty list, as its wording promises; it recorded the word.
- A generated skill says the onboarding interview ends when `next` prints `{"done": true}`.
- Every module is shorter (14,208 lines to 12,529): single-use helpers folded, duplicates merged, dead branches and
  section dividers gone. No comment or docstring runs past two lines; the help that `crewkit new --spec`, `<crew> flow`
  and `<crew> upload` print moved from module docstrings into `crewspec.md`, `flow.md` and `upload.md`.

Consumers: nothing a crew imports changes. A crew's skill that teaches `--host` drops it.

## 0.57.0 (2026-12-08)

mypy over every module, a wider ruff, imports at the top, and no test that only reads prose.

- mypy checks every module: the list of modules it skipped is gone, and the errors it hid are fixed.
- ruff holds `B`, `C4`, `I`, `PIE`, `RET`, `SIM`, `UP` and `RUF` besides `E4`, `E9` and `F`; a raise that translates an
  error drops the original's traceback (`from None`), and each `zip` states whether its lengths must match.
- `generate.grow` is the one way `tool add`, `flow add` and `onboard add` write a grown spec and regenerate.
- `schema.check` refuses a hierarchical crew with no `manager`.
- Unused parameters are gone: `credentials.questions`, `knowledge.index_text`, `write_index` and `done`,
  `generate.guard_py`, `tool.test_text`; so are `agent_sdk.ROUTES` and the always-true check in `stopline --check`.
- Imports sit at the top of each module. An import stays inside a function only to break a cycle, to reach an optional
  extra (CrewAI, the Agent SDK) or to keep it off the guard hook's path, which runs on every tool call.
- `usage.result_text` is the one reader of a tool result's text; `wake` had its own copy. Two one-line wrappers
  (`manage._version`, `knowledge._today`) are gone.
- CI ran its `crewai` job twice under one key; it runs once.
- Eight tests that read the docs' wording, or repeated another test, are gone; every test left runs code.

Consumers: a crew that calls `knowledge.write_index(home, kdir)` or `credentials.questions(home, kdir, settings)` drops
`home`.

## 0.56.0 (2026-12-08)

One pass over every file for duplication, dead code and shims kept for older crews and workspaces.

Removed:

- `crewkit.migrate`, `workspace migrate`, `workspace upgrade` and the layout's `upgrades:` key. A record kept
  elsewhere comes in with `<crew> workspace import <ws> --from <dir>[=<into>] [--apply]` (`crewkit.gather`), and
  `workspace apply` brings a workspace to the crew's release.
- `crewkit spec extract`, `generate.install_mapping` and the version-1 spec. `crew.spec.yaml` holds its
  `config:`; a compact spec (the interview's) becomes a crew through `crewkit new --spec`.
- The `[tool.crewkit]` `hook =` key and `skills_dir`, a pre-hooks install record, the `uninstall <crew>` alias
  (use `crewkit remove`), `find_records`, and the `Task` tool name in the guard (Claude Code calls it `Agent`).
- The Databricks gateway route, its module, its `databricks` extra and its fixtures. `crewkit.routes` keeps
  `direct` and `register()`; `Verdict.databricks_service` is now `Verdict.service`.
- The console's `headless` and `session` action modes (never run) and its single-workspace server: `serve`
  and `bind` take a `Hub`.
- Dead code: `llm.model_id`, `Host.headless`, `wake.armed`, `agents.target_of`, `Interview.current`, the
  `env` interview function, `denylist.check`, `commands.py`, `INSTALLER = app.INSTALLER` in a crew's
  `main.py`, and an empty `install: {}` in a spec.

One of each:

- `crewkit.shell` is the one shell reader. The guard, the hook's rule matching and `credentials.touched` all
  read Bash through it.
- `crewkit.git.git` runs git for manage, home, worktrees and update; `guard.above` finds a workspace for the
  guard, the hook, wake and the console; `workspace.set_block` writes the `vcs`, `credentials`, `browser` and
  `mail` blocks; `workspace.read_yaml` reads YAML files; `llm.pick` picks the backend for llm, models and
  agent_sdk; `spec.cache_dir` places every cache (`$XDG_CACHE_HOME`, else `~/.cache`, on macOS too).
- `onboard.get`/`put`, `crewspec.CRON`, `crewspec.NAME`, `crewspec.default_skill`, `sdlc.ANSWER_STATES`,
  `agents.tool_names`, `render.collapse`, `usage.starts_cycle` and the tier table in `crewkit.models`.
- `app.py` holds the crew CLI, `run()` and `CLONELESS`; `layout.BASE` holds the `state/`, `journal/` and
  `evidence/` rows; `crewspec.skill_files` returns only the skill; `CrewConfig` loads through `schema.load`.
- `crewkit.mail` takes a `Box(crew, settings)` instead of module globals, and its text names no crew.

Docs: `docs/README.md` indexes the pages; `docs/modules.md` lists every module; the plan backend's notes
moved to `docs/models.md`; `docs/factory.md` and `docs/extraction.md` are gone.

Consumers: regenerate (`crewkit spec generate`), drop `version: 2` from `crew.spec.yaml`, replace a
`hook =` key with `[[tool.crewkit.hooks]]`, call `workspace import` and `workspace apply` where a flow
said `migrate` or `upgrade`, and run `workspace apply` on each workspace. A crew's upload cache moves to
`~/.cache/<crew>/upload`.
