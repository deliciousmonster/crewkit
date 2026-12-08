# Changelog

Each release is an annotated git tag, `vX.Y.Z`; a consumer pins it in `[tool.uv.sources]`. The
"Consumers" line says what moving a pin to that release changes. Entries before 0.16.0 are
summarised from the tag messages and release commits.

## 0.55.2 (2026-12-08)

- The interview function `found_sources` is registered under its own name; the decorator sat on `vcs_default`, so
  every onboard interview offered `commit`, `ask` or `none` as the default knowledge sources.
- A role's or task's `model:` reaches the headless CrewAI run: `crewkit.builder` resolves each through
  `crewkit.models` and no longer hands the key to CrewAI's agent or task config.
- `crewkit.models.run` calls Claude through `claude_headless`, the argv `crewkit.plan_llm` uses: no tools, MCP
  servers, settings or saved session, in an empty folder, with the API key kept out of the plan's environment.
- LiteLLM is in the `run` extra, which `crewkit model run --backend api` imports.
- crewkit's README is a user's path through it: Install, Create a New Crew, Import an Existing Crew, Deploy New Crew
  Workspace, Add Crew to Existing Workspace, Full Crewkit CLI and License. `crewkit.standard` holds crewkit's
  README to those sections (`CREWKIT_README_SECTIONS`) and a crew's to its own six, unchanged; how crewkit works
  lives in `docs/`, and how to work on it in `AGENTS.md`.

Consumers: none. A crew whose onboard interview uses `found_sources` offers the folders it finds once it moves its
pin.

## 0.55.1 (2026-12-07)

- `vcs_base_default` and `vcs_merge_default` offer what the workspace's state/workspace.yaml already records before
  reading git, so onboarding a workspace again keeps the owner's base branch and merge rule.

Consumers: none.

## 0.55.0 (2026-12-07)

- A writing connection may carry `standing:`, the owner's approval in advance in their words and with its conditions.
  Only then may a role hold it, it gets no approval asked each time, and the skill lists it under "Acts the owner
  approved in advance". `crewspec.check` refuses a role holding a writing connection without one, a blank one, one on
  a connection that doesn't write, and an approval whose rules a standing connection already covers.
  `crewspec.connection_rules` is the one place a connection's tool rules are worked out.
- Onboarding records the account the crew acts as: `account_github` (default: the login `gh` is signed in as) and
  `account_git_author` (default: git's `user.name <user.email>` in the folder), both optional, written to
  state/workspace.yaml's `account:`. `workspace resolve` returns it, and the generated skill has the Lead check `gh`
  and the commit author against it before anything writes to GitHub or commits.

Consumers: optional. A crew built on the template can add the two `account_*` questions and their `onboard.writes`
entries; a crew spec can give a connection `standing:` where its owner approved the act in advance.

## 0.54.0 (2026-12-07)

Comparing a generated workspace with one a crew had kept for months showed two gaps in what `crewkit new` writes.

- A generated crew's map names every folder a workspace keeps: `state/workspace.yaml`, `state/decisions.md`,
  `knowledge/` and `archive/` beside `state/state.md`, `journal/` and `evidence/`, and its workspace template starts
  `state/decisions.md`.
- Onboarding records how the folder is versioned: `vcs.kind` from what the folder shows (git, drive or none), and two
  questions after `vcs`, the branch the record's changes reach (`vcs_base`, default origin's default branch or the
  branch checked out) and whether they reach it directly or by a pull request (`vcs_merge`, default `pr` when there is
  an origin).
- An interview's text question may be `optional: true`: a blank answer settles it.

Consumers: optional. A crew built on the template can add the `vcs_base` and `vcs_merge` questions and their
`onboard.writes` entries (`vcs.base`, `vcs.merge`); one that already asks for them keeps its own.

## 0.53.5 (2026-12-07)

- A flow names a folder only where the slash ends the word or leads to a file (`plans/ entry`, `changes/<date>`,
  `plans/a.md`); 0.53.4 read a git ref like `origin/dev` as a folder `origin/` and refused the flow.

Consumers: none.

## 0.53.4 (2026-12-07)

Two live crew interviews from the same answers drafted different flows, connections, roles and `never` lists. Each
run's `never` list missed a production path the other covered, and one named the record folder `agents/` as an
output. What a draft decides stays the owner's to confirm; these checks no longer depend on it.

- A cli connection that writes declares `never:`, what its command must not run (the acts that reach production,
  publish, or delete what others share), beside the rules it may; the generated config refuses every connection's
  `never` to every role, and `crewspec.check` refuses a writing connection without one. The connections prompt asks
  for it. crewkit's own list adds the remaining forms of a git force-push.
- `crewspec.check` refuses `agents/` as an output of a project crew, and a flow whose `starts` or steps name a
  folder that no flow writes (the project's own folders, like `app/` and `docs/`, and a source's `paths` aside).
- crewkit's prompts, comments and docs name no platform a crew might be built for; examples use a made-up `acme`.

Consumers: none; it changes what `crewkit new` generates and checks.

## 0.53.3 (2026-12-07)

- The crew interview's flows prompt names the folders every workspace keeps and says what the crew learns goes in
  `knowledge/`, so a draft never gives notes a second home (`notes/`).

Consumers: none; only `crewkit new` reads the prompt.

## 0.53.2 (2026-12-07)

- The project's own repository, declared as a source, reads its documentation (README files and `docs/`-like
  folders) unless `paths` names more, so ingest never hands a reader the project's code.
- An outline indexes documents only (`.md`, `.mdx`, `.txt`, `.rst`, `.adoc`, and names like `LICENSE`); 0.53.1
  indexed `.gitignore` as a page.

Consumers: none.

## 0.53.1 (2026-12-07)

- `workspace init --spec` walks the onboarding interview from its open question, so a second run after adding the
  answer it stopped on picks up there; an answer the workspace already holds that the spec contradicts is reported,
  never overwritten. 0.53.0 re-answered every question and was refused on the first one already closed.

Consumers: none.

## 0.53.0 (2026-12-07)

Generating a crew and a workspace from files, end to end, found 25 places where a person had to step in; this
release closes them.

