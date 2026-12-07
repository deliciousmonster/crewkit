# crewkit as a library

## Install

A crew depends on crewkit from its git tag; it is not on PyPI.

```sh
uv add "crewkit[agent-sdk] @ git+https://github.com/deliciousmonster/crewkit@v0.45.0"
# or
pip install "crewkit[agent-sdk] @ git+https://github.com/deliciousmonster/crewkit@v0.45.0"
```

Python 3.11 or newer, on macOS or Linux. The `agent-sdk` extra pins `claude-agent-sdk==0.2.183`,
which bundles Claude Code 2.1.326; add `databricks` for the gateway route and `run` for the CrewAI
path.

## One gated call

```python
import anyio
from claude_agent_sdk import ClaudeAgentOptions, ResultMessage

from crewkit.agent_sdk import AgentSdkError, connect

options = ClaudeAgentOptions(
    tools=[],                   # no built-in tools
    setting_sources=[],         # no user, project or local settings
    strict_mcp_config=True,
    permission_mode="dontAsk",
    max_budget_usd=0.10,        # required under the api backend
)


async def main() -> None:
    try:
        async with connect(options, backend="api") as (client, verdict):
            print(verdict.backend, verdict.route, verdict.cli_version)
            await client.query("Name one prime number.")
            async for message in client.receive_response():
                if isinstance(message, ResultMessage):
                    print(message.result)
    except AgentSdkError as err:
        print("not run:", err.reason)


anyio.run(main)
```

Export `ANTHROPIC_API_KEY` first, or pass `key_file=Path(...)` to `connect`. The key goes to the
Claude Code child alone and leaves this process's environment once the gate passes. The block above
is run by `tests/test_readme.py` against a stand-in CLI, so a change to `connect` that breaks it
fails the suite.

`connect` raises `Refused` when policy stops the run and `Unavailable` when the CLI doesn't answer,
both subclasses of `AgentSdkError` whose text is a reason code and nothing else:

| Reason | Raised when |
|---|---|
| `backend_invalid`, `plan_not_pinned` | `CREW_LLM_BACKEND` is unknown, or `auto` would fall to the plan |
| `route_invalid`, `route_needs_backend`, `route_not_built:api`, `databricks_gateway_unconfigured` | `CREW_LLM_ROUTE` can't be taken as set |
| `options_unsafe:<field>` | an option would bring back built-in tools, settings or another route |
| `keep_env_forbidden:<name>` | `keep_env` names a credential, provider, proxy or Node variable |
| `no_key`, `empty_key`, `key_unreadable:<errno>` | `api` has no usable key |
| `account_missing`, `account_shape`, `provider:<name>`, `api_key_present`, `token_present`, `not_subscription`, `subscription_in_api_mode`, `cli_version_unknown` | the CLI's account report doesn't match the backend |
| `connect_timeout`, `cli_failed:<error>` | `Unavailable`: the CLI didn't start or answer within `timeout_s` |
| `databricks_gateway_*` | `DatabricksGatewayUnavailable`, before any child starts (see below) |

What `connect` does not do: bound a turn (it bounds only the start, `timeout_s`), fall back from
the gateway to the direct route, or stop Claude Code from reading managed settings or an Anthropic
profile under the `HOME` it keeps. While the SDK starts the child, `os.environ` holds only the
allowlist, for every thread in the process; call `connect` before starting threads that read or
write the environment.

## The `run` extra

The core needs only `pyyaml`: `import crewkit`, `crewkit.workspace`, `crewkit.migrate`, `crewkit.sdlc`, `crewkit.denylist`, `crewkit.spec` and `crewkit.install` never import CrewAI. CrewAI and crewai-tools (pinned, Python below 3.14) are the extra `crewkit[run]`, needed for `crewkit.builder`, `crewkit.cli` and `crewkit.plan_llm`, the headless path. `crewkit.agent_sdk` needs `crewkit[agent-sdk]` and `crewkit.databricks_gateway` `crewkit[databricks]`; both import their SDK only when called. A crew depends on plain `crewkit` and offers its own extra, for example `examplecrew[run] = ["crewkit[run]"]`.

