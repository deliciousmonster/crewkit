# Ingest: drawing notes from the knowledge sources

Every crew carries this flow from crewkit, as it carries the SDLC. It turns the sources a crew or a workspace declares
(`knowledge/sources.yaml`) into notes the roles read, each citing what it came from. `<crew>` below is the crew's
command, and `--ws <ws>` works on a workspace's sources while `--crew <clone>` works on a crew's own; write the one
you mean on every call. The Lead runs it when the owner asks, when `workspace resolve` lists a source under
`knowledge.behind`, or right after a source is added.

1. **Bring the sources current.** For a source under `knowledge.stale`, or one the owner named,
   `<crew> knowledge --ws <ws> sync [<name>]`. It fetches, moves the pin and lists what changed. A source with `via`
   is fetched by that crew flow: run the flow first, then `sync` reads the copy it saved. A source refused for want
   of a credential is marked `blocked`: `<crew> credentials --ws <ws> ask` gives the question for the owner, and
   their answer is recorded with `knowledge --ws <ws> credential`. Never open a key file to check it.
2. **See what to read.** `<crew> knowledge --ws <ws> plan --json` gives each source's `root` (the folder its files are
   read from) and its `files`: everything before the first ingest, and only what changed since the last one after
   that. A file marked `(gone)` was removed upstream; the notes that cite it are corrected or retired.
3. **Split the reading.** Group each source's files by folder into batches of about the same size, around 40 files or
   200 KB each, and spawn one reader per batch with the crew's reading role (or a general agent where the crew has
   none). Brief each reader with the source's name and root, its files, the existing notes for that source
   (`knowledge/<source>/`), and the rules below. Readers write only under `knowledge/<source>/`.
4. **Check and index.** When every reader is back, `<crew> knowledge --ws <ws> check` names each note that's missing
   its frontmatter or cites a file that isn't there; fix each one. Then `<crew> knowledge --ws <ws> index` rewrites
   `knowledge/sources.md`, the one list of every note, which is what a role reads first.
5. **Close it.** `<crew> knowledge --ws <ws> done <name>` for each source read, so the next plan lists only what
   changes after this. Append a journal entry naming the sources, the notes written or changed, and the files
   skipped, and keep the change as `state/workspace.yaml` says.

## The notes, for the readers

- One note per topic, not one per file: a topic is what a role would look up ("how a table replicates", "the auth
  model"), and a note may draw on several files. Before writing, read the source's existing notes, and change the
  one that covers a topic rather than starting a second.
- Every note is `knowledge/<source>/<topic>.md`, its file name the topic in lowercase words joined by dashes, and it
  opens with:

  ```markdown
  ---
  name: <the file's name, without .md>
  description: "<one line: what it holds and when to read it, specific enough to decide whether to load it>"
  metadata:
    type: reference
  sources:
    - {source: <name>, path: <the file, relative to the source's root>}
  ---
  ```

- Write in the crew's own words. A note distills; it doesn't copy. Quote only where the exact wording is the point
  (an API name, a limit, a flag), and keep each quote short. A note that reads like the page it came from is wrong.
- Keep what a role acts on: the mechanism, the limits and defaults with their numbers, the trade-offs, and what the
  source says not to do. Leave out the marketing, the navigation and what any engineer already knows.
- Mark what the source left unsettled, or where two of its files disagree, rather than choosing quietly.
- Sources are in priority order, the first the primary one: where two disagree, the earlier wins, and the note
  says so. A project's notes win over the crew's domain notes on the same point; a reader for a workspace source that
  contradicts the domain says so in the note.
