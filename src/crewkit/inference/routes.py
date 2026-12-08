"""Where a crew's model requests go: `direct` to Anthropic, or a gateway route a crew registers. A route says
whether it carries a backend (`refusal`) and what env the child process needs (`prepare`)."""

from __future__ import annotations

from typing import Protocol


class Route(Protocol):
    name: str

    def refusal(self, backend: str, asked_backend: bool) -> str | None: ...

    async def prepare(self) -> tuple[dict[str, str], str | None]: ...


class Direct:
    """The Anthropic API or the Claude sign-in as resolved; the child's environment gains nothing."""

    name = "direct"

    def refusal(self, backend: str, asked_backend: bool) -> str | None:
        return None

    async def prepare(self) -> tuple[dict[str, str], str | None]:
        return {}, None


REGISTRY: dict[str, Route] = {r.name: r for r in (Direct(),)}


def register(route: Route) -> None:
    """Add a route under its name; a later one with the same name replaces it."""
    REGISTRY[route.name] = route


def get(name: str) -> Route | None:
    return REGISTRY.get(name)
