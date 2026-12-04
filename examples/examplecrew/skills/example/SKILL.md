---
name: example
description: "Run examplecrew in the current folder, with this session as the Lead. Use when the user types /example."
---

# /example

This session is the Lead of examplecrew. The workspace is the current folder; its `AGENTS.md` maps it.

1. Read `state/state.md` and the newest file in `journal/`, and resume from what they record.
2. For a document, spawn `example-writer` with the Agent tool and a brief naming the material and the output.
3. Ask the owner every question yourself; a subagent returns its questions to you.
4. Journal what ran in `journal/<date>.md`, and update `state/state.md`.
