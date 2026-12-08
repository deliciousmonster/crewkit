# Which model does each role and each task run on, from which provider, and who pays. A crew's models.yaml declares
# its providers and what each tier means at each; a role (agents.yaml) or a task (tasks.yaml, a flow in a crew spec)
# names a model by a reference:
#
#   deep                     a tier, at the crew's default provider (or, for a task, its role's provider)
#   openai:standard          a tier at a named provider
#   openai/gpt-5.1           one exact model at a provider
#
# A task's reference wins over its role's, and a role's over its tier. Every provider bills one of two ways, the
# same choice Claude has always had here: `plan`, through the provider's own CLI and its sign-in (a subscription),
# or `api`, through the provider's key, per token. `crewkit model run` makes one call either way, which is how a role
# assigned to another provider does its drafting and judging from inside a Claude Code subagent, whose tool calls
# the crew's guard still checks.
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

TIERS = ("deep", "standard", "light")


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    key_env: str  # the api backend's key
    cli: str  # the plan backend's command; empty when the provider has none
    headless: Callable[[str], list[str]]  # argv for one read-only call to `model`; the prompt goes on stdin
    litellm: str  # the prefix LiteLLM routes the api backend by
    tiers: dict = field(default_factory=dict)  # built-in tier models, used when models.yaml names none
    note: str = ""


PROVIDERS: dict[str, Provider] = {}

CLAUDE = os.environ.get("CREW_CLAUDE_BIN", "claude")


def claude_headless(model: str, *extra: str) -> list[str]:
    """`claude -p` on `model` with no tools, no MCP servers, no settings and no saved session: a plain completion
    on the plan. The CrewAI adapter (crewkit.plan_llm) and `run` both call Claude through this."""
    return [CLAUDE, "-p", *extra, "--model", model, "--tools", "", "--no-session-persistence", "--strict-mcp-config",
            "--setting-sources", ""]


def register(p: Provider) -> None:
    """Add a provider, or replace one with the same name."""
    PROVIDERS[p.name] = p


register(Provider("anthropic", "Anthropic (Claude)", "ANTHROPIC_API_KEY", "claude",
                  lambda m: claude_headless(m), "anthropic/",
                  {"deep": "claude-opus-5-5", "standard": "claude-sonnet-5-5", "light": "claude-haiku-5-5"}))
register(Provider("openai", "OpenAI", "OPENAI_API_KEY", "codex",
                  lambda m: ["codex", "exec", "--sandbox", "read-only", "--model", m, "-"], "openai/",
                  note="plan bills the ChatGPT sign-in Codex holds"))
register(Provider("google", "Google (Gemini)", "GEMINI_API_KEY", "gemini",
                  lambda m: ["gemini", "--model", m], "gemini/",
                  note="Gemini CLI's own sign-in ended for consumer accounts on 2026-06-18; expect to use a key"))

CLAUDE_ALIASES = {"deep": "opus", "standard": "sonnet", "light": "haiku"}


@dataclass(frozen=True)
class Choice:
    provider: str
    model: str
    tier: str | None  # the tier it came from, None for an exact model
    ref: str  # the reference as written

    @property
    def text(self) -> str:
        return f"{self.provider}/{self.model}"


def parse(ref: str) -> tuple[str | None, str | None, str | None]:
    """(provider, tier, model) from a reference; the parts it doesn't name are None."""
    ref = str(ref or "").strip()
    if "/" in ref:
        provider, _, model = ref.partition("/")
        return provider or None, None, model or None
    if ":" in ref:
        provider, _, tier = ref.partition(":")
        return provider or None, tier or None, None
    return None, ref or None, None


def default_provider(models: dict) -> str:
    return (models.get("default") or ((models.get("runtimes") or {}).get("claude_code") or {}).get("provider")
            or "anthropic")


def tier_model(models: dict, provider: str, tier: str) -> str | None:
    declared = (models.get("providers") or {}).get(provider) or {}
    builtin = PROVIDERS[provider].tiers if provider in PROVIDERS else {}
    return declared.get(tier) or builtin.get(tier)


def known(models: dict, provider: str) -> bool:
    return provider in PROVIDERS or provider in (models.get("providers") or {})


