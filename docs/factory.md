# crewkit as a factory

Status, 2026-12-05: every phase below has landed.

- **0.30.0**, project 1: the interview engine, the crew interview, the version-2 spec. employmentcrew and developercrew are generated from their specs, their config byte for byte.
- **0.31.0**, projects 2 and 3: `crewkit tool add` and `tool check` (in every contract test); the workspace rebuild (`generate:` and `files:` in the layout, `<crew> workspace verify|rebuild|apply`); onboarding settings as an interview (`onboard:` in the layout, `workspace interview|onboard|extract`). Every workspace either crew had made on the author's machine verifies.
- **0.32.0**, the rest of project 3: the generic tools are crewkit's (flow, upload, usage, questions, mail), and employmentcrew 0.8.0 keeps thin layers over them. Its `render.py` stays its own, since its briefs have a shape of their own and the spec's `render: command` selects it. A workspace resolves, starts and upgrades across releases from the layout (`workspace:`, `upgrades:`). employmentcrew's onboarding is one interview from the resume to the settings; the bank is an inference slot checked by `facts check`'s rules and confirmed by the owner, and its draft is recorded so the same resume and answers onboard to the same bytes. A generated crew starts its workspaces the same way, and `crewkit flow add` and `crewkit onboard add` grow a crew beside `tool add`.
- **0.33.0**: employmentcrew's `workspace`, `facts` and `mail` are crewkit's commands too (employmentcrew 0.9.0). Its own words on them (`workspace migrate`, `facts check`, `mail pull|check`) come in through the layout's `commands:`, so its tools directory holds only the job search's code. The Project 2 acceptance runs in employmentcrew's `tests/test_grow.py` on pangram, mail having become crewkit's.
- **0.34.0**: developercrew's `usage` and `workspace` are crewkit's too (developercrew 0.7.0). Per-ticket usage moved into crewkit.usage, and its `resolve` (a folder, or a repository to clone), `init` and `migrate` are its words on crewkit's `workspace`. Every command either crew runs that a third crew could use is crewkit's.
- **0.35.0**: onboarding writes whole documents and runs after-steps, so employmentcrew 0.10.0's `onboard.md` is the interview and three prompts (the bank, the base resume, the voice and key phrase), each draft checked and confirmed. The Lead relays questions, hands off the password and LinkedIn to the owner, and closes.
- **0.36.0**: the crew interview gives the same spec through an agent as from a terminal, byte for byte. An inferred default goes to the agent as `default_prompt`, the last of Project 1's criteria.

Some files a rebuild can regenerate and some it can't. Since the derived files (the map, the status table, the base resumes and LinkedIn rendered from the record) come out of functions, they come back byte for byte. What a flow wrote by inference before these releases (a fact bank, a tailored letter, a journal) has no recorded reply to replay, so the rebuild carries it as a source, named by the rule for the flow that wrote it. From 0.31.0 on, the onboarding answers are recorded as they're given, and they replay to the same files.

## Where this ends up

Most of crewkit is functions. It interviews, checks what it was told, and renders that into the files a crew or a workspace needs. Those are YAML config, Markdown skills and maps, Python stubs, the console's page and the guard's roles.json. Crews are mostly skills and config that arrange those functions and declare what to ask the owner. Workspaces hold the structure, the skills' context and the generated content an agent needs to stay in control, know where it is and reach the same result from the same inputs.

Inference has a place in that, but a declared one. Models are called only from a slot an interview or a tool declares, and the reply must parse as the slot's type and pass the slot's check. Then the owner confirms what it wrote, and the file records where every value came from. Everything else is a function, and every rendered file has a source and a `--check` that fails when the two disagree.

Today the split runs the other way in two places. What `crewkit new` generates is three files of about 18 lines and some Markdown; compare employmentcrew, which crewkit can't generate, at about 9,200 lines of Python and 44,000 words of skill, flow and role Markdown. And the crew interview is 106 lines of `skills/crewkit/SKILL.md` an agent interprets, while onboarding a workspace is a 64-line flow in which the agent drafts the fact bank freehand.

## The layers

| Layer | Holds | Made of |
|---|---|---|
| crewkit | the interview engine, the generator, the renderers, the checks, the generic tools (workspace, flow sections, questions, mail, upload, usage, console, guard) | functions, tested |
| a crew | `crew.spec.yaml`, the config it generates, its interviews, its flows, its own tools (each a function and the narrative that uses it), its workspace template | config and skills, plus domain functions |
| a workspace | the map (`AGENTS.md`), state, decisions, the role slices of its knowledge, the answers with their provenance, the generated content | files, every derived one rendered from its source |

## Project 1: an interview engine, and a spec that can describe employmentcrew

