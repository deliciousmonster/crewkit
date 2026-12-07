# __NAME__

__PURPOSE__

__TITLE__ is a crew on [crewkit](https://github.com/deliciousmonster/crewkit). crewkit holds the runtime: the
renderer, the guard hook, the CLI, the workspace layout and the checks `lint` runs. This repository holds only what
is particular to this crew's work.

## Quickstart

```sh
uv run __PROG__ install    # link the skill, agents and hooks into Claude Code
```

Restart Claude Code, then run `/__SKILL__ <folder>` in it. The crew keeps its record in that folder.

## Usage

`/__SKILL__ <folder>` runs the crew in a working folder. `uv run __PROG__ --help` lists the commands the crew's CLI
answers; `__PROG__ workspace verify <folder>` checks a workspace, and `__PROG__ sdlc status --ws <folder>` says where
its project stands.

## How it works

`crew.spec.yaml` is the one source: the roles, their capabilities, the flows and the workspace layout.
`uv run crewkit spec generate .` writes `src/__PKG__/config/` from it, and `uv run __PROG__ render` writes each
role's brief, the Claude Code agents and the policy the guard hook enforces (`.claude/roles.json`). The skill's flows
are in `skills/__SKILL__/flows/`.

## Workspace

A workspace is the folder the crew works in. `templates/workspace/` seeds it, and its `AGENTS.md` maps every folder
and file. The layout is `src/__PKG__/config/layout.yaml`, read over crewkit's base; crewkit's
[standard](https://github.com/deliciousmonster/crewkit/blob/main/docs/standard.md) says what every workspace holds.

## Development

```sh
uv run python -m unittest discover -s tests    # the tests
uv run crewkit spec generate . --check          # the generated files match crew.spec.yaml
uv run __PROG__ render --check                  # the rendered files match config/
uv run __PROG__ lint                            # config/, the flows and crewkit's standard
```

A release bumps `version` in `pyproject.toml`, adds its entry to `CHANGELOG.md`, and is tagged `vX.Y.Z`.

## License

MIT; see `LICENSE`.
