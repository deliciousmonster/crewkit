---
name: crewkit
description: "Install, build and manage agent crews with crewkit. Use when the user types /crewkit, optionally followed by setup, install <owner/repo or URL>, new [name], list, upgrade <crew>, uninstall <crew> or doctor, or asks to install a crew, build a new crew, or set crewkit up."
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

Build a new crew by interviewing the owner, writing a crew spec, and generating the crew from it.

1. Run `crewkit new --guide`. It prints the spec format and an example; read it whole.
2. Interview the owner in rounds (below), recording answers as you go in `crew.spec.yaml` in a scratch folder. Ask,
   don't assume; propose a default in each question so a short answer works.
3. Show the owner the spec, plainly: the roles and what each does, the model each role and flow runs on and who
   pays for it, what it connects to, what it writes, when it runs, and the acts it will always stop and ask about. Revise until they approve it.
4. Run `crewkit new <name> --spec <path to crew.spec.yaml>`. It checks the spec, writes the crew into the crews
   folder as a new git repository with one commit, renders it, and runs its tests. If the check fails, fix the spec
   and run it again.
5. Ask whether to install it for this agent now (`crewkit install <crews folder>/<name> --yes` after showing the
   plan), and separately whether to create a GitHub repository for it. A new repository is private unless the owner
   says otherwise, and is created only with `gh repo create` on their yes.

The interview rounds. Each round is a few questions; skip what an earlier answer already settled.

1. **Purpose.** What work should the crew do, for whom, and what does a good week of it produce? What is the crew
   called, and what should its slash command be?
2. **Flows.** The repeatable jobs inside that work. For each: what starts it, its steps, what it produces and where.
3. **Roles.** Who does each flow. A role per distinct skill or context (a scout reads widely, a writer drafts, a
   reviewer checks); fewer is better. For each: its goal, how careful it must be (tier deep, standard or light), and
   whether several may run at once.
4. **Models.** Which model each role runs on, and any flow that should differ from its role. Propose the default
   from each role's tier (deep Opus, standard Sonnet, light Haiku), then ask whether any role or flow should use
   another model or provider: a cheaper model for reading at volume, a stronger one for judgment, another provider
   for a second opinion. For another provider, ask for the model id at each tier it is used for (never guess one;
   the owner or the provider's docs name it) and record it under `models.providers`. Say how each provider bills:
   `plan` through its own CLI and the owner's sign-in there (a subscription: `claude`, `codex`), or `api` through its
   key (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`), and which the owner has. A role at another provider
   still runs as a Claude subagent so the guard checks its tools, and hands its drafting and judging to its model.
5. **Connections.** What each role needs to reach: the web, files, a browser, mail, a calendar, an issue tracker,
   an MCP server, a CLI. Name the MCP server and the tools on it. Mark anything that writes or sends.
6. **Approvals.** Every act that leaves the machine or can't be undone (send, post, submit, pay, push, delete).
   Each becomes a guarded act: the crew stops and the owner approves each one.
7. **Outputs and workspace.** The folders the crew's workspace keeps, and what each holds.
8. **Schedules.** Anything that should run on its own: what, and when (a cron line).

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
