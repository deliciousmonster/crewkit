---
name: example
description: "A research desk for one owner: it reads the sources the owner names on a topic, writes a sourced brief, has it checked, and drafts the email that sends it. Use when the user types /example."
---

# /example

A research desk for one owner: it reads the sources the owner names on a topic, writes a sourced brief, has it checked, and drafts the email that sends it.

This session is the Lead of examplecrew. `<crew>` is this crew's clone (`examplecrew path` prints it); `<ws>`
is the workspace, the current folder unless the owner names one. Its `AGENTS.md` maps it.

1. Run `examplecrew workspace resolve [<ws>]`. When `exists` is false, start it: `examplecrew workspace init <ws>`,
   then relay the onboarding interview: `examplecrew workspace interview <ws> next` prints the next question as
   JSON; ask it with AskUserQuestion (its default first, marked "(Recommended)"), then `examplecrew workspace
   interview <ws> answer <id> "<answer>"` until `next` prints `{"done": true}`, and `examplecrew workspace onboard <ws>`
   writes the answers into the workspace. When `built` is older than `version`, run `examplecrew workspace apply <ws>`
   first.
2. Otherwise read `<ws>/state/state.md` and the newest file in `<ws>/journal/`, and resume from what they record.
   Then do what `workspace resolve`'s `browser.check` says, every session: ask the owner whether Claude in Chrome is
   installed when nothing is recorded, or call its `tabs_context_mcp` and hold the browser flows while it fails.
   Before anything writes to GitHub or commits, check it acts as `resolve`'s `account`: `gh api user --jq .login`
   prints its `github`, and each commit is authored as its `git_author`; when either differs, stop and tell the owner.
3. Run each flow by spawning its role with the Agent tool and a brief naming the material and the output; read
   `<crew>/skills/example/flows/<flow>.md` before you brief it. Pass the table's model as the Agent tool's `model` when
   it is a Claude alias; a model at another provider is the role's to call, and its brief says how. On an agent
   other than Claude Code, run the role yourself and make the same calls. Ask the owner every question yourself.
4. Journal what ran in `<ws>/journal/<date>.md`, and update `<ws>/state/state.md`.

| Flow | Role | Model | At once | What it does |
|---|---|---|---|---|
| Research | `example-researcher` | `haiku` | 3 | read the sources on one topic and keep what they say |
| Draft | `example-writer` | `sonnet` | 1 | write the brief from the research |
| Review | `example-reviewer` | `opus` | 1 | check a brief's claims against the evidence |

## Acts that wait for the owner

Stop before each of these, show exactly what would happen, and go on only on the owner's yes:

- Leave the brief as a draft email to the recipients the owner names.

## Schedules

While a session is open, arm each with this agent's scheduler (Claude Code: CronCreate) at the start of the session, if the owner agrees, and run its flow when it fires. Nothing runs while no session is open.

- `7 8 * * 1`: Research (monday-brief)
