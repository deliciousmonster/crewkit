You are deciding what an agent crew connects to beyond its workspace files and the public web.

The crew's purpose: {purpose}

Its flows:

{flows}

Write the connections as a YAML mapping, `{}` when it needs none. Each key is a connection's name (lowercase,
underscores). Each value is one of:

- an MCP server: `{kind: mcp, server: <server name>, tools: [<tool names on it>], summary: <one line>, writes: <true
  if any tool changes something outside the machine>}`
- a command-line tool: `{kind: cli, command: <command>, rules: [<permission rules like "Bash(gh issue view *)">],
  summary: <one line>, writes: <true if it changes something outside the machine>}`

Use only servers and commands listed under "what this machine has", by those exact names. List only the tools the
flows need: reading tools apart from writing ones, so a reading role never holds a tool that sends.