- Knowledge sources. A git source clones one commit deep with blobs on demand, sparse to its `paths`, and its
  submodule is marked `shallow` (`.gitmodules` is now in the crew standard). A `dir` source takes `paths`, reads only
  tracked files inside a checkout and never the workspace's own record. Declaring the project's own repository makes
  a `dir` source of the checkout. Default names are a repository's name or a site's brand and what it holds
  (`mylib`, `example-docs`; no dots), and a site's default scope is its URL. `knowledge sync` rewrites the outline
  and `sources.md`. A spec's `knowledge:` and the onboarding `sources` answer take mappings (`{url, paths, limit,
  refresh}`).
- The crew spec. `record: folder | project` (a project crew keeps its record in `agents/`, and its onboarding looks
  for knowledge in the project), asked by the crew interview. `outputs` never names a folder every workspace keeps.
  The `never` question drafts rules from the purpose and connections, and the connections prompt says how to name a
  connection and write one rule for every package manager. `crewkit spec check <file>`; `spec generate` also
  renders. `crewkit new` commits `uv.lock` and fills the crew's command into its onboarding interview.
- The guard matches a command run through a launcher (`npx`, `npm exec --`, `pnpm dlx|exec`, `yarn dlx|exec`, `bunx`,
  `<crew> credentials exec --`) by the command it launches.
- Credentials. A location may name `env`, and `<crew> credentials --ws <ws> exec -- <cmd>` runs a command with that
  key in its environment; the guard refuses an `exec` that would print it. The onboarding answer takes `{path,
  holds, env}`.
- Onboarding asks about version control (`vcs`: commit, commit-push, ask, none; a clone with an origin defaults to
  commit), and `<crew> workspace init <ws> --spec <file>` answers the interview from a file and onboards.

Consumers: regenerate from the spec (`crewkit spec generate .`), and add the `vcs` question to the onboarding
interview (the template has it) unless the crew already asks `vcs.commit` and `vcs.push`. A crew source named with a dot gets a new default name only when declared again;
rename existing ones in `knowledge/sources.yaml` by hand if wanted.

## 0.52.0 (2026-12-07)

- `knowledge outline [name]` indexes a whole source without a reader: one `knowledge/<source>/outline-<folder>.md`
  for each folder (a folder of more than 150 pages by its subfolders), listing every page's title and its second-
  and third-level sections, each linked to the original: the live page and its anchors for a site, the file on
  GitHub at the pinned commit for a repository, the file itself for a folder, and the saved copy's sections for a
  page a crew flow reads. Run after every sync; the next run rewrites it.
- The ingest guide's notes are an index of their topic with detail on its key points, each point linked to its
  place in the original, copied from the outline. A note's name never starts with `outline-`.

Consumers: none; `knowledge outline` is new, and the guide says when to run it.

## 0.51.0 (2026-12-07)

- The browser (docs/browser.md). Every onboarding asks whether Claude in Chrome is installed, and
  `state/workspace.yaml` records it (`browser: {agent: claude-in-chrome|none, decided}`; `<crew> browser --ws <ws>
  status | set`). `workspace resolve` carries `browser: {agent, check}`, and every crew's skill does what `check`
  says at each session start: ask when nothing is recorded, or call `tabs_context_mcp` and hold the browser flows
  while it fails. The generated crew skill says so.

Consumers: add the `browser` question to the onboarding interview and the check to the skill's start (the template
and the generated skill have both).

## 0.50.0 (2026-12-07)

- Credentials (docs/credentials.md). A workspace's `state/workspace.yaml` names where keys are kept
  (`credentials: [{path, holds}]`), and crewkit's guard hook refuses any tool call that would read one: a file tool at
  or under it, or a shell command naming it. `<crew> credentials --ws <ws> list | add | remove | ask`; every
  onboarding asks for them after the knowledge sources.
- A workspace source can name the key it connects with: `credential: {path, use}` in `knowledge/sources.yaml`, set
  by `knowledge credential <name> <path> --use ssh-key|token|cookies|netrc`, and only under a named location.
  crewkit's process reads it when `knowledge sync` connects; git never prompts. A sync refused for want of one
  marks the source `blocked`, and `credentials ask` lists it. A crew's own sources take none.
- `knowledge sync` goes on past a source that fails, and exits 1 if any did.

Consumers: add the `credentials` question to the onboarding interview (the template has it).

## 0.49.0 (2026-12-07)

- A source note's frontmatter is the one every workspace note has: `name` (its file's), `description` and
  `metadata.type: reference`, then `sources:`. It had been `summary` and `load_when`, a second shape in the same
  folder; no source notes existed yet. `knowledge check` holds the new shape, and `knowledge/sources.md` lists each
  note by its description.

Consumers: none; write source notes in the shape `knowledge guide` gives.

## 0.48.1 (2026-12-07)

- `knowledge add` refuses a name whose notes folder, `knowledge/<name>/`, already holds something else (a crew's
  `roles/`, say), and the names `sources`.

Consumers: nothing to change.

## 0.48.0 (2026-12-07)

- A web source a crew flow fetches: `knowledge add <url> --via <flow> --copy <file>` declares a page behind a
  sign-in (a LinkedIn profile), and crewkit reads the copy that flow saves instead of crawling. `sync` refuses
  until the copy exists.
- Sources are in priority order: the first is the primary one (`knowledge add --first`), marked by `list` and
  `knowledge/sources.md`, and the ingest guide has the earlier source win where two disagree.

Consumers: nothing to change; declare a page your crew reads in the owner's browser with `--via` and `--copy`.

## 0.47.0 (2026-12-07)

- Knowledge sources, release two: the notes. A source's notes sit in `knowledge/<source>/<topic>.md`, each opening
  with a summary, a load_when and its citations. `knowledge plan` lists the files to read (only what changed since
  `knowledge done`), `knowledge index` writes `knowledge/sources.md`, and `knowledge check` (with `lint` and
  `workspace verify`) fails on a note without its frontmatter, a citation that doesn't resolve, or an out-of-date
  list. `knowledge guide` prints the ingest flow every crew carries.
- `workspace resolve` carries a `knowledge` field, `{sources, stale, behind}`, when the workspace declares sources.
  It replaces the wake row the design named, since the wake hook never runs on a schedule.
- The layout's BASE gives `knowledge/` a file rule, so a crew's layout needn't name it.

Consumers: have the Lead read `knowledge` from `workspace resolve` and offer `knowledge sync` or the ingest flow
(`<crew> knowledge guide`) for what it names.

## 0.46.2 (2026-12-07)

- `examples/examplecrew` regenerated at this version; 0.46.1's was written before its bump, so its own suite failed.

Consumers: nothing changes; pin 0.46.2 rather than 0.46.1.

## 0.46.1 (2026-12-07)

- `found_sources`, an interview function: the onboarding `sources` question's default is the folders of project
  knowledge the workspace already holds (`docs/`, `adr/`, `requirements/`, `context/` and their like), and with
  `up: true` the working folder that holds it. The crew template's onboarding uses it.

Consumers: `default: {fn: found_sources}` on your onboarding's `sources` question (`args: {up: true}` when the
workspace sits in its project's `agents/`).

## 0.46.0 (2026-12-07)

- Knowledge sources, release one of [docs/knowledge.md](docs/knowledge.md). A crew's clone and a workspace each
  declare sources in `knowledge/sources.yaml`: a folder read in place, a git repository (a submodule pinned in the
  home when it's in git, a cached clone otherwise), or a documentation site crawled into crewkit's cache and never
  committed. `<crew> knowledge --ws <ws> | --crew <clone> add | list | sync | check`, and `crewkit knowledge` with
  no crew. `sync` lists only what changed since the last fetch.
- `crewkit new`'s interview asks where the domain's knowledge lives, and the crew template's onboarding asks where
  the project's does; each answer is declared as a source. The layout's BASE rules name `knowledge/sources.yaml` and
  `knowledge/sources/`, and `lint` and `workspace verify` check sources.yaml's shape.
- `scripts/push.sh` runs `crewkit denylist` first and refuses to push on a hit. The design page went out
  with two private terms in it, which this would have stopped.

Consumers: add the `sources` question to `interviews/onboard.yaml` (as crewkit's template has it), and mention
`<crew> knowledge` where your skill lists crewkit's commands.

## 0.45.2 (2026-12-07)

- The crew template's README named `sdlc status --ws <folder>`, which the CLI refuses; it's `sdlc --ws <folder>
  status`. A test holds every doc, template and skill here to that order.
- `docs/standard.md`: the rules `crewkit.agents` writes for agents reach a crew's prompts through its renderer, never
  pasted into its own files.

Consumers: fix any `sdlc <command> --ws` in your docs and skills; render crewkit's agent rules rather than copying them.

## 0.45.1 (2026-12-07)

The README and the docs pages revised for length and plainness; no fact, command or code block changed, and the
README no longer says the spec and the example crew twice.

Consumers: nothing changes.

## 0.45.0 (2026-12-06)

One standard for every repository and workspace, written once and checked:

- `crewkit.standard` and `docs/standard.md`: what sits at the top of crewkit, a crew and a workspace; the sections a
  README (Quickstart, Usage, How it works, Workspace, Development, License) and an AGENTS.md (What this is, Install,
  Layout, Rules for working here) hold; CLAUDE.md as `@AGENTS.md` alone; a CHANGELOG entry for the current version.
- `crewkit lint` checks a crew's repository and its layout against it: a stray top-level file, a missing one, a file
  rule for a top-level pattern (`*.md`) or a folder the map does not name. `<crew> workspace verify` checks the
  workspace's AGENTS.md and CLAUDE.md.
- `BASE` names `.claude/` and `**/.gitignore`, so no crew repeats them; the generated layout no longer writes the
  `*.md` and `projects/` rules.
- `crewkit new` writes AGENTS.md, CLAUDE.md, CHANGELOG.md, LICENSE, the workspace template's CLAUDE.md, and a README
  in the standard's sections.
- crewkit's README is the overview in those sections; the reference moved to `docs/` (models, install, flows, sdlc,
  usage, background, library, modules, private terms, worktrees), and a test checks every relative link resolves.

Consumers: add AGENTS.md, CLAUDE.md and CHANGELOG.md; fold any other top-level file into README.md or AGENTS.md; put
the README and AGENTS.md sections in order; drop layout rules for `*.md`, `.claude/`, `**/.gitignore` and any
unmapped folder.

## 0.44.2 (2026-12-06)

- `sdlc next`, `status` and the session line name each deliverable by its workspace path (`sdlc/brief.md`,
  `sdlc/<slug>/brief.md`), so an agent reading them writes into `sdlc/`.

Consumers: none.

## 0.44.1 (2026-12-06)

- `BASE` names each deliverable again (`brief`, `interview`, `requirements`, `design`, `development`), now under
  `sdlc/`, so a console provider can watch `interview` as before.

Consumers: none.

## 0.44.0 (2026-12-06)

The SDLC deliverables in one folder, so a workspace's root is its map and folders:

- `brief.md`, `interview.md`, `requirements.md`, `design/` and `development.md` live in the workspace's `sdlc/`
  (`crewkit.sdlc.FOLDER`), and a workspace with several projects keeps each in `sdlc/<slug>/` (was `projects/<slug>/`).
  `sdlc init`, `workspace init` and `workspace migrate --sdlc` write them there, and `sdlc status` and `lint` name
  each project by its path (`sdlc`, `sdlc/<slug>`). `--project design` is refused.
- `BASE` has an `sdlc` path and one `sdlc/` file rule in place of the five deliverables' rules, and `SDLC_MAP`'s
  rows are `sdlc/...`.

Consumers: move a workspace's deliverables into `sdlc/`; write a layout's `sdlc.sources` targets as `sdlc/...`; name
the deliverables by their `sdlc/` paths in flows and templates.

## 0.43.0 (2026-12-06)

One way to find a workspace, one place for flows:

- A workspace is the folder holding its layout's settings file (`paths.settings`, `state/workspace.yaml`), under
  its `root` when it has one. `WorkspaceLayout.workspace_of(path)` finds it from inside it or from the folder that
  holds it, and `workdir_of(ws)` gives that folder back. `rebuild.Spec.root_of`, `layout.record`, the guard hook,
  the wake hook's `--workspace`, `crewkit sdlc` and the console all use this rule. The layout's `workspace.marker`
  and `workspace.root_of`, and ui.yaml's `workspace`, are gone; `crewkit lint` names a `workspace:` key other than
  `resolve`, `describe` and `commands`.
- `<crew> workspace init` starts the workspace under the layout's root in the folder named, and `<crew> workspace
  migrate [<folder>] [--from <dir>] [--sdlc] [--apply]` (crewkit.migrate) is every crew's. It rewrites the map only,
  so a rerun on a workspace in shape changes no byte.
- Every role policy carries the record place (`record`, was `workspace`) and the capability table (no
  `capabilities=` option), so a workspace's `roles:` binds in every crew. `render.role_policy` and
  `render.standard` take the layout instead of a marker path.
- Every crew's flows are in `skills/<skill>/flows/`: `install.flows` is gone, the generated `[tool.crewkit.flows]`
  always names that path, and `crewkit flow` and `crewkit lint` read the table without guessing.
- `crewkit sdlc --ws <path>` takes the path as the workspace; `<crew> sdlc` finds it by the crew's layout. The guess
  at `./agents` is gone.

Consumers: drop `workspace.marker`, `workspace.root_of` and ui.yaml's `workspace`; give a test workspace its
`state/workspace.yaml`; keep flows in `skills/<skill>/flows/`; pass the layout to `role_policy`.

## 0.42.0 (2026-12-06)

One form for everything, with no older form still read:

- crewkit's commands run under crewkit's names in every crew. `mail` joins the defaults (`sdlc`, `wake`, `console`,
  `workspace`, `flow`, `upload`, `usage`, `questions`, `mail`). A crew's `cli.commands` runs only its own code:
  `crewkit tool check` names an entry that runs crewkit's (an alias like `facts: crewkit.questions`, or a repeat).
  `app.listed` and the `word` a crewkit command took are gone.
- The legacy layouts are gone: a layout's `legacy` block, `migrate`'s relocate and lift (with its path rewriting),
  and the second record place the guard looked in. `WorkspaceLayout.place` is the record's one place, and
  `record(cwd)` returns its folder. roles.json carries it as `record` (was `layouts`). `migrate` gathers records kept
  elsewhere (`--from`), puts loose evidence and knowledge in shape, and with `sdlc` scaffolds the deliverables.
- The map is `{path: {holds, load_when?}}` only, and `crewkit lint` names a layout key no crewkit module reads.
  `WorkspaceLayout`'s `map_key` is gone; the map file is `paths.map`.
- `install:` is a mapping only; `crewkit spec extract` turns a hand-kept [tool.crewkit] table into one
  (`generate.install_mapping`).
- No crewkit code, layout or template names an OS's own files. A file the machine's global gitignore matches
  (`core.excludesFile`: Finder's `.DS_Store`, a Drive folder's `Icon\r` with `Icon?`) is never read, copied or
  written by a rebuild, a template copy or `migrate` (`crewkit.workspace.machine_ignores`, `ignored`, `files_under`).
  BASE keeps the build-output junk rules.

Consumers: take crewkit modules out of `cli.commands` and teach them under crewkit's names; drop `legacy`; read the
record place from `layout.place`; list the OS's files in the global gitignore, not the crew's.

## 0.41.0 (2026-12-06)

- The legacy layouts are deprecated: a layout's `legacy` block (the older `agents/<crew>/` record `migrate` moves
  from, and that `WorkspaceLayout.record` still finds for the guard) stays readable in this release, and `migrate`'s
  summary now says so on every plan that moves from one. A later release stops reading them; a workspace still in one
  migrates first (`<crew> workspace migrate <folder> --apply`).

## 0.40.0 (2026-12-06)

- `state/workspace.yaml` has one shape in every crew's workspace: `crewkit.workspace.SETTINGS` fixes its `vcs` block
  (kind git, drive or none; commit and push yes, no or ask; merge direct or pr; base, remote and decided as text),
  its `account` block (github, git_author, decided) and its `roles` block (what crewkit.hook reads). Any other
  top-level key is the crew's own. `settings_problems` names each value outside the shape, and `<crew> workspace
  verify` prints them and fails on one. A blank value passes; it is asked later.
- `workspace.policy` reads YAML's true and false in commit and push as yes and no.

Consumers: a workspace whose commit or push is free text moves the condition to base, merge, remote or decided.
An onboarding question that fills vcs.commit or vcs.push takes no free answer. developercrew 0.11.0 does both.

## 0.39.0 (2026-12-06)

- A crew's layout is read over `crewkit.layout.BASE`: the paths every workspace has (the map file as `map`, state,
  settings, decisions, journal, evidence, knowledge, archive and the SDLC deliverables), the junk rules (`.DS_Store`,
  `Icon\r`, `__pycache__/`, `.venv/`, `node_modules/`), and the rules for `design/`, `archive/`, the deliverables and
  `state/onboard*.yaml`, each after the crew's own. `crewkit lint` (the schema) names a path or rule that repeats it.
- One map form: `map: {path: {holds, load_when?}}`. A list of `{path, holds}` is still read, and lint names it.
  `WorkspaceLayout` drops the table style; every map renders as the rebuild renders it.
- `crewkit new` writes only the crew's own layout entries.

Consumers: take out of the layout what lint names, write the map as a mapping, and read paths through
`WorkspaceLayout` (or `crewkit.rebuild.crew_spec(root).layout`), not the raw file, so BASE's are there.
employmentcrew 0.13.0 (whose map file's name moves from `agents` to `map`) and developercrew 0.10.0 do this.

## 0.38.0 (2026-12-06)

- A spec's `install:` may be a mapping that names only what is the crew's own (`repo`, `hook`, `permissions`, `flows`,
  `hooks`, `prerequisites`); `crewkit spec generate` writes the rest of the `[tool.crewkit*]` tables the same way for
  every crew: the name, skill and command, `[tool.crewkit.flows]`, and the hooks every crew runs: the guard on
  `PreToolUse` with one matcher (`MATCHER`, which adds `Monitor`, `NotebookEdit`, `Workflow` and the cron tools where a
  crew's own matcher lacked them), on `SubagentStop` when `guard:` has a `stop`, the stopline, and the wake check scoped
  to the layout's workspace marker. `install:` as text is still spliced in as written.
- `crewkit new` writes `install: {}`, so a new crew gets the wake hook and the full matcher too; examplecrew moves to the
  mapping.

Consumers: replace `install: |` with the mapping and run `crewkit spec generate`, then `<crew> install` so
settings.json carries the new matcher (install replaces the crew's old hook groups). employmentcrew 0.12.0 and
developercrew 0.9.0 do this.

## 0.37.0 (2026-12-06)

- `<crew> sdlc` is crewkit's for every crew: after `init` it renders the workspace's map afresh through the crew's
  layout (`crewkit.sdlc.crew_main`), so a crew no longer wraps it to keep `AGENTS.md` current.
- `crewkit tool check`, and so every crew's contract test, flags a `cli.commands` entry that only repeats a command
  crewkit gives every crew (`usage: crewkit.usage`). A crew word that runs one of those commands under its own name
  (`facts: crewkit.questions`) is listed once in the crew's usage; both words still run.

Consumers: take out of `cli.commands` each entry `tool check` names, and any wrapper of `sdlc` that only refreshed
the map. employmentcrew 0.11.0 and developercrew 0.8.0 do both.

## 0.36.0 (2026-12-05)

- In agent mode, a question whose default a model would suggest carries `default_prompt` and `default_model`: the
  agent proposes it as the terminal's model would, so the crew interview gives the same spec through an agent as from
  a terminal (a test holds the two byte for byte).

Consumers: no change needed; a crew relaying an interview through an agent sees the new fields.

## 0.35.0 (2026-12-05)

- Onboarding writes documents. A `writes` field `.` is the whole file (a resume, a voice file), a path's `{dotted}`
  parts are answers (`resumes/base/{base.slug}.md`), and the layout's `onboard.after` names functions
  `function(ws, answers)` that `workspace onboard` runs once the answers are written. `extract` reads a document back
  unless it is still the template's copy.

Consumers: employmentcrew 0.10.0 makes the rest of onboarding an interview: the base resume, the voice and the
letters' key phrase are drafted and confirmed in it, and the record is built after.

## 0.34.0 (2026-12-05)

- `<crew> usage` reports per key: `--keys` totals every agent whose label names a key (a ticket, `Build: ABC-123`)
  across the folder's sessions, `--ticket <KEY>` prints one key's line, with `--key <pattern>` and `--since`; the
  spec's `usage.key` sets the pattern and `usage.default: keys` makes it what a bare call prints. `--dir` is `--ws`'s
  other name, sessions are found from the nearest folder Claude Code ran in, and `--line` alone means the cycle.
- A crew's own `workspace` word can stand in for one of crewkit's (developercrew's `resolve` and `init`), and its
  words are listed in `<crew> workspace --help`.

Consumers: developercrew 0.7.0 drops its own `usage` and `workspace` commands for crewkit's.

## 0.33.0 (2026-12-05)

- A crew adds its own words to crewkit's commands instead of keeping a command module of its own: a layout block's
  `commands: {word: "module:function"}` (under `workspace:`, `questions:` and the new `mail:`) runs the crew's function
  for that word, and everything else stays crewkit's. A `workspace` or `questions` word is `function(argv, ws_of)`;
  a `mail` word is a pair `(add_arguments(parser), run(m, ws, args))` over the connected mailbox. The layout's
  `workspace.root_of` names a crew's own way to find a workspace from a path.
- `<crew> questions` and `<crew> mail` take `--ws` after the command word as well as before it, as a crew's flows
  write it (`facts ask --about ... --ws <ws>`); 0.32.0 refused it there.
- A crewkit command's usage line names the crew's word for it (`employmentcrew facts`, not `questions`).

Consumers: employmentcrew 0.9.0 moves `workspace`, `facts` and `mail` to crewkit's. Any crew on 0.32.0 whose flows
put `--ws` after a `questions` or `mail` word should move.

## 0.32.0 (2026-12-05)

- The generic tools a crew needs move into crewkit, each answering through the crew's own command and configured by
  its spec: `<crew> flow` (crewkit.flow: a flow's head and sections, or the skill's rules.md), `<crew> upload`
  (crewkit.upload), `<crew> usage` (crewkit.usage, its command and role budgets from the spec's `usage:`),
  `<crew> questions` (crewkit.questions: the owner's open questions in a workspace store, the layout's `questions:`
  naming it) and crewkit.mail (IMAP, read-only, the app password in the Keychain; a crew adds commands over the
  mailbox). A crewkit module with `crew_main(argv, root, prog)` is called with the crew's clone.
- A workspace says what it is and what made it. The layout's `workspace:` names the marker that makes a folder a
  started workspace and the fields `<crew> workspace resolve` reads; `describe` adds a crew's own. `<crew> workspace
  init` starts one from the template; `upgrade` runs the layout's `upgrades:` steps newer than the release that last
  built it (`state/build.yaml`), then refreshes it. A crew's release comes from its clone's pyproject.
- Onboarding replays. A draft the relaying agent writes for an interview's inference slot is kept as the reply to that
  prompt (`state/onboard.replies.yaml`), and a recorded reply is replayed instead of asked for again, so the same
  inputs and the same answers onboard two folders to the same bytes. New interview functions: `files_at`,
  `newest_at`, `text_of` (a PDF, .docx or text file's text) and `answer_or_file`. `set_text` writes lists as blocks
  and takes a key list for a key that holds a dot.
- A crew grows without hand edits: `crewkit flow add` (a flow's frame, given to a role in the spec) and `crewkit
  onboard add` (one more onboarding question, its `writes` row and the template's field), beside `crewkit tool add`.
- `crewkit new` gives a crew a settings file (`state/workspace.yaml`, its marker), an onboarding interview
  (`interviews/onboard.yaml`: the owner and the goal) and a skill that starts a workspace through them.

Consumers: optional. A crew can point `flow`, `upload` and `usage` at crewkit's and delete its own; one with a fact
bank or mailbox of its own can build on crewkit.questions and crewkit.mail; `workspace resolve|init|upgrade` work once
the layout names a `workspace:` marker.

## 0.31.0 (2026-12-05)

- A workspace is rebuildable. A crew's layout names the functions that compute its derived files (`generate:`; `map`
  is crewkit's, the map between `AGENTS.md`'s markers) and who writes every other file (`files:`, globs of kind
  `source`, `template` or `junk`, each with the flow that writes it; a file the template holds needs no rule).
  `<crew> workspace verify <ws>` builds it twice in a scratch folder with the sources linked, never copied, and
  passes when every file has a rule and the second build changes nothing; `rebuild <ws> <new>` writes the copy,
  `apply` refreshes the derived files in place, and each build writes `state/build.yaml`, the crew and release that
  made it. A crew with no `workspace` command of its own gets crewkit's, `init` included.
- Onboarding is an interview. The layout's `onboard:` names a crew's `interviews/onboard.yaml`, where its answers
  live in the workspace, and `writes:`, each answer's field in each starting file. `<crew> workspace interview <ws>
  next|answer` relays it, `onboard` writes the answers into the files with every comment kept, `extract` reads them
  back out of any workspace, and `verify` checks that the answers a workspace holds start a fresh one with the same
  fields. New interview functions: `from_file`, `answer_of`.
- `crewkit tool add <crew> --answers <file>` adds a tool from the tool interview (`crewkit/interviews/tool.yaml`):
  the module and its test, the spec's `cli.commands` entry and the regenerated `main.py`, a teaching paragraph in the
  skill file that runs it, and a `files:` rule for what it writes. It checks the new spec generates before it writes
  anything. `crewkit tool check <crew>` fails on a command no skill teaches, or a taught `<crew> <word>` that is no
  command.
- The generated contract test gains two tests: every command is taught, and a fresh workspace rebuilds to a fixed
  point. `crewkit new` writes `generate:` and `files:` into a new crew's layout.

Consumers: optional. A crew adds `generate:` and `files:` (and `onboard:`) to its layout in `crew.spec.yaml`, runs
`crewkit spec generate`, and then `<crew> workspace verify` on each of its workspaces until no file is unclassified.

## 0.30.0 (2026-12-04)

- `crewkit interview run|next|answer|status|check`: an interview is a YAML file of questions, each with a type, the
  path its answer fills, what it needs answered first and when to ask it. Its `options`, `default` or `answer` is a
  literal, a registered function or an inference (one call through `crewkit model run`, seeing only the answers and
  declared inputs), checked by a function and confirmed by the owner when it asks for that. The record beside the
  output keeps each answer's source (answered, default, derived, inferred, edited, agent); the same answers and
  recorded replies (`--replies`) give the same bytes. `--agent` hands each inference to the agent as a draft.
- The crew interview is the first: `/crewkit new` runs it instead of interviewing from the skill's prose.
- A crew spec at version 2 is a crew's one source: name, skill, purpose, its commands (`cli:`), the headless run, its
  guard checks, its install tables (`install:`), and each config file whole under `config:`, comments kept.
  `crewkit spec extract <crew>` writes it for a crew built by hand; `crewkit spec generate [--check]` writes the
  config, `src/<pkg>/main.py`, `src/<pkg>/guard.py`, `render.py` (standard briefs), the `[tool.crewkit]` tables and
  `tests/test_contract.py` from it.
- `crewkit new` writes a version-2 spec and generates its frame from it; the scaffold no longer carries `main.py`,
  `guard.py`, `render.py` or `tests/test_crew.py`.

Consumers: optional. A crew adopts the spec with `crewkit spec extract`, then names its commands, headless run and
guard checks in it and runs `crewkit spec generate`; its hand-written `main.py` and guard entry are replaced.

## 0.29.0 (2026-12-04)

- An action can name a `status:` provider, which prints `{"set": true|false, "summary": ...}`, and an `undo:
  {label, command}`. Once its status is set, the page shows the summary with Change and the undo button (asked
  once inline) instead of the form; the status refreshes when the provider's watched paths change.

Consumers: none needed.

## 0.28.0 (2026-12-04)

- One console serves every workspace added to it, of any crew, with a switcher in the page's header (each
  workspace's name and what's waiting in it). `<crew> console [--name NAME]` adds its workspace and serves the
  list; `<crew> console add | remove | list`; `crewkit console` serves the list alone. The list and the token live
  in `~/.config/crewkit/console.yaml` (mode 0600), so the page's address survives a restart. A workspace whose crew
  or folder is gone stays listed with the reason instead of stopping the console.
- The console's port is 3000, or the next free one up to 3019 when `--port` isn't given.
- An action can declare `fields:` (`id`, `label`, `kind: text | secret`, `required`, `hint`): the page shows a form,
  a secret field as a password box, and the values reach the command as one JSON object on stdin and nowhere else
  (not its arguments, the run record, a log or a file). Only tool actions take fields; `crewkit lint` checks them.
- API routes are per workspace: `/api/workspaces`, then `/api/w/<slug>/ui`, `/view/<id>`, `/answer/...`, and so on.

Consumers: none needed.

## 0.27.0 (2026-12-04)

Questions for an owner who isn't in the session, answered in the console (docs/console.md).

- A `questions` view: a provider prints `{"questions": [...]}` and the view's `answer` command records each answer,
  the owner's words on its stdin, `{id}` and `{state}` (answered, or deferred for Not now) in its words. The page
  shows one form per question, keeps a draft in the browser while she types, and never refreshes under her typing;
  the sidebar counts what's waiting.
- `crewkit sdlc questions` (interview.md's questions as JSON) and `crewkit sdlc answer Q-<n> [--state deferred]`
  (her words on stdin or `--words`, kept quoted on one line, with the date and who). An answer edits only that
  entry, never the template's example inside a comment.
- `ui.yaml`: `questions` is a view kind, with a provider and an `answer` command.

Consumers: none needed. A crew shows its questions by adding a questions view to `config/ui.yaml`.

## 0.26.0 (2026-12-04)

A crew's console: a local web page over one workspace, declared by the crew (docs/console.md).

- `crewkit.console`, answering `<crew> console [--ws PATH] [--port N] [--open] [--check]` in every crew's console
  script. It serves 127.0.0.1 only, answers an API request only with the token it printed, and refuses a Host that
  isn't loopback. Board, table and markdown views; each view's files are polled and the page refreshes the view
  whose files changed. `tool` actions run a crew command in the workspace, one at a time, with their output
  streamed to the page. `headless` and `session` actions are declared and shown but not yet run.
- `config/ui.yaml`, optional, checked by `crewkit lint` (`crewkit.schema.check_ui`): providers, views, actions and
  config files, each path a layout.yaml path name.

Consumers: none needed. A crew gets a console by adding `config/ui.yaml`.

## 0.25.0 (2026-12-04)

Different providers and different models per role and per task, designed into a crew from its interview.

- `crewkit.models`: a model reference is a tier (`deep`), a tier at a provider (`openai:standard`) or one exact model
  (`openai/<id>`). A task's wins over its role's, a role's over its tier; a task's bare tier stays at its role's
  provider. Providers: Anthropic (built-in tiers), OpenAI, Google, and any a crew registers. Each bills `plan`
  through its own CLI (`claude -p`, `codex exec`, `gemini`) or `api` through its key, per provider
  (`CREW_LLM_BACKEND_<PROVIDER>`), `auto` taking the key when one is set.
- `models.yaml` may declare `default` and any provider's tier models; `agents.yaml` roles and `tasks.yaml` tasks may
  carry `model:`. `crewkit.schema` checks every reference resolves.
- A crew spec carries a role's and a flow's `model:` and a `models:` block. The generated skill's table names each
  flow's model; a role at another provider renders as a Claude subagent on its tier (so the guard checks its tools)
  with a brief section handing its drafting and judging to its model, and holds `model_calls`, the one Bash rule
  `crewkit model run *`.
- The /crewkit interview gains a Models round, between Roles and Connections.
- `crewkit model run <ref>` (prompt on stdin, no tools) and `crewkit model show <crew>`.
- Headless: `crewkit.llm.llm` takes a reference; a model at another provider runs on that provider's key through
  LiteLLM.
- Not yet run against live OpenAI or Google accounts; see README, Models and billing.

Consumers: none needed. A crew that renders with `crewkit.render.standard` gets per-role models and bridges on its
next render; one with its own renderer keeps its own.

## 0.24.1 (2026-12-04)

- `crewkit new` makes its first commit on a machine with no git identity (a new laptop, a CI runner), authored as
  crewkit, as the home repository's commits are. It failed there before, which is what turned CI red on 0.23.1 and
  0.24.0; macOS git invents an identity from the hostname, so it passed locally. The test now runs with none.
- README: getting started as three steps (install crewkit from GitHub, install a crew someone built, build a new
  one), agents in their own section, and Models and billing: which model a crew uses and who pays, interactively and
  headless, and that headless runs are Claude only.

Consumers: none needed.

## 0.24.0 (2026-12-04)

Worktrees live beside their repository, in `<repo>.worktrees/<name>`, never inside it and never in a folder shared
across repositories.

- `crewkit.worktrees` and `crewkit worktree add | list | prune | move`. `list` says what removing each worktree
  would lose: changed files, and commits found on no remote and not on the default branch. `prune` removes only
  worktrees that lose nothing, and their merged branches; it never forces.
- crewkit declares Claude Code `WorktreeCreate` and `WorktreeRemove` hooks, which `crewkit setup` installs, so the
  worktrees Claude Code makes itself go beside the repository too. Setup says so.
- `crewkit.agents.WORKTREES`, the rule in every role brief `crewkit.render.standard` writes.

Consumers: rerender (`<crew> render`) to carry the rule into role briefs; a crew that composes its own subagent
rules adds `kit.WORKTREES`. Rerun `crewkit setup` to install the hooks.

## 0.23.1 (2026-12-04)

- `crewkit uninstall <crew>` is another name for `crewkit remove <crew>`: it removes what install added to the agent
  (skill, agents, hooks, permissions, launcher) and keeps the crew's folder. `crewkit uninstall` with no name still
  acts on the crew clone at or above the current folder.

Consumers: none needed.

## 0.23.0 (2026-12-04)

The crews folder becomes the owner's crewkit home: their own git repository, crewkit and each crew a submodule
pinned at the release it runs.

- `install.sh` makes the home folder a repository with crewkit as a submodule (`crewkit home init`). Run from a home
  that `git clone --recursive` brought to a new machine, it keeps crewkit at the pinned commit.
- `crewkit install --yes`, `upgrade --yes` and `home sync` adopt each crew as a submodule (an existing clone where
  it is) and commit its current release. A crew with no remote, such as one `crewkit new` just made, joins once it
  has one. Nothing is pushed; `home init` asks the agent to offer a private remote.
- `crewkit setup` checks out submodules a clone without `--recursive` lacks, and offers to install each crew in the
  folder that isn't installed for the agent.
- `crewkit upgrade` holds off while a process runs from the crew's environment, which every open session of it
  shares; `--now` overrides on the owner's word.

Consumers: none needed. An existing crews folder becomes a home repository only on `crewkit home init`.

## 0.22.2 (2026-12-04)

crewkit says what it is, and how each agent starts it.

- crewkit is described as what it is: a command-line tool you drive through your coding agent, and the library
  crews are built on. `install.sh` ends with a sentence to paste into the agent, `Run crewkit and follow the next:
  lines it prints`, which reads the same in every agent.
- Each host says how its owner starts a skill (`/crewkit` in Claude Code and Cursor, `$crewkit` in Codex,
  `@crewkit` in opencode, asking for the skill in Gemini CLI), and setup and install name that form.
- Outside an agent crewkit recognizes, setup no longer stops with an error; its `next:` line has the agent ask the
  owner which agent it is and rerun with `--host`.
- Claude Code is also recognized by `CLAUDE_CODE_ENTRYPOINT`, for a `! crewkit` that may not carry `CLAUDECODE`.

Consumers: none needed.

## 0.22.1 (2026-12-04)

A patch release from the first run of the published installer in a clean home folder.

- `install.sh` clones without `--branch`, then checks out the tag, so git no longer warns that an annotated tag is
  not a commit.
- `crewkit list` writes the home folder as `~`, as the other commands do.

Consumers: none needed; a crew may move its pin.

## 0.22.0 (2026-12-04)

crewkit installs, builds and runs crews from a coding agent, starting from one command.

- `install.sh`: checks for git and uv (offering uv's own installer), clones crewkit at its newest release, builds
  its environment and writes the `crewkit` launcher. It edits no shell profile and touches no agent.
- Bare `crewkit` (`crewkit setup`) installs the `/crewkit` skill for the agent running it, checks prerequisites, and
  asks, through the agent, where crews live and how headless runs bill. The answers are kept in
  `~/.config/crewkit/config.json`; a saved backend stands in for an unset `CREW_LLM_BACKEND`.
- `crewkit install <owner/repo | URL>[@tag]` clones a crew into the crews folder at its newest release, builds and
  lints it, and prints every skill, agent, hook and permission it would add. With `--yes`, the owner's answer, it
  runs the crew's tests and installs. `list`, `upgrade` (commits and any change to what install writes, shown
  before the move; a failing release is rolled back) and `remove`.
- `crewkit.hosts`: Claude Code (guard enforced), Codex (skills in `~/.agents/skills`, role agents as TOML) and any
  agent reading `~/.agents/skills` (Gemini CLI, Cursor, opencode, Grok). The guard is advisory outside Claude Code
  until each agent's tool names are checked against it.
- `crewkit.crewspec` and `crewkit new --spec`: the crew spec the `/crewkit new` interview writes (purpose, roles,
  flows, capabilities, connections, approvals, outputs, schedules), checked, and turned into the config, the skill
  and the flows. The crew is a new git repository whose tests check that its config still matches its spec.
  `examples/examplecrew` is now generated from `templates/crew.spec.example.yaml`.

Consumers: a pin and lock change. `crewkit` with no arguments now runs setup instead of printing usage.

## 0.21.0 (2026-12-04)

crewkit becomes the harness its crews are built on. The renderer, the guard hook, the workspace layout and the
console script that employmentcrew and developercrew each kept a copy of are now crewkit modules, with a schema for
the crew contract, a scaffold for a new crew and a route registry. `docs/extraction.md` records how each was found
and moved, and how both crews' rendered output stayed byte-identical through it.

- `crewkit.render`: the pieces of a role brief, the thin agent file, `role_policy()` for `.claude/roles.json`,
  `sync()` with `--check`, and `standard()`, a whole crew's files from config alone.
- `crewkit.hook` and `crewkit.shell`: the PreToolUse guard every crew runs, with the crew's own checks after the
  shared ones, and the shell reader it sees Bash lines through. `guard.rule_matches` now splits short flags on
  both sides, so `Bash(rm -rf *)` matches `rm -r -f x` and the reverse.
- `crewkit.layout.WorkspaceLayout`: a crew's `layout.yaml`, its workspace map and its legacy layout.
- `crewkit.app`: a crew's console script from its command table.
- `crewkit.schema`: the six config files a crew holds and how they agree. `crewkit lint` runs it on every crew,
  and the flow-tools check after it when the crew has a flows table.
- `crewkit new <dir>`: a crew on crewkit from `templates/crew/`, rendered and passing its own tests.
  `examples/examplecrew` is its output, held to it by a test.
- `crewkit.routes`: the `Route` protocol and registry `agent_sdk` resolves `CREW_LLM_ROUTE` through; `direct` and
  `databricks-gateway` are built in, and `register()` adds another with no change to `agent_sdk`.

Consumers: a pin and lock change. A crew may then replace its own renderer, guard, layout and CLI with the
modules above; employmentcrew and developercrew do so at the same time. `crewkit lint` now fails a crew whose
`config/` breaks the schema, and runs on a crew without a flows table instead of refusing.

## 0.20.4 (2026-12-02)

A patch release: `wake check` closes an agent whose last notification was interim once its own background
work is done. On 2026-12-02 it had flagged such an agent `silent` for 1d18h: every notification said it was
waiting on its own background work, its shells had all completed, its meta file said `"finished": true`, and
no further notification would come.

- An interim agent is closed when its `agent-<id>.meta.json` says `"finished": true`, was written no earlier
  than its transcript, and a scan of that transcript finds nothing in flight. Any of the three unknown keeps
  the row.
- The scan of the agent's own transcript follows none of its agents; an interim agent of a subagent keeps
  its parent listed.
- A SendMessage resume clears the interim mark, so the agent is tracked again.

Consumers: a pin and lock change.

## 0.20.3 (2026-11-30)

A patch release: `wake check` no longer calls a bounded shell silent. On 2026-11-30 it flagged a healthy
`timeout 5400 sh -c '<gate> > log 2>&1; ...'` as `silent` after its output file went 33 minutes without a
write; the gate's own log had been written 3 seconds earlier and its deadline was 56 minutes away.

- A shell with a `timeout` head is judged by its deadline only: `ok` before it, `overdue` 60 s past it.
- A shell with no parsed deadline keeps the silence check on its output file, and an agent keeps the
  30-minute transcript rule.

Consumers: a pin and lock change.

## 0.20.2 (2026-11-30)

A patch release: one wake per session when two crews install the `crewkit.wake` Stop hook. On 2026-11-30 a
developer-crew session met both crews' hooks at Stop, each blocking with its own CronCreate.

- A crew scopes its hook with `wake stop <crew> --workspace <rel>`, repeatable: the hook speaks only when
  the session's cwd, or a folder above it, holds `<rel>`. The cwd is the Stop event's `cwd`, else the last
  one the transcript recorded; with neither, a scoped hook is silent. A hook with no `--workspace` speaks
  in every session, as before.
- A wake cron counts when its prompt names the session id and `wake check` in any form, so
  `python -m crewkit.wake check --session=<id>` arms it as `<crew> wake check --session <id>` does. Any
  crew's cron already silenced every crew's hook in 0.20.1; the README now says so.

Consumers: a pin and lock change, then add `--workspace <marker>` to the hook's command in
`[[tool.crewkit.hooks]]` and reinstall, so the user settings carry the scoped command.

## 0.20.1 (2026-11-30)

A patch release: two gaps in `guard.background` that the 2026-11-30 reviews reproduced in 0.20.0.

- Detached work is refused: `docker run -d` (and `--detach`, `-itd`, `--detach=true`, `docker container
  run`, `docker exec -d`), `docker compose up -d` or `--wait`, `docker-compose up -d`, `podman run -d`,
  `screen -dm`, `tmux new -d`, `tmux new-session -d`, `tmux new-window` and `tmux split-window`, in a
  command or any script the guard reads. The container refusal names the soak procedure: a container runs
  in the foreground with `--rm`, or is stopped by name before its deadline. The new `crewkit.detached`
  module holds the flag rules.
- A background call bounds every command in its top-level list, not only the first: each side of `;`,
  `&&`, `||`, `&` and `|`, each subshell and each `$(...)` starts with `timeout <duration>`, or the whole
  call runs as one `timeout <duration> sh -c '...'`. `timeout 45m sleep 9; sleep 99999` is refused.
- A background `timeout` past `guard.CEILING`, 24h, is refused; `timeout 9999d sleep 9` no longer passes.
- `agents.BACKGROUND` names the list rule, the 24h ceiling and the detached commands.

Consumers: a pin and lock change, then a render. Background calls of the form `timeout <d> a; b` or
`timeout <d> a | b` are refused from this release on; give each command its own head or wrap the call in
one `timeout <d> sh -c '...'`.

## 0.20.0 (2026-11-30)

A minor release: background work ends with its work, and a Lead with work in flight keeps a wake armed. On
2026-11-30 a Lead sat silent for 5h13m while a soak agent's detached sampler outlived its docker run.

- `guard.background(event)` refuses a Bash call that detaches (`nohup`, `setsid`, `disown`, `coproc`,
  `at`, a `&` with no later `wait`), holds an unbounded wait (`while true`, `while :`, `until false`,
  `sleep infinity`, `tail -f`, `yes` unless piped into `head`), or runs with `run_in_background` without a
  `timeout <duration>` head, for every agent in every folder; Monitor is exempt. It reads `sh -c`, `eval`,
  `$(...)` and backtick bodies, and the script a shell reads from a here-document, a here-string or an
  `echo`, `printf` or `cat` piped into it, past wrappers such as `env`, `nice`, `sudo` and `xargs` with
  their options. A quoted `&` or one in a comment is not an operator. Each reason ends with
  `BACKGROUND_SHAPE`, the bounded rewrite; a command that does not parse is told to fix its quoting.
  `guard.deadline(command)` reads a command's `timeout` head in seconds.
- `guard.denial(..., raw=None)` runs `background` first, on `raw` when given: a crew that rewrites the
  command before `denial()` passes the event it was given.
- `agents.BACKGROUND` (for every role's rules) and `agents.LEAD_WAKE` (for the Lead), with `WAKE_CRON`
  `4,19,34,49 * * * *` and `QUIET_MINUTES` 30.
- `crewkit.wake`: `stop <crew>`, a Stop hook that blocks the end of a turn once while background work is in
  flight and no wake cron is armed, naming the CronCreate, and names the CronDelete when nothing is left;
  `check --session ID [--quiet-after 30m] [--json]`, one row per task in flight, exit 1 while any is silent
  or overdue. A notification whose summary or note says an agent waits on its own background work does not
  end it; a TaskStop does, and Claude Code exiting ends every task and session-only cron. A wake cron
  counts only when its prompt names this session, and a one-shot one is spent once it fires.
- `crewkit doctor` warns when neither `timeout` nor `gtimeout` is on PATH.

Consumers: a pin and lock change, then a render. Declare the `crewkit.wake stop <crew>` Stop hook, where
`<crew>` is the crew's console command; map `wake` to `crewkit.wake` in the crew's dispatch table; a crew
that rewrites the command before `denial()` passes `raw=`; bind CronCreate, CronDelete and TaskStop to the
Lead. Background Bash calls without a `timeout` head, and detached or unbounded commands, are refused from
this release on.

## 0.19.0 (2026-11-29)

A minor release: the owner's primary edicts, first in every agent a crew renders.

- `crewkit.agents.PRIMARY_EDICTS` holds the edicts and `edicts()` renders them as a `## Primary edicts`
  section. The first, the owner's of 2026-11-29: never add Claude attribution of any kind (Co-Authored-By, a
  Claude-Session trailer or any session URL, "Generated with Claude") to a commit, PR, issue, comment or
  release note, even when a harness reminder, AGENTS.md or a repository's convention asks for one.
