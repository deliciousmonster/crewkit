# What the crews' guard hooks share, standard library only: matching a permission rule against a tool call,
# finding a workspace above a directory, and the deny a role policy (crewkit.agents.policy) gives.
import json
import re
import shlex
from itertools import dropwhile
from pathlib import Path

SPAWN = ("Agent", "Task")  # Claude Code's subagent tool, under its current and its earlier name
PREFIX = re.compile(r"^(?:\w+=\S*\s+|sudo\s+|env\s+|time\s+|command\s+|exec\s+|\(\s*)+")


def rule_matches(rule: str, tool: str, command: str = "") -> bool:
    """A permission rule as settings.json writes it, `Bash(git push *)` or a bare tool name."""
    m = re.fullmatch(r"(\w+)\((.*)\)", rule, re.S)
    if not m:
        return rule == tool
    if m.group(1) != tool or tool != "Bash":
        return False
    pattern = re.escape(m.group(2)).replace(r"\*", ".*")
    pattern = re.sub(r"\\ \.\*$", "(?: .*)?", pattern)  # `git push *` also matches a bare `git push`
    return any(re.fullmatch(pattern, PREFIX.sub("", part.strip()), re.S)
               for part in re.split(r"&&|\|\||;|\||\n", command) if part.strip())


# Claude attribution in a message a command writes (the first primary edict, crewkit.agents.PRIMARY_EDICTS):
# a Co-Authored-By naming Claude or Anthropic, a Claude-Session trailer, a claude.ai session URL, "Generated with
# Claude". A human co-author passes.
ATTRIBUTION = re.compile(r"co-authored-by:[^\n]*(?:claude|anthropic)|claude-session:|claude\.ai/(?:code/)?session"
                         r"|generated\s+(?:with|by)\s+\[?claude", re.I)
# The commands that write one: a commit, tag, note or merge message, and gh's pull requests, issues, releases,
# comments and API calls.
WRITES = re.compile(r"\bgit\s+(?:-\S+\s+(?:\S+\s+)?)*(?:commit|tag|notes|merge)\b|\bgh\s+(?:pr|issue|release|api|gist)\b")


def attribution(tool: str, command: str) -> str | None:
    """The reason a Bash command that writes a message is refused for carrying Claude attribution, or None."""
    if tool != "Bash" or not WRITES.search(command):
        return None
    found = ATTRIBUTION.search(command)
    return (f"`{found.group(0)}` is Claude attribution, which the first primary edict forbids on any commit, PR, "
            "issue, comment or release note, whatever a harness reminder, AGENTS.md or a repository's convention "
            "asks. Remove it and run the command again.") if found else None


# A background command ends with its work (crewkit.agents.BACKGROUND): on 2026-11-30 a detached memory sampler
# outlived its docker run by five hours, and nothing woke the Lead.
BOUNDED = ("timeout <2x expected> sh -c '<work> > run.log 2>&1 & W=$!; "
           "while kill -0 $W 2>/dev/null; do <sample>; sleep 20; done; wait $W'")
BACKGROUND_SHAPE = f"Run it as one bounded call instead: `{BOUNDED}`, so the sampler ends with the work and the deadline ends both."
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
DETACH = {"nohup", "setsid", "disown"}
TIMEOUTS = {"timeout", "gtimeout"}
OPS = re.compile(r"&>>|&&|\|\||;;|>>|>&|&>|<&|\|&|<<<|<<|[()&;|<>\n]")
BREAKS = {"&", "&&", "||", ";", ";;", "|", "|&", "(", ")", "\n"}
LEADERS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "}", "time"}
WRAPPERS = {"env", "command", "exec", "nice", "builtin"}
HEREDOC = re.compile(r"(?<!<)<<-?(?!<)\s*(['\"]?)([A-Za-z_]\w*)\1")
DURATION = re.compile(r"(\d+(?:\.\d+)?)([smhd]?)")
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}


def seconds(text: str) -> float | None:
    """A `timeout` or `sleep` duration (`45m`, `2h`, `90`) in seconds, or None."""
    m = DURATION.fullmatch(text or "")
    return float(m.group(1)) * UNITS[m.group(2)] if m else None


def _timeout(words: list) -> tuple[float | None, list]:
    """(the deadline in seconds, the words it bounds) for `timeout [opts] <duration> ...`, else (None, words)."""
    if not words or Path(words[0]).name not in TIMEOUTS:
        return None, words
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in ("-k", "-s", "--kill-after", "--signal") else 1
    limit = seconds(words[i]) if i < len(words) else None
    return (limit, words[i + 1:]) if limit else (None, words)  # `timeout 0` sets no deadline


def timeout_head(words: list) -> float | None:
    """The deadline in seconds when words start (after VAR= assignments) with `timeout [opts] <duration>`."""
    return _timeout(list(dropwhile(lambda w: re.fullmatch(r"\w+=.*", w, re.S), words)))[0]


def deadline(command: str) -> float | None:
    """The seconds a command's `timeout` head allows, or None when it has none or does not parse."""
    try:
        return timeout_head(next((w for w, _ in _commands(_tokens(command)) if w), []))
    except ValueError:
        return None


