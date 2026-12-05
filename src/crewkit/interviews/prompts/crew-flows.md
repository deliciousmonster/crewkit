You are designing the flows of an agent crew: the repeatable jobs inside the work it does.

The crew's purpose: {purpose}

Write the flows as a YAML mapping. Each key is a flow's name (lowercase letters, digits, underscores). Each value has:

- `title`: two or three words, capitalized.
- `description`: one line, lowercase, saying what the flow does.
- `starts`: one sentence: what starts it.
- `steps`: three to six imperative steps, each one sentence an agent can act on. The last step is a `"Report: ..."`
  line naming what the flow hands back. Name the files it writes by their path in the workspace (`briefs/<date>.md`).
- `outputs`: the workspace folders it writes, each ending in `/` (optional).

Prefer few flows that each produce something the owner uses. Don't add a flow for setup, onboarding or status;
crewkit provides those.