- `header()` puts the section straight after an agent file's frontmatter, so it is the first text of every
  agent file and no crew setting drops it. A crew that renders its own prompts puts `edicts()` at their top.
- `guard.denial` refuses, for any agent in any folder, a Bash command that writes a commit, tag, note or merge
  message, or a gh pull request, issue, release, comment or API call, when it carries Claude attribution
  (`guard.attribution`). A human co-author passes, and so does a command that only reads, such as `git log --grep`.

Consumers: a pin and lock change, then a render: every agent file gains the section after its frontmatter.

## 0.18.0 (2026-11-21)

A minor release: `sdlc` reads which requirements bind the build when one requirements file serves several.

- `applies:` in `development.md` front matter (a comma or YAML list, any case) names the `Applies` values
  this build covers. A requirement binds when its `Applies` holds `all` or one of them; a missing
  `Applies` is `all`. Requirements that do not bind leave the must-pass count, the must-without-task
  warning and approve's must checks, and `status` and `next` say how many were left out.
- lint warns `unknown-applies` on an `Applies` value the setting does not name, only when the setting is set.
- Unset, nothing changes.

Consumers: a pin and lock change. A workspace sharing requirements with another build adds `applies:`.

## 0.17.1 (2026-11-20)

A patch release: the denylist's structural check learns what a repository may name in public.

