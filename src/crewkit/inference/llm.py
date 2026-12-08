"""The model behind a tier, billed to an API key or to the Claude plan Claude Code is signed in to."""
import os
from pathlib import Path

from crewkit.inference import models as refs
from crewkit.machine import home

BACKENDS = ("auto", "api", "plan")


def key_present(key_file: Path | None) -> bool:
    """An empty ANTHROPIC_API_KEY is no key; a key file counts whatever it holds."""
    return bool(os.environ.get("ANTHROPIC_API_KEY")) or bool(key_file and key_file.exists())


def pick(asked: str, has_key: bool) -> str:
    """The backend `asked` bills, `api` or `plan`: auto takes a key if set; ValueError for any other value."""
    if asked not in BACKENDS:
        raise ValueError(f"backend `{asked}` is not one of {', '.join(BACKENDS)}")
    return ("api" if has_key else "plan") if asked == "auto" else asked


def asked_backend() -> str | None:
    """CREW_LLM_BACKEND, else the backend `crewkit setup --backend` saved; None means `auto`."""
    return os.environ.get("CREW_LLM_BACKEND") or home.load().get("backend")


def backend(key_file: Path | None = None) -> str:
    try:
        return pick(asked_backend() or "auto", key_present(key_file))
    except ValueError:
        raise SystemExit("CREW_LLM_BACKEND must be auto, api or plan") from None


def llm(models: dict, tier: str, key_file: Path | None = None):
    """The CrewAI LLM for a tier or model reference: a Claude model bills the backend, another provider its own key."""
    runtime = models["runtimes"]["crewai"]
    choice = refs.resolve(models, tier, runtime["provider"])
    if choice.provider != "anthropic":
        from crewai import LLM

        provider = refs.PROVIDERS[choice.provider]
        if not os.environ.get(provider.key_env):
            raise SystemExit(f"{choice.text} runs headless on its API key; set {provider.key_env}")
        return LLM(model=provider.litellm + choice.model)
    if backend(key_file) == "plan":
        from crewkit.inference.plan_llm import ClaudePlanLLM

        return ClaudePlanLLM(model=choice.model)
    from crewai import LLM

    if not os.environ.get("ANTHROPIC_API_KEY"):
        if not (key_file and key_file.exists()):
            raise SystemExit(f"the api backend needs ANTHROPIC_API_KEY or {key_file}")
        # Read at the point of use, handed over in the environment, never printed.
        os.environ["ANTHROPIC_API_KEY"] = key_file.read_text().strip()
    return LLM(model=runtime.get("prefix", "") + choice.model)
