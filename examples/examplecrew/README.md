# examplecrew

Examplecrew, a crew on [crewkit](https://github.com/deliciousmonster/crewkit), made by `crewkit new`. crewkit holds
the runtime (the renderer, the guard hook, the CLI, the workspace layout, the schema `lint` checks); this crew holds
only what is particular to its work: the roles and capabilities in `src/examplecrew/config/`, the flows in
`skills/example/flows/`, and any checks of its own in `src/examplecrew/guard.py`.

```sh
uv run examplecrew render     # the role briefs, agents and roles.json from config/
uv run examplecrew lint       # config/ against crewkit's schema, and every flow's **Tools:** line
uv run examplecrew install    # link the skill, agents and hooks into Claude Code
```

Then `/example` in Claude Code.
