"""A crew spec: everything the /crewkit interview learns about a crew, in one file the owner can read and approve,
and that `crewkit new --spec` turns into a crew the same way every time. The spec is kept in the crew's repository
as crew.spec.yaml. The config it generates (crewkit.schema's six files), the crew's skill and its flows are
regenerated from it; anything else in the crew is the owner's.

    name: notescrew                 the crew's name, its repository and its command
    skill: notes                    its slash command, /notes
    purpose: >                      what the crew does and for whom; opens its skill
    roles:                          the subagents; the Lead (this session) is added, holding every capability
      <role>: {title, goal, backstory, tier: deep|standard|light, model?, flows: [..], capabilities: [..], parallel?: N}
    flows:                          the repeatable jobs
      <flow>: {title, description, starts, steps: [..], outputs?: [..], model?}
    models:                         optional: which providers, and the model each tier means at each
      default: anthropic            the provider a bare tier means
      providers: {<provider>: {deep: <model id>, standard: .., light: ..}}   Anthropic's are built in

A `model` is a reference (crewkit.models): a tier (`light`), a tier at a provider (`openai:standard`), or one exact
model (`openai/gpt-5.1`, `anthropic/claude-opus-5-5`). A flow's wins over its role's, and a role's over its tier.
A role on another provider than Anthropic still runs as a Claude subagent, so the guard checks its tool calls, and
hands its drafting and judging to its model with `crewkit model run`; each provider bills through its own CLI's
sign-in (`plan`) or its key (`api`).
    capabilities:                   what a role may use
      <name>: {summary, tools: [..], allow?: [..], outbound?: bool}
    connections:                    what the crew reaches; each is a capability a role may hold
      <name>: {kind: mcp, server, tools: [..], summary, writes?: bool, standing?: text}
      <name>: {kind: cli, command, rules: [..], summary, writes?: bool, never?: [..], standing?: text}
                                    `never`: what the command must not run (required when it writes); every role is refused it
                                    `standing`: the owner's standing approval of a writing connection, in their words and
                                    with its conditions; only then may a role hold it, and it is never asked each time
    approvals:                      acts the crew always stops for; only the Lead holds them, each asked each time (every
                                    writing connection without a `standing` approval)
      <act>: {description, rules: [..]}
    never: [..]                     permission rules no one runs, added to crewkit's own and to each connection's `never`
    knowledge: [..]                 optional: where the domain's knowledge lives, each a folder, git URL or site, or a
                                    mapping of it with the fields knowledge/sources.yaml takes ({url, name?, paths?, track?,
                                    scope?, limit?, refresh?}); `crewkit new` declares each there, which holds them from then on
    record: folder | project        where a workspace keeps the crew's record: the folder itself (folder, the default), or
                                    agents/ inside a project the crew works on, such as a code repository (project)
    outputs: {<path>: what it holds} the workspace's folders; never one every workspace keeps, nor agents/ for a project
                                    crew, and a flow names no folder that nothing writes (the project's own aside)
    schedules: [{name, cron, flow}] what runs on its own while a session is open
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from crewkit.schema import RULE

TIERS = {"deep": ("claude-opus-5-5", "opus"), "standard": ("claude-sonnet-5-5", "sonnet"),
         "light": ("claude-haiku-5-5", "haiku")}
NEVER = ["Bash(rm -rf *)", "Bash(git push --force *)", "Bash(git push * --force *)", "Bash(git push -f *)",
         "Bash(git push * -f *)", "Bash(git reset --hard *)"]
SUBAGENTS_NEVER = ["Bash(git commit *)", "Bash(git push *)"]
# Project folders a flow may name that are the project's, not the workspace's.
PROJECT_FOLDERS = {"app", "src", "lib", "pages", "public", "components", "tests", "test", "docs", "scripts", "api",
                   "styles", "packages", "apps", "node_modules", "dist", "build", "out"}
# A folder a flow names: `plans/` before a space, a placeholder or punctuation, or before a file (`plans/a.md`);
# never a ref or a path into something else (`origin/dev`, `lane/x`), nor a host (`example.com/docs`).
FOLDER = re.compile(r"(?<![\w./:@<>-])([a-z][a-z0-9_-]*)/(?=[\s<`'\"*),;:]|\.(?:\s|$)|$|[\w-]+\.[a-z]{1,5}\b)"
                    r"(?![\w-]*\.(?:com|dev|org|io)\b)")


def connection_never(spec: dict) -> list[str]:
    """Every cli connection's own `never`: what its command must not run, declared beside the rules it may."""
    out: list[str] = []
    for c in (spec.get("connections") or {}).values():
        if isinstance(c, dict):
            out += [r for r in c.get("never") or [] if r not in out]
    return out
