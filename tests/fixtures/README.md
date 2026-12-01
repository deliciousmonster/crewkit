# Recorded fixtures

`accounts/<cli version>/` holds the `account` block of the initialize answer the bundled Claude Code CLI
gave on each route, zero prompts, with `email` and `organization` replaced by neutral values;
`initialize.json` holds the answer's key names. `CREWKIT_LIVE=1` runs `tests/test_agent_sdk_live.py`,
which fails when the live shapes differ and prints the command that re-records them.

`databricks/<date>/` holds a model provider service in relayed mode and the gateway's models list, as
the REST API answered them, every string value but the model names replaced by its key path. The
endpoint and `config.anthropic.relayed` are undocumented; `test_live_databricks` in
`tests/test_agent_sdk_live.py` checks the live body still has these key paths.

`wake/` holds rows cut from real Claude Code 2.1.x transcripts on 2026-11-30, for `crewkit.wake`. Each row
keeps only its type, timestamp and the fields `wake` reads; prompts, replies, results and labels are
replaced, paths are rewritten under `/tmp/claude/project/`, and the task ids, tool-use ids and session ids
are the recorded ones. Three values are written in, not recorded: the wake-cron prompts (the recorded
crons predate `wake check`), the background Bash command in `shell.jsonl` (`timeout 2h ...`; no recorded
launch had a `timeout` head) and the subagent's command in `incident-lead/subagents/`, which is the
2026-11-30 incident line with its paths cut. `incident-lead.jsonl` is the incident Lead: an agent whose last
notification says it is waiting on its own background work. `probe.jsonl` and `probe-stops.jsonl` record a
`claude -p` run (2.1.332) whose Stop hook blocked once: the session went on to a second reply, and the
second Stop event carried `stop_hook_active: true`. `stopped.jsonl` is a workflow ended by TaskStop with
no notification after it; `task-status.jsonl` an agent whose `completed` snapshot came between a waiting
notification and its final one; `exit.jsonl` the `cost-state` row Claude Code wrote as it exited before a
resume; `cron-fire.jsonl` a wake cron's `scheduled_task_fire` row; `monitor.jsonl` a Monitor launch, from
a 2026-10-15 session in another project. `two-crews.jsonl` is written in, not recorded: a user row carrying
a `cwd` under `/tmp/claude/project/workspace/`, then `wake-cron.jsonl`'s two rows with the prompt
`employmentcrew wake check --session 00000000-0000-4000-8000-00000000c0de`, a made-up session id.
