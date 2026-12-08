# __NAME__: agent brief

## What this is

__TITLE__, a crew on crewkit that runs as the `/__SKILL__` skill in Claude Code. `README.md` says what it does and
how it works.

## Install

If the user asks you to install the skill, run `uv run --project . __NAME__ install` from this folder and report
the doctor lines it prints as they are: a `[FAIL]` line is a hard miss to fix first. Then tell the user to restart
Claude Code. `uv run --project . __NAME__ uninstall` removes it.

## Layout

- `crew.spec.yaml`: the one source. Edit it, then `uv run crewkit spec generate .`.
- `src/__PKG__/config/`: generated from the spec; never edited by hand.
- `skills/__SKILL__/`: the skill, its flows in `flows/`, each role's rendered brief in `roles/`.
- `.claude/`: rendered by `uv run __NAME__ render`; never edited by hand.
- `templates/workspace/`: what a new workspace starts with.
- `tests/`: `uv run python -m unittest discover -s tests`.

## Rules for working here

- Never write a user's own data (names, documents, anything from their workspace) into this repository.
- Change the spec or a flow, regenerate, render, and run the tests and `uv run __NAME__ lint` before proposing it.
- Propose changes as a diff; commit and push only when the user asks.
