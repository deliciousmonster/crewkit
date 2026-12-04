"""Where a crew's model requests go. A route is one way to reach a model: `direct` to Anthropic, or through a
provider's gateway. crewkit.agent_sdk resolves the route CREW_LLM_ROUTE names and asks it, before any child
process starts, whether it can carry this backend and what environment the child needs. A new route is a class with
these three members, registered here; no caller changes.

    class Route(Protocol):
        name: str
        def refusal(self, backend: str, asked_backend: bool) -> str | None   # a reason code, or None to carry it
        async def prepare(self) -> tuple[dict[str, str], str | None]          # the child's env, the service name

`databricks-gateway` (crewkit.databricks_gateway, behind the `databricks` extra) is the first provider route.
"""

from __future__ import annotations

import os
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


class DatabricksGateway:
    """A Databricks model provider service in relayed mode. Only under a named `plan` backend, and only with
    CREW_DATABRICKS_PROFILE and CREW_DATABRICKS_SERVICE set; prepare() runs the gateway's preflight, which raises
    DatabricksGatewayUnavailable before anything is spawned, sent or billed."""

    name = "databricks-gateway"

    def refusal(self, backend: str, asked_backend: bool) -> str | None:
        if not asked_backend:
            return "route_needs_backend"
        if backend == "api":
            return "route_not_built:api"
        if not (os.environ.get("CREW_DATABRICKS_PROFILE") and os.environ.get("CREW_DATABRICKS_SERVICE")):
            return "databricks_gateway_unconfigured"
        return None

    async def prepare(self) -> tuple[dict[str, str], str | None]:
        from crewkit import databricks_gateway

        settings = databricks_gateway.from_env()
        return await databricks_gateway.preflight(settings), settings.service


REGISTRY: dict[str, Route] = {r.name: r for r in (Direct(), DatabricksGateway())}


def register(route: Route) -> None:
    """Add a route under its name; a later one with the same name replaces it."""
    REGISTRY[route.name] = route


def get(name: str) -> Route | None:
    return REGISTRY.get(name)
