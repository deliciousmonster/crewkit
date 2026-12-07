# Installing a crew's skills from a clone

A user with access to the crew's repo clones it anywhere, tells their Claude Code agent "install the skill", then runs `/<skill> <target dir>`. The mechanics live here; the crew declares what it ships in its own `pyproject.toml`.

A crew with a spec writes these tables from it. When the spec's `install:` is a mapping, `crewkit spec generate`
writes what every crew installs (`[tool.crewkit]` from the name, skill and command; `[tool.crewkit.flows]`; the guard
on `PreToolUse` with one matcher for every crew, and on `SubagentStop` when `guard:` has a `stop`; the stopline; the
wake check, scoped to the layout's settings file), and the mapping names only what is the crew's own:

```yaml
install:
  repo: owner/examplecrew                 # optional
  hook: uv run --project {crew_path} examplecrew memory state   # optional SessionStart command
  permissions: ["Bash(examplecrew *)"]    # optional
  hooks: [{event: Notification, command: "..."}]                  # optional, after crewkit's
  prerequisites: [{name: poppler, level: soft, binaries: [pdftotext], hint: brew install poppler}]
```

The tables it writes:

```toml
[tool.crewkit]
skills = ["example"]           # required: folders under skills_dir, each holding a SKILL.md
name = "examplecrew"           # default: [project] name; names ~/.config/<name>/ and <NAME>_HOME
skills_dir = "skills"          # default
repo = "owner/examplecrew"     # named in install errors, so a missing GitHub access is clear
agents_dir = "agents-claude"   # optional: *.md copied to .claude/agents/, {crew_path} substituted
hook = "uv run --project {crew_path} python -m crew status"  # optional SessionStart command; in a hook,
                                 # {crew_path} goes in shell-quoted, so the template leaves it unquoted

permissions = ["Bash(uv run *)"]  # optional settings.json permissions.allow entries, {crew_path} substituted
bin = ["<console script>"]        # optional: a launcher in ~/.local/bin (or $CREWKIT_BIN) running
                                 # `uv run --quiet --project <clone> <script> "$@"`; doctor warns when it is off PATH;
                                 # the first is the command every hint names (without one, `uv run --directory <clone> crewkit`)
[tool.crewkit.flows]             # what `crewkit lint` and `<crew> flow` read; every crew's flows are in skills/<skill>/flows/
tools = "src/<crew>/config/tools.yaml"   # the capabilities, as crewkit.agents reads them
crew = "src/<crew>/config/crew.yaml"     # roles.<role>.claude_code.flows names each role's flows
path = "skills/<skill>/flows/{flow}.md"  # where a flow's file is, {flow} its name

[[tool.crewkit.hooks]]           # optional, any number: any Claude Code hook event, with an optional matcher
event = "PreToolUse"
matcher = "Bash"
command = "python3 {crew_path}/guard.py pre"

[[tool.crewkit.hooks]]           # the cycle's usage line after every reply (crewkit 0.15.0 or later)
event = "Stop"
command = "{crew_path}/.venv/bin/python -I -m crewkit.stopline <skill> || true"

[[tool.crewkit.prerequisites]]   # optional; level is "hard" (fails doctor) or "soft" (warns)
name = "poppler"
binaries = ["pdftotext", "pdfinfo"]   # any one on PATH satisfies it; omit for a manual note
level = "soft"
hint = "brew install poppler"
```

```
crewkit install   [--root CLONE] [--scope user|project] [--target DIR] [--force]
crewkit uninstall [--root CLONE]
crewkit doctor    [--root CLONE]
crewkit update    [--root CLONE] [--force]
crewkit lint      [--root CLONE]
```

`lint` checks each role's flows against the tools the role holds (see [flow tool declarations](flows.md#flow-tool-declarations)), prints one `[FAIL]` row per problem and exits 1 on any. It reads the `[tool.crewkit.flows]` table `crewkit spec generate` writes.

`update` reports, and changes nothing: whether the crew's clone is current, ahead, behind or diverged from its upstream (`git ls-remote`, no fetch, so when the remote's tip is a commit the clone hasn't fetched it can't tell behind from diverged, and says the remote has moved on since the last fetch and names the fetch that tells which), and whether the crewkit tag the crew's `[tool.uv.sources]` pins is older than crewkit's newest tag; a pin that is not an x.y.z tag, or a remote with none, reads `not checked`, since there is nothing to compare. The first line is `update: something is behind`, `update: up to date`, or, when part of the check could not run, what it did and did not look at (`update: the crewkit pin not behind; the clone not checked`), and a later line names the step to take where there is one to name (a diverged clone is the owner's to reconcile); moving the pin stays a crew change (bump, `uv lock`, tests, `install`). The answer is kept in `~/.config/<crew>/update-check.json` for the rest of the day while the clone's commit and the pin are the ones it checked, so a pull or a new pin asks again (`--force` asks again too); a check that can't reach the remote says `not checked` and is not kept. A kept answer that is JSON but not an object, today's answer without a list of lines, one that can't be read, and a remote that no longer has the branch the clone tracks each stop with one line and exit 1, writing nothing (`--force` replaces a kept answer); text that is not JSON at all, such as a write cut short, is asked again and replaced, like an answer from an earlier day, another clone, another commit or another pin. An answer that can't be written is noted under the report. A crew's skill runs it first thing in a session.

Run from the clone, `--root` is found by walking up to the nearest `pyproject.toml` with `[tool.crewkit]`. A crew exposes the same through its own CLI with `sys.exit(crewkit.install.main(argv, root=CREW_ROOT))`, where `CREW_ROOT` comes from the crew package's real path (`Path(__file__).resolve()`), never from skill text.

`install` runs `doctor` (hard: uv, git, Python 3.11 or newer; soft: what the crew declares, and, when a hook runs `crewkit.stopline`, that the crew's `.venv` imports it, ``[warn] stopline hook - run `uv sync` in <clone>`` when not; exit non-zero only on a hard miss), writes `~/.config/<crew>/crew-path`, and symlinks `<crew>/skills/<name>` into `~/.claude/skills/` (`--scope user`, the default) or `<target>/.claude/skills/` (`--scope project`). A link already pointing at the clone is left alone; any other existing path stops the install unless `--force`, which moves it aside as `<name>.bak-<timestamp>`. Every link, agent file and launcher (a link to nothing counts as one that is not ours) is checked, and `agents_dir` with them, before the first one is made: each that conflicts is listed in one `conflicts found, nothing installed:` message in the doctor's `[FAIL]` form, and a file where a folder must be made (which `--force` does not move) is listed with them. Agents, hooks and permissions apply only when declared; `settings.json` is merged after a timestamped backup. When the crew declares hooks or permissions, or an earlier install recorded settings entries, `install` and `uninstall` read `settings.json` and every other installed crew's `install.json` before they change anything; a `settings.json` that is a link to nothing or not a JSON object stops either one with nothing installed or nothing removed, and so does one that holds the wrong type where the crew reads or writes it (`hooks` not an object, a hook event the crew declares or recorded not a list, `permissions` not an object, `permissions.allow` not a list), listed as `[FAIL]` rows under `conflicts found, nothing installed:` or `nothing removed:`; a part the crew never touches is not checked. The crew's own `install.json` is read first, every time, and a link to nothing, text that is not a JSON object, or a list there in a shape `install` never writes (`links: null` after a hand edit) stops either one the same way. Another crew's `install.json` is read as far as it parses: a missing or null list counts as empty, a hook record with no group protects nothing, and the output names what it skipped. `~/.config/<crew>/install.json` records each link with its target, each agent file with a hash of the text written, and only the hooks (each with its event) and permissions the install added. A later `install` removes a recorded hook group or permission the crew no longer declares, so a changed matcher replaces its group instead of joining it; an entry the user had stays, and so does one another installed crew's `install.json` still records (a crew that declares an entry already present records it too, so the other dropping it leaves it). `uninstall` removes a link only while it still points at the clone, an agent file only while its text is unchanged, and only the settings entries recorded; an entry the user already had stays. It names what it leaves, including any path `--force` moved aside; it also leaves the stop line's state under `~/.cache/crewkit/stopline/`. Only the hook prunes that folder, so once the last crew declaring it is uninstalled nothing does; remove it by hand with `rm -r ~/.cache/crewkit/stopline` (under `$XDG_CACHE_HOME` when that is set). A second run changes nothing. macOS and Linux only; Windows is unsupported.

A crew's repository may be private. Without access, `uv run` fails while fetching it, before crewkit starts, so the access message comes from uv and git; each crew's Quickstart says so before the first command.

A skill finds the crew in this order: `$<CREW>_HOME` (name upper-cased, `-` as `_`), then `~/.config/<crew>/crew-path`, then two levels up from the real path of the skill's own directory. `crewkit.install.resolve_crew_path(crew, skill_dir)` implements it.

A crew depends on it by tag:

```toml
[tool.uv.sources]
crewkit = { git = "https://github.com/deliciousmonster/crewkit", tag = "v0.45.0" }
```
