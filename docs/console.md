# The console: a crew's local web UI

Crews run through a coding agent, and everything one knows lives in the owner's workspace as files. That suits an
owner who lives in a terminal; many don't. The console is one local web page over a crew's workspaces: what the crew
has in flight, the questions it's waiting on, and buttons for the crew's own commands.

The server, the page and the question channel are the same for every crew, so they live in crewkit as
`crewkit.workspace.console`. What the page shows and which buttons it has are the crew's, so the crew declares them in
`config/ui.yaml` and supplies the data through its own commands.

## What it holds to

- **The workspace is the record.** The console keeps no state of its own. It reads the workspace's files and writes
  only by running the crew's commands, so a derived file is still rebuilt from its source.
- **Words for the owner.** Labels, questions and errors are written for someone who doesn't know the crew's commands.
  A provider that fails says what to do about it, and the command line it ran goes in a detail the owner can open.
- **Local only.** It binds 127.0.0.1, answers only a request that carries its token, and refuses a `Host` header that
  isn't loopback, which closes DNS rebinding.
- **No build step.** Standard library and yaml in the server; one HTML file with plain JavaScript for the page.

## `ui.yaml`

It sits in the crew's `config/` beside the other six. It's optional; `crewkit lint` checks it against
`crewkit.crew.schema` when it is there.

```yaml
title: Reports

providers:                         # crew commands that print JSON; {ws} is the workspace's path
  drafts:
    command: [drafts, --ws, "{ws}", list]
    watch: [drafts]                # layout path names; a change to any refreshes what reads it
  questions:
    command: [questions, --ws, "{ws}", list]
    watch: [notes]

views:
  - id: drafts
    title: Drafts
    kind: board                    # board | table | markdown | questions
    provider: drafts
  - id: questions
    title: Questions for you
    kind: questions
    provider: questions
    answer: [questions, --ws, "{ws}", answer, "{id}", --state, "{state}"]   # the owner's words on stdin
  - id: guide
    title: How this works
    kind: markdown
    path: guide                    # a layout path name

actions:
  - id: rebuild
    label: Rebuild the index
    mode: tool
    command: [index, --ws, "{ws}"]
  - id: connect
    label: Connect the mailbox
    mode: tool
    command: [mail, --ws, "{ws}", setup, --stdin]
    fields:                        # asked on the page; their values go to the command's stdin as JSON
      - {id: address, label: Address}
      - {id: password, label: App password, kind: secret}
    status: mail-status            # a provider saying what is set up
    undo: {label: Disconnect, command: [mail, --ws, "{ws}", forget]}

config:
  - id: settings
    title: Settings
    path: settings                 # a layout path name, shown read-only
```

Each view's `kind` fixes the JSON shape its provider prints. A `board` is
`{"columns": [{"id", "title", "items": [{"id", "title", "subtitle"?, "url"?, "fields"?: {name: value}}]}]}`, a
`table` is `{"columns": [name, ...], "rows": [[value, ...], ...]}`, and a `markdown` view names a layout path
instead of a provider. Each provider runs as `<crew> <command...>`, the crew's own console script, with a 30-second
limit.

## Actions

Each action is a button that runs `<crew> <command...>` in the workspace, with no model. One runs at a time per
workspace: a second button, or an answer saved while one runs, waits until the first ends. `confirm: true` asks before
it runs.

Fields are optional; declaring them turns the button into a form. A `secret` field is a password box: what the owner
types goes from the page to the server to the command's stdin, as JSON, and nowhere else. It is not in the command's
arguments (which other processes can read), the run record the page polls, or any file, and the page clears the box
once it sends.

An action whose setup persists names a `status` provider and an `undo` command, so the page shows what is set up, with
Change and the undo button, instead of an empty form that looks as if nothing happened.

## Questions

A `questions` view reads a provider that prints `{"questions": [{id, topic, question, notes, answer, answered, by,
state}]}` and saves each answer by running its `answer` command with the owner's words on stdin, `{id}` and
`{state}` (answered, or deferred for Not now) filled in. That serves questions left for an owner who wasn't there:
crewkit's own `sdlc questions` and `sdlc answer` over `sdlc/interview.md`, and a crew's `questions` store
(`crewkit.interview.questions`).

## Updates

On load the page opens one server-sent event stream. Behind it, the server checks the modification times of every
path a view reads, once a second, and names the views whose paths changed; the page refetches those. Polling keeps it
portable and dependency-free, and a workspace is a few hundred files.

## More than one workspace

One console serves every workspace its owner has added, of any crew, with a switcher in the page's header.
`<crew> console [--ws <folder>] [--name <name>] [--port N] [--open]` adds a workspace and serves the list;
`<crew> console add | remove | list` keeps the list without serving; `crewkit console` serves it alone. The port is
3000, or the next free one when 3000 is taken. The list and the page's token live in
`~/.config/crewkit/console.yaml`, readable by its owner alone, so the address stays the same between starts. A
workspace that can't be loaded (its crew uninstalled, its folder moved) stays in the switcher, greyed, with the reason.

Each workspace keeps its own crew, `ui.yaml` and runs; only the server and its token are shared. Anyone who opens the
page sees every workspace on it, since the console has no sign-in per person: two people who shouldn't see each
other's work each use their own login, and each login runs its own console.
