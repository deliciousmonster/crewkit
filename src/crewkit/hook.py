# The guard hook every crew runs from Claude Code (PreToolUse, and SubagentStop for a gated role), over the policy its
# renderer wrote to .claude/roles.json (crewkit.render.role_policy). A crew's own guard is its vertical checks and
# one call to main(); crewkit holds the rest:
#   - each Bash line read as the commands it runs (crewkit.shell), and a bare `mcp__<server>` rule naming every tool
#     of that server, as settings.json reads it;
#   - the subagent never-list, which binds only inside a subagent;
#   - a workspace's `credentials:` (crewkit.credentials): no tool call reads a location it names;
#   - a workspace's `roles:` (grant, revoke, never, allow) from the nearest record's
#     settings, and the guarded acts a workspace's `allow:` lifts for the Lead alone;
#   - crewkit.guard.denial: background work, attribution, the never-list, spawning, tools and capabilities;
#   - then the crew's checks, in order, each (event, policy) -> reason or None;
#   - on SubagentStop, a gated role sent back when it edited after its last passing gate run (gate_stop).
# A backstop fails open: an unreadable event or policy denies nothing, and the crew's rules still bind.
import json
import re
import sys
from pathlib import Path

from crewkit.guard import denial, deny, in_workspace, rule_matches
from crewkit.shell import commands

def records(cwd: str, policy: dict) -> list[Path]:
    """The settings file of each record at or above cwd, nearest first: a folder holding roles.json's `record`
    (layout.yaml's place) settings file."""
    settings = policy["record"]["settings"]
    return [d / settings for d in [Path(cwd or "."), *Path(cwd or ".").parents] if (d / settings).is_file()]


def overrides(cwd: str, policy: dict) -> dict:
    """The `roles:` section of the nearest workspace.yaml above cwd, or {}, with `never` and `subagents.never`
    joined from every workspace above it, so a checkout's rules also bind a worktree that carries a record."""
    found = []
    for settings in records(cwd, policy):
        text = settings.read_text() if settings.is_file() else ""
        roles: dict = {}
        if re.search(r"^roles:", text, re.M):
            import yaml

            try:
                roles = (yaml.safe_load(text) or {}).get("roles") or {}
            except yaml.YAMLError:  # a half-edited file fails open, as the backstop does
                pass
        found.append(roles)
    if not found:
        return {}
    sub = [r for f in found for r in (f.get("subagents") or {}).get("never") or []]
    return found[0] | {"never": [r for f in found for r in f.get("never") or []], "subagents": {"never": sub}}


def secrets(cwd: str, policy: dict) -> list[Path]:
    """Every credential location named by a workspace at or above cwd (crewkit.credentials), as absolute paths."""
    from crewkit.credentials import expand

    found = []
    for settings in records(cwd, policy):
        text = settings.read_text() if settings.is_file() else ""
        if not re.search(r"^credentials:", text, re.M):
            continue
        import yaml

        try:
            listed = (yaml.safe_load(text) or {}).get("credentials") or []
        except yaml.YAMLError:
            continue
        ws = Path(str(settings)[: -len(policy["record"]["settings"])]) / (policy["record"].get("workspace") or "")
        found += [expand(c["path"], ws) for c in listed if isinstance(c, dict) and c.get("path")]
    return found


def adjusted(policy: dict, roles: dict) -> dict:
    """The policy with a workspace's grants, revokes and extra never-rules applied: a grant lifts the capability's
    rules from the role's deny map and adds its tools, and a revoke the reverse. A role key is a role as tools.yaml
    names it (engineer covers every engineer-<language>), or "*" for every role."""
    def named(key, agent):
        return [c for k in (agent["role"], "*") for c in ((roles.get(key) or {}).get(k) or [])]

    caps, agents = policy["capabilities"], {}
    for name, agent in policy["agents"].items():
        granted, revoked = set(named("grant", agent)), set(named("revoke", agent))
        deny = {r: c for r, c in agent["deny"].items() if c not in granted}
        deny |= {r: c for c in revoked for r in caps.get(c, {}).get("rules", [])}
        held = [c for c, cap in caps.items() if (agent["role"] in cap["roles"] or c in granted) and c not in revoked]
        agents[name] = agent | {"deny": deny, "tools": list(dict.fromkeys(t for c in held for t in caps[c]["tools"]))}
    return policy | {"agents": agents, "never": policy["never"] + list(roles.get("never") or [])}


def allowed(roles: dict, policy: dict) -> set:
    """The guarded acts a workspace's `roles: allow:` lifts: the `acts` of each entry that records the owner's
    `words` and a `date`. An entry without both lifts nothing."""
    entries: list = roles["allow"] if isinstance(roles.get("allow"), list) else []
    return {a for e in entries if isinstance(e, dict) and e.get("words") and e.get("date")
            for a in e.get("acts") or [] if a in policy.get("guarded", {})}


def guarded(event: dict, policy: dict, lifted: set, bound: bool) -> str | None:
    """The reason to deny a guarded act, or None: it binds where the never-list does, and a lift reaches only the
    Lead, the main session, never a subagent."""
    tool, command = event.get("tool_name", ""), (event.get("tool_input") or {}).get("command", "")
    lead = not event.get("agent_id") and event.get("agent_type") not in policy["agents"]
    for act, spec in (policy.get("guarded") or {}).items():
        rule = next((r for r in spec["rules"] if rule_matches(r, tool, command)), None)
        if not rule or not bound or (lead and act in lifted):
            continue
        if not lead:
            return (f"`{rule}` is the guarded act `{act}` (tools.yaml): {spec['description']} Only the Lead does it, "
                    f"where the workspace allows it; report what you would do.")
        return (f"`{rule}` is the guarded act `{act}` (tools.yaml): {spec['description']} This workspace does not "
                f"allow it. On the owner's word, add to `roles:` in state/workspace.yaml: "
                f"`allow: [{{acts: [{act}], words: \"<the owner's words>\", date: <YYYY-MM-DD>}}]`.")
    return None