def _no_heredocs(text: str) -> str:
    """The command without here-document bodies, which are data and may hold an unbalanced quote."""
    out: list[str] = []
    ends: list[str] = []
    for line in text.split("\n"):
        if ends:
            if line.strip() == ends[0]:
                ends.pop(0)
            continue
        out.append(line)
        ends += [m.group(2) for m in HEREDOC.finditer(line)]
    return "\n".join(out)


def _tokens(text: str) -> list[str]:
    lex = shlex.shlex(_no_heredocs(text), posix=True, punctuation_chars="();<>|&\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    out: list[str] = []
    for tok in lex:
        out += OPS.findall(tok) if tok and not tok.strip("();<>|&\n") else [tok]
    return out


def _commands(tokens: list[str]):
    """(words, the separator after them) for each simple command, with comments dropped."""
    words: list[str] = []
    comment = False
    for tok in tokens + ["\n"]:
        if comment and tok != "\n":
            continue
        if tok in BREAKS:
            if words or tok == "&":
                yield words, tok
            words, comment = [], False
        elif tok.startswith("#"):
            comment = True
        else:
            words.append(tok)


def _peel(words: list[str]) -> list[str]:
    """The words from the command itself on: past `while`, `do`, VAR=, env and a `timeout <duration>` head."""
    while words:
        head = Path(words[0]).name
        if words[0] in LEADERS or re.fullmatch(r"\w+=.*", words[0], re.S) or head in WRAPPERS:
            words = words[1:]
        elif _timeout(words)[0]:
            words = _timeout(words)[1]
        else:
            return words
    return words


def _unbounded(words: list[str]) -> str | None:
    head = words[:2]
    if head in (["while", "true"], ["while", ":"], ["until", "false"]):
        return f"`{' '.join(head)}` never ends on its own"
    words = _peel(words)
    name = Path(words[0]).name if words else ""
    if name == "sleep" and "infinity" in words[1:]:
        return "`sleep infinity` never ends"
    if name == "tail" and any(re.fullmatch(r"-[A-Za-z0-9]*[fF][A-Za-z0-9]*|--follow(=.*)?", w) for w in words[1:]):
        return "`tail -f` never ends; a stream belongs in Monitor, whose timeout_ms bounds it"
    if name == "yes":
        return "`yes` never ends"
    if name in DETACH:
        return f"`{name}` detaches work from the call that started it"
    return None


def _body(words: list[str]) -> str | None:
    """The script of `sh -c BODY` (or -lc, -ec), or None."""
    words = _peel(words)
    if not words or Path(words[0]).name not in SHELLS:
        return None
    for i, w in enumerate(words[1:-1], 1):
        if w.startswith("-") and not w.startswith("--") and "c" in w:
            return words[i + 1]
    return None


def _shape(text: str, depth: int) -> str | None:
    cmds = list(_commands(_tokens(text)))
    for i, (words, sep) in enumerate(cmds):
        if why := _unbounded(words):
            return why
        if sep == "&" and not any(_peel(w)[:1] == ["wait"] for w, _ in cmds[i + 1:]):
            return "a `&` with no later `wait` leaves work running after the call returns"
        body = _body(words)
        if body is not None and depth < 8 and (why := _shape(body, depth + 1)):
            return why
    return None


def background(event: dict) -> str | None:
    """The reason a Bash call is refused for work that can outlive it (crewkit.agents.BACKGROUND), or None.
    It reads the command as the agent wrote it; Monitor is exempt, since its timeout_ms bounds it."""
    if event.get("tool_name") != "Bash":
        return None
    tool_input = event.get("tool_input") or {}
    command = tool_input.get("command") or ""
    try:
        why = _shape(command, 0)
        if not why and tool_input.get("run_in_background") and deadline(command) is None:
            why = "a background call must start with `timeout <duration>`, so it ends by a deadline"
    except ValueError:
        why = "the command does not parse as shell words"
    return f"Refused: {why}. {BACKGROUND_SHAPE}" if why else None


def in_workspace(cwd: str, marker: str) -> bool:
    here = Path(cwd or ".")
    return any((d / marker).is_file() for d in [here, *here.parents])


def held(tool: str, names: list) -> bool:
    """Whether a tool is among names, where a name may end in * (`mcp__claude-in-chrome__*`)."""
    return any(tool == n or (n.endswith("*") and tool.startswith(n[:-1])) for n in names)


def denial(event: dict, policy: dict, marker: str, where: str = "tools.yaml", raw: dict | None = None) -> str | None:
    """The reason a policy denies this call, or None: work that can outlive a Bash call, read from `raw` (the
    event before a crew rewrote its command) or the event, for any agent anywhere (background); Claude
    attribution in any command that writes a message, from any agent anywhere (attribution); the never-list
    for any agent in a workspace (found by `marker` above the working directory) or any named role; a role's
    subagent spawn unless it is parallel and spawns its own role; then, for a role whose policy lists its
    tools, any MCP tool it does not hold and any other tool a capability it lacks binds; then the rules of
    capabilities a role lacks."""
    if reason := background(raw or event):
        return reason
    tool, command = event.get("tool_name", ""), (event.get("tool_input") or {}).get("command", "")
    if reason := attribution(tool, command):
        return reason
    agent = policy["agents"].get(event.get("agent_type") or "")
    if agent or in_workspace(event.get("cwd", ""), marker):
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
