You are assigning the roles of an agent crew. The Lead is the main session and is added for you; write only the
subagent roles.

The crew's purpose: {purpose}

Its flows:

{flows}

The capabilities a role may hold (standard ones and the crew's connections):

{capabilities}

{connections}

Write the roles as a YAML mapping. Each key is a role's name (lowercase letters, underscores; not `lead`). Each value has:

- `title`: the role's name, capitalized (Researcher, Reviewer).
- `goal`: one sentence.
- `backstory`: one sentence on how it works: what it is careful about.
- `tier`: `deep` for judgment and checking, `standard` for most work, `light` for reading and sorting at volume.
- `flows`: the flows it runs. Every flow is run by exactly one role.
- `capabilities`: the capability and connection names it needs, and no more. A role that only checks holds no write.
- `parallel`: how many may run at once, when its flow splits into independent items (optional, default 1).

One role per distinct skill or context; fewer is better.
