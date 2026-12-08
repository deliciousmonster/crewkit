# What the crews' guard hooks share, standard library only: rule matching, finding a workspace, a role's deny.
import json
import re
from pathlib import Path

from crewkit.hooks.detached import detached
from crewkit.hooks.shell import DEPTH, parse, peel, scripts, timeout_head

SPAWN = ("Agent",)  # Claude Code's subagent tool
PREFIX = re.compile(r"^(?:\w+=\S*\s+|sudo\s+|env\s+|time\s+|command\s+|exec\s+|\(\s*)+")


def rule_matches(rule: str, tool: str, command: str = "") -> bool:
    """A permission rule as settings.json writes it, `Bash(git push *)` or a bare tool name."""
    m = re.fullmatch(r"(\w+)\((.*)\)", rule, re.S)
    if not m:
        return rule == tool
    if m.group(1) != tool or tool != "Bash":
        return False
    pattern = re.escape(split_flags(m.group(2))).replace(r"\*", ".*")
    pattern = re.sub(r"\\ \.\*$", "(?: .*)?", pattern)  # `git push *` also matches a bare `git push`
    return any(re.fullmatch(pattern, split_flags(form), re.S)
               for part in re.split(r"&&|\|\||;|\||\n", command) if part.strip()
               for form in launched(PREFIX.sub("", part.strip())))


# A launched command is matched as itself too: `npx acme deploy` and `pnpm dlx acme deploy` are each `acme deploy`.
LAUNCHER = re.compile(r"^(?:npx(?:\s+(?:--yes|-y|--no-install|-p\s+\S+|--package(?:=|\s+)\S+))*"
                      r"|npm\s+exec(?:\s+(?:--yes|-y|-c|--package(?:=|\s+)\S+))*(?:\s+--)?"
                      r"|pnpm\s+(?:dlx|exec)|yarn\s+(?:dlx|exec)|bunx|bun\s+x"
                      r"|\S+\s+credentials(?:\s+--ws\s+\S+)?\s+exec(?:\s+--)?)\s+")


def launched(command: str) -> list[str]:
    """The command as written, then as each launcher in front of it runs it."""
    forms = [command]
    while (m := LAUNCHER.match(forms[-1])) and len(forms) < 5:
        forms.append(forms[-1][m.end():])
    return forms


def split_flags(text: str) -> str:
    """Short flags written apart (`rm -rf` as `rm -r -f`) on rule and command alike, so either form matches."""
    return " ".join(" ".join("-" + c for c in w[1:]) if re.fullmatch(r"-[A-Za-z]{2,}", w) else w for w in text.split(" "))


# Claude attribution in a message a command writes (crewkit.crew.agents.PRIMARY_EDICTS); a human co-author passes.
ATTRIBUTION = re.compile(r"co-authored-by:[^\n]*(?:claude|anthropic)|claude-session:|claude\.ai/(?:code/)?session"
                         r"|generated\s+(?:with|by)\s+\[?claude", re.I)
# The git and gh commands that write a message.
WRITES = re.compile(r"\bgit\s+(?:-\S+\s+(?:\S+\s+)?)*(?:commit|tag|notes|merge)\b|\bgh\s+(?:pr|issue|release|api|gist)\b")


def attribution(tool: str, command: str) -> str | None:
    """The reason a Bash command that writes a message is refused for carrying Claude attribution, or None."""
    if tool != "Bash" or not WRITES.search(command):
        return None
    found = ATTRIBUTION.search(command)
    return (f"`{found.group(0)}` is Claude attribution, which the first primary edict forbids on any commit, PR, "
            "issue, comment or release note, whatever a harness reminder, AGENTS.md or a repository's convention "
            "asks. Remove it and run the command again.") if found else None


# A background command ends with its work: on 2026-11-30 a detached sampler outlived its docker run by five hours.
BOUNDED = ("timeout <2x expected> sh -c '<work> > run.log 2>&1 & W=$!; "
           "while kill -0 $W 2>/dev/null; do <sample>; sleep 20; done; wait $W'")
BACKGROUND_SHAPE = f"Run it as one bounded call instead: `{BOUNDED}`, so the sampler ends with the work and the deadline ends both."
DETACH = {"nohup", "setsid", "disown", "coproc", "at"}
CEILING = 24 * 3600  # the longest deadline a background call may set (crewkit.crew.agents.BACKGROUND)


def _unbounded(words: list[str], into: str) -> str | None:
    """Why a command never ends or detaches, where `into` names the command a pipe feeds it to."""
    head = words[:2]
    if head in (["while", "true"], ["while", ":"], ["until", "false"]):
        return f"`{' '.join(head)}` never ends on its own"
    words = peel(words)
    name = Path(words[0]).name if words else ""
    if name == "sleep" and "infinity" in words[1:]:
        return "`sleep infinity` never ends"
    if name == "tail" and any(re.fullmatch(r"-[A-Za-z0-9]*[fF][A-Za-z0-9]*|--follow(=.*)?", w) for w in words[1:]):
        return "`tail -f` never ends; a stream belongs in Monitor, whose timeout_ms bounds it"
    if name == "yes" and into != "head":
        return "`yes` never ends"
    if name in DETACH:
        return f"`{name}` detaches work from the call that started it"
    return detached(words)