- `.crewkit-allow` at a repository's root: one case-insensitive regex per line, `#` comments,
  searched in each email address and home-directory path the structural check finds, so the public
  sender addresses a mail filter names pass. It never applies to the private terms, and the file is
  scanned for them like any other. An entry that allows nothing prints as
  `denylist: note: .crewkit-allow line N allowed nothing` and does not fail the run; a bad regex
  exits 2.
- A `noreply` or `no-reply` address passes with no entry.
- `denylist.report(root)` returns the hits, the skip reason and the notes; `check` is unchanged.

Consumers: a pin and lock change. A repository whose check flagged public vendor addresses can
commit a `.crewkit-allow` for them; nothing else moves.

## 0.17.0 (2026-11-20)

A minor release: the public API grows and no name changes.

- `crewkit.sdlc`, the agent SDLC every crew follows: five deliverables per project (`brief.md`,
  `interview.md`, `requirements.md`, `design/`, `development.md`) at the workspace root or under
  `projects/<slug>/`, the stage computed from them, and three owner gates recorded as `## Sign-off`
  rows with a hash of what was signed. `status`, `next_gate`, `scaffold`, `approve`, `change`
  (change requests, which bump the requirements' `rev`), `retire` (to `archive/pre-sdlc/`, with
  each reference to the moved file rewritten outside `journal/`, `evidence/` and `archive/`), `line` for a SessionStart
  hook, `guide`, `SDLC_MAP` for a crew's workspace map, and `crewkit.sdlc.lint.lint`.
