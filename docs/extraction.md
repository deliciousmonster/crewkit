# Drawing the harness out of two crews

crewkit started as the runtime two crews shared: model tiers, the billing gate, the installer. Each crew still wrote
its own renderer, guard hook, workspace layout and console script, and over two months each had grown its own copy
of the same ideas. This is the record of finding those copies and moving them into crewkit, so a crew carries only
what's particular to its work.

It's the job a platform team does with field teams who each extend a core product. You read what every
implementation does, find what they all do the same way, and move that into the core behind an interface the
implementations fill. Then you prove nothing changed.

## The two crews

employmentcrew runs a job search. It scouts boards, scores postings against a fact bank, tailors a resume and fills
the application in the owner's browser, stopping before Submit. developercrew maintains open-source projects and
builds products on them; it reproduces defects, writes failing tests, files issues to a bar and gates each change
through review. They share no domain, and neither renderer was written with the other open.

## Finding the commonalities

I put the two crews' modules side by side by function, then by docstring, then by source. A function both crews had,
doing the same job, was a candidate. One crew's function that the other lacked was not, however general it looked.

| Module | employmentcrew | developercrew | What both did |
|---|---|---|---|
| Renderer | 155 lines | 372 lines | the generated-file notice, the primary edicts, the role's title, goal and backstory, the capabilities and tools lines, the thin agent file pointing at the brief, `roles.json`, and the write-or-check loop |
| Guard hook | 104 | 317 | read the event, apply the workspace's role overrides, read the Bash line, check the never-lists, the role's tools and the guarded acts, then run the crew's own checks (developercrew alone had a SubagentStop gate) |
| Workspace layout | 287 | 203 | load `layout.yaml` into paths and a map, write the map into the workspace's `AGENTS.md`, and find which layout a folder is in |
| Console script | 80 | 115 | crewkit's installer words, `sdlc` and `wake`, then a table of the crew's own commands |

Every row had already drifted, and the guard is where it mattered. developercrew read a Bash line into the simple
commands it runs, through wrappers, `sh -c`, substitutions and heredocs. employmentcrew matched its rules against
the line as typed. So `sh -c "rm -rf x"` and `timeout 5 rm -rf x` passed employmentcrew's never-list, and a heredoc
that only mentioned `rm -rf` in its text was denied. developercrew also expanded a bare `mcp__server` rule to every
tool on that server; employmentcrew didn't. A copy is a fork, and these forks had begun to disagree about what an
agent may run.

What stayed in each crew is the vertical. employmentcrew keeps its checks on archived mail and file uploads, and its
alert-mail role. developercrew keeps its engineers' language tracks, its gate on edits outside the record, and its
legacy layout.

## The interfaces

Each extraction left a seam the crew fills, and I chose each so the crew's part is data or one small function.

- `crewkit.render` gives the pieces of a brief and `role_policy()`, and the crew composes the body.
  `render.standard()` composes one from config alone, for a crew with nothing to add.
- `crewkit.hook.pre(event, policy, checks)` runs the shared order, then each check the crew passes. A check takes
  the event and the policy and returns a reason to deny, or None.
- `crewkit.layout.WorkspaceLayout` takes the crew's `layout.yaml`. The crew writes no code for it.
- `crewkit.app.main(prog, root, commands)` takes the crew's command table, `{"render": "mycrew.render:main"}`.
- `crewkit.routes.Route` has three members: a name, a refusal check and a prepare step. Databricks is the first
  implementation beside `direct`.

Until then the contract had lived only in the two crews' habits. `crewkit.schema` now says what the six config files hold
and how they agree, and `crewkit lint` runs it: each role a capability names is in `agents.yaml`, each tier has a
model, each permission rule parses. Both crews passed it unchanged, so the contract was already there, unwritten.

## Proving nothing changed

After each extraction, each crew's rendered output was byte-identical to what it had committed before:
`render --check` reported 19 files current in employmentcrew and 50 in developercrew. Each crew's own suite ran
after each step (357 tests in employmentcrew, 191 in developercrew), and so did crewkit's suite, ruff and mypy.

Where the core was stricter than a crew's copy, that crew gained it on purpose. employmentcrew now reads Bash lines
with the full shell reader, expands bare server rules, and matches `-rf` against `-r -f`. That last one surfaced in
the move. Since the shared reader splits short flags, a never-rule written as `rm -rf` would have stopped matching the
command it was written for. The fix went into crewkit's matcher, on both sides of the comparison, and into neither
crew.

## After

| Module | employmentcrew | developercrew | crewkit |
|---|---|---|---|
| Renderer | 155 → 134 | 372 → 270 | `render`, 150 |
| Guard hook | 104 → 106 | 317 → 38 | `hook`, 193, and `shell`, 134 |
| Workspace layout | 287 → 270 | 203 → 19 | `layout`, 101 |
| Console script | 80 → 71 | 115 → 77 | `app`, 70 |

developercrew lost 421 lines of source and employmentcrew 90, against 48 and 45 added to call the core.
employmentcrew's guard grew by two lines because it now names its checks as a tuple the core runs. Its renderer and
layout shrank less than developercrew's because most of their lines are its own brief text and migration rules.

I'd weigh the third crew above those counts. `crewkit new` writes one from a scaffold whose renderer is 18 lines,
guard 17 lines and console script 12, all over crewkit. Before its owner edits anything it passes the schema and its
own tests, which render it and try its never-list. `examples/examplecrew` is that output, and a test regenerates it and compares the two byte for
byte, so the scaffold can't drift from the harness it shows.

## Next

The scaffold asks nothing. Next is a crew spec (purpose, roles, connections, outputs, schedules and the acts that
need the owner's word) written by an interview skill, which `crewkit new --spec` turns into a crew the same way each
time. Below that, both crews still keep their own `usage` wrappers around `crewkit.usage`, and that's the next
candidate by the same test: both do it, the same way.
