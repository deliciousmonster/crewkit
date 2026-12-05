"""The functions crewkit's own interviews name: what this machine has, what an earlier answer implies, and the checks
that hold a block of a crew spec to crewspec's rules before the rest of the spec exists."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from crewkit import crewspec
from crewkit.interview import Ctx, function, get

CLIS = ("gh", "git", "glab", "docker", "kubectl", "aws", "gcloud", "az", "terraform", "npm", "uv", "psql", "jq")
STANDARD_CAPABILITIES = {
    "read": {"summary": "Read and search the workspace and the crew's files.", "tools": ["Read", "Grep", "Glob"]},
    "write": {"summary": "Write files in the workspace.", "tools": ["Write", "Edit"]},
    "web": {"summary": "Search the web and read pages.", "tools": ["WebSearch", "WebFetch"]},
}


@function("default_skill")
def default_skill(ctx: Ctx) -> str:
    from crewkit.new import default_skill as skill

    return skill(str(get(ctx.doc, "name") or ""))


@function("crew_name")
def crew_name(ctx: Ctx) -> list[str]:
    """A name crewspec accepts and no crew in the crews folder already has."""
    name = str(ctx.value or "")
    if not crewspec.NAME.match(name):
        return ["lowercase letters, digits and dashes, starting with a letter"]
    try:
        from crewkit import home

        if name in home.crews():
            return [f"a crew called {name} is already in {home.crews_dir()}"]
    except Exception:  # noqa: BLE001  no crews folder yet is no collision
        pass
    return []


@function("slug")
def slug(ctx: Ctx) -> list[str]:
    return [] if crewspec.NAME.match(str(ctx.value or "")) else ["lowercase letters, digits and dashes"]


@function("machine")
def machine(ctx: Ctx) -> dict:
    """The MCP servers this agent has configured and the command-line tools on PATH: what a crew can connect to."""
    servers: set[str] = set()
    for path in (Path.home() / ".claude.json", Path.home() / ".claude" / "settings.json"):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        servers |= set((data.get("mcpServers") or {}))
        for proj in (data.get("projects") or {}).values():
            if isinstance(proj, dict):
                servers |= set(proj.get("mcpServers") or {})
    return {"mcp_servers": sorted(servers), "clis": [c for c in CLIS if shutil.which(c)],
            "note": "Claude.ai connectors (Gmail, Google Drive, Calendar) are servers named claude_ai_<Name>."}


@function("standard_capabilities")
def standard_capabilities(ctx: Ctx) -> dict:
    return {k: dict(v) for k, v in STANDARD_CAPABILITIES.items()}


@function("approvals_for")
def approvals_for(ctx: Ctx) -> dict:
    """One approval per connection that writes: every tool of a writing MCP connection, or a writing CLI's rules."""
    out = {}
    for name, c in (get(ctx.doc, "connections") or {}).items():
        if not isinstance(c, dict) or not c.get("writes"):
            continue
        if c.get("kind") == "mcp":
            rules = [f"mcp__{c['server']}__{t}" for t in c.get("tools") or []]
        else:
            rules = list(c.get("rules") or [f"Bash({c.get('command')} *)"])
        out[name] = {"description": f"{c.get('summary') or name} (asked each time)", "rules": rules}
    return out


@function("outputs_from_flows")
def outputs_from_flows(ctx: Ctx) -> dict:
    """Each folder a flow writes that the standard workspace doesn't already map, with what the flow says of it."""
    standard = {"state/", "journal/", "evidence/"}
    out: dict = {}
    for f in (get(ctx.doc, "flows") or {}).values():
        for o in (f or {}).get("outputs") or []:
            if o not in standard and o not in out:
                out[o] = f"What {f.get('title', 'its flow')} writes: {f.get('description', '')}".strip()
    return out


def _spec_problems(ctx: Ctx, key: str, ignore: tuple[str, ...] = ()) -> list[str]:
    spec = dict(ctx.doc)
    spec[key] = ctx.value
    spec.setdefault("name", "draftcrew")
    spec.setdefault("skill", "draft")
    spec.setdefault("purpose", "draft")
    found = crewspec.check(spec)
    return [p for p in found if p.split(".")[0].split(":")[0] == key and not any(i in p for i in ignore)]


@function("spec_block")
def spec_block(ctx: Ctx, key: str, ignore: list[str] | None = None) -> list[str]:
    """crewspec's problems with one block of the spec, the rest as answered so far; `ignore` drops problems that
    only a later answer can settle (a flow no role runs yet)."""
    return _spec_problems(ctx, key, tuple(ignore or ()))


@function("env")
def env(ctx: Ctx, name: str) -> str:
    return os.environ.get(name, "")
