# Background work and wake-ups

On 2026-11-30 a Lead sat silent for 5h13m, because a load-testing agent had started a memory sampler with
`( while true; ... ) &` and the docker run with `nohup ... &`. It stopped with that work still running,
and nothing was armed to wake the Lead. Three rules close that class, and crewkit enforces the first two.

1. A background command ends with its work. `guard.background`, the first check in `guard.denial`,
   refuses a Bash call for every agent in every folder when it detaches (`nohup`, `setsid`, `disown`,
   `coproc`, `at`, or a `&` with no later `wait`). It also refuses one that holds an unbounded wait
   (`while true`, `while :`, `until false`, `sleep infinity`, `tail -f`, or `yes` unless piped into
   `head`), and one that starts a container or session detached (`docker run -d`, `docker exec -d`,
   `docker compose up -d` or `--wait`, `podman run -d`, `screen -dm`, `tmux new -d`, `tmux new-window`,
   `tmux split-window`). The refusal says how to run Docker work instead: a container in the foreground with
   `--rm`, or one stopped by name before its deadline.

   Any call with `run_in_background` must start with `timeout <duration>`, at most 24h. So must every
   command in its top-level list: each side of `;`, `&&`, `||`, `&` and `|`, each subshell, and each
   `$(...)` or backtick body, since a substitution runs before the head it sits in. Since a `timeout`
   head bounds only its own command, `timeout 45m sleep 9; sleep 99999` is refused. Bare `wait` needs
   no head, since it waits only on bounded children. Wrapping the whole call as
   `timeout <duration> sh -c '...'` is the one shape that always passes.

   Inside a call, the guard reads `sh -c`, `eval`, `$(...)` and backtick bodies, along with the script a
   shell reads from a here-document, a here-string or an `echo`, `printf` or `cat` piped into it. It
   sees past `env`, `nice`, `sudo`, `caffeinate`, `xargs`, `time` and like wrappers with their options.
   It doesn't count a quoted `&` as an operator, nor one in `$((...))` or in a comment. Monitor is
   exempt, since its `timeout_ms` bounds it. Every refusal ends with `BACKGROUND_SHAPE`; a command that
   doesn't parse (an unclosed quote or substitution) is told to fix that instead:

   > Run it as one bounded call instead: `timeout <2x expected> sh -c '<work> > run.log 2>&1 & W=$!; while kill -0 $W 2>/dev/null; do <sample>; sleep 20; done; wait $W'`, so the sampler ends with the work and the deadline ends both.

   The guard reads the command as the agent wrote it. If a crew rewrites the command before `denial()`
   (peeling `timeout`, dropping loop keywords, splitting on `&`), it passes the event it was given as
   `raw=`, so the background check reads the original while the never-list reads the rewrite.
2. The Lead never ends a turn with background work in flight and no wake armed. In flight means an Agent,
   Task, Bash or Workflow launched in the background, or an agent resumed by SendMessage, with no final
   task-notification or TaskStop. If a notification's summary or note says the agent is waiting on its
   own background work, it isn't final; in the incident every notification after the launch said
   exactly that. Finality isn't read from the agent's own report in `<result>`. As its wake, the Lead arms
   one recurring CronCreate, cron `4,19,34,49 * * * *`, whose prompt is `<crew> wake check --session <id>`.
3. At each wake the Lead acts on every row `wake check` flags. It sends a SendMessage asking for status
   to an agent whose transcript has had no write for 30 minutes, and a TaskStop to a shell past its
   `timeout` deadline (plus 60 s), and reports each to the owner.

Two constants give every crew one wording to render: `agents.BACKGROUND` (rule 1, for every role's
rules) and `agents.LEAD_WAKE` (rules 2 and 3, for the Lead). Rule 2 also runs as a Claude Code `Stop`
hook, `python -I -m crewkit.hooks.wake stop <crew>`, declared beside the stopline hook:

```toml
[[tool.crewkit.hooks]]
event = "Stop"
command = "{crew_path}/.venv/bin/python -I -m crewkit.hooks.wake stop <crew> || true"
```

In that line `<crew>` is the console command that runs the crew, since the hook writes it into the
cron prompt. Every crew's hook goes into the one user settings file, so all of them run at each Stop of
every session. To scope its hook, a crew passes `--workspace <rel>`, repeatable, and the hook then
speaks only when the session's cwd, or a folder above it, holds `<rel>`. That cwd is the Stop event's
`cwd` (present in `claude -p` 2.1.333, measured on 2026-11-30), else the last `cwd` a transcript row
recorded. With neither, a session isn't the crew's. Each `<rel>` is a path relative to the workspace
root, with no `..`.

At each stop the hook reads the session's transcript forward once. With work in flight and no live
wake cron, it prints `{"decision": "block", "reason": ...}`, naming up to five tasks (each label cut to
60 characters) and the exact CronCreate. It counts a wake cron as live when its prompt names this
session's id and `wake check`, whichever crew's command runs it, so one cron serves every crew's hook.
That cron has to be created and not deleted, inside the expiry Claude Code gave it, and not a one-shot
that has fired. As it exits, Claude Code writes a `cost-state` row (seen on 2026-11-17 before a
resume); at that row every task and every session-only cron ends, since both died with the process.

