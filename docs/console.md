# The console: a crew's local web UI

Crews run through a coding agent, and everything it knows lives in the owner's workspace as files. That suits an
owner who lives in a terminal. Many don't: a job seeker who has never opened Claude Code still needs to see forty
postings in flight, answer the crew's questions, approve an application and add a company's board. For that owner the
console is the crew. Every flow starts from a button, every question the crew asks appears as a form, and every
setting is a form too. Nobody types a command after setup.

Every crew needs the same server, action runner, question channel and page shell, so those live in crewkit as
`crewkit.console`. What the page shows and which buttons it has are particular to the crew, so the crew declares them
in a seventh config file, `ui.yaml`, and supplies the data through its own commands.

## What it holds to

- **The workspace is the record.** The console keeps no state of its own beyond the questions waiting on the owner,
  which it also keeps in the workspace. It reads the workspace's files and writes only by running the crew's own
  commands or flows, so a derived file (employmentcrew's `status.md`) is still rebuilt from its source, and the guard
  still sees every write a model makes.
- **Nothing outward without the owner.** No button submits an application, sends mail or publishes a profile. A flow
  that reaches one of those acts stops and asks, as it does in a terminal, and the console shows the ask as an
  approval naming exactly what will happen. Only the owner's click lets it go on.
- **Words for the owner.** Labels, questions and errors are written for someone who doesn't know the crew's
  commands. A provider that fails says what to do about it ("Claude isn't signed in on this Mac: open Claude and sign
  in"), and the command line it ran goes in a detail the owner can open.
- **Local only.** It binds 127.0.0.1, answers only a request that carries its token, and refuses a `Host` header that
  isn't loopback, which closes DNS rebinding. Owner data never leaves the machine except through the flows that
  already send it (the model, Gmail, the browser).
- **No build step.** Standard library and yaml in the server; one HTML file with plain JavaScript for the page. A
  `flow` action needs the `agent-sdk` extra.

## `ui.yaml`

It sits in the crew's `config/` beside the other six. It's optional; `crewkit lint` checks it against
`crewkit.schema` when it is there.

```yaml
title: Job search
workspace: facts/facts.yaml        # the file that marks a workspace
asks: asks                         # layout path name of the folder the waiting questions are kept in

providers:                         # crew commands that print JSON; {ws} is the workspace's path
  lanes:
    command: [ui, lanes, --ws, "{ws}"]
    watch: [log, scout]            # layout path names; a change to any refreshes what reads it

views:
  - id: pipeline
    title: Pipeline
    kind: board                    # board | table | markdown | questions
    provider: lanes
    item_actions: [pick, decline]  # buttons on each card; the action gets the card's id as {item}
  - id: interview
    title: Interview
    kind: questions                # the questions waiting from the flows named, then the history
    flows: [interview]
    history: interviews            # a layout path; its markdown files, newest first

actions:
  - id: tracker
    label: Rebuild the tracker
    mode: tool                     # tool | flow
    command: [tracker, --ws, "{ws}"]
  - id: interview
    label: Start an interview round
    mode: flow
    prompt: /employ interview
  - id: resume
    label: Build a resume for a title
    mode: flow
    prompt: /employ resume {title}
    inputs:                        # filled in on the page before it runs
      - {id: title, label: Job title, kind: text}
  - id: pick
    label: Apply
    mode: tool
    command: [ui, pick, --ws, "{ws}", "{item}"]

config:
  - id: targets
    title: What to search for
    path: targets
    write: [ui, write-targets, --ws, "{ws}"]   # gets the form's JSON on stdin; validates, writes, or refuses
    form:
      - {id: titles, label: Job titles, kind: list}
      - {id: places, label: Where, kind: list, help: "Cities, countries or Remote"}
      - {id: min_pay, label: Lowest base pay, kind: number}
```

Each view's `kind` fixes the JSON shape its provider prints. For a `board` it's
`{"columns": [{"id", "title", "items": [{"id", "title", "subtitle"?, "url"?, "fields"?: {name: value}}]}]}`, a
`table` is `{"columns": [name, ...], "rows": [[value, ...], ...]}`, and a `markdown` view names a layout path
instead of a provider. Each provider runs as `<crew> <command...>`, the crew's own console script, with a 30-second
limit.

Each config entry with a `form` is edited as a form; one without is shown read-only. Its `write` command, not the
console, decides what a valid file is, so the crew's own loader stays the only code that writes it.

## Actions

Each action is a button, and its `mode` says what runs:

| Mode | What runs | For |
|---|---|---|
| `tool` | `<crew> <command...>` in the workspace, no model | rebuilding a derived file, picking a posting, adding a board, any check |
| `flow` | the crew's skill with `prompt`, through `crewkit.agent_sdk.connect`'s billing gate, in the workspace, with the crew's hooks | anything the crew does with a model |

Its `inputs` (text, a URL, a choice) are asked on the page and replace `{name}` in its command or prompt.
Each run gets an id and its progress streams to the page: for a `flow`, the steps it reports and the agents it
starts, not the transcript.

One run at a time per workspace: a second button waits until the first ends. Each run holds a lock file in the
workspace that `crewkit.wake` reads, so a terminal session and the console never both write the log.

## Questions and approvals

A `questions` view reads a provider that prints `{"questions": [{id, topic, question, notes, answer, answered, by,
state}]}` and saves each answer by running its `answer` command with the owner's words on stdin, `{id}` and
`{state}` (answered, or deferred for Not now) filled in. That serves questions left for an owner who wasn't there:
crewkit's own `sdlc questions` and `sdlc answer` over interview.md, and a crew's own store, such as employmentcrew's
fact bank. The rest of this section is about questions a running flow asks.

Every crew flow already asks its owner through `AskUserQuestion`: up to four questions, each with a header, two to
four options with descriptions, multi-select where answers coexist, and a free "Other" answer. The console renders
that shape and doesn't ask flows to change.

Each `flow` run passes a `can_use_tool` callback to the Agent SDK. When the flow calls `AskUserQuestion`, the callback
writes the questions to the `asks` folder (`<id>.json`: the run, the flow, the questions, asked when), the page shows
them, and the callback waits. The answers go back as the tool's input, and the flow carries on as if they'd
answered in a terminal. Any permission the crew's tools mark `ask`, or an act the guard holds for the owner, comes
through the same callback and shows as an approval: what will happen, where, and Approve or Decline.

Owners answer when they get to it, perhaps the next morning, so a question waits in the `asks` folder, not in memory.
If the console stops while a run waits, the next start resumes the flow's session from its id, with the answers as
the owner's next message. Any question older than the crew's limit (a week by default) is closed, and the flow's
record says it went unanswered. Beside every view the page shows a count of what's waiting on the owner beside every view, so a question asked by a scout run is seen
as soon as the owner opens the page.

## Updates

On load the page opens one server-sent event stream. Behind it, the server polls the modification times of every path a
view reads, once a second, and names the views whose paths changed; the page refetches those. Polling keeps it
portable and dependency-free, and a workspace is a few hundred files. New questions and a run's progress come down
the same stream.

## Starting it

An owner who doesn't use a terminal never starts it by hand. `<crew> console install` writes a login item (a
launchd agent on macOS, a systemd user unit on Linux) that serves one workspace on a fixed port at login, with its
token in a file only the owner can read, and a shortcut on the Desktop and in Applications that opens the page. Its
first page checks what the crew needs (Claude signed in, the Chrome extension connected, the crew installed) and
says in plain words what's missing. Someone comfortable with a terminal still sets the machine up once: crewkit, the crew, Claude's sign-in and the
Chrome extension. `<crew> console [--ws PATH] [--port N] [--open]` serves one by hand on port 3000, or the next free port when 3000 is taken.

## Forms and secrets

An action may declare fields, which turn its button into a form. A `secret` field is a password box: what the owner
types goes from the page to the server to the command's stdin, as JSON, and nowhere else. It is not in the command's
arguments (which other processes can read), the run record the page polls, or any file, and the page clears the
box once it sends. An agent working in the workspace never sees it, because it is never written where the agent
reads. employmentcrew's Connect email is the first: an address and a Gmail app password, which its `mail setup
--stdin` checks by logging in once and then keeps in the macOS Keychain.

An action whose setup persists names a `status` provider and an `undo` command, so the page shows what is set up
(Connected: the crew reads job mail at ...) with Change and Disconnect, instead of an empty form that looks as if
nothing happened.

## More than one workspace

One console serves every workspace its owner has added, of any crew, on port 3000, with a switcher in the page's
header naming each and what's waiting in it. `<crew> console --ws <folder> --name <name>` adds a workspace and
serves the list; `<crew> console add | remove | list` keeps the list without serving; `crewkit console` serves it
alone, which is what the login item will run. The list and the page's token live in `~/.config/crewkit/console.yaml`,
readable by its owner alone, so the address stays the same between starts. A workspace that can't be loaded (its
crew uninstalled, its folder moved) stays in the switcher, greyed, with the reason.

Each workspace keeps its own crew, `ui.yaml`, lock and runs; only the server and its token are shared. Anyone who
opens the page sees every search on it, since the console has no sign-in per person: two people who shouldn't see
each other's searches each use their own macOS login, and each login runs its own console. Only one can hold port
3000, so the second takes the next free port.

## employmentcrew on it

Its views, in the order the page lists them:

- **Today**: what waits on the owner (questions, approvals, replies to send, follow-ups due) and what the crew did
  since the last visit.
- **Pipeline**: three columns from `applications/log.json` and the scout's surveys.
  - *Triage*: surveyed and neither picked nor declined. Apply on a card tailors a resume and prepares the
    application; Decline writes the log the way the scout flow's step 5 does.
  - *Action*: tailored or held, waiting on Apply or the owner's approval, linked to the application's folder.
  - *Followup*: applied with no confirming mail, interviewing or in an assessment, a reply draft waiting, outreach
    with no pick.
- **Questions for you**: what the crew still wants to know, from the fact bank's `questions:`, each under the
  role or field its answer would fill and with what an answer adds. The owner answers in her own words and the
  answer is saved verbatim at once (`employmentcrew facts answer`); the crew's next run turns it into facts and
  files the question, with the facts it became, in `interviews/<date>.md`. Start a round runs the Interview flow
  for new questions. A crew session with no owner present leaves its questions here instead of waiting.
- **About the search**: the SDLC `interview.md`'s questions, which are about the search itself, answered the same
  way (`crewkit sdlc answer`).
- **Inbox**: the last inbox run, what was filed and archived, the unconfirmed applications, and the drafts waiting to
  be sent from Gmail.
- **Searches**: `targets.yaml` as a form: titles, levels, places, pay, knockouts, the lowest fit score worth showing.
- **Boards**: the companies in `companies.yaml` with their tags, an Add a company field that takes a careers page
  URL (the crew finds the board), Remove, and the catalog's cross-company sources as switches.
- **Resumes and profile**: the base resumes with their PDFs, Build for a title, and LinkedIn sync.
- **Activity**: the journal and the console's runs.

Its buttons cover every flow the skill has: check for new jobs (the quiet check), scout one source or company, check
mail, apply to a posting by URL, build a resume, LinkedIn sync, outreach, interview, record, the Pangram check.
`facts.yaml` stays read-only: every resume and form answer is drawn from it, and it changes only through Interview and
Record, whose questions the owner answers here.

Two changes in the crew come first. First, the scout writes each survey as JSON beside its prose (the posting, its score,
its folder), since its surveys are prose in `applications/scout/<date>.md` today. And `targets.yaml` and
`companies.yaml` each get a `ui write-*` command that validates a form's JSON and writes the file.

## What isn't verified yet

- crewkit's pinned Agent SDK (0.2.183) has `can_use_tool`, an allow result that replaces the tool's input, and session
  resume; that much is read from its types. That `AskUserQuestion` reaches the callback in a headless run and takes
  its answers as replaced input is expected, not measured.
- Apply, LinkedIn sync, Outreach and the Google and Meta scouts drive Chrome through the Claude in Chrome extension.
  Whether a session the SDK starts connects to the extension is not known yet. Until it is, those buttons would hand
  off to Claude Code.
- Any flow waiting a day on an answer holds a Claude Code process the whole time. Resume makes that safe to stop; how
  long to hold one before stopping it is a choice to make from use.

## Build order

1. crewkit 0.26.0 (released): the server, `ui.yaml` in the schema and lint, `board`, `table` and `markdown` views,
   `tool` actions, config shown read-only.
2. A spike on the two unknowns above, against the pinned SDK and a live sign-in. Its answer decides whether a
   Chrome flow runs in the console or hands off.
3. crewkit 0.27.0: `flow` actions through the billing gate, questions and approvals with the `asks` folder and
   resume, action `inputs`, `item_actions`, config forms with `write`, the `questions` view, and the run lock.
   `headless` and `session`, declared in 0.26.0 and never run, give way to `flow`.
4. employmentcrew: the scout's JSON surveys, the providers and write commands, and its `ui.yaml` with the views
   above.
5. crewkit 0.28.0 (released): one console over every registered workspace with a switcher, port 3000, and action
   `fields` with `secret` values on stdin (employmentcrew's Connect email).
6. crewkit 0.29.0 (released): an action's `status` and `undo`, so a set-up action shows what it set up.
7. Next: `console install` (the login item and shortcuts) and the first-run checks.

## Open questions

- Settled 2026-12-04: one console serves every workspace on the machine, with a switcher (More than one workspace).
- Whether a flow that needs Chrome should wait in the console for the extension to connect, or say so and stop.
