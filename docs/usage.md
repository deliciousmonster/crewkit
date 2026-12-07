# Token use and API price

`crewkit.usage` reads Claude Code's transcripts for a folder and reports what a run used: each API call
once (Claude Code writes one row per content block, each with the whole call's usage), its context, its
tokens and its price at API list rates by model (`PRICES`: input, 5-minute and 1-hour cache writes,
cache reads, output; fast mode doubled). `report(session, turn, command=, budgets=)` covers the last
turn, every turn, or the cycle since a command such as `/example`; `line(rep)` is the cycle's closing
line, `Tokens this cycle: 54.1k · API price: $0.02`; `by_key([rep, ...])` totals the subagents whose
label names a key, a Linear ticket by default (`Build: ABC-123`). The price is what the calls would
cost on the API, not what a Claude plan bills. Through a crew's command, `<crew> usage` prints the last turn, the
cycle (`--line`), every key's row and the total (`--keys`, or a bare call when the spec's `usage.default` is `keys`)
or one key's line (`--ticket ABC-123`).

A report selects every agent its window spawned at any depth: one named by an `Agent` call or result in
the window, and one whose `parentAgentId` names a selected agent. One set of call ids spans the whole
report, the Lead's window and every selected agent, so a call a fork replays from its parent counts once,
where it is first visited; under `"all"` that set spans the session. A call is keyed by its message id,
`requestId` or `uuid`, else by its file and byte offset, and rows split on newlines only, since JSON
leaves U+2028 unescaped. Each call is priced in integer nano-dollars, `nanos` beside every `usd`
(the Lead, each agent, the total and each `by_key` row), and `usd` is `cycle_usd(nanos)`, so a ticket's
figure and the cycle's line over the same calls print the same cents. Against 0.14.1, totals rise on
sessions with depth-2 agents, and a per-agent or per-ticket figure can fall where a fork's replayed
calls now count in the window that first visits them. `session_path(id)` returns the one transcript
named by a session id, so a crew's command can take `--session` instead of guessing by mtime.

`python -I -m crewkit.stopline <skill>` is that line as a Claude Code `Stop` hook: after each reply in a
cycle started by typing `/<skill>`, it prints `{"systemMessage": "Tokens this cycle: …"}`, counted by
the rule above over the Lead and every selected agent. It reads only the bytes appended since its last
run, keeping its place, its call ids and its sums in `~/.cache/crewkit/stopline/<session>-<skill>.json`
(`$XDG_CACHE_HOME` when set; mode 0600, no prompt or reply text), and recounts from the start when the
transcript was replaced or rewritten. It prints nothing before a typed `/<skill>`, after another
installed crew's skill was typed later, when the reply's last call is not yet in the transcript after
three tries 100 ms apart, or past its 1.5 s budget (a 3 s alarm ends it outright); it never fails the
hook. The command names the crew's own interpreter with `-I`, so the folder Claude Code runs it in
can't shadow `crewkit`, and `|| true` keeps a crew without a `.venv` silent. A crew pinned below 0.15.0
has no hook; `crewkit doctor` warns when the crew's `.venv` can't import it. Through the crew's own
launcher `uv run` syncs `.venv` first, so the row reads `[warn]` mainly from `crewkit doctor --root <clone>`.
