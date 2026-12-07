---
name: crewkit
description: "Install, build and manage agent crews with crewkit. Use when the user types /crewkit, optionally followed by setup, install <owner/repo or URL>, new [name], tool <crew>, workspace <crew> <folder>, list, upgrade <crew>, uninstall <crew> or doctor, or asks to install a crew, build a new crew, add a tool to a crew, rebuild a crew's workspace, or set crewkit up."
---

# /crewkit

crewkit builds and runs **crews**: a team of agent roles for one kind of work (a job search, open-source maintenance,
a research desk), each crew its own git repository with its own slash command. This session is the owner's agent;
the owner is the person typing. Every crewkit command prints what it found and then `next:` lines addressed to you.
Do what each `next:` line says, in order, and never do what it says waits on the owner without their answer.

Run `crewkit` exactly as written, every call. If `command -v crewkit` prints nothing, the launcher is not on PATH:
use `~/.local/bin/crewkit`, and tell the owner to add `~/.local/bin` to PATH.

## Rules that hold in every command

- Ask the owner before anything that installs software, writes into this agent's configuration, creates a
  repository, or sends anything anywhere. crewkit's `--yes` flags mean "the owner said yes to the plan just shown";
  never pass one on your own judgment.
- Show the owner crewkit's plan as it printed it (the skills, agents, hooks and permissions a crew would add),
  not a summary of it.
- Ask one question at a time unless the questions are independent; put the option you'd recommend first.
- Never edit files inside the crewkit clone. A crew's files are the owner's; edit them only in `new` or when asked.

## /crewkit or /crewkit setup