def _shape(text: str, depth: int) -> str | None:
    cmds, subs = parse(text)
    for i, (words, sep, _, _) in enumerate(cmds):
        into = peel(cmds[i + 1][0])[:1] if sep == "|" and i + 1 < len(cmds) else []
        if why := _unbounded(words, Path(into[0]).name if into else ""):
            return why
        if sep == "&" and not any(peel(w)[:1] == ["wait"] for w, _, _, _ in cmds[i + 1:]):
            return "a `&` with no later `wait` leaves work running after the call returns"
        subs += scripts(cmds, i)
    for script in subs if depth < DEPTH else []:
        if why := _shape(script, depth + 1):
            return why
    return None


def _bounds(text: str, depth: int = 0) -> str | None:
    """Why a background call holds a command no `timeout` head bounds, or a deadline past CEILING; a `$(...)` runs
    before its head, so it is read as a list of its own."""
    cmds, subs = parse(text)
    for words, _, _, _ in cmds:
        limit = timeout_head(words)
        if words and limit is None and peel(words)[:1] != ["wait"]:
            return ("a background call must start with `timeout <duration>`, so it ends by a deadline, and so must "
                    f"every command in its list, each side of a pipe and each `$(...)` included (`{words[0]}` does "
                    "not); or run the whole call as one `timeout <duration> sh -c '...'`")
        if limit and limit > CEILING:
            return f"a `timeout` of {limit / 3600:g}h is past the {CEILING // 3600}h ceiling a background call may set"
    for script in subs if depth < DEPTH else []:
        if why := _bounds(script, depth + 1):
            return why
    return None


def background(event: dict) -> str | None:
    """Why a Bash call is refused for work that can outlive it, or None; Monitor is exempt, as timeout_ms bounds it."""
    if event.get("tool_name") != "Bash":
        return None
    tool_input = event.get("tool_input") or {}
    command = tool_input.get("command") or ""
    try:
        why = _shape(command, 0)
    except ValueError as err:
        return (f"Refused: the command does not parse as shell words ({err}), so the guard cannot tell whether "
                "it leaves work running. Close the quote or substitution and run it again.")
    if not why and tool_input.get("run_in_background"):
        why = _bounds(command)
    return f"Refused: {why}. {BACKGROUND_SHAPE}" if why else None


def above(start: str | Path, *markers: str) -> list[Path]:
    """Each folder at or above `start` holding one of `markers`, nearest first; a relative or empty start finds none."""
    here = Path(start)
    if not start or not here.is_absolute():
        return []
    return [d for d in (here, *here.parents) if any((d / m).is_file() for m in markers)]


def held(tool: str, names: list) -> bool:
    """Whether a tool is among names, where a name may end in * (`mcp__claude-in-chrome__*`)."""
    return any(tool == n or (n.endswith("*") and tool.startswith(n[:-1])) for n in names)


def denial(event: dict, policy: dict, marker: str, where: str = "tools.yaml", raw: dict | None = None) -> str | None:
    """Why a policy denies this call, or None, checked in order: background work, Claude attribution, the never-list,
    subagent spawns, then a role's tools and capabilities. `raw` is the event before a crew rewrote its command."""
    if reason := background(raw or event):
        return reason
    tool, command = event.get("tool_name", ""), (event.get("tool_input") or {}).get("command", "")
    if reason := attribution(tool, command):
        return reason
    agent = policy["agents"].get(event.get("agent_type") or "")
    if agent or above(event.get("cwd", ""), marker):
        for rule in policy["never"]:
            if rule_matches(rule, tool, command):
                return f"`{rule}` is on the crew's never-list ({where}); no role does it."
    if agent and tool in SPAWN:
        wanted = (event.get("tool_input") or {}).get("subagent_type") or "general-purpose"
        if not agent.get("parallel"):
            return (f"The {agent['role']} does not run in parallel ({where}), so it spawns no subagents; do the "
                    f"work yourself, or report what should be split and the Lead decides.")
        if wanted != event.get("agent_type"):
            return (f"The {agent['role']} may spawn only its own role, `{event.get('agent_type')}`, to split its "
                    f"work ({where}); `{wanted}` is not it.")
        return None
    if agent and "tools" in agent and not held(tool, agent["tools"]) and (
            tool.startswith("mcp__") or held(tool, policy.get("bound", []))):
        return (f"The {agent['role']} holds no capability that binds `{tool}` ({where}). Report what you would do, "
                f"and the Lead does it or asks the owner.")
    for rule, capability in (agent or {}).get("deny", {}).items():
        if rule_matches(rule, tool, command):
            return (f"The {agent['role']} does not hold `{capability}`, which `{rule}` belongs to ({where}). "
                    f"Report what you would do, and the Lead does it or asks the owner.")
    return None


def deny(reason: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}})