NAME = re.compile(r"^[a-z][a-z0-9-]*$")
KEY = re.compile(r"^[a-z][a-z0-9_]*$")
CRON = re.compile(r"^\S+ \S+ \S+ \S+ \S+$")
EXAMPLE = Path(__file__).parent / "templates" / "crew.spec.example.yaml"


def load(path: Path) -> dict:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: a crew spec is a mapping")
    return data


def _map(found, where, value, required=()) -> dict:
    if not isinstance(value, dict):
        found.append(f"{where}: expected a mapping")
        return {}
    found += [f"{where}: missing `{k}`" for k in required if not value.get(k)]
    return value


def _list(found, where, value, of=str) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, of) for v in value):
        found.append(f"{where}: expected a list")
        return []
    return value


def _rules(found, where, value) -> list:
    rules = _list(found, where, value)
    found += [f"{where}: `{r}` is not a permission rule (Tool, Tool(pattern) or mcp__server__tool)"
              for r in rules if not RULE.match(r)]
    return rules


def check(spec: dict) -> list[str]:
    """Every way the spec is incomplete or inconsistent, as `key: why`; empty when it can generate a crew."""
    found: list[str] = []
    for k in ("name", "skill"):
        if not isinstance(spec.get(k), str) or not NAME.match(spec[k]):
            found.append(f"{k}: lowercase letters, digits and dashes, starting with a letter")
    if not isinstance(spec.get("purpose"), str) or not spec["purpose"].strip():
        found.append("purpose: say what the crew does and for whom")
    flows = _map(found, "flows", spec.get("flows") or {})
    caps = _map(found, "capabilities", spec.get("capabilities") or {})
    conns = _map(found, "connections", spec.get("connections") or {})
    roles = _map(found, "roles", spec.get("roles") or {})
    if not roles:
        found.append("roles: a crew needs at least one role besides the Lead")
    if not flows:
        found.append("flows: a crew needs at least one flow")
    for name in [*flows, *caps, *conns, *roles]:
        if not KEY.match(str(name)):
            found.append(f"`{name}`: a name is lowercase letters, digits and underscores")
    if "lead" in roles:
        found.append("roles.lead: the Lead is this session and is added for you; name the subagent roles")
    for clash in set(caps) & set(conns):
        found.append(f"`{clash}` is both a capability and a connection")
    holdable = set(caps) | set(conns)
    run_by: dict[str, list[str]] = {}
    for role, r in roles.items():
        r = _map(found, f"roles.{role}", r, ("title", "goal", "backstory", "tier"))
        if r.get("tier") and r["tier"] not in TIERS:
            found.append(f"roles.{role}.tier: one of {', '.join(TIERS)}")
        for f in _list(found, f"roles.{role}.flows", r.get("flows")):
            if f not in flows:
                found.append(f"roles.{role}.flows: `{f}` is not under flows")
            run_by.setdefault(f, []).append(role)
        for c in _list(found, f"roles.{role}.capabilities", r.get("capabilities")):
            if c not in holdable:
                found.append(f"roles.{role}.capabilities: `{c}` is not under capabilities or connections")
        if "parallel" in r and not (isinstance(r["parallel"], int) and r["parallel"] >= 1):
            found.append(f"roles.{role}.parallel: a whole number of 1 or more")
    found += _model_problems(spec, roles, flows)
    for flow, f in flows.items():
        f = _map(found, f"flows.{flow}", f, ("title", "description", "steps"))
        _list(found, f"flows.{flow}.steps", f.get("steps"))
        _list(found, f"flows.{flow}.outputs", f.get("outputs"))
        if flow not in run_by:
            found.append(f"flows.{flow}: no role runs it; add it to a role's flows")
        elif len(run_by[flow]) > 1:
            found.append(f"flows.{flow}: run by {', '.join(run_by[flow])}; one role runs each flow")
    for cap, c in caps.items():
        c = _map(found, f"capabilities.{cap}", c, ("summary",))
        _rules(found, f"capabilities.{cap}.tools", c.get("tools"))
        _rules(found, f"capabilities.{cap}.allow", c.get("allow"))
    for name, c in conns.items():
        c = _map(found, f"connections.{name}", c, ("kind", "summary"))
        if c.get("kind") == "mcp":
            if not c.get("server") or not _list(found, f"connections.{name}.tools", c.get("tools")):
                found.append(f"connections.{name}: an mcp connection names its server and the tools it uses")
        elif c.get("kind") == "cli":
            if not c.get("command"):
                found.append(f"connections.{name}: a cli connection names its command")
            _rules(found, f"connections.{name}.rules", c.get("rules"))
            if c.get("writes") and "never" not in c:
                found.append(f"connections.{name}: a connection that writes says what its command must never run "
                             "(`never: [..]`, the acts that reach production, publish or delete; [] when none)")
            _rules(found, f"connections.{name}.never", c.get("never"))
        elif c.get("kind"):
            found.append(f"connections.{name}.kind: mcp or cli")
    for name, c in conns.items():
        if not isinstance(c, dict):
            continue
        if "standing" in c and (not c.get("writes") or not isinstance(c["standing"], str) or not c["standing"].strip()):
            found.append(f"connections.{name}.standing: the owner's standing approval of a connection that writes, in "
                         "their words with its conditions")
        holders = [r for r, v in roles.items() if isinstance(v, dict) and name in (v.get("capabilities") or [])]
        if c.get("writes") and not c.get("standing") and holders:
            found.append(f"connections.{name}: {', '.join(holders)} holds a connection that writes; it is the Lead's, "
                         "asked each time, unless the owner gives it a `standing` approval")
        asked = [a for a, v in (spec.get("approvals") or {}).items()
                 if isinstance(v, dict) and set(v.get("rules") or []) & set(connection_rules(c))]
        if c.get("standing") and asked:
            found.append(f"approvals.{asked[0]}: {name} has a standing approval; it is not also asked each time")
    for act, a in _map(found, "approvals", spec.get("approvals") or {}).items():
        a = _map(found, f"approvals.{act}", a, ("description", "rules"))
        _rules(found, f"approvals.{act}.rules", a.get("rules"))
    _rules(found, "never", spec.get("never"))
    known = spec.get("knowledge")
    fields = {"url", "path", "name", "kind", "paths", "track", "scope", "limit", "refresh"}
    if known is not None and (not isinstance(known, list) or not all(
            (isinstance(k, str) and k.strip()) or (isinstance(k, dict) and (k.get("url") or k.get("path"))
                                                   and not set(k) - fields) for k in known)):
        found.append("knowledge: a list of folders, git URLs or documentation sites, each a string or a mapping of "
                     f"{', '.join(sorted(fields))}")
    if spec.get("record", "folder") not in ("folder", "project"):
        found.append("record: folder (the workspace is the folder) or project (agents/ inside the project)")
    from crewkit.layout import BASE

    base = {p.split("/")[0] + "/" for p in BASE["paths"].values()}
    if spec.get("record") == "project":
        base.add("agents/")  # the record itself
    for path in (spec.get("outputs") or {}) if isinstance(spec.get("outputs"), dict) else {}:
        if str(path) in base:
            found.append(f"outputs.{path}: every workspace already keeps {path}; an output is a folder of the crew's own")
    flows_: dict = spec["flows"] if isinstance(spec.get("flows"), dict) else {}
    written = {str(o) for f in flows_.values() if isinstance(f, dict) for o in f.get("outputs") or []}
    written |= {str(o) for o in (spec.get("outputs") or {})} if isinstance(spec.get("outputs"), dict) else set()
    sourced = {str(p).strip("/").split("/")[0] for k in known or [] if isinstance(k, dict) for p in k.get("paths") or []}
    for name, f in flows_.items():
        if not isinstance(f, dict):
            continue
        for o in f.get("outputs") or []:
            if str(o) == "agents/" and spec.get("record") == "project":
                found.append(f"flows.{name}.outputs: agents/ is the record itself; write a folder of the crew's own")
        text = " ".join(str(x) for x in [f.get("starts") or "", *(f.get("steps") or [])])
        for folder in dict.fromkeys(FOLDER.findall(text)):
            if (f"{folder}/" not in written | base and folder not in PROJECT_FOLDERS | sourced):
                found.append(f"flows.{name}: names {folder}/, which no flow writes; add it to a flow's outputs, or "
                             "name what holds it")
    for path, holds in _map(found, "outputs", spec.get("outputs") or {}).items():
        if not isinstance(holds, str) or not holds.strip():
            found.append(f"outputs.{path}: say what it holds")
    for i, s in enumerate(_list(found, "schedules", spec.get("schedules"), dict)):
        if not isinstance(s.get("cron"), str) or not CRON.match(s["cron"]):
            found.append(f"schedules[{i}].cron: five fields, minute hour day month weekday")
        if s.get("flow") not in flows:
            found.append(f"schedules[{i}].flow: `{s.get('flow')}` is not under flows")
    return found


