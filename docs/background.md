# Background work and wake-ups

On 2026-11-30 a Lead sat silent for 5h13m: a soak agent started a memory sampler with `( while true; ... ) &`
and the docker run with `nohup ... &`, stopped with that work still running, and nothing was armed to wake
the Lead. Three rules close that class, and crewkit enforces the first two.

1. A background command ends with its work. `guard.background`, the first check in `guard.denial`, refuses
   for every agent in every folder a Bash call that detaches (`nohup`, `setsid`, `disown`, `coproc`, `at`,
   or a `&` with no later `wait`), that holds an unbounded wait (`while true`, `while :`, `until false`,
   `sleep infinity`, `tail -f`, or `yes` unless piped into `head`), or that starts a container or session
   detached (`docker run -d`, `docker exec -d`, `docker compose up -d` or `--wait`, `podman run -d`,
   `screen -dm`, `tmux new -d`, `tmux new-window`, `tmux split-window`). Docker work belongs to the soak
   procedure, which runs a container in the foreground with `--rm` or stops it by name before its deadline,
   and the refusal says so. A call with `run_in_background` must start with `timeout <duration>`, at most
   24h, and so must every command in its top-level list: each side of `;`, `&&`, `||`, `&` and `|`, each
   subshell, and each `$(...)` or backtick body, since a substitution runs before the head it sits in. A
   `timeout` head bounds only its own command, so `timeout 45m sleep 9; sleep 99999` is refused. A bare
   `wait` needs no head, since it waits only on bounded children. The one shape that always passes is the
   whole call wrapped as `timeout <duration> sh -c '...'`. It reads `sh -c`, `eval`, `$(...)` and backtick bodies, and the
   script a shell reads from a here-document, a here-string or an `echo`, `printf` or `cat` piped into it,
   past `env`, `nice`, `sudo`, `caffeinate`, `xargs`, `time` and like wrappers with their options. A quoted
   `&`, one in `$((...))` and one in a comment are not operators. Monitor is exempt, since its `timeout_ms`
   bounds it. Every refusal ends with `BACKGROUND_SHAPE`; a command that does not parse (an unclosed quote
   or substitution) is told to fix that instead:

   > Run it as one bounded call instead: `timeout <2x expected> sh -c '<work> > run.log 2>&1 & W=$!; while kill -0 $W 2>/dev/null; do <sample>; sleep 20; done; wait $W'`, so the sampler ends with the work and the deadline ends both.

   The guard reads the command as the agent wrote it. A crew that rewrites the command before `denial()`
   (peeling `timeout`, dropping loop keywords, splitting on `&`) passes the event it was given as
   `raw=`, so the background check reads the original while the never-list reads the rewrite.
2. The Lead never ends a turn with background work in flight and no wake armed. In flight means an Agent,
   Task, Bash or Workflow launched in the background, or an agent resumed by SendMessage, with no final
   task-notification or TaskStop. A notification whose summary or note says the agent is waiting on its own
   background work is not final; in the incident every notification after the launch said exactly that.
   The agent's own report in `<result>` is not read for it. The wake is one recurring
   CronCreate, cron `4,19,34,49 * * * *`, whose prompt is `<crew> wake check --session <id>`.
3. At each wake the Lead acts on every row `wake check` flags: a SendMessage asking for status to an agent
   whose transcript has had no write for 30 minutes, and a TaskStop to a shell past its `timeout` deadline
   (plus 60 s), each reported to the owner.

