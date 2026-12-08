# crewkit: agent brief

## What this is

crewkit builds, installs and runs agent crews, and is the Python library they're built on. `README.md` says what it
does; `docs/standard.md` is the shape every crew repository and workspace holds, and `docs/modules.md` lists every
module.

## Install

If the user asks you to set crewkit up, run `crewkit` and follow the `next:` lines it prints; without the launcher,
the installer is `install.sh` (`README.md`, Install). To work on crewkit itself, `uv sync` in this clone is enough.

## Layout

- `src/crewkit/`: the library and the `crewkit` command, one folder per job (`machine/`, `crew/`, `interview/`,
  `workspace/`, `inference/`, `hooks/`, `sdlc/`; `docs/modules.md` maps them). `templates/crew/` is what `crewkit new`
  writes, and `templates/sdlc/` the SDLC deliverables.
- `tests/`: `uv run python -m unittest discover -s tests`; `tests/fixtures/` holds recorded shapes, never real data.
- `docs/`: one page per subject; `docs/standard.md` is the shape every crew holds, `docs/modules.md` every module.
- `examples/examplecrew/`: exactly what `crewkit new` writes from the example spec; regenerate it, never edit it.
- `skills/crewkit/`: the `/crewkit` skill.
- `install.sh`: the installer the README's Install section pipes to `sh`.

## Rules for working here

- One form for each thing: no aliases, no reader for an old shape, no deprecation window. A change of shape migrates
  every crew and workspace in the same pass.
- A change to `crewkit.crew.standard` changes `docs/standard.md` in the same commit, and the reverse.
- A change to `templates/crew/` regenerates `examples/examplecrew/` (`tests/test_new.py` says how).
- Run the tests, `uv run ruff check .` and `uv run mypy src` before proposing a change, and add its
  `CHANGELOG.md` entry with its Consumers line. `uv run --extra run --python 3.13 python -m unittest discover -s
  tests` runs the CrewAI tests the plain run skips.
- A release bumps `version` in `pyproject.toml` and the pins in `docs/library.md` and `docs/install.md`, adds its
  `CHANGELOG.md` entry, and is an annotated tag, `vX.Y.Z`, which crews pin.
- Never write a user's own data (names, paths, addresses, anything from a workspace) into this repository;
  `crewkit denylist` checks.
- Propose changes as a diff; commit and push only when the user asks.