- `crewkit sdlc status | next | lint [--strict] [--json] | init | approve | change | retire | guide`;
  a crew offers it as `<crew> sdlc` with one `crewkit.commands.dispatch` line,
  `"sdlc": "crewkit.sdlc"`. Exit 0 clean, 1 findings or a refusal, 2 usage (a `--project` that does
  not exist or is not a plain name included).
- `approve` refuses a gate before its stage (G1 needs the brief ready and the interview closed, G2
  approved requirements, G3 every task done or dropped and every `must` passing) and while lint has
  an error. Requirements are approved once; later edits go through `change` and `approve CR-<n>`,
  and `change` refuses a REQ that does not exist.
- Lint errors: a deliverable missing for the stage, a required heading missing, an unknown status, a
  gate signed while the project is at an earlier stage, a sign-off with no words, a signed section
  edited since (for requirements, unless a proposed change request names every REQ whose text
  changed; G1 records a digest per REQ in `signed_reqs`), front matter, a rev or a shared copy
  that cannot be read (`unreadable`), a duplicate id, a citation of a REQ that
  does not exist, an interview marked complete with a question open. Warnings: a requirement without
  Success or Acceptance, a `must` requirement no design doc or no task cites, a design doc stale
  against `requirements_rev`, a brief changed since the interview's `brief_hash`, a `done` task with
  no evidence on disk, open feedback on an approved design, a task with no ticket when a tracker is
  set, a `shared_with` copy that differs.
