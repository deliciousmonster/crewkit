# The agent SDLC

Every crew delivers a project through five documents in its workspace's `sdlc/` folder: `brief.md` (what to
deliver, in the owner's words), `interview.md` (the agent's questions and the owner's quoted
answers), `requirements.md` (`REQ-n` entries with success and acceptance, signed by the owner),
`design/` (an index, one doc per component, and review rounds in `feedback.md`) and
`development.md` (`TASK-n` rows tracked to done, and acceptance per requirement). The crew keeps its
own roles and tasks; crewkit owns the documents, the three owner gates and the lint.

```sh
crewkit sdlc init            # write the deliverables the workspace lacks; never overwrites
crewkit sdlc status          # the stage, each gate and what is next
crewkit sdlc lint --strict   # every check; warnings fail too
```

The stage is computed from the files: brief, interview, requirements, design, development,
acceptance, done. `crewkit sdlc approve <requirements|design|acceptance> --by owner --words "..."`
records a gate as a row in the document's `## Sign-off` table with a hash of what was approved, and
`lint` reports an edit made after it. A change after sign-off goes through `crewkit sdlc change`
and `crewkit sdlc approve CR-<n>`, which bumps the requirements' `rev`. `crewkit sdlc retire <path>`
moves a superseded plan to `archive/pre-sdlc/` and rewrites references to it outside `journal/`,
`evidence/` and `archive/`. A `requirements.md` shared by several builds marks each entry
`- Applies: <values>`, and each build's `development.md` names the values it covers with `applies:`;
a requirement that does not apply is left out of the must checks. `crewkit sdlc guide` prints the
whole process in one page.

Every command reads only the deliverables, in `sdlc/` or under `sdlc/<slug>/`; a test
runs `status` and `lint` beside 30,000 files in `evidence/` and checks that none is opened. Exit
codes are 0 clean, 1 findings or a refusal, 2 usage. Every crew built on `crewkit.app` answers `<crew> sdlc ...`;
after `init`, it renders the workspace's map afresh through the crew's layout, so the deliverables it wrote are
mapped. A crew on its own dispatch table adds `"sdlc": "crewkit.sdlc"` to it.

crewkit cannot tell an owner's words from an agent's claim. A crew lets only its Lead run `approve`,
after the owner has answered; the hash makes a later silent edit visible, not a forged approval
impossible.