`agents.BACKGROUND` (rule 1, for every role's rules) and `agents.LEAD_WAKE` (rules 2 and 3, for the Lead)
give every crew one wording to render.

`python -I -m crewkit.wake stop <crew>` is rule 2 as a Claude Code `Stop` hook, declared beside the stopline
hook:

```toml
[[tool.crewkit.hooks]]
event = "Stop"
command = "{crew_path}/.venv/bin/python -I -m crewkit.wake stop <crew> || true"
```

`<crew>` is the console command that runs the crew, since the hook writes it into the cron prompt. Every
crew's hook goes into the one user settings file, so all of them run at each Stop of every session. A crew
scopes its hook with `--workspace <rel>`, repeatable: the hook then speaks only when the session's cwd, or a
folder above it, holds `<rel>`. The cwd is the Stop event's `cwd` (present in `claude -p` 2.1.333,
measured on 2026-11-30), else the last `cwd` a transcript row recorded; a session with neither is not the
crew's. `<rel>` is a path relative to the workspace root, with no `..`. The hook
reads the session's transcript forward once. With work in flight and no live wake cron, it prints
`{"decision": "block", "reason": ...}`, naming up to five tasks (each label cut to 60 characters) and the
exact CronCreate. A live wake cron is one whose prompt names this session's id and `wake check`, whichever
crew's command runs it, so one cron serves every crew's hook; it is created and not deleted, inside the expiry Claude Code gave it, and not a one-shot that has fired. Claude Code writes a
`cost-state` row as it exits (seen on 2026-11-17 before a resume), and at that row every task and every
session-only cron ends, since both died with the process. With nothing in flight and a wake cron alive, it
prints a `systemMessage` naming the CronDelete. It prints nothing under `stop_hook_active`, on any error, and
past its 3 s alarm. Claude Code continues a session a Stop hook blocks and sets `stop_hook_active` on the next
stop, so the hook blocks once per turn: measured with `claude -p` 2.1.332 on 2026-11-30
(`tests/fixtures/wake/probe.jsonl`). Claude Code may fire a recurring job late, by up to half its period.

`wake check --session <id> [--quiet-after 30m] [--json]` prints one row per task in flight (id, label, kind,
age, last write, deadline, flag) and exits 1 while any row is `silent` or `overdue`. A shell whose command
`guard.deadline` bounds is judged by that deadline alone: `ok` before it and `overdue` 60 s past it, however
long its output file goes unwritten, since a bounded shell that redirects its work to its own log writes the
output file only at the end. A shell with no parsed deadline, and every agent, is `silent` once its file has
had no write for the quiet period. An agent whose last notification was interim ("waiting on its own
background work") is closed once its own work is done: its `agent-<id>.meta.json` says `"finished": true`,
was written no earlier than its transcript, and one scan of that transcript finds nothing in flight. A
missing or unreadable meta file or transcript keeps the row, and that scan follows no agent of its own. A
SendMessage resume tracks the agent again. Every crew built on `crewkit.app` answers `<crew> wake`; a crew on its own
dispatch table maps `wake` to `crewkit.wake` in it. `crewkit doctor` warns when neither `timeout` nor
`gtimeout` is on PATH.

Not covered, each a choice of where the line sits:

- `tail -f` is refused even when a pipe would bound it; a stream belongs in Monitor. `x & fg` is refused,
  since a shell without job control has no `fg`.
- The list rule is per simple command, so a bounded pipe needs a head on each side
  (`timeout 1h make | timeout 1h tail -5`) or one `sh -c` around both, even where the reader would end at
  EOF. A `$(...)` in an unquoted here-document body runs outside the head and is not read.
- Detached work is matched by flag on `docker`, `podman`, `docker-compose`, `podman-compose`, `screen` and
  `tmux`. An option of `docker run` the guard does not know is read as taking a value, which can shift the
  image and read a container's own `-d` as the run's. `docker start`, `tmux -c` and `tmux run-shell -b`
  are not read.
- The `wait` test is positional: `x & false && wait`, and a `wait` inside a function never called, pass.
  A script a shell reads from a file (`sh run.sh`, `cat f | sh`, `curl ... | sh`) is not read.
- A `task_status` attachment that says `completed` is not final. On 2026-11-03 an agent went from a waiting
  notification through a `completed` snapshot to a final notification nine minutes later, with no resume
  between, so an agent whose children end with no later notification stays in flight until its meta file
  and own transcript show it settled, or a status SendMessage resumes it.
- Two crews whose markers both sit at or above one cwd each block, each naming its own cron; arming either
  silences both.
- A Monitor is neither a task in flight nor a wake. Its result (`taskId`, `timeoutMs`, `persistent`) carries
  no launch status, so the hook asks for the cron even while a Monitor would wake the Lead.
- A Claude Code process that dies without its `cost-state` row (a crash or a kill) leaves its session
  crons counted live until their expiry.
- An agent's silence is judged by its transcript's mtime, so an agent blocked inside one long tool call
  reads as silent.
