# Changelog

Each release is an annotated git tag, `vX.Y.Z`; a consumer pins it in `[tool.uv.sources]`. The
"Consumers" line says what moving a pin to that release changes. crewkit is pre-release: the current
version is the only version, and the history before it is in the tags.

## Unreleased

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
