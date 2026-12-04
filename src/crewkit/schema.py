# The contract between crewkit and a crew: the six files in a crew's config/ that crewkit reads, what each must hold,
# and how they must agree with each other. `crewkit lint` (and `<crew> lint`) runs check() on the crew's config/; a
# crew may hold more keys than these, which crewkit leaves to it. Standard library and yaml only.
#
#   agents.yaml   {role: {role, goal, backstory, tier, model?}}               CrewAI's schema, plus `tier` and a model
#                                                                              reference (crewkit.models)
#   tasks.yaml    {task: {description, expected_output, agent?}}              CrewAI's schema
#   crew.yaml     {process, manager?, inputs?, roles: {role: {knowledge?, claude_code?: {description, flows?,
#                  parallel?: {max, split}}}}}
#   tools.yaml    {capabilities: {name: {roles, summary, outbound?, claude_code?: {tools?, allow?, ask?}}},
#                  never: {claude_code: {deny}, subagents?, guarded?: {id: {description, rules}}}}
#   models.yaml   {tiers, default?, providers: {provider: {tier: model}}, runtimes: {claude_code: {provider, aliases?}}}
#   tasks.yaml    a task may carry `tier` or `model`, which win over its role's
#   layout.yaml   {root?, paths: {name: path}, map, sdlc?, legacy?}           crewkit.layout
import re
from pathlib import Path

import yaml

FILES = ("agents", "tasks", "crew", "tools", "models", "layout")
RULE = re.compile(r"^(?:[\w-]+|mcp__[\w.-]+(?:__[\w*.-]+)?\*?|\w+\(.*\))$", re.S)


def load(config_dir: Path) -> dict:
    """Each of FILES that exists in config_dir, parsed; a file that does not parse is a problem check() reports."""
    out = {}
    for name in FILES:
        path = Path(config_dir) / f"{name}.yaml"
        if path.is_file():
            try:
                out[name] = yaml.safe_load(path.read_text()) or {}
            except yaml.YAMLError as e:
                out[name] = e
    return out


def _mapping(found: list, where: str, value, required=()) -> bool:
    if not isinstance(value, dict):
        found.append(f"{where}: expected a mapping")
        return False
    found += [f"{where}: missing `{k}`" for k in required if k not in value]
    return True


def _strings(found: list, where: str, value) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        found.append(f"{where}: expected a list of strings")
        return []
    return value


def _rules(found: list, where: str, value) -> None:
    found += [f"{where}: `{r}` is not a permission rule (Tool, Tool(pattern) or mcp__server__tool)"
              for r in _strings(found, where, value) if not RULE.match(r)]


def check(config: dict) -> list[str]:
    """Every way the crew's config breaks the contract, as `file.yaml: key: why`; empty when it holds."""
    found: list[str] = []
    for name in FILES:
        if name not in config:
            found.append(f"{name}.yaml: missing")
        elif isinstance(config[name], Exception):
            found.append(f"{name}.yaml: does not parse: {config[name]}")
    if found:
        return found
    agents, tasks, crew, tools, models, layout = (config[n] for n in FILES)

    providers = models.get("providers") or {}
    cc = (models.get("runtimes") or {}).get("claude_code") or {}
    if _mapping(found, "models.yaml: runtimes.claude_code", cc, ("provider",)) and cc.get("provider") not in providers:
        found.append(f"models.yaml: runtimes.claude_code.provider `{cc.get('provider')}` is not under providers")
    from crewkit import models as model_refs

    for role, spec in agents.items():
        _mapping(found, f"agents.yaml: {role}", spec, ("role", "goal", "backstory", "tier"))
    found += model_refs.check(models, {r: s for r, s in agents.items() if isinstance(s, dict)},
                              {t: s for t, s in tasks.items() if isinstance(s, dict)})

    for task, spec in tasks.items():
        if _mapping(found, f"tasks.yaml: {task}", spec, ("description", "expected_output")) and \
                spec.get("agent") and spec["agent"] not in agents:
            found.append(f"tasks.yaml: {task}: agent `{spec['agent']}` is not in agents.yaml")

    if crew.get("manager") and crew["manager"] not in agents:
        found.append(f"crew.yaml: manager `{crew['manager']}` is not in agents.yaml")
    roles = crew.get("roles") or {}
    if _mapping(found, "crew.yaml: roles", roles):
        found += [f"crew.yaml: roles.{r}: not in agents.yaml" for r in roles if r not in agents]
        for role, spec in roles.items():
            where = f"crew.yaml: roles.{role}"
            if not _mapping(found, where, spec or {}):
                continue
            _strings(found, f"{where}.knowledge", (spec or {}).get("knowledge"))
            code = (spec or {}).get("claude_code")
            if code is None or not _mapping(found, f"{where}.claude_code", code, ("description",)):
                continue
            _strings(found, f"{where}.claude_code.flows", code.get("flows"))
            par = code.get("parallel")
            if par is not None and _mapping(found, f"{where}.claude_code.parallel", par, ("max", "split")) and \
                    not (isinstance(par.get("max"), int) and par["max"] >= 1):
                found.append(f"{where}.claude_code.parallel.max: expected a whole number of 1 or more")

    caps = tools.get("capabilities") or {}
    if _mapping(found, "tools.yaml: capabilities", caps):
        for name, cap in caps.items():
            where = f"tools.yaml: capabilities.{name}"
            if not _mapping(found, where, cap, ("roles", "summary")):
                continue
            found += [f"{where}.roles: `{r}` is not in agents.yaml"
                      for r in _strings(found, f"{where}.roles", cap.get("roles")) if r not in agents]
            if "outbound" in cap and not isinstance(cap["outbound"], bool):
                found.append(f"{where}.outbound: expected true or false")
            code = cap.get("claude_code") or {}
            if _mapping(found, f"{where}.claude_code", code):
                _rules(found, f"{where}.claude_code.tools", code.get("tools"))
                for k in ("allow", "ask"):
                    _rules(found, f"{where}.claude_code.{k}", code.get(k))
    never = tools.get("never") or {}
    if _mapping(found, "tools.yaml: never", never, ("claude_code",)):
        _rules(found, "tools.yaml: never.claude_code.deny", (never.get("claude_code") or {}).get("deny"))
        _rules(found, "tools.yaml: never.subagents", never.get("subagents"))
        for act, spec in (never.get("guarded") or {}).items():
            if _mapping(found, f"tools.yaml: never.guarded.{act}", spec, ("description", "rules")):
                _rules(found, f"tools.yaml: never.guarded.{act}.rules", spec.get("rules"))

    paths = layout.get("paths") or {}
    if _mapping(found, "layout.yaml: paths", paths):
        found += [f"layout.yaml: paths.{k}: expected a path" for k, v in paths.items() if not isinstance(v, str)]
    rows = layout.get("map")
    rows = rows if isinstance(rows, list) else [{"path": p, **(e or {})} for p, e in (rows or {}).items()]
    found += [f"layout.yaml: map: `{r.get('path', '?')}` says nothing under `holds`" for r in rows
              if not isinstance(r, dict) or not r.get("holds")]
    return found