### The engine (`crewkit.interview`)

Each interview is a YAML file of questions. Any parameter of a question can be a literal, a registered function
(`{fn: name}`) or an inference (`{infer: <model ref>, prompt: <file or text>, inputs: [...]}`).

| Parameter | What it is |
|---|---|
| `id` | unique in the interview |
| `fills` | the path in the output document the answer goes to |
| `type` | `text`, `choice`, `multi`, `bool`, `number`, `cron`, `path`, `yaml:<schema>`: parses and validates the answer |
| `ask`, `why` | the question and one line on what its answer is for; `{field}` interpolates earlier answers |
| `needs`, `when` | the questions answered first, and a condition for asking at all |
| `options`, `default` | the choices and the recommended one, each a literal, a function or an inference |
| `answer` | when set, the engine produces the answer itself instead of asking |
| `check` | a function beyond the type: a collision, a schema block |
| `confirm` | show a produced answer; accept, edit, or redo it with a note |
| `inputs` | files or commands an inference may read |

In order of `needs`, the loop skips a question whose `fills` is set or whose `when` is false, and resolves `options` and `default`. It takes the answer from `answer` or the owner, parses it as `type`, runs `check` and confirms if asked. Then it writes the answer atomically with its provenance (`answered`, `derived`, or `inferred <model> <date>, approved <date>`). If an inference fails its parse or check, it's retried once with the errors in its prompt, then asked as an ordinary question with the failed draft as its default. Since the output file is the state, an interview resumes wherever it stopped.

Inference goes through `crewkit.models.run`, one call with no tools, billed the way `crewkit setup` recorded. It sees only the answers so far and the declared `inputs`, which keeps it bounded and lets a test replay it from a recorded reply.

Owners answer through any of three channels, all over the same two calls. One is a terminal prompt, and another is `crewkit interview next <file>` and `answer <file> <id> <value>` as JSON for an agent, which relays each with AskUserQuestion. The third is a console form, built on the action fields 0.28.0 added.

Beside these, the engine takes an `extract` question. The owner answers a broad question in their own words, an inference maps it onto several fields, the owner confirms each, and the loop skips what that filled. That keeps a fixed order from forcing the owner through questions they've already answered in passing.

### The spec grows to describe a crew like employmentcrew

`crew.spec.yaml` gains what employmentcrew writes by hand:

