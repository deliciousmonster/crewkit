"""Where a crew's model requests go. A route is one way to reach a model: `direct` to Anthropic, or through a
provider's gateway a crew registers. crewkit.agent_sdk resolves the route CREW_LLM_ROUTE names and asks it, before any child
process starts, whether it can carry this backend and what environment the child needs. A new route is a class with
these three members, registered here; no caller changes.

    class Route(Protocol):
        name: str
        def refusal(self, backend: str, asked_backend: bool) -> str | None   # a reason code, or None to carry it
        async def prepare(self) -> tuple[dict[str, str], str | None]          # the child's env, the service name

`direct` is the one route crewkit builds in.
"""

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