def models_config(spec: dict) -> dict:
    """models.yaml: the tiers, Anthropic's built-in models plus each provider the spec declares, and the default."""
    declared = (spec.get("models") or {}).get("providers") or {}
    providers = {"anthropic": {t: m for t, (m, _) in TIERS.items()} | dict(declared.get("anthropic") or {})}
    providers |= {p: dict(v) for p, v in declared.items() if p != "anthropic"}
    out = {"tiers": {"deep": "the Lead's judgment, and roles that must be careful", "standard": "most work",
                     "light": "reading and sorting at volume"}}
    if (spec.get("models") or {}).get("default"):
        out["default"] = spec["models"]["default"]
    return out | {"providers": providers,
                  "runtimes": {"claude_code": {"provider": "anthropic",
                                               "aliases": {t: a for t, (_, a) in TIERS.items()}}}}


def _model_problems(spec: dict, roles: dict, flows: dict) -> list[str]:
    from crewkit import models

    block = spec.get("models") or {}
    if not isinstance(block, dict) or not isinstance(block.get("providers") or {}, dict):
        return ["models: a mapping with `default` and `providers: {provider: {tier: model}}`"]
    cfg, found = models_config(spec), []
    if block.get("default") and not models.known(cfg, block["default"]):
        found.append(f"models.default: no provider `{block['default']}`")
    for role, r in roles.items():
        if isinstance(r, dict) and (r.get("model") or r.get("tier") in TIERS):
            try:
                base = models.resolve(cfg, r.get("model") or r["tier"])
            except ValueError as e:
                found.append(f"roles.{role}.model: {e}")
                continue
            for f in r.get("flows") or []:
                if isinstance(flows.get(f), dict) and flows[f].get("model"):
                    try:
                        models.resolve(cfg, flows[f]["model"], base.provider)
                    except ValueError as e:
                        found.append(f"flows.{f}.model: {e}")
    return found


