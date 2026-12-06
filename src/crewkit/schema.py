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
#   layout.yaml   {root?, paths: {name: path}, map: {path: {holds}}, ...}   crewkit.layout (LAYOUT_KEYS)
#   ui.yaml       optional: {title?, providers?, views, actions?,      crewkit.console, docs/console.md
#                  (a questions view has a provider and an `answer` command, the words on its stdin)
#                  config?}; every path it names is a layout.yaml path name
import re
from pathlib import Path

import yaml

from crewkit.layout import BASE

FILES = ("agents", "tasks", "crew", "tools", "models", "layout")
# Every key a layout.yaml may hold, each read by crewkit.layout, crewkit.rebuild, crewkit.onboard, crewkit.mail or
# crewkit.questions.
LAYOUT_KEYS = ("root", "paths", "map", "sdlc", "files", "generate", "workspace", "upgrades", "onboard", "questions",
               "mail")
WORKSPACE_KEYS = ("resolve", "describe", "commands")  # layout.yaml's workspace: (crewkit.rebuild)
OPTIONAL = ("ui",)  # checked when present
VIEW_KINDS = ("board", "table", "markdown", "questions")
ACTION_MODES = ("tool", "headless", "session")
FIELD_KINDS = ("text", "secret")  # a secret field is a password box; its value reaches the command's stdin alone
UI_ID = re.compile(r"^[a-z][a-z0-9-]*$")
RULE = re.compile(r"^(?:[\w-]+|mcp__[\w.-]+(?:__[\w*.-]+)?\*?|\w+\(.*\))$", re.S)


def load(config_dir: Path) -> dict:
    """Each of FILES that exists in config_dir, parsed; a file that does not parse is a problem check() reports."""
    out = {}
    for name in (*FILES, *OPTIONAL):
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
        found += [f"layout.yaml: paths.{k}: crewkit's own (layout.BASE); take it out of the crew's layout"
                  for k, v in paths.items() if BASE["paths"].get(k) == v]
        paths = {**BASE["paths"], **paths}
    rows = layout.get("map") or {}
    if _mapping(found, "layout.yaml: map", rows):
        found += [f"layout.yaml: map: `{p}` says nothing under `holds`" for p, e in rows.items()
                  if not isinstance(e, dict) or not e.get("holds")]
    found += [f"layout.yaml: {k}: not a layout key ({', '.join(LAYOUT_KEYS)})" for k in layout if k not in LAYOUT_KEYS]
    ws = layout.get("workspace") or {}
    found += [f"layout.yaml: workspace.{k}: not a workspace key ({', '.join(WORKSPACE_KEYS)}); a workspace is the "
              "folder holding paths.settings" for k in (ws if isinstance(ws, dict) else {}) if k not in WORKSPACE_KEYS]
    found += [f"layout.yaml: files: `{r['path']}` repeats crewkit's own rule (layout.BASE); take it out of the crew's "
              "layout" for r in layout.get("files") or [] if r in BASE["files"]]
    if "ui" in config:
        ui = config["ui"]
        found += ([f"ui.yaml: does not parse: {ui}"] if isinstance(ui, Exception)
                  else check_ui(ui, paths if isinstance(paths, dict) else {}))
    return found


def _command(found: list, where: str, value) -> None:
    if not isinstance(value, list) or not value or not all(isinstance(w, str) and w for w in value):
        found.append(f"{where}: expected a list of words, the crew command's arguments")


def _fields(found: list, where: str, fields, mode) -> None:
    if mode != "tool":
        found.append(f"{where}: only a tool action takes fields")
    if not isinstance(fields, list) or not fields:
        found.append(f"{where}: expected a list of {{id, label, kind?, required?, hint?}}")
        return
    seen = set()
    for i, f in enumerate(fields):
        at = f"{where}[{i}]"
        if not isinstance(f, dict) or not isinstance(f.get("id"), str) or not UI_ID.fullmatch(f["id"]):
            found.append(f"{at}.id: expected a lowercase id")
            continue
        if f["id"] in seen:
            found.append(f"{at}.id: `{f['id']}` appears twice")
        seen.add(f["id"])
        if not isinstance(f.get("label"), str) or not f["label"].strip():
            found.append(f"{at}.label: expected the words the owner reads")
        if f.get("kind", "text") not in FIELD_KINDS:
            found.append(f"{at}.kind: `{f.get('kind')}` is not one of {', '.join(FIELD_KINDS)}")
        if "required" in f and not isinstance(f["required"], bool):
            found.append(f"{at}.required: expected true or false")