def pre(event: dict, policy: dict, checks=()) -> str | None:
    """The reason to deny this call, or None. `checks` are the crew's own, run after crewkit's find nothing."""
    raw = event  # crewkit's background check reads the call as written: Monitor, `timeout` and `nohup` intact
    if event.get("tool_name") == "Monitor":  # its command runs in the Bash shell
        event = event | {"tool_name": "Bash"}
    lifted: set = set()
    if roles := overrides(event.get("cwd", ""), policy):
        policy, lifted = adjusted(policy, roles), allowed(roles, policy)
        if event.get("agent_id"):
            policy = policy | {"never": policy["never"] + roles["subagents"]["never"]}
    tool = event.get("tool_name", "")
    if tool == "Bash":
        command = "\n".join(commands((event.get("tool_input") or {}).get("command") or ""))
        event = event | {"tool_input": {"command": command}}
    if locs := secrets(event.get("cwd", ""), policy):
        from crewkit.credentials import reason as secret, touched

        probe = event  # a Bash line is read as written too: the shell reader drops redirections like `< file`
        if tool == "Bash":
            written = str((raw.get("tool_input") or {}).get("command") or "")
            probe = event | {"tool_input": {"command": f"{written}\n{event['tool_input']['command']}"}}
        if loc := touched(probe, locs, Path(event.get("cwd") or ".")):
            return secret(loc)
    else:  # a bare `mcp__<server>` rule names every tool of that server, as settings.json reads it
        policy = policy | {"never": policy["never"] + [tool for r in policy["never"] if tool.startswith(f"{r}__")]}
    if event.get("agent_id") and tool == "Bash":
        command = event["tool_input"]["command"]
        if rule := next((r for r in policy.get("subagents_never") or [] if rule_matches(r, tool, command)), None):
            return f"`{rule}` is on the crew's subagent never-list (tools.yaml); only the Lead does it, on the owner's word."
    marker, where = policy["record"]["settings"], "tools.yaml, or the workspace's roles:"
    bound = event.get("agent_type") in policy["agents"] or in_workspace(event.get("cwd", ""), marker)
    if reason := guarded(event, policy, lifted, bound):
        return reason
    if reason := denial(event, policy, marker, where, raw=raw):
        return reason
    for check in checks:
        if reason := check(event, policy):
            return reason
    return None


def tool_calls(transcript: str) -> tuple:
    """(name, input, is_error) for each tool call in a subagent's transcript, in order, and its last text."""
    uses, errors, text = [], {}, ""
    for line in Path(transcript).read_text().splitlines():
        entry = json.loads(line)
        if entry.get("type") not in ("assistant", "user"):
            continue
        content = (entry.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "text" and entry["type"] == "assistant":
                text = part.get("text") or ""
            elif part.get("type") == "tool_use":
                uses.append((part.get("id"), part.get("name"), part.get("input") or {}))
            elif part.get("type") == "tool_result":
                errors[part.get("tool_use_id")] = bool(part.get("is_error"))
    return [(name, given, errors.get(i)) for i, name, given in uses], text


def gate_stop(event: dict, policy: dict, edits, command: str, hint: str = "") -> str | None:
    """The reason to send a gated subagent back, or None: it edited (by `edits(name, input, policy)`) after its
    last passing run of the gate. A workspace's `roles: gate:` may name another `command`, or a `hold` line that
    the report ends with while the workspace holds the gate. `hint` says how to run the default gate."""
    agent = policy["agents"].get(event.get("agent_type") or "")
    if not agent or not agent["gated"] or event.get("stop_hook_active") or not event.get("agent_transcript_path"):
        return None
    gate = overrides(event.get("cwd", ""), policy).get("gate") or {}
    run_cmd, hold = gate.get("command") or command, gate.get("hold")
    calls, text = tool_calls(event["agent_transcript_path"])
    if hold and hold in text:
        return None
    last_edit = last_pass = -1
    for n, (name, given, failed) in enumerate(calls):
        if edits(name, given, policy):
            last_edit = n
        elif name == "Bash" and run_cmd in given.get("command", "") and failed is False:
            last_pass = n
    if last_edit > last_pass:
        run = f"`{run_cmd}`" if gate.get("command") else (hint or f"`{run_cmd}`")
        held = f" If this workspace holds the gate for now, end your report with `{hold}`." if hold else ""
        return (f"You edited code after the last passing gate run. Run {run}, fix what it finds, and report its "
                f"result; a change is not done until it passes.{held}")
    return None


def main(roles: Path, argv: list | None = None, checks=(), stop=None) -> int:
    """The hook's entry: `pre` (or no argument) for PreToolUse, `stop` for SubagentStop with the crew's `stop`
    (event, policy) -> reason. Prints Claude Code's deny or block, and always exits 0."""
    argv = sys.argv[1:] if argv is None else argv
    try:
        event, policy = json.load(sys.stdin), json.loads(Path(roles).read_text())
    except (OSError, ValueError):
        return 0  # a backstop fails open; the crew's rules still bind
    if argv[:1] in ([], ["pre"]):
        if reason := pre(event, policy, checks):
            print(deny(reason))
    elif argv[:1] == ["stop"] and stop:
        if reason := stop(event, policy):
            print(json.dumps({"decision": "block", "reason": reason}))
    return 0
