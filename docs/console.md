# The console: a crew's local web UI

A crew runs through a coding agent, and everything it knows lives in the owner's workspace as files. That works
for doing the work and badly for seeing it. With forty postings in flight, an owner wants a board: what to triage,
what waits on them, what needs a follow-up. They want a button for the inbox run and a form for the scout's
targets, not a chat turn for each. That page is the console, served from the owner's machine.

Every crew needs the same server, action runner and page shell, so those live in crewkit as
`crewkit.console`. What the page shows and which buttons it has are particular to the crew, so the crew declares
them in a seventh config file, `ui.yaml`, and supplies the data through its own commands.

## What it holds to

- **The workspace is the record.** It keeps no state of its own. It reads the workspace's files and
  writes only by running the crew's own commands, so a derived file (employmentcrew's `status.md`) is still
  rebuilt from its source, and the guard still sees every write a model makes.
- **Nothing outward without the owner.** No button submits an application, sends mail or publishes a profile. Those
  acts already stop for approval inside the agent session, and the console hands them to a session rather than
  routing around the stop.
- **Local only.** It binds 127.0.0.1, answers only a request that carries the token it printed at start, and
  refuses a `Host` header that isn't loopback, which closes DNS rebinding. Owner data never leaves the machine.
- **No build step.** Standard library and yaml, like the rest of crewkit's core. It's one HTML file with plain
  JavaScript.

## `ui.yaml`

It sits in the crew's `config/` beside the other six. It's optional; `crewkit lint` checks it against
`crewkit.schema` when it is there.

```yaml
title: Job search
workspace: facts/facts.yaml        # the file that marks a workspace; --ws or the cwd, walked up to it

providers:                         # crew commands that print JSON; {ws} is the workspace's path
  lanes:
    command: [ui, lanes, --ws, "{ws}"]
    watch: [log, scout]            # layout path names; a change to any refreshes what reads it

views:
  - id: pipeline
    title: Pipeline
    kind: board                    # board | table | markdown
    provider: lanes
  - id: status
    title: Applications
    kind: markdown
    path: status                   # a layout path name, read as a file

actions:
  - id: tracker
    label: Rebuild the tracker
    mode: tool                     # tool | headless | session
    command: [tracker, --ws, "{ws}"]
  - id: inbox
    label: Read the inbox
    mode: headless
    prompt: /employ inbox

config:
  - id: targets
    title: Scout targets
    path: targets
```

Each view's `kind` fixes the JSON shape its provider prints. For a `board` it's
`{"columns": [{"id", "title", "items": [{"id", "title", "subtitle"?, "url"?, "fields"?: {name: value}}]}]}`, a
`table` is `{"columns": [name, ...], "rows": [[value, ...], ...]}`, and a `markdown` view names a layout path
instead of a provider. Each provider runs as `<crew> <command...>`, the crew's own console script, with a 30-second
limit; one that fails or prints anything but JSON shows its error in the view and nowhere else.

## Actions

Each action is a button, and its `mode` says what runs:

| Mode | What runs | For |
|---|---|---|
| `tool` | `<crew> <command...>` in the workspace, no model | rebuilding a derived file, a report, any check |
| `headless` | `claude -p "<prompt>"` in the workspace, through `crewkit.agent_sdk.connect`'s billing gate, with the crew's hooks | a flow that runs to its end without the owner |
| `session` | an interactive agent session with the prompt typed in, or a request queued for the Lead's next wake | a flow that stops for the owner: a survey, an approval |

Each run gets an id, its output streams to the page, and it's kept in the server's memory for the life of the
process. One run at a time per workspace: a second button waits until the first ends. During a headless run it holds a lock
file in the workspace that `crewkit.wake` reads, so a live agent session and the console never both write the log.

Whether a flow is `headless` or `session` is the crew's call, and the test is whether it ever asks the owner
anything. employmentcrew's Inbox files mail and drafts replies without asking, so it can run headless; its Scout
surveys the owner on which postings to pick, so it can't.

## Updates

On load the page opens one server-sent event stream. Behind it, the server polls the modification times of every path a view reads,
once a second, and names the views whose paths changed; the page refetches those. Polling keeps it portable and
dependency-free, and a workspace is a few hundred files.

## Starting it

Each crew's console script answers `console`: `employmentcrew console [--ws <path>] [--port N] [--open]`. It finds
the workspace, prints `http://127.0.0.1:<port>/?t=<token>`, and serves until interrupted. Only
that process knows the token. Provider and tool commands run through the same console script that started the server.

## employmentcrew on it

employmentcrew supplies two providers and the declaration.

`employmentcrew ui lanes` projects `applications/log.json` and the scout's surveys into three columns:

- **Triage**: postings surveyed and neither picked nor declined. Pick and Decline write the log the way the scout
  flow's step 5 does.
- **Action**: tailored or held, waiting on Apply or the owner's approval, linked to the application's folder.
- **Followup**: applied with no confirming mail (`inbox unconfirmed`), interviewing or in an assessment, a reply
  draft waiting, outreach with no pick.

Triage needs one change to the scout first. Its surveys are prose in `applications/scout/<date>.md` today, and a
posting reaches `log.json` only once it's picked or declined. So the scout will write each survey as JSON beside the
prose, with the posting, its score and its folder.

`employmentcrew ui inbox` reports the last inbox run from `state/scout-runs.yaml`, what was filed and archived,
the unconfirmed applications, and the drafts waiting. Only the session reads Gmail, through its connector; the console
reads what the session filed.

Of the buttons, Inbox, the quiet check, `resume <title>` and Pangram run headless; Scout, Apply, LinkedIn, Outreach,
Interview and Record are `session`. Config forms cover `targets.yaml`, `companies.yaml` and the inbox rules in
`workspace.yaml`. `facts.yaml` stays read-only in the console: every resume and form answer is drawn from it, and
it changes only through Interview and Record.

## Build order

1. crewkit: the server, `ui.yaml` in the schema and lint, `board`, `table` and `markdown` views, `tool` actions,
   config files shown read-only. Tested against a fixture crew in `tests/`; examplecrew stays what `crewkit new`
   writes byte for byte, so it gains a console only when the generator does.
2. employmentcrew: the scout's JSON surveys, the `lanes` and `inbox` providers, Pick and Decline.
3. `headless` actions through the billing gate, the run log and the workspace lock.
4. `session` actions and editable config forms, each write validated by the crew's own loader.

## Open questions

- For a `session` action, the console can open a terminal with the agent started, or queue a request the running Lead picks up on
  its wake cron. Opening one works with no session open; the second keeps one Lead per workspace.
- One console per workspace, or one serving every workspace of every crew in the crewkit home.
- Headless runs bill by the backend `crewkit setup` recorded. Whether the console should show the account a run is
  about to bill before its first headless run.