def choices(spec: dict) -> tuple[dict, dict]:
    """({role: Choice}, {flow: Choice}) for the spec, as crewkit.models resolves them."""
    from crewkit import models

    cfg = config(spec)
    return ({r: models.for_role(cfg["models"], cfg["agents"], r) for r in spec["roles"]},
            {f: models.for_task(cfg["models"], cfg["agents"], cfg["tasks"], f) for f in spec["flows"]})


# ---- generation -------------------------------------------------------------------------------------------------------

def connection_rules(c: dict) -> list[str]:
    """The tool rules a connection's use matches: every tool of an MCP server, or a CLI's rules."""
    if c.get("kind") == "mcp":
        return [f"mcp__{c.get('server')}__{t}" for t in c.get("tools") or []]
    return list(c.get("rules") or [f"Bash({c.get('command')} *)"])


def capabilities(spec: dict) -> dict:
    """tools.yaml's capabilities: the spec's, each connection's, and each approval as the Lead's alone."""
    roles = spec["roles"]
    held = lambda cap: ["lead", *[r for r, v in roles.items() if cap in (v.get("capabilities") or [])]]  # noqa: E731
    out = {}
    for name, c in (spec.get("capabilities") or {}).items():
        code = {k: list(c[k]) for k in ("tools", "allow") if c.get(k)}
        out[name] = {"roles": held(name), "summary": c["summary"], **({"outbound": True} if c.get("outbound") else {}),
                     **({"claude_code": code} if code else {})}
    for name, c in (spec.get("connections") or {}).items():
        if c["kind"] == "mcp":
            code = {"tools": [f"mcp__{c['server']}__{t}" for t in c["tools"]]}
        else:
            code = {"tools": ["Bash"], **({"allow": list(c["rules"])} if c.get("rules") else {})}
        out[name] = {"roles": held(name), "summary": c["summary"], **({"outbound": True} if c.get("writes") else {}),
                     "claude_code": code}
    off_claude = _off_claude(spec)
    if off_claude:
        out["model_calls"] = {"roles": ["lead", *off_claude], "summary": "One call to the role's or flow's assigned "
                              "model at another provider, with no tools: `crewkit model run <provider/model>`.",
                              "claude_code": {"tools": ["Bash"], "allow": ["Bash(crewkit model run *)"]}}
    for act, a in (spec.get("approvals") or {}).items():
        tools = sorted({r.split("(")[0] for r in a["rules"]})
        out[f"approve_{act}"] = {"roles": ["lead"], "outbound": True, "summary": a["description"],
                                 "claude_code": {"tools": tools, "ask": list(a["rules"])}}
    return out