- Templates for the five deliverables and a one-page `GUIDE.md` ship in
  `crewkit/templates/sdlc/`.
- `workspace.init(..., sdlc=True)` writes the deliverables the crew's own template lacks, never over
  a file. `migrate.Layout` gains `sdlc` and `sdlc_sources`; with `sdlc`, `plan` adds a `scaffold`
  step per missing deliverable and a review line per draft source it finds, and moves nothing.
- Every command reads only the deliverables; a test builds 30,000 files under `evidence/` and checks
  that `status`, `lint` and `retire` open none of them.
- `crewkit.denylist` and `crewkit denylist [--dir]`: tracked files (not `uv.lock`) against a
  private-terms list kept outside the repository (`$CREWKIT_PRIVATE_TERMS` or
  `~/.config/crewkit/private-terms`), reported as `path:line` and the term's line in the list, never
  the term; a file whose name holds a term is reported as `file #N`, its index in `git ls-files`.
  A pattern that matches empty text is refused. Skipped with the reason when no list is installed. A structural check needs no list and
  flags home-directory paths and email addresses outside the example and noreply domains.
  `assert_clean(test, root)` is a crew's three-line test. CI runs the term scan when the
  `PRIVATE_TERMS` secret is set.
- Examples, docstrings and test fixtures use generic crew, skill and command names.