Two task keys beside CrewAI's schema change how a task builds. `runtime: claude_code` marks a task
that needs a signed-in browser or the owner's approval; the builder skips it and says so. `gate: <name>`
names a guardrail factory the crew passes to `main(cfg, gates={...})`: it takes the run's inputs and
returns the CrewAI guardrail, so a failed check sends the task back to its agent. A role's
`inline_sections` in `crew.yaml` keeps only the named `## ` sections of a knowledge file.

## The Agent SDK path

`crewkit.agent_sdk.connect(options)` is an async context manager over `claude_agent_sdk.ClaudeSDKClient`,
in the extra `crewkit[agent-sdk]`, which pins `claude-agent-sdk==0.2.183` (Claude Code 2.1.326). It
resolves the backend, runs the Claude Code child with only `HOME`, `USER`, `LOGNAME`, `PATH`,
`TMPDIR`, `LANG`, `TZ` and the names in `keep_env` inherited, hands an API key to that child alone, and
asks it which account it is about to bill before yielding `(client, verdict)`. A report that doesn't
match the backend, in either direction, raises `Refused` with a reason code, and no prompt is sent;
a CLI that doesn't answer raises `Unavailable`. Both are ordinary exceptions whose text is the code.
The options must name `tools` as a list, `setting_sources=[]`, `strict_mcp_config=True` and
`permission_mode="dontAsk"`, carry no `settings` or `extra_args`, and in `api` set `max_budget_usd`.
`os.environ` is reduced only while the SDK starts the child, so call `connect` before starting threads
that read or write the environment. An exported `ANTHROPIC_API_KEY` stays removed once `connect` has
yielded; a refusal or an `Unavailable` before then puts it back, so the call can be retried. The one
`CLAUDE` name `options.env` and `keep_env` may carry is `CLAUDE_CODE_MAX_RETRIES`, which sets how many
times the CLI retries a failed API request inside your turn.

crewkit runs the Agent SDK on one of two credentials. `CREW_LLM_BACKEND=api` uses an Anthropic API
key, the authentication the Agent SDK documents for anything you deploy, and `auto` (the default)
means `api` on this path: with no key, it refuses rather than fall back. `CREW_LLM_BACKEND=plan`, set
by name, uses the Claude subscription Claude Code is signed in to, for your own use on your own
machine and nothing you offer to others. Anthropic's Agent SDK overview says: "Unless previously
approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for
their products, including agents built on the Claude Agent SDK. Use the API key authentication
methods described in the Quickstart instead." Either way, crewkit checks which account the CLI
reports before sending a prompt, and refuses on a mismatch.

`CREW_LLM_ROUTE=databricks-gateway`, with `CREW_LLM_BACKEND=plan`, sends that same sign-in through a
Databricks Unity AI Gateway model provider service in relayed mode, so each call is logged in the
workspace's `system.ai_gateway.usage`. It doesn't change what the sign-in is for: your own use on your
own machine, under the note above. Set `CREW_DATABRICKS_PROFILE` to a `~/.databrickscfg` profile and
`CREW_DATABRICKS_SERVICE` to the service's full name, and install `crewkit[agent-sdk,databricks]`.
Before each session crewkit fetches a Databricks token through that profile, checks the service is
relayed (so it can't bill an API key behind your back) and serves models, and hands the token to the
Claude Code child alone, where other processes of your user can read it for the child's life. If any
of that fails, `connect` raises `DatabricksGatewayUnavailable` before anything is sent (a service name
other than `<catalog>.<schema>.<name>` of letters, digits, `_` and `-` is
`databricks_gateway_service_invalid`, and a redirect from the workspace is
`databricks_gateway_unreachable`, never followed with the token); going direct
is your program's choice, with `connect(..., route="direct")`. Databricks documents this mode for
`ug claude` run by a developer; crewkit's SDK route is tested against it but is not that documented
client. The route applies to `crewkit.agent_sdk` only; the CrewAI path ignores it.

The account report is undocumented in part (`apiProvider`), so the gate matches the exact key set
Claude Code 2.1.326 reported on each route, recorded under `tests/fixtures/accounts/2.1.326/`; a CLI
that adds or drops a key refuses until its shapes are recorded. `CREWKIT_LIVE=1` runs
`tests/test_agent_sdk_live.py` against the real CLI with no prompt sent.
