A crew's flows: print one, or only the sections of it a step needs, so an agent never reads a whole flow file.

    <crew> flow <name> [<section words> ...]      a flow's head and its sections' sizes, or the sections named
    <crew> flow rules                             the skill's rules.md, whole

A crew's flows live in `skills/<skill>/flows/{flow}.md`, as its pyproject's `[tool.crewkit.flows] path` says.
With no section, `flow <name>` prints the flow's head (its **Reads:** and **Tools:** lines and what comes before the
first `## ` heading) and a list of its sections with their sizes; with words, each `## ` section whose heading holds
any of them (case-insensitive). Headings inside fenced code blocks don't split a flow.
