# Models and billing

Every role in a crew has a model, and any flow can run on a different one. You choose them when you design the crew,
and change them in its spec. You name a model by a reference:

| Reference | Means |
|---|---|
| `deep`, `standard`, `light` | A tier at the crew's default provider. Anthropic's are built in: Opus, Sonnet, Haiku. |
| `openai:standard` | A tier at a named provider. The crew's `models.yaml` says which model that tier means there. |
| `openai/<model id>`, `anthropic/claude-opus-5-5` | One exact model. |

A flow's reference wins over its role's, and a role's over its tier. One spec might put the researcher on `light`, its
summarizing flow on `standard`, and the reviewer on another provider for a second opinion:

```yaml
roles:
  reviewer: {tier: deep, model: "openai:deep", ...}
flows:
  summarize: {model: standard, ...}
models:
  providers:
    openai: {deep: <model id>, standard: <model id>, light: <model id>}
```

`crewkit model show <crew>` lists every role's and flow's model. It also says whether each provider can bill on
this machine.

**How a role runs on its model.** In Claude Code, a role on a Claude model runs as a subagent on that model. Put a
role on another provider's model and it still runs as a Claude subagent, on its tier's Claude model. That way the
guard keeps checking every tool call it makes. Its brief tells it to do the reading and file work itself and hand each step that drafts,
decides or judges to its model: `crewkit model run openai/<model id> < prompt`. That model sees only the prompt. It
doesn't make tool calls. On other agents (Codex, Cursor, opencode, Gemini CLI) the Lead runs every role in the session's
own model and makes the same `crewkit model run` calls for roles assigned elsewhere.

**Who pays.** Each provider bills one of two ways, and crewkit's interview asks which you have:

| Provider | `plan`: a subscription, through its own CLI | `api`: per token, through its key |
|---|---|---|
| Anthropic | `claude -p`, your Claude sign-in (Pro, Max, Team, Enterprise) | `ANTHROPIC_API_KEY` |
| OpenAI | `codex exec`, the ChatGPT sign-in Codex holds | `OPENAI_API_KEY` |
| Google | `gemini`, though its consumer sign-in ended on 2026-06-18, so expect a key | `GEMINI_API_KEY` |

Whatever backend you pick in `crewkit setup` applies to every provider: `plan`, `api`, or `auto`, which takes a
provider's key when it's set and its plan otherwise. `CREW_LLM_BACKEND` overrides it for one run, and
`CREW_LLM_BACKEND_OPENAI` (and so on, per provider) for one provider. Adding a provider is one
`crewkit.models.register(Provider(...))`: its key variable, its CLI's read-only call, and LiteLLM's prefix for it.

Interactive work in Claude Code bills the session's own sign-in, and Claude-model roles bill with it. Headless runs
(the Agent SDK path, CrewAI where a crew ships it) bill the backend: `crewkit.agent_sdk.connect` checks which account
the Claude CLI is about to bill before the first prompt and stops on a mismatch, so a run meant for your plan never
quietly bills a key. Where Claude requests go is a route (`crewkit.routes`): `direct`, or one a crew registers. Each crew reports a cycle's
tokens and their price at API list rates (`<crew> usage`), so you can see what a plan run would have cost on a key.

Tested here: model resolution, crew generation, rendering and the guard, on Claude Code with the Anthropic models.
The OpenAI and Google calls are built from those CLIs' documented flags and LiteLLM's model prefixes; they haven't
run against a live account yet.

## The plan backend under CrewAI

On the plan backend, a reply in Claude's own tool-call markup (`<invoke name=...>`) is rewritten as the
`Action:` lines CrewAI parses, and a worker holding tools that gives a final answer before any tool
result is asked once to call a tool first. `CREW_PLAN_DEBUG=<file>` appends one JSON line per
`claude -p` call: the agent, the model, `session` (`new`, `reused`, `retry` or `oneshot`), `sent` (the
characters sent), the wall time and the CLI's own `duration_ms` and `duration_api_ms`, so process
startup can be told from model time, then what was sent and the reply. A reused process reports
`duration_api_ms` summed over its life.

Each conversation keeps one `claude -p` process in stream-json mode, and a call sends it only what
CrewAI added since its last reply, usually the tool's `Observation:`. That saves a process start
per call: on a three-lookup CrewAI task on 2026-10-27, startup overhead fell from 1.24 s to 0.14 s a
call and later calls sent the process a few hundred characters instead of the whole history. A
process is reused only while the reply it remembers is the one CrewAI kept; a reply that wrote past a
stop word, or was rewritten from tool-call markup, starts a new process with the full history. At
most eight idle processes are kept, and all close when the run exits. `CREW_PLAN_PERSIST=0` restores
one process per call.
