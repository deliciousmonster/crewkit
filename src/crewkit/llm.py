"""The model behind a tier, billed to an API key or to the Claude plan Claude Code is signed in to.

CREW_LLM_BACKEND: "api" bills an API key, "plan" sends each call through `claude -p`, and "auto" (the default) takes
the key when one is set or filed, and the plan otherwise. Unset, the backend the owner saved with `crewkit setup
--backend` stands in for it.
"""
import os
from pathlib import Path

BACKENDS = ("auto", "api", "plan")


def key_present(key_file: Path | None) -> bool:
    """An empty ANTHROPIC_API_KEY is no key; a key file counts whatever it holds."""
    return bool(os.environ.get("ANTHROPIC_API_KEY")) or bool(key_file and key_file.exists())


def pick(asked: str, has_key: bool) -> str:
    """The backend an asked value bills, `api` or `plan`: auto takes the key when there is one. The one rule
    llm.backend, crewkit.models.backend_for and crewkit.agent_sdk.resolve share; ValueError for any other value."""
    if asked not in BACKENDS:
        raise ValueError(f"backend `{asked}` is not one of {', '.join(BACKENDS)}")
    return ("api" if has_key else "plan") if asked == "auto" else asked


def asked_backend() -> str | None:
    """The backend the owner named: CREW_LLM_BACKEND, else the one saved by `crewkit setup --backend`; None for
    neither, which means `auto`."""
    if os.environ.get("CREW_LLM_BACKEND"):
        return os.environ["CREW_LLM_BACKEND"]
    from crewkit import home

    return home.load().get("backend")


def backend(key_file: Path | None = None) -> str:
    try:
        return pick(asked_backend() or "auto", key_present(key_file))
    except ValueError:
        raise SystemExit("CREW_LLM_BACKEND must be auto, api or plan") from None


def llm(models: dict, tier: str, key_file: Path | None = None):
    """The CrewAI LLM for a tier or a model reference. A Claude model bills the backend (plan through `claude -p`, or
    the Anthropic key); a model at another provider bills that provider's key, through LiteLLM."""
    from crewkit import models as refs

    runtime = models["runtimes"]["crewai"]
    choice = refs.resolve(models, tier, runtime["provider"])
    if choice.provider != "anthropic":
        from crewai import LLM

        provider = refs.PROVIDERS[choice.provider]
        if not os.environ.get(provider.key_env):
            raise SystemExit(f"{choice.text} runs headless on its API key; set {provider.key_env}")
        return LLM(model=provider.litellm + choice.model)
    model = choice.model
    if backend(key_file) == "plan":
        from crewkit.plan_llm import ClaudePlanLLM

        return ClaudePlanLLM(model=model)
    from crewai import LLM

    if not os.environ.get("ANTHROPIC_API_KEY"):
        if not (key_file and key_file.exists()):
            raise SystemExit(f"the api backend needs ANTHROPIC_API_KEY or {key_file}")
        # Read at the point of use, handed over in the environment, never printed.
        os.environ["ANTHROPIC_API_KEY"] = key_file.read_text().strip()
    return LLM(model=runtime.get("prefix", "") + model)