def _off_claude(spec: dict) -> list[str]:
    """The roles whose model, or one of whose flows' models, is at a provider other than Anthropic."""
    from crewkit import models

    cfg = models_config(spec)
    out = []
    for role, r in spec["roles"].items():
        base = models.resolve(cfg, r.get("model") or r["tier"])
        refs = [base] + [models.resolve(cfg, spec["flows"][f]["model"], base.provider)
                         for f in r.get("flows") or [] if spec["flows"][f].get("model")]
        if any(c.provider != "anthropic" for c in refs):
            out.append(role)
    return out


def role_tools(caps: dict, role: str) -> list[str]:
    seen: list[str] = []
    for c in caps.values():
        if role in c["roles"]:
            seen += [t for t in (c.get("claude_code") or {}).get("tools") or [] if t not in seen]
    return seen


def config(spec: dict) -> dict:
    """The six config files crewkit.schema checks, as data."""
    roles = spec["roles"]
    agents = {"lead": {"role": "Lead", "goal": f"Run /{spec['skill']} for the owner: {_line(spec['purpose'])}",
                       "backstory": "The main session. It briefs each role, reads what comes back, asks the owner "
                                    "every question, and decides what runs next.", "tier": "deep"}}
    agents |= {r: {"role": v["title"], "goal": _line(v["goal"]), "backstory": _line(v["backstory"]), "tier": v["tier"],
                   **({"model": v["model"]} if v.get("model") else {})} for r, v in roles.items()}
    flows = spec["flows"]
    run_by = {f: r for r, v in roles.items() for f in v.get("flows") or []}
    tasks = {f: {"description": _line(v["description"]), "expected_output": "The paths written and a short report.",
                 "agent": run_by[f], **({"model": v["model"]} if v.get("model") else {})} for f, v in flows.items()}
    crew_roles: dict = {"lead": {"knowledge": []}}
    for r, v in roles.items():
        names = ", ".join(flows[f]["title"] for f in v.get("flows") or [])
        code: dict = {"description": f"Use for /{spec['skill']}'s {names} flow"
                                     f"{'s' if len(v.get('flows') or []) > 1 else ''}: {_line(v['goal'])}",
                      "flows": list(v.get("flows") or [])}
        if v.get("parallel", 1) > 1:
            code["parallel"] = {"max": v["parallel"], "split": "one item each"}
        crew_roles[r] = {"knowledge": [], "claude_code": code}
    crew = {"process": "hierarchical", "manager": "lead", "inputs": ["workspace"], "roles": crew_roles}
    if spec.get("schedules"):
        crew["schedules"] = [dict(s) for s in spec["schedules"]]
    tools = {"capabilities": capabilities(spec),
             "never": {"claude_code": {"deny": _merge(_merge(NEVER, connection_never(spec)), spec.get("never"))}, "subagents": list(SUBAGENTS_NEVER)}}
    models = models_config(spec)
    outputs = spec.get("outputs") or {}
    # The paths (state, settings, journal, evidence, the map file) and the junk and SDLC rules are crewkit.layout's BASE.
    layout = {**({"root": "agents"} if spec.get("record") == "project" else {}),
              "map": {"state/state.md": {"holds": "What is true now, and what is next."},
                      "state/workspace.yaml": {"holds": "The owner, the goal, how the folder is versioned, the browser "
                                                        "and where keys are kept: the onboarding's answers."},
                      "state/decisions.md": {"holds": "The owner's dated rulings, one heading a day."},
                      "journal/": {"holds": "One file a day: what ran and what it showed."},
                      "evidence/": {"holds": "What each run read, by date."},
                      "knowledge/": {"holds": "Notes drawn from the sources, each citing what it came from; "
                                              "sources.yaml declares the sources and sources.md lists the notes."},
                      "archive/": {"holds": "Retired copies, kept rather than deleted."},
                      **{p: {"holds": _line(h)} for p, h in outputs.items()}},
              # crewkit.rebuild: what regenerates a workspace (the map), and who writes every other file
              "generate": ["map"],
              "files": [*[{"path": p, "kind": "source", "by": _line(h)} for p, h in outputs.items()],
                        {"path": "state/", "kind": "source", "by": "the Lead: what is true now, at each milestone"},
                        {"path": "journal/", "kind": "source", "by": "every flow: one file a day"},
                        {"path": "evidence/", "kind": "source", "by": "every flow: what each run read"},
                        {"path": "knowledge/", "kind": "source", "by": "the ingest flow: notes and their sources"},
                        {"path": "archive/", "kind": "source", "by": "the Lead: what it retires"}],
              # crewkit.rebuild: a folder is a started workspace once it holds its settings; resolve reads these
              "workspace": {"resolve": {"owner": "settings:owner.name", "goal": "settings:goal"}},
              # crewkit.onboard: the onboarding interview (`crewkit onboard add` grows it) and where its answers go
              "onboard": {"interview": "interviews/onboard.yaml", "answers": "state/onboard.yaml",
                          "writes": {"state/workspace.yaml": {"owner.name": "owner.name", "goal": "goal",
                                                              "vcs.base": "vcs_base", "vcs.merge": "vcs_merge",
                                                              "account.github": "account_github",
                                                              "account.git_author": "account_git_author"}}}}
    return {"agents": agents, "tasks": tasks, "crew": crew, "tools": tools, "models": models, "layout": layout}


