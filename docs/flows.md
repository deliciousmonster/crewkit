# Flows and delegation

## Flow tool declarations

A flow is a Markdown file a role's subagent follows, named in `crew.yaml` under
`roles.<role>.claude_code.flows`. Each flow says what tools it asks of the role that runs it, on a
`**Tools:**` line with every tool name in backticks, as `tools.yaml` binds them:

```markdown
**Tools:** `Read`, `Grep`, `Glob`, `Edit`, `Write`, `Bash`
**Tools (lead):** `WebSearch`, `WebFetch`, `mcp__claude-in-chrome__navigate`
```

An unscoped line binds every role that runs the flow. `**Tools (<role>, ...):**` binds only the roles it
names, for the steps a flow gives one of them, such as the Lead's steps in a flow a subagent also reads.
`**Tools:** none.` declares that the flow needs no tool. A declaration runs on until a blank line, a list
item, a heading or the next `**...:**` line, so it may wrap. A name ending in `*` held by the role covers any
tool it prefixes.

`crewkit.lint.check_flow_tools` fails on each tool a role's flows ask for that the role's capabilities do not
bind, naming the role, the flow file and the tool, and on a flow that is missing, declares nothing, lists names
without backticks, or scopes a line to a role the crew does not have. It reads only the declaration, never the
prose, so it is deterministic; it cannot tell that a step's prose asks for a tool the declaration leaves out,
which is the flow author's to keep in step. A crew's renderer calls it beside rendering, so `render --check`
fails with it, and `crewkit lint` (or `<crew> lint`, through `crewkit.install.main`) runs it alone:

```python
from crewkit import lint
problems = lint.check_flow_tools(tools, lint.flows_of(crew, "skills/example/flows/{flow}.md", ROOT), list(crew["roles"]))
```

This came from a crew whose writer role followed its flow's instruction to search the web, and the
guard denied WebSearch, which the role does not hold.

## Agent labels

Claude Code labels each notification from a background agent with the description the Agent tool was given
when it was spawned, and keeps that label for the agent's life. A SendMessage that continues the agent for a
different target changes nothing crewkit or a hook can reach: on 2026-10-29 an agent spawned as "Apply: Netflix
Agent Platform SEM" was continued for Asurion and then Parallax, and every notification still read Netflix.
crewkit cannot relabel an agent. What it gives a crew to render:

- `LEAD_DELEGATION`, rules for the Lead's skill: one agent per target, spawned with `label(flow, target)`
  (`Apply: Asurion - Staff SEM`, one line, at most 60 characters); SendMessage only to continue an agent on the
  target it was spawned for, opening with `Target: <target>` and with `summary` set to the same; and a
  report's first line, not the notification's title, as the truth about which target it covers.
- `SUBAGENT_TARGET`, a rule for every role's brief: each report opens with `Target: <target>`, and a
  continuation for a different target says so on its second line.
- `target_of(report)`, the target a report's first line names, for a Lead's tooling or a crew's tests.

The title of a notification can still be stale when a Lead breaks the rule; the first line of its body is not.