def resolve(models: dict, ref: str, provider: str | None = None) -> Choice:
    """The model a reference names. `provider` is the one a bare tier means (default: the crew's)."""
    p, tier, model = parse(ref)
    p = p or provider or default_provider(models)
    if not known(models, p):
        raise ValueError(f"`{ref}`: no provider `{p}` (known: {', '.join(sorted(set(PROVIDERS) | set(models.get('providers') or {})))})")
    if model:
        return Choice(p, model, None, ref)
    if not tier:
        raise ValueError(f"`{ref}`: names no tier or model")
    found = tier_model(models, p, tier)
    if not found:
        raise ValueError(f"`{ref}`: {p} has no {tier} model; name one under models.yaml providers.{p}.{tier}")
    return Choice(p, found, tier, ref)


def for_role(models: dict, agents: dict, role: str) -> Choice:
    spec = agents[role]
    return resolve(models, spec.get("model") or spec["tier"])


def for_task(models: dict, agents: dict, tasks: dict, task: str) -> Choice:
    """A task's model: its own reference; else its tier at its role's provider; else its role's model."""
    spec = tasks[task]
    role = spec.get("agent")
    base = for_role(models, agents, role) if role in agents else resolve(models, "deep")
    if spec.get("model"):
        return resolve(models, spec["model"], base.provider)
    if spec.get("tier"):
        return resolve(models, spec["tier"], base.provider)
    return base


def check(models: dict, agents: dict, tasks: dict) -> list[str]:
    """Every role's and task's reference resolves to a model at a known provider."""
    found = []
    for name, spec in (models.get("providers") or {}).items():
        if not isinstance(spec, dict):
            found.append(f"models.yaml: providers.{name}: expected a mapping of tier to model")
    for role, spec in agents.items():
        if isinstance(spec, dict) and (spec.get("model") or spec.get("tier")):
            try:
                for_role(models, agents, role)
            except ValueError as e:
                found.append(f"agents.yaml: {role}: {e}")
    for task, spec in tasks.items():
        if isinstance(spec, dict) and (spec.get("model") or spec.get("tier")):
            try:
                for_task(models, agents, tasks, task)
            except (ValueError, KeyError) as e:
                found.append(f"tasks.yaml: {task}: {e}")
    return found


def claude_code(models: dict, choice: Choice) -> str | None:
    """What a Claude Code agent file's `model:` says for this choice: an alias for a Claude tier, the id for an exact
    Claude model, None for another provider (that role's agent runs on Claude and calls its model)."""
    if choice.provider != "anthropic":
        return None
    aliases = ((models.get("runtimes") or {}).get("claude_code") or {}).get("aliases") or {}
    if choice.tier and aliases.get(choice.tier):
        return aliases[choice.tier]
    return choice.model


def bridge(choice: Choice, prog: str = "crewkit") -> str:
    """The section a role brief carries when its model is not the Claude its agent runs on."""
    return f"""## Your model

This role's model is `{choice.text}` ({PROVIDERS[choice.provider].label if choice.provider in PROVIDERS else choice.provider}). You run on Claude so that the crew's guard checks
every tool call you make; do the reading, searching and file work yourself, and hand each step that drafts, decides
or judges to your model: write the prompt (the step, the material it needs, the output it must return) to a file
under `<ws>/evidence/<date>/`, run `{prog} model run {choice.text} < <that file>`, and use what it returns as that
step's result, saying so in your report. It sees only what the prompt holds and makes no tool calls."""


def billing(provider: str, backend: str) -> tuple[bool, str]:
    """(ready, what it needs) for one provider under `plan` or `api`."""
    p = PROVIDERS[provider]
    if backend == "plan":
        if not p.cli:
            return False, f"{p.label} has no CLI to bill a plan through; use api"
        return bool(shutil.which(p.cli)), f"`{p.cli}` installed and signed in" + (f" ({p.note})" if p.note else "")
    return bool(os.environ.get(p.key_env)), f"{p.key_env} set"


def backend_for(provider: str) -> str:
    """CREW_LLM_BACKEND_<PROVIDER>, else CREW_LLM_BACKEND, else the saved choice, else auto; auto takes the key when
    it is set and the plan otherwise."""
    from crewkit import llm

    asked = os.environ.get(f"CREW_LLM_BACKEND_{provider.upper()}") or llm.asked_backend() or "auto"
    if asked == "auto":
        return "api" if os.environ.get(PROVIDERS[provider].key_env) else "plan"
    return asked


