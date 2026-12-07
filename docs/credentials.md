# Credentials

> Decided by the owner on 2026-12-07. Ships in crewkit 0.50.0.

Some knowledge sources sit behind a login: a private repository, a docs site for paying customers, an internal wiki.
Connecting to one takes a key, and a key is the one thing an agent should never hold. It would end up in a
transcript, a journal entry or a note, and from there in a commit. So crewkit splits the two jobs. The owner says
where keys are kept and which source uses which key; crewkit's own process reads the key when it connects; and no
agent reads it, in any form, because the guard hook refuses the call.

## Where keys live

A workspace's `state/workspace.yaml` names the files and folders that hold keys. Every crew's onboarding asks for
them after the knowledge sources, and each answer is named here:

```yaml
credentials:  # where keys are kept: the crew uses them and never reads them (crewkit.credentials)
  - {path: "~/.ssh/", holds: "ssh keys"}
  - {path: "../.env", holds: "the project's API tokens"}
```

Relative paths are read from the workspace, as a `dir` source's is. Only `path` and `holds` are allowed (the key
itself is never written here), and `workspace verify` names any other field. Because the list belongs to the
workspace rather than to one source, the guard covers every connection a crew makes, not only knowledge sources.

| Command | What it does |
|---|---|
| `<crew> credentials --ws <ws> list` | The locations named |
| `<crew> credentials --ws <ws> add <path> [--holds "..."]` | Names a file or folder |
| `<crew> credentials --ws <ws> remove <path>` | Stops naming it |
| `<crew> credentials --ws <ws> ask` | What the Lead asks the owner, as JSON: where keys live when none is named, then each source that needs one |

## The guard

On PreToolUse, crewkit's guard hook (`crewkit.hook`, which every crew runs) reads the `credentials:` of each
workspace at or above the working folder and denies a call that would touch one:

- Read, Edit, Write, NotebookEdit, Grep or Glob at or under a location;
- a Bash or Monitor command that names one: the absolute path, the `~` or `$HOME` form, or the path relative to the
  working folder. The command is read as written as well as through the shell reader, so `base64 < key` is caught
  even though the reader drops redirections.

Only `<crew> credentials ...` is let through, since it records where a key is and reads nothing. Its `exec` is
the one exception, held to the rule below. On Claude Code,
where the hook runs, this holds; elsewhere it's an instruction in the brief and nothing more. I'd call the guard
a strong backstop rather than a sandbox: a command that builds a path at run time (`cat $(echo ~)/.ssh/id`) gets
past a text match, and the defense there is that a role has no reason to try.

## A key a command uses

A command-line tool the crew drives (vercel, gh, a cloud's CLI) usually signs in with a key in an environment
variable. A location that is one file holding one key names that variable as `env`:

```yaml
credentials:
  - {path: "~/.config/vercel/TOKEN", holds: "Vercel token", env: VERCEL_TOKEN}
```

`<crew> credentials --ws <ws> exec -- vercel deploy` runs the command with `VERCEL_TOKEN` set from the file, and the
agent sees the command's output and never the key. The guard reads the command after `exec --` like any other, so a
rule on `vercel deploy --prod *` still holds it, and it refuses an `exec` whose command reads variables back
(`printenv`, `env`, `$VERCEL_TOKEN`), which would print the key. `credentials add <file> --env NAME` names one, and
the onboarding interview takes `{path, holds, env}` as an answer.

## A source's credential

In `knowledge/sources.yaml`, a workspace source names the key it connects with:

```yaml
  - name: partner-docs
    kind: web
    url: https://docs.partner.example/
    credential: {path: "~/.config/partner/token", use: token}
```

`knowledge --ws <ws> credential <name> <path> --use <how>` writes it, and refuses a path under none of the named
locations, so a key the guard doesn't cover is never used. Each kind takes these:

| `use` | Kind | What crewkit does with the file |
|---|---|---|
| `ssh-key` | git | `GIT_SSH_COMMAND="ssh -i <file> -o IdentitiesOnly=yes"` |
| `token` | git | An `Authorization` header through `GIT_CONFIG_*`, never on the command line |
| `token` | web | `Authorization: Bearer <token>` on every page |
| `cookies` | web | A Netscape `cookies.txt` exported from a signed-in browser |
| `netrc` | web | The site's login from a `.netrc` file, as basic auth |

Every git call runs with `GIT_TERMINAL_PROMPT=0` and ssh in batch mode, so a missing key fails rather than waits on a
prompt nobody sees. When `knowledge sync` is refused for want of a credential (an auth error from git, or a 401 or
403 on a site's start page), it marks the source `blocked` with the reason, and `credentials ask` lists it with the
question to relay. Naming its credential clears the mark.

On 2026-12-07 the owner ruled that a crew's own sources take no credential. Its repository is public and can't
name the owner's paths, and an environment variable would make a crew's domain knowledge depend on whoever happens
to run its sync; `lint` names a crew source with a `credential`.
