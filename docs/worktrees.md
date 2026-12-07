# Worktrees

A worktree lives beside its repository, never inside it:

```
~/src/app/                    the repository
~/src/app.worktrees/fix-42/   its worktrees, one per branch
```

Inside the repository (`.claude/worktrees/`, Claude Code's default) a worktree is a second copy of the code that
linters, test runners and editor indexers read, that Node resolves packages through, and that deleting the
repository deletes with it. One folder shared by every repository avoids that but loses which repository and session
each worktree belongs to, so nobody can clean it up without checking each one.

- On Claude Code, `crewkit setup` installs a `WorktreeCreate` and `WorktreeRemove` hook, so the worktrees Claude
  Code makes itself (a subagent's `isolation: "worktree"`, `claude --worktree`, `EnterWorktree`) go beside the
  repository on a branch `worktree-<name>`. The remove hook takes a worktree away only when it holds no
  uncommitted or unpushed work, and never forces.
- `crewkit worktree add <repo> <name>` makes one there by hand; `list` shows each worktree of a repository and
  what removing it would lose; `prune` removes those that lose nothing and their merged branches; `move` brings
  worktrees made inside the repository beside it. `prune` and `move` show their plan and act on `--yes`.
- Each crew's subagent rules carry the same rule, for the agents and repositories crewkit's hook doesn't reach.
- With Claude Code's sandbox on, sandboxed commands write only inside the working folder, so a worktree beside it
  needs the parent in `sandbox.filesystem.allowWrite`. Worktrees the hook makes are created by the hook, outside
  the sandbox.