def run(choice: Choice, prompt: str, backend: str | None = None, timeout: int = 900) -> str:
    """One call to the chosen model, with no tools: through the provider's CLI (plan) or its API key (api)."""
    if choice.provider not in PROVIDERS:
        raise RuntimeError(f"no runner for provider `{choice.provider}`; register one in crewkit.models")
    p, backend = PROVIDERS[choice.provider], backend or backend_for(choice.provider)
    ready, needs = billing(p.name, backend)
    if not ready:
        raise RuntimeError(f"{choice.text} on the {backend} backend needs {needs}")
    if backend == "plan":
        # The plan bills the sign-in; a key in the environment would take precedence over it.
        env = {k: v for k, v in os.environ.items() if k != p.key_env}
        # An empty working folder keeps any project's CLAUDE.md or AGENTS.md out of the call.
        with tempfile.TemporaryDirectory() as empty:
            done = subprocess.run(p.headless(choice.model), input=prompt, capture_output=True, text=True,
                                  timeout=timeout, env=env, cwd=empty)
        if done.returncode:
            raise RuntimeError(f"`{p.cli}` exited {done.returncode}: {done.stderr.strip()[-400:]}")
        return done.stdout.strip()
    try:
        import litellm
    except ImportError as e:
        raise RuntimeError("the api backend needs LiteLLM: install crewkit with the `run` extra") from e
    reply = litellm.completion(model=p.litellm + choice.model, messages=[{"role": "user", "content": prompt}])
    return reply.choices[0].message.content or ""


def table(config: dict) -> list[tuple[str, str, str, str]]:
    """(kind, name, model, how it runs on Claude Code) for every role and task of a crew's config."""
    models, agents, tasks = config["models"], config["agents"], config.get("tasks") or {}
    rows = []
    for role in agents:
        c = for_role(models, agents, role)
        alias = claude_code(models, c)
        how = ("the session itself" if role == "lead" else f"subagent on {alias}" if alias
               else "Claude subagent; drafts on its model")
        rows.append(("role", role, c.text, how))
    for task in tasks:
        c, role = for_task(models, agents, tasks, task), tasks[task].get("agent")
        if role not in agents or c.text != for_role(models, agents, role).text:
            alias = claude_code(models, c)
            rows.append(("task", task, c.text, f"briefed at {alias}" if alias else "drafts on its model"))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit model", description="Models per role and task, and one call to any.")
    sub = ap.add_subparsers(dest="action", required=True)
    r = sub.add_parser("run", help="one call to a model, prompt on stdin, reply on stdout; no tools")
    r.add_argument("model", help="provider/model, provider:tier or a tier")
    r.add_argument("--backend", choices=("plan", "api"), help="default: CREW_LLM_BACKEND_<PROVIDER>, then the saved one")
    s = sub.add_parser("show", help="each role's and task's model, and what each provider needs to bill")
    s.add_argument("root", nargs="?", default=".", help="a crew's clone (default: here)")
    a = ap.parse_args(argv)
    try:
        if a.action == "run":
            choice = resolve({}, a.model)
            print(run(choice, sys.stdin.read(), a.backend))
            return 0
        rows = table(_config(Path(a.root).resolve()))
        width = max(len(n) for _, n, _, _ in rows)
        for kind, name, model, how in rows:
            print(f"{kind:4} {name:{width}}  {model:32} {how}")
        for provider in sorted({m.split("/")[0] for _, _, m, _ in rows}):
            if provider in PROVIDERS:
                for backend in ("plan", "api"):
                    ready, needs = billing(provider, backend)
                    print(f"{provider} {backend}: {'ready' if ready else 'not ready'}, needs {needs}")
        return 0
    except (ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"crewkit model: {e}", file=sys.stderr)
        return 1


def _config(root: Path) -> dict:
    from crewkit import schema

    found = sorted(root.glob("src/*/config/models.yaml"))
    if not found:
        raise ValueError(f"{root}: no src/<package>/config/models.yaml")
    return schema.load(found[0].parent)


if __name__ == "__main__":
    sys.exit(main())
