A crew spec: everything the /crewkit interview learns about a crew, in one file the owner can read and approve,
and that `crewkit new --spec` turns into a crew the same way every time. The spec is kept in the crew's repository
as crew.spec.yaml. The config it generates (crewkit.crew.schema's six files), the crew's skill and its flows are
regenerated from it; anything else in the crew is the owner's.

    name: notescrew                 the crew's name, its repository and its command
    skill: notes                    its slash command, /notes
    purpose: >                      what the crew does and for whom; opens its skill
    roles:                          the subagents; the Lead (this session) is added, holding every capability
      <role>: {title, goal, backstory, tier: deep|standard|light, model?, flows: [..], capabilities: [..], parallel?: N}
    flows:                          the repeatable jobs
      <flow>: {title, description, starts, steps: [..], outputs?: [..], model?}
    models:                         optional: which providers, and the model each tier means at each
      default: anthropic            the provider a bare tier means
      providers: {<provider>: {deep: <model id>, standard: .., light: ..}}   Anthropic's are built in

A `model` is a reference (crewkit.inference.models): a tier (`light`), a tier at a provider (`openai:standard`), or one exact
model (`openai/gpt-5.1`, `anthropic/claude-opus-5-5`). A flow's wins over its role's, and a role's over its tier.
A role on another provider than Anthropic still runs as a Claude subagent, so the guard checks its tool calls, and
hands its drafting and judging to its model with `crewkit model run`; each provider bills through its own CLI's
sign-in (`plan`) or its key (`api`).
    capabilities:                   what a role may use
      <name>: {summary, tools: [..], allow?: [..], outbound?: bool, requires?: {browser: claude-in-chrome}}
                                    `requires`: the workspace record its tools need; the guard denies them until it holds
    connections:                    what the crew reaches; each is a capability a role may hold
      <name>: {kind: mcp, server, tools: [..], summary, writes?: bool, standing?: text}
      <name>: {kind: cli, command, rules: [..], summary, writes?: bool, never?: [..], standing?: text}
                                    `never`: what the command must not run (required when it writes); every role is refused it
                                    `standing`: the owner's standing approval of a writing connection, in their words and
                                    with its conditions; only then may a role hold it, and it is never asked each time
    approvals:                      acts the crew always stops for; only the Lead holds them, each asked each time (every
                                    writing connection without a `standing` approval)
      <act>: {description, rules: [..]}
    never: [..]                     permission rules no one runs, added to crewkit's own and to each connection's `never`
    knowledge: [..]                 optional: where the domain's knowledge lives, each a folder, git URL or site, or a
                                    mapping of it with the fields knowledge/sources.yaml takes ({url, name?, paths?, track?,
                                    scope?, limit?, refresh?}); `crewkit new` declares each there, which holds them from then on
    record: folder | project        where a workspace keeps the crew's record: the folder itself (folder, the default), or
                                    agents/ inside a project the crew works on, such as a code repository (project)
    outputs: {<path>: what it holds} the workspace's folders; never one every workspace keeps, nor agents/ for a project
                                    crew, and a flow names no folder that nothing writes (the project's own aside)
    schedules: [{name, cron, flow}] what runs on its own while a session is open