Run `crewkit setup`. It installs /crewkit for this agent, checks prerequisites, and lists the crews it finds. Then
follow its `next:` lines: the crews folder (default: beside the crewkit clone), how a crew's headless runs bill
(`plan`, the owner's own sign-in to this agent, or `api`, a key), and anything missing. For a missing prerequisite,
tell the owner what it's for and the command that installs it, and run that command only on their yes.

## /crewkit install <owner/repo | URL>[@tag]

1. Run `crewkit install <source>`. It clones the crew into the crews folder at its newest release tag, builds its
   environment and lints its config. It runs none of the crew's code and installs nothing.
2. Show the owner the plan it printed and ask whether to install. Say what "guard enforced" or "guard advisory"
   means for this agent: enforced, a hook denies each tool call a role may not make; advisory, the role rules are
   instructions the model is asked to follow.
3. On their yes, run `crewkit install <source> --yes`: the crew's tests, then the install.
4. Tell the owner to restart the agent, then start the crew with its slash command in the folder it should work in.

## /crewkit new [name]

Build a new crew by running crewkit's crew interview, which asks, checks and records each answer, and drafts the
parts that need judgment (the flows, the connections, the roles) for the owner to accept, edit or redo.

1. Make a scratch folder for the spec, then run `crewkit interview next crew --out <scratch>/crew.spec.yaml --agent`.
   It prints the open question as JSON.
2. Relay each question to the owner with AskUserQuestion: its `ask`, its `why`, its `options` with the `default`
   first and marked (Recommended). Record the answer with `crewkit interview answer crew --out <same> <id> <value>`
   (`-` reads a multi-line value from stdin; no value takes the default). It prints the next question, or
   `{"done": true}`.
   - `kind: confirm`: show the owner the `draft` whole. On their yes, `answer <id> --accept`; for a change,
     `answer <id> -` with the edited YAML; to try again, `answer <id> --redo "<what to change>"`.
   - `kind: draft`: crewkit hands you the drafting. Read its `prompt`, write the value it asks for (YAML for a
     mapping), and `answer <id> -` with it; the same check holds it, and the owner confirms it next.
   - `default_prompt`: the default is yours to propose (the terminal asks its model). Write what the prompt asks,
     offer it to the owner as the first option, marked (Recommended), and answer with what they choose.
   - `errors`: say what was wrong and ask again. Never answer for the owner.
3. When it's done, show the owner the spec plainly: the roles and what each does, the model each runs on and who
   pays for it, what it connects to, what it writes, when it runs, and the acts it will always stop and ask about.
   A change is another `answer` (`crewkit interview status crew --out <same>` lists what's answered).
4. Run `crewkit new <name> --spec <scratch>/crew.spec.yaml`. It writes the crew into the crews folder as a new git
   repository with one commit: its version-2 `crew.spec.yaml`, the config and frame generated from it, its skill and
   flows, rendered briefs, and a contract test. The domain sources the owner named are declared in its
   `knowledge/sources.yaml`; fetch them with `crewkit knowledge --crew <crews folder>/<name> sync`, then draw the
   crew's notes from them with the ingest flow (`crewkit knowledge guide`, run with `--crew`), and commit
   (`git -C <it> add -A && git -C <it> commit -m "knowledge: the domain sources and their notes"`).
5. Ask whether to install it for this agent now (`crewkit install <crews folder>/<name> --yes` after showing the
   plan), and separately whether to create a GitHub repository for it. A new repository is private unless the owner
   says otherwise, and is created only with `gh repo create` on their yes.

From then on `crew.spec.yaml` is the crew's source: edit it and run `crewkit spec generate` in the crew, never the
generated config, `main.py`, `guard.py` or `[tool.crewkit]` tables. `crewkit spec extract <crew>` writes a spec for a
crew that has none, from its config and pyproject.

## /crewkit tool <crew>

Add a tool to a crew with crewkit's tool interview, in the crew's clone (`crewkit list` names its folder):

1. `crewkit interview next tool --out <scratch>/tool.yaml --agent`, run from the crew's folder, prints the first
   question. Relay each as in **/crewkit new**: its name (a command word the crew doesn't have), what it does, the
   skill file that teaches it, the paragraph that teaches it, and the workspace files it writes, if any.
2. `crewkit tool add <crew folder> --answers <scratch>/tool.yaml --check` lists what it would write; on the owner's
   yes, run it without `--check`. It writes the module and its test, adds the command to `crew.spec.yaml`'s `cli:`
   and regenerates `main.py`, appends the paragraph to the skill file, and adds a layout `files:` rule for anything
   it writes. Then fill the module's `run` and its test, and run the crew's tests.

`crewkit tool check <crew folder>`, and every crew's contract test, fail when a command no skill teaches, or a skill
teaches `<crew> <word>` that is no command.

The crew grows the same way in two other places, each through `crew.spec.yaml` and checked before anything is written
(`--check` lists the files; run it again without on the owner's yes):

- `crewkit flow add <crew folder> <name> --title T --role R [--purpose ..] [--reads ..] [--tools ..]` writes a flow's
  frame (title, **Reads:** and **Tools:** lines, a first step to replace) and gives it to the role; then write its
  steps with the owner, and `<crew> lint` holds its **Tools:** line to what the role may use.
- `crewkit onboard add <crew folder> --id I --ask Q --file F --field D [--type T] [--default V]` asks the owner one
  more thing when a workspace starts: the question joins `interviews/onboard.yaml`, its row the layout's
  `onboard.writes`, and the field the template's copy of the file.

## /crewkit workspace <crew> <folder>

A crew's workspace is a rebuildable thing: the layout's `generate:` names the functions that compute its derived
files, and its `files:` names who writes every other file. `<crew> workspace verify <folder>` rebuilds it twice in a
scratch folder and passes when the second rebuild changes nothing and every file has a rule; report what it lists
as refreshed, added and dropped. `<crew> workspace rebuild <folder> <new folder>` writes the rebuilt copy, `apply`
refreshes the derived files in place on the owner's yes, and `extract` prints the onboarding answers a workspace
holds, which `onboard` writes into a fresh one. `<crew> workspace resolve <folder>` says whether it is started and
which release last built it; when that is older than the crew's, `<crew> workspace upgrade <folder>` runs the layout's
`upgrades:` steps and refreshes it. Never touch an owner's sources: the rebuild copies them.

## Models

`crewkit model show <crew folder>` lists each role's and flow's model and whether each provider's `plan` and `api`
billing is ready on this machine. To change one, edit the crew's `crew.spec.yaml` (or its `models.yaml`,
`agents.yaml` `model:`, `tasks.yaml` `model:`), rerender with `<crew> render`, and run its tests.

## /crewkit list, upgrade <crew>, uninstall <crew>

- `crewkit list`: the crews in the crews folder, the release each is at, and whether it is installed.
- `crewkit upgrade <crew>`: shows the commits and any change to what install writes (hooks, permissions, agents)
  between the crew's release and its newest. Show the owner, and on their yes run `crewkit upgrade <crew> --yes`;
  it tests the new release and reinstalls, or stays where it was if the tests fail.
- `crewkit uninstall <crew>` (or `crewkit remove <crew>`): removes what install added to this agent (its skill, agents,
  hooks and permissions) and keeps its folder.

## Worktrees

A worktree lives beside its repository, at `<repo>.worktrees/<name>`, never inside it and never in a folder shared
across repositories. Make one with `crewkit worktree add <repo> <name>`, not `git worktree add`. When the owner asks
to clean up worktrees, run `crewkit worktree list <repo>` and `crewkit worktree prune <repo>`, show them the plan,
and run it with `--yes` on their word; `crewkit worktree move <repo>` brings worktrees made inside the repository
beside it the same way.

Once a day, the first time /crewkit runs, run `crewkit update` for crewkit itself and tell the owner in one line if
a newer crewkit release exists; updating crewkit is rerunning its install.sh, on their yes.
