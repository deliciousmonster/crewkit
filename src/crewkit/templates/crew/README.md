# __NAME__

__TITLE__, a crew on [crewkit](https://github.com/deliciousmonster/crewkit), made by `crewkit new`. crewkit holds
the runtime (the renderer, the guard hook, the CLI, the workspace layout, the schema `lint` checks); this crew holds
only what is particular to its work: the roles and capabilities in `src/__PKG__/config/`, the flows in
`skills/__SKILL__/flows/`, and any checks of its own in `src/__PKG__/guard.py`.

```sh
uv run __PROG__ render     # the role briefs, agents and roles.json from config/
uv run __PROG__ lint       # config/ against crewkit's schema, and every flow's **Tools:** line
uv run __PROG__ install    # link the skill, agents and hooks into Claude Code
```

Then `/__SKILL__` in Claude Code.