- `ui`: the console's views, providers and actions (today `ui.yaml`).
- `layout`: the workspace's `paths` and its `map` rows (today a thin `outputs:` list).
- `tools`: each crew command, its module, its summary, the capability that holds it and the flows that use it.
- `guard`: checks beyond the never-list, each a named function in the crew (employmentcrew's resume gate).
- `interviews`: the crew's own interviews, starting with `onboard` (project 3).
- `render`: `standard`, or the name of the crew's renderer when its briefs need a shape of their own.

The crew interview itself becomes `crewkit/interviews/crew.yaml`, run by the engine. In `skills/crewkit/SKILL.md`, the `new` section shrinks to "run it, relay what it asks, fill the `draft` slots it opens".

### Done when

- employmentcrew has a `crew.spec.yaml`, and `crewkit new --spec` from it reproduces its seven config files, its skill's frame, its `main.py` and its contract test byte for byte; the test that holds a generated crew to its spec passes in employmentcrew.
- The crew interview runs from a terminal with no agent, and through an agent, to the same spec.

## Project 2: adding a tool

Each tool is three things that today drift apart. There's the function, its declaration (`COMMANDS`, a capability in
`tools.yaml`) and the narrative that tells a role when and how to run it (a flow's `**Tools:**` line and steps).

Behind `crewkit tool add <crew> <name>` is `crewkit/interviews/tool.yaml`, which asks what the tool does, its subcommands and their arguments, and what it reads and writes in the workspace (named through `layout.paths`). It also asks whether the tool reaches outside the machine, which role holds it and which flows call it. From the answers, `crewkit tool add` writes:

- the module, `src/<crew>/tools/<name>.py`, with its argparse frame, its docstring and one stub per subcommand;
- a test file that fails until the stubs are filled;
- the spec's `tools` entry, regenerating `COMMANDS`, the capability and the role's tool list;
- the narrative: the flow steps that call it, with the command written out in full, and the `**Tools:**` line;
- if it writes outward, an `approvals` entry and a guard check.

To hold the three together, `crewkit lint` checks that every command a flow names exists, every tool is named by some flow, every path a tool's declaration names is in the layout, and every outward tool has an approval. A companion skill, `/crewkit tool`, covers what the interview can't, which is filling the stubs and writing the flow narrative where judgment matters (when to run the tool, what to do with what it returns).

### Done when

- An employmentcrew tool re-added through `crewkit tool add` (mail is the test: it was added by hand this week) produces the same declarations and a flow fragment equivalent to what was written by hand.
- Lint fails on a flow that names a tool no crew command provides, and on a tool no flow names.

## Project 3: a workspace built by functions

### What moves into crewkit

In this project, employmentcrew's generic tools become crewkit's, configured by the crew's spec:

| Today in employmentcrew | Lines | Becomes |
|---|---|---|
| `tools/workspace.py` (resolve, init, migrate, map) | 270 | `crewkit.workspace`, driven by `layout` |
| `tools/flow.py` (a flow's sections) | 59 | `crewkit flow` |
| `tools/facts.py` (questions kept beside what they fill) | 267 | `crewkit.questions`, over any YAML store |
| `tools/mail.py` (IMAP, Keychain, the console form) | 389 | `crewkit.mail` |
| `tools/upload.py`, `tools/usage.py` | 143 | crewkit, as they stand |
| `render.py` | 139 | `crewkit.render` pieces the spec's `render` selects |

What stays is the domain: the record, ats_check, build_resume, scouts, outreach, inbox matching, pangram, the
tracker. That's still most of employmentcrew's code, but every line of it is about job searching.

### Onboarding as an interview

In a new folder, `/employ` runs `<crew> workspace init`, then `<crew> interview onboard`, and the onboarding flow's six steps become questions:

- the resume to start from: `options: {fn: workspace.resumes}`, newest first;
- its text: `answer: {fn: extract_text}` (pdftotext, docx, plain), saved under `evidence/`;
- the bank: `type: yaml:facts`, `answer: {infer: deep, prompt: prompts/bank.md, inputs: [resume text]}`, `check: {fn: facts.check}`, `confirm: true`;
- the target title, work authorization, location, search terms: `ask`, with the resume's own title as the default;
- sources and companies: `multi` from the catalog, written by `scouts select`;
- mail: `bool`, then the console's Connect email form, the password never passing through the engine;
- the base resume and the record: `answer: {fn: ...}` over `build_resume` and `record import`;
- `state.md` and the first journal entry: rendered from the answers.

New in this project is `facts check`, which checks the bank's shape (ids, a source on every fact, the required `person:` fields) as it's written, not first when a resume cites it. Generated crews get the same: their scaffold includes `workspace init|resolve|migrate` and an `onboard` interview, and the skill calls them instead of telling the agent to copy the template by hand.

### What a workspace records

- `state/workspace.yaml` records the crew and the release that made it (`crew: employmentcrew 0.6.1`), so a later run knows which skills and layout it was built for, and `migrate` knows what to bring forward.
- `interviews/` keeps each interview's answers with their provenance, so a re-run asks only what changed.
- `knowledge/roles/<role>.md` stays the role's slice; the map, the slices and `CLAUDE.md` are rendered, never edited.

### Done when

- `onboard.md` is an interview file and two or three prompts; the Lead's part of onboarding is relaying questions.
- employmentcrew's tools directory holds only domain code; its `workspace`, `flow`, `facts` (questions), `mail`, `upload` and `usage` commands are crewkit's, named in its spec.
- A scratch workspace onboarded twice from the same resume and the same recorded answers comes out identical, inferred values included when replayed.

## Order

1. The engine, with the crew interview as its first user. Nothing else can start before it.
2. The spec's new fields and employmentcrew's round trip. This forces every field to be real.
3. `crewkit tool add`, on those fields.
4. The generic tools move to crewkit, one release each, employmentcrew pinning each as it lands.
5. Onboarding as an interview, with `facts check`.

Each step is a crewkit minor release and an employmentcrew release that pins it. Every one of them keeps both suites green and both workspaces resolving.

## Open questions

- **Skills in the workspace, or referenced from it.** The workspace could hold a copy of the skills it was made with, which makes it self-contained and frozen; or it records the crew release and reads the skills from the crew, which is how it works now and lets a fix reach every workspace. Recommended: reference with the release recorded, and `migrate` when the release changes.
- **Where an inference runs inside an agent session.** `models.run` under `plan` shells out to `claude -p`, a second session billed to the same plan. Inside Claude Code the engine could instead hand a `draft` slot back to the agent as a JSON request. Recommended: both, chosen by the channel; the terminal calls the model, an agent fills the slot itself, and the same check gates either.
- **How far the spec reaches into flows.** Generated flows are step lists; employmentcrew's are long, sectioned and hand-written. Recommended: the spec owns a flow's frame (its `**Reads:**` and `**Tools:**` lines, its sections and the commands it calls), the owner owns the prose inside, and lint holds the two together.
