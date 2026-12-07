# The browser

> Asked for by the owner on 2026-12-07. Ships in crewkit 0.51.0.

Claude Code drives one browser: the Claude in Chrome extension, through its `mcp__claude-in-chrome__*` tools.
Other assistants ship their own (OpenAI's ChatGPT extension, Gemini in Chrome, Perplexity's Comet browser), but
none of them is a tool a Claude session can call, so a crew records only whether the owner has Claude in Chrome.

Each workspace's `state/workspace.yaml` keeps the answer:

```yaml
browser:  # the browser the crew drives, checked at every session start (crewkit.browser)
  agent: claude-in-chrome     # or none
  decided: 2026-12-07
```

Every crew's onboarding asks it, and `<crew> browser --ws <ws> set claude-in-chrome|none` records it later. An
installed extension still drops its connection when Chrome quits or the account changes, so the answer isn't
enough on its own. `workspace resolve` carries a `browser` field, `{agent, check}`, and the Lead does what `check`
says before any flow, in every session:

- When nothing is recorded, it asks the owner whether Claude in Chrome is installed and records the answer.
- With `claude-in-chrome`, it calls `tabs_context_mcp`. A tab list means the extension is active; an error means the
  owner is told to reconnect it (Chrome running, signed in to the same claude.ai account) and every flow that needs
  the browser waits until they say it's back.
- With `none`, a flow that needs a browser stops at that step and says so.

crewkit can't make the call itself, since the extension's tools belong to the session rather than to any process
crewkit runs. That's why the check sits in each crew's skill and not in `workspace resolve`. `<crew> browser --ws
<ws> status` prints what's recorded and the check.