With nothing in flight and a wake cron alive, the hook prints a `systemMessage` naming the CronDelete.
It prints nothing under `stop_hook_active`, on any error, and past its 3 s alarm. When a Stop hook
blocks, Claude Code continues the session and sets `stop_hook_active` on the next stop, so the hook
blocks once per turn (measured with `claude -p` 2.1.332 on 2026-11-30,
`tests/fixtures/wake/probe.jsonl`). Claude Code may fire a recurring job late, by up to half its period.

`wake check --session <id> [--quiet-after 30m] [--json]` prints one row per task in flight (id, label,
kind, age, last write, deadline, flag) and exits 1 while any row is `silent` or `overdue`. If
`guard.deadline` bounds a shell's command, that deadline alone judges it: `ok` before it and `overdue`
60 s past it, however long its output file goes unwritten. That's because a bounded shell that
redirects its work to its own log writes the output file only at the end. Every agent, and any shell
with no parsed deadline, is `silent` once its file has had no write for the quiet period.

When an agent's last notification was interim ("waiting on its own background work"), the agent is
closed once its own work is done. Done means its `agent-<id>.meta.json` says `"finished": true` and was
written no earlier than its transcript, and one scan of that transcript finds nothing in flight. If the
meta file or transcript is missing or unreadable, the row stays, and that scan follows no agent of its
own. Resuming the agent with SendMessage tracks it again.

Every crew built on `crewkit.app` answers `<crew> wake`; a crew on its own dispatch table maps `wake`
to `crewkit.hooks.wake` in it. On a machine where neither `timeout` nor `gtimeout` is on PATH,
`crewkit doctor` warns. What follows isn't covered, each a choice of where the line sits:

- `tail -f` is refused even when a pipe would bound it; a stream belongs in Monitor. And `x & fg` is
  refused, since a shell without job control has no `fg`.
- Since the list rule is per simple command, a bounded pipe needs a head on each side
  (`timeout 1h make | timeout 1h tail -5`) or one `sh -c` around both, even where the reader would end
  at EOF. Inside an unquoted here-document body, a `$(...)` runs outside the head and isn't read.
- Detached work is matched by flag on `docker`, `podman`, `docker-compose`, `podman-compose`, `screen`
  and `tmux`. If the guard doesn't know an option of `docker run`, it reads it as taking a value, which
  can shift the image and read a container's own `-d` as the run's. It doesn't read `docker start`,
  `tmux -c` or `tmux run-shell -b`.
- Because the `wait` test is positional, `x & false && wait` passes, and so does a `wait` inside a
  function never called. Nor does the guard read a script a shell reads from a file (`sh run.sh`,
  `cat f | sh`, `curl ... | sh`).
- A `task_status` attachment that says `completed` isn't final. On 2026-11-03 an agent went from a
  waiting notification through a `completed` snapshot to a final notification nine minutes later, with
  no resume between. So an agent whose children end with no later notification stays in flight until
  its meta file and own transcript show it settled, or until a status SendMessage resumes it.
- When two crews' markers both sit at or above one cwd, each blocks and names its own cron; arming
  either silences both.
- A Monitor is neither a task in flight nor a wake. Its result (`taskId`, `timeoutMs`, `persistent`)
  carries no launch status, so the hook asks for the cron even while a Monitor would wake the Lead.
- If a Claude Code process dies without its `cost-state` row (a crash or a kill), its session crons
  stay counted live until their expiry.
- Since silence is judged by the transcript's mtime, an agent blocked inside one long tool call reads
  as silent.

## The survey check

A decision the owner has to make goes to them with AskUserQuestion, the option the Lead prefers first and its
label ending "(Recommended)". Crews said so in prose and a Lead still ended a reply on a paragraph headed
"Decision for you". Every crew now installs a second Stop hook beside the wake check:

```toml
[[tool.crewkit.hooks]]
event = "Stop"
command = "{crew_path}/.venv/bin/python -I -m crewkit.hooks.survey stop --workspace <rel> || true"
```

It reads the turn backward from the transcript's end to the row that began it (a typed prompt or a task
notification; tool results and the hook's own feedback don't count). When no AskUserQuestion was called in that
turn and the reply (the Stop event's `last_assistant_message`, else the turn's last text) hands the owner a call,
it prints `{"decision": "block", "reason": ...}` naming the rule and the signal that matched. The signals live in
`crewkit.hooks.survey.ANYWHERE` (a decision heading, `Owner call:`, "your call", an `Options:` list) and `LAST`
(offers and questions in the final paragraph: "want me to", "should I", "let me know which", and a final question
addressed to the reader). Code blocks, inline code, quoted words and blockquotes are cut first, so a relayed
question doesn't count. It blocks once: the next Stop carries `stop_hook_active`, so a Lead that judges the match
wrong ends the turn. A subagent's report fires SubagentStop, which the hook never reads, so "Decision for the
Lead" stays where it belongs. `--workspace` scopes it as it scopes the wake check.