Consumers: a pin and lock change. Both `sdlc` switches default to off, so a crew that passes neither
is untouched; one that passes `sdlc=True` gets the five documents scaffolded on its next init or
migrate. A crew may add the three-line `denylist.assert_clean` test.

## 0.16.2 (2026-11-20)

A patch release: no public name changes.

- `migrate.apply` renames a tracked knowledge file with `git mv` on every volume, so the index
  follows a format rename such as `INDEX.md` to `index.md` or `OldFact.md` to `old-fact.md`. It
  wrote the new name and unlinked the old one, which left the old name in the index as a deletion
  and the new one untracked; only a case-only rename on a case-insensitive volume took `git mv`.
- The update test reads `@{u}` after its pushes. Git 2.56.1 moves `origin/main` on a push to
  origin's URL given by URL, and 2.55 does not, so the test no longer assumes either. `update.check`
  still never fetches.

Consumers: a pin and lock change. A migration run in a git checkout now stages each tracked
knowledge rename, on any volume.

## 0.16.1 (2026-11-20)

A patch release: no public name changes, and every change is a fix or an addition.

- `agent_sdk.connect` keeps an exported `ANTHROPIC_API_KEY` in `os.environ` until the gate passes.
  In 0.16.0 it removed the key before its last refusal check, so a refusal or an `Unavailable`
  left the process with no key and a retry came back `Refused("no_key")`. The key still leaves
  for good once `connect` yields. A key put back after a refusal stays in `os.environ` for the
  life of the process unless a later `connect` passes, so every subprocess started meanwhile
  inherits it; 0.16.0 removed it on every path.