def check_ui(ui, paths: dict) -> list[str]:
    """Every way ui.yaml breaks the console's contract (docs/console.md), as `ui.yaml: key: why`. `paths` is
    layout.yaml's paths: a view, a watch or a config entry names one of them, never a raw path."""
    found: list[str] = []
    if not _mapping(found, "ui.yaml", ui, ("views",)):
        return found
    if "workspace" in ui:
        found.append("ui.yaml: workspace: not a ui key; a workspace is the folder holding layout.yaml's settings file")
    if "title" in ui and not isinstance(ui["title"], str):
        found.append("ui.yaml: title: expected text")

    def layout_name(where, name):
        if name not in paths:
            found.append(f"ui.yaml: {where}: `{name}` is not a path name in layout.yaml")

    providers = ui.get("providers") or {}
    if _mapping(found, "ui.yaml: providers", providers):
        for name, spec in providers.items():
            where = f"providers.{name}"
            if not _mapping(found, f"ui.yaml: {where}", spec, ("command",)):
                continue
            _command(found, f"ui.yaml: {where}.command", spec.get("command"))
            for w in _strings(found, f"ui.yaml: {where}.watch", spec.get("watch")):
                layout_name(f"{where}.watch", w)

    def entries(key, required):
        items = ui.get(key) or []
        if not isinstance(items, list):
            found.append(f"ui.yaml: {key}: expected a list")
            return []
        seen, out = set(), []
        for i, item in enumerate(items):
            where = f"{key}[{i}]"
            if not _mapping(found, f"ui.yaml: {where}", item, ("id", *required)):
                continue
            ident = item.get("id")
            if not isinstance(ident, str) or not UI_ID.match(ident):
                found.append(f"ui.yaml: {where}.id: expected lowercase letters, digits and hyphens")
            elif ident in seen:
                found.append(f"ui.yaml: {where}.id: `{ident}` is used twice")
            seen.add(ident)
            out.append((f"{key}.{ident}", item))
        return out

    for where, view in entries("views", ("kind",)):
        kind = view.get("kind")
        if kind not in VIEW_KINDS:
            found.append(f"ui.yaml: {where}.kind: `{kind}` is not one of {', '.join(VIEW_KINDS)}")
        elif kind == "markdown":
            if "path" not in view:
                found.append(f"ui.yaml: {where}: a markdown view names a layout `path`")
            else:
                layout_name(f"{where}.path", view["path"])
        elif view.get("provider") not in providers:
            found.append(f"ui.yaml: {where}.provider: `{view.get('provider')}` is not under providers")
        if kind == "questions":
            _command(found, f"ui.yaml: {where}.answer", view.get("answer"))
    if not ui.get("views"):
        found.append("ui.yaml: views: the console needs at least one view")

    for where, action in entries("actions", ("label", "mode")):
        mode = action.get("mode")
        if mode not in ACTION_MODES:
            found.append(f"ui.yaml: {where}.mode: `{mode}` is not one of {', '.join(ACTION_MODES)}")
        elif mode == "tool":
            _command(found, f"ui.yaml: {where}.command", action.get("command"))
        elif not isinstance(action.get("prompt"), str) or not action["prompt"].strip():
            found.append(f"ui.yaml: {where}: a {mode} action needs a `prompt`")
        if "confirm" in action and not isinstance(action["confirm"], bool):
            found.append(f"ui.yaml: {where}.confirm: expected true or false")
        if "fields" in action:
            _fields(found, f"ui.yaml: {where}.fields", action["fields"], mode)
        if "status" in action and action["status"] not in providers:
            found.append(f"ui.yaml: {where}.status: `{action['status']}` is not under providers")
        if "undo" in action:
            undo = action["undo"]
            if mode != "tool" or not isinstance(undo, dict):
                found.append(f"ui.yaml: {where}.undo: expected {{label, command}} on a tool action")
            else:
                if not isinstance(undo.get("label"), str) or not undo["label"].strip():
                    found.append(f"ui.yaml: {where}.undo.label: expected the words the owner reads")
                _command(found, f"ui.yaml: {where}.undo.command", undo.get("command"))

    for where, entry in entries("config", ("path",)):
        layout_name(f"{where}.path", entry["path"])
    return found