def flow_file(spec: dict, flow: str, caps: dict) -> str:
    f = spec["flows"][flow]
    role = next(r for r, v in spec["roles"].items() if flow in (v.get("flows") or []))
    tools = ", ".join(f"`{t}`" for t in role_tools(caps, role))
    steps = "\n".join(f"{i}. {_line(s)}" for i, s in enumerate(f["steps"], 1))
    outs = "".join(f"- `<ws>/{o}`\n" for o in f.get("outputs") or [])
    return (f"# {f['title']}\n\n**Tools:** {tools}\n\nRun by the {spec['roles'][role]['title']}. "
            f"{_line(f.get('starts') or '')}\n\n{steps}\n" + (f"\nWrites:\n\n{outs}" if outs else ""))


def skill_file(spec: dict) -> str:
    s, roles, flows = spec["skill"], spec["roles"], spec["flows"]
    prefix = f"{s}-"
    from crewkit import models

    by_role, by_flow = choices(spec)
    cfg = models_config(spec)

    def model_cell(r, f):
        c = by_flow[f]
        alias = models.claude_code(cfg, c)
        return f"`{alias}`" if alias else f"`{c.text}`, through `crewkit model run`"

    rows = "\n".join(f"| {flows[f]['title']} | `{prefix}{r.replace('_', '-')}` | {model_cell(r, f)} | "
                     f"{v.get('parallel', 1)} | {_line(flows[f]['description'])} |"
                     for r, v in roles.items() for f in v.get("flows") or [])
    approvals = "\n".join(f"- {_line(a['description'])}" for a in (spec.get("approvals") or {}).values()) or "- None."
    standing = "\n".join(
        f"- {_line(c['summary'])} ({', '.join(r for r, v in roles.items() if n in (v.get('capabilities') or []))}): "
        f"{_line(c['standing'])}" for n, c in (spec.get("connections") or {}).items() if c.get("standing"))
    standing_text = ("\n## Acts the owner approved in advance\n\nThese need no yes each time, only while their "
                     f"conditions hold; when one doesn't, it waits for the owner like the acts above.\n\n{standing}\n"
                     ) if standing else ""
    scheds = "\n".join(f"- `{x['cron']}`: {flows[x['flow']]['title']} ({x['name']})"
                       for x in spec.get("schedules") or [])
    sched_text = ("\n## Schedules\n\nWhile a session is open, arm each with this agent's scheduler (Claude Code: "
                  "CronCreate) at the start of the session, if the owner agrees, and run its flow when it fires. Nothing "
                  f"runs while no session is open.\n\n{scheds}\n") if scheds else ""
    return f"""---
name: {s}
description: "{_line(spec['purpose']).replace('"', "'")} Use when the user types /{s}."
---

# /{s}

{_line(spec['purpose'])}

This session is the Lead of {spec['name']}. `<crew>` is this crew's clone (`{spec['name']} path` prints it); `<ws>`
is the workspace, the current folder unless the owner names one. Its `AGENTS.md` maps it.

1. Run `{spec['name']} workspace resolve [<ws>]`. When `exists` is false, start it: `{spec['name']} workspace init <ws>`,
   then relay the onboarding interview: `{spec['name']} workspace interview <ws> next` prints the next question as
   JSON; ask it with AskUserQuestion (its default first, marked "(Recommended)"), then `{spec['name']} workspace
   interview <ws> answer <id> "<answer>"` until `next` prints `done`, and `{spec['name']} workspace onboard <ws>`
   writes the answers into the workspace. When `built` is older than `version`, run `{spec['name']} workspace upgrade
   <ws>` first.
2. Otherwise read `<ws>/state/state.md` and the newest file in `<ws>/journal/`, and resume from what they record.
   Then do what `workspace resolve`'s `browser.check` says, every session: ask the owner whether Claude in Chrome is
   installed when nothing is recorded, or call its `tabs_context_mcp` and hold the browser flows while it fails.
   Before anything writes to GitHub or commits, check it acts as `resolve`'s `account`: `gh api user --jq .login`
   prints its `github`, and each commit is authored as its `git_author`; when either differs, stop and tell the owner.
3. Run each flow by spawning its role with the Agent tool and a brief naming the material and the output; read
   `<crew>/skills/{s}/flows/<flow>.md` before you brief it. Pass the table's model as the Agent tool's `model` when
   it is a Claude alias; a model at another provider is the role's to call, and its brief says how. On an agent
   other than Claude Code, run the role yourself and make the same calls. Ask the owner every question yourself.
4. Journal what ran in `<ws>/journal/<date>.md`, and update `<ws>/state/state.md`.

| Flow | Role | Model | At once | What it does |
|---|---|---|---|---|
{rows}

## Acts that wait for the owner

Stop before each of these, show exactly what would happen, and go on only on the owner's yes:

{approvals}
{standing_text}{sched_text}"""


def files(spec: dict) -> dict[str, str]:
    """Every file the spec generates, by path in the crew's repository, given its package name."""
    pkg = re.sub(r"\W", "_", spec["name"])
    cfg = config(spec)
    caps = cfg["tools"]["capabilities"]
    out = {f"src/{pkg}/config/{n}.yaml": yaml.safe_dump(d, sort_keys=False, width=110, allow_unicode=True)
           for n, d in cfg.items()}
    out[f"skills/{spec['skill']}/SKILL.md"] = skill_file(spec)
    out |= {f"skills/{spec['skill']}/flows/{f}.md": flow_file(spec, f, caps) for f in spec["flows"]}
    out["crew.spec.yaml"] = yaml.safe_dump(spec, sort_keys=False, width=110, allow_unicode=True)
    return out


def _line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _merge(base: list, extra) -> list:
    return base + [r for r in extra or [] if r not in base]