- `keep_env` is checked before the key is read.
- `CLAUDE_CODE_MAX_RETRIES` may be set in `options.env` or named in `keep_env`; every other
  `CLAUDE` name is still refused.
- The Databricks gateway's pre-check reads follow no redirect: a 3xx is
  `databricks_gateway_unreachable`, and the token's headers never reach another host.
- `CREW_DATABRICKS_SERVICE` must be `<catalog>.<schema>.<name>` of letters, digits, `_` and `-`;
  anything else is `databricks_gateway_service_invalid`, raised before the token is fetched.
- Packaging: MIT `LICENSE`, `py.typed`, a full `[project]` table (readme, licence, URLs,
  classifiers), and an sdist without `uv.lock` or `scripts/`.
- The README opens on what crewkit does, with the install line and a Quickstart that a test runs.
- CI on GitHub Actions: ruff, mypy and the tests on ubuntu and macOS, Python 3.11 and 3.13.
- `scripts/push.sh` pushes whether the repository is private or public.

Consumers: a pin and lock change. A caller that relied on the key being gone after a failed
`connect` now finds it back; a service name with any other character now refuses before the
token fetch.

## 0.16.0 (2026-11-17)

- `crewkit.agent_sdk.connect(options)` yields a `ClaudeSDKClient` only once the CLI's account
  report matches the backend crewkit resolved, matched on the exact key set Claude Code 2.1.326
  reported on each route. `plan` is taken only by name; `auto` means `api` there and refuses
  without a key. The child inherits an allowlisted environment, and an API key reaches the child
  alone. Refusals are `Refused` and `Unavailable` exceptions whose text is the reason code.
- `CREW_LLM_ROUTE=databricks-gateway` under a named `plan` sends the sign-in through a relayed Unity
  Catalog model provider service; `crewkit.databricks_gateway.preflight` checks the token, the
  relayed mode and the models list, and raises `DatabricksGatewayUnavailable` before any child
  starts.
- Extras `agent-sdk` (`claude-agent-sdk==0.2.183`, `anyio>=4.5`) and `databricks`
  (`databricks-sdk==0.167.0`, `anyio>=4.5`).

Consumers: a pin and lock change for a crew that imports neither new module; `llm.backend()` and
`llm.BACKENDS` behave as in 0.15.0.

## 0.15.0 (2026-11-17)

The cycle's usage line is printed by a Stop hook (`crewkit.stopline`).

## 0.14.2 (2026-11-17)

Usage counts nested agents, and each API call once.

## 0.14.1 (2026-11-05)

Usage: a transcript row with no message id is its own call.

## 0.14.0 (2026-11-05)

Usage reads transcripts once per API call and prices each call at API list rates, with a per-ticket
roll-up. Totals differ from 0.13.0's.

## 0.13.0 (2026-10-29)

Flows declare their tools and `crewkit lint` checks them against each role; one agent per target.

## 0.12.0 (2026-10-29)

`update` reads a remote tip the clone hasn't fetched as moved on since the last fetch; install and
update shell-quote the clone path in hooks and launchers.

## 0.11.0 to 0.11.2 (2026-10-28)

`<crew> update` reports a clone or crewkit pin that is behind, once a day, and changes nothing.
Install checks every link, agent file, launcher and `agents_dir` before it makes the first link, and
install and update refuse bad shapes before they change anything.

## 0.10.0 to 0.10.4 (2026-10-27 to 2026-10-28)

A parallel role may split its work across copies of itself, and no other spawn. A tool's string exit
is printed. Install prunes what an earlier install recorded and the crew no longer declares, keeps an
entry another installed crew still records, and reads `settings.json` and every other crew's
manifest before it changes anything.

## 0.9.0 (2026-10-27)

A role is held to its tools from the policy, so a new capability needs no restart.

## 0.8.0 (2026-10-27)

A launcher per console script, subcommand dispatch, and a skill lint for command aliases.

## 0.7.0 (2026-10-27)

Shared agent rendering and the role guard.

## 0.6.0 (2026-10-27)

Install hooks for any Claude Code event.

## 0.5.0 (2026-10-27)

One `claude -p` process per conversation on the plan backend.

## 0.4.0 (2026-10-16)

`scripts/push.sh` pushes as the account to the private origin only.

## 0.3.0 (2026-10-16)

`workspace` and `migrate`, shared by every crew.

## 0.2.3 (2026-10-16)

A shared builder for YAML-defined CrewAI crews.

## 0.1.0 (2026-10-15)

Model tiers, the API or Claude-plan backend, knowledge inlining and a config-driven crew builder for
CrewAI 1.15.28.
