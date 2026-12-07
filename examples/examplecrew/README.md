# examplecrew

A research desk for one owner: it reads the sources the owner names on a topic, writes a sourced brief, has it checked, and drafts the email that sends it.

Examplecrew is a crew on [crewkit](https://github.com/deliciousmonster/crewkit). crewkit holds the runtime: the
renderer, the guard hook, the CLI, the workspace layout and the checks `lint` runs. This repository holds only what
is particular to this crew's work.

## Quickstart

```sh
uv run examplecrew install    # link the skill, agents and hooks into Claude Code
```

Restart Claude Code, then run `/example <folder>` in it. The crew keeps its record in that folder.

## Usage

`/example <folder>` runs the crew in a working folder. `uv run examplecrew --help` lists the commands the crew's CLI
answers; `examplecrew workspace verify <folder>` checks a workspace, and `examplecrew sdlc --ws <folder> status` says where
its project stands.

## How it works

`crew.spec.yaml` is the one source: the roles, their capabilities, the flows and the workspace layout.
`uv run crewkit spec generate .` writes `src/examplecrew/config/` from it, and `uv run examplecrew render` writes each
role's brief, the Claude Code agents and the policy the guard hook enforces (`.claude/roles.json`). The skill's flows
are in `skills/example/flows/`.

## Workspace

A workspace is the folder the crew works in. `templates/workspace/` seeds it, and its `AGENTS.md` maps every folder
and file. The layout is `src/examplecrew/config/layout.yaml`, read over crewkit's base; crewkit's
[standard](https://github.com/deliciousmonster/crewkit/blob/main/docs/standard.md) says what every workspace holds.

## Development

```sh
uv run python -m unittest discover -s tests    # the tests
uv run crewkit spec generate . --check          # the generated files match crew.spec.yaml
uv run examplecrew render --check                  # the rendered files match config/
uv run examplecrew lint                            # config/, the flows and crewkit's standard
```

A release bumps `version` in `pyproject.toml`, adds its entry to `CHANGELOG.md`, and is tagged `vX.Y.Z`.

## License

MIT; see `LICENSE`.
