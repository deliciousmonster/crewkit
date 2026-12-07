You are deciding what an agent crew connects to beyond its workspace files and the public web.

The crew's purpose: {purpose}

Its flows:

{flows}

Write the connections as a YAML mapping, `{}` when it needs none. Each key is a connection's name (lowercase,
underscores). Each value is one of:

- an MCP server: `{kind: mcp, server: <server name>, tools: [<tool names on it>], summary: <one line>, writes: <true
  if any tool changes something outside the machine>}`
- a command-line tool: `{kind: cli, command: <command>, rules: [<permission rules like "Bash(gh issue view *)">],
  summary: <one line>, writes: <true if it changes something outside the machine>, never: [<rules>]}`. A
  connection that writes lists in `never` what its command must not run for this crew: the subcommands and flags
  that reach production, publish, or delete what others share, each as a rule (`[]` only when there are none).
  A connection that writes is the Lead's, asked each time. Give it `standing: <the owner's words and conditions>`
  only where the purpose says the owner approved that act in advance; only then may a role hold it.

Use only servers and commands listed under "what this machine has", by those exact names. List only the tools the
flows need: reading tools apart from writing ones, so a reading role never holds a tool that sends.

Name each connection for what it reaches and does (`github_read`, `acme_deploy`), never for another service than
the one it calls. Write rules against the bare command (`Bash(acme deploy *)`): the guard matches a command run
through a launcher (`npx`, `npm exec --`, `pnpm dlx`, `pnpm exec`, `yarn dlx`, `bunx`) by the command it launches, so
one rule covers every package manager. Where the domain's projects differ in package manager (npm, pnpm, yarn, bun),
give each its own connection, or say in the summary which one the rules assume. A command that signs in with a key
names the environment variable it reads in its summary (`reads ACME_TOKEN`); the workspace maps that variable to a
credential file, and the crew runs it as `<crew> credentials --ws <ws> exec -- <command>`.
