# What the crews' guard hooks share, standard library only: matching a permission rule against a tool call,
# finding a workspace above a directory, and the deny a role policy (crewkit.agents.policy) gives.
import json
import re
from itertools import dropwhile
from pathlib import Path

from crewkit.detached import detached

SPAWN = ("Agent", "Task")  # Claude Code's subagent tool, under its current and its earlier name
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


# A command run through a launcher is matched as itself too: `npx vercel deploy`, `pnpm dlx vercel deploy` and
# `vercelcrew credentials --ws x exec -- vercel deploy` are each `vercel deploy`, so one rule holds them all.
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
    """Combined short flags written apart, `rm -rf x` as `rm -r -f x`, on a rule and on a command alike, so a
    rule matches however either is written (crewkit.shell writes them apart)."""
    return " ".join(" ".join("-" + c for c in w[1:]) if re.fullmatch(r"-[A-Za-z]{2,}", w) else w for w in text.split(" "))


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
DETACH = {"nohup", "setsid", "disown", "coproc", "at"}
TIMEOUTS = {"timeout", "gtimeout"}
OPS = re.compile(r"&>>|&&|\|\||;;|>>|>&|>\||&>|<&|\|&|<<<|<<-|<<|[()&;|<>\n]")
BREAKS = {"&", "&&", "||", ";", ";;", "|", "|&", "(", ")", "\n"}
HERE = {"<<", "<<-", "<<<"}
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z_][\w.-]*)\2")
LEADERS = {"do", "then", "else", "elif", "if", "while", "until", "!", "{", "}"}
# A command that runs the command after its own options, with the options that take an argument.
WRAPPERS = {"env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string", "-P"}, "command": set(),
            "exec": {"-a"}, "builtin": set(), "nice": {"-n", "--adjustment"}, "time": {"-o", "-f"},
            "sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U", "-T"}, "doas": {"-u", "-C"},
            "caffeinate": {"-t", "-w"}, "stdbuf": {"-i", "-o", "-e"}, "ionice": {"-c", "-n", "-p"},
            "xargs": {"-I", "-L", "-n", "-P", "-s", "-E", "-d", "-a", "-J", "-R", "-S"}}
SHELL_ARG = {"-o", "+o", "-O", "+O"}
ASSIGN = re.compile(r"\w+=.*", re.S)
DURATION = re.compile(r"(\d+(?:\.\d+)?)([smhd]?)")
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
CEILING = 24 * 3600  # the longest deadline a background call may set (crewkit.agents.BACKGROUND)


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
    return _timeout(list(dropwhile(ASSIGN.fullmatch, words)))[0]


def deadline(command: str) -> float | None:
    """The seconds a command's `timeout` head allows, or None when it has none or does not parse."""
    try:
        return timeout_head(next((w for w, _, _ in _parse(command)[0] if w), []))
    except ValueError:
        return None


def _close(text: str, i: int, depth: int) -> int:
    """The index past the `)` that closes `depth` open parentheses, scanning from text[i] and past the
    bodies of here-documents opened inside."""
    quote, docs = None, []
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 1
        elif not quote and (m := HEREDOC.match(text, i)):
            docs.append((m.group(3), bool(m.group(1))))
            i = m.end() - 1
        elif c == "\n" and docs and not quote:
            i = _bodies(text, i + 1, docs)[1] - 1
            docs = []
        elif quote:
            quote = None if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in "()":
            depth += 1 if c == "(" else -1
            if not depth:
                return i + 1
        i += 1
    raise ValueError("unclosed $(")


def _span(text: str, i: int, subs: list) -> tuple[str, int]:
    """(the literal, the index past it) for the quote or substitution at text[i]; a script run in `$(...)`
    or backticks goes on subs."""
    c, n = text[i], len(text)
    if text.startswith("$((", i):
        j = _close(text, i + 3, 2)
        return text[i:j], j
    if text.startswith("$(", i):
        j = _close(text, i + 2, 1)
        subs.append(text[i + 2:j - 1])
        return text[i:j], j
    stop = {"'": "'", "`": "`", "$": "}", '"': '"'}[c]
    out, j = [], i + (2 if c == "$" else 1)
    while j < n and text[j] != stop:
        if text[j] == "\\" and c in '"`' and j + 1 < n:
            out.append("" if text[j + 1] == "\n" else text[j + 1] if text[j + 1] in '$`"\\' else text[j:j + 2])
            j += 2
        elif c == '"' and (text[j] == "`" or text.startswith(("$(", "${"), j)):
            lit, j = _span(text, j, subs)
            out.append(lit)
        else:
            out.append(text[j])
            j += 1
    if j >= n:
        raise ValueError(f"unclosed {c}")
    if c == "`":
        subs.append("".join(out))
    return ("".join(out) if c in "'\"" else text[i:j + 1]), j + 1


def _bodies(text: str, i: int, docs: list) -> tuple[list, int]:
    """(the bodies, the index past them) of the here-documents, each (delimiter, strip tabs), whose lines
    start at text[i]."""
    out = []
    for delim, tabs in docs:
        lines = []
        while i < len(text):
            j = text.find("\n", i)
            j = len(text) if j < 0 else j
            line, i = text[i:j], j + 1
            if (line.lstrip("\t") if tabs else line) == delim:
                break
            lines.append(line)
        out.append("\n".join(lines))
    return out, min(i, len(text))


def _lex(text: str) -> tuple[list, list]:
    """(tokens, scripts): each token is (text, True) for an unquoted operator or (word, False) for a word with
    its quotes removed, and a here-document's body stands in its delimiter's place. Comments are dropped."""
    toks: list = []
    subs: list = []
    docs: list = []  # (token index, delimiter, strip tabs) of here-documents whose bodies start next line
    word: list = []
    started, i = False, 0
    while i <= len(text):
        c = text[i] if i < len(text) else " "
        if c in " \t\r" or c in "();<>|&\n":
            if started:
                if toks and toks[-1][1] and toks[-1][0] in ("<<", "<<-"):
                    docs.append((len(toks), "".join(word), toks[-1][0] == "<<-"))
                toks.append(("".join(word), False))
            word, started = [], False
            if c not in " \t\r":
                m = OPS.match(text, i)
                op = m.group(0) if m else c
                toks.append((op, True))
                i += len(op)
                if op == "\n" and docs:
                    bodies, i = _bodies(text, i, [d[1:] for d in docs])
                    for (k, _, _), body in zip(docs, bodies):
                        toks[k] = (body, False)
                    docs = []
                continue
            i += 1
        elif c == "\\":
            word.append(text[i + 1:i + 2].replace("\n", ""))
            started, i = started or text[i + 1:i + 2] != "\n", min(i + 2, len(text))
        elif c == "#" and not started:
            j = text.find("\n", i)
            i = j if j >= 0 else len(text)
        elif c in "'\"`" or (c == "$" and text[i + 1:i + 2] in ("(", "{")):
            lit, i = _span(text, i, subs)
            word.append(lit)
            started = True
        else:
            word.append(c)
            started, i = True, i + 1
    for k, _, _ in docs:
        toks[k] = ("", False)
    return toks, subs


def _parse(text: str) -> tuple[list, list]:
    """(commands, scripts): each simple command as (words, the separator after it, the text on its stdin or
    None), and the scripts its substitutions run."""
    toks, subs = _lex(text)
    cmds: list = []
    words: list = []
    stdin, target = None, None
    for tok, op in toks + [("\n", True)]:
        if target and not op:
            stdin, target = (tok if target == "data" else stdin), None
        elif op and tok in BREAKS:
            if words or tok == "&":
                cmds.append((words, tok, stdin))
            words, stdin, target = [], None, None
        elif op:
            target = "data" if tok in HERE else "file"
        else:
            words.append(tok)
    return cmds, subs


def _options(words: list, takes: set) -> list:
    """The words past a wrapper's options, where an option in `takes` consumes the word after it."""
    i = 0
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "--":
            return words[i + 1:]
        i += 2 if words[i] in takes else 1
    return words[i:]


def _peel(words: list[str]) -> list[str]:
    """The words from the command itself on: past `while`, `do`, VAR=, env, sudo and the like with their
    options, and a `timeout <duration>` head."""
    while words:
        head = Path(words[0]).name
        if words[0] in LEADERS or ASSIGN.fullmatch(words[0]):
            words = words[1:]
        elif head in WRAPPERS:
            words = _options(words[1:], WRAPPERS[head])
        elif _timeout(words)[0]:
            words = _timeout(words)[1]
        else:
            return words
    return words


def _unbounded(words: list[str], into: str) -> str | None:
    """Why a command never ends or detaches, where `into` names the command a pipe feeds it to."""
    head = words[:2]
    if head in (["while", "true"], ["while", ":"], ["until", "false"]):
        return f"`{' '.join(head)}` never ends on its own"
    words = _peel(words)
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


def _shell(words: list[str]) -> tuple[str | None, bool]:
    """(the script of `sh -c BODY`, whether the shell reads its script from stdin) for a shell command."""
    if not words or Path(words[0]).name not in SHELLS:
        return None, False
    args, c = iter(words[1:]), False
    for w in args:
        if w in SHELL_ARG:
            next(args, None)
        elif w.startswith("--"):
            continue
        elif w[:1] in "-+" and len(w) > 1:
            if w[0] == "-" and "s" in w and not c:
                return None, True
            c = c or (w[0] == "-" and "c" in w)
        else:
            return (w if c else None), False
    return None, not c


def _scripts(cmds: list, i: int) -> list[str]:
    """The scripts command i runs: an `sh -c` or `eval` body, and what a shell reads from a here-document,
    a here-string or an `echo`, `printf` or `cat` piped into it."""
    words = _peel(cmds[i][0])
    if words[:1] == ["eval"]:
        return [" ".join(words[1:])]
    body, stdin = _shell(words)
    if body is not None or not stdin:
        return [body] if body is not None else []
    if cmds[i][2] is not None:
        return [cmds[i][2]]
    prev, sep, data = cmds[i - 1] if i else ([], "", None)
    prev = _peel(prev)
    name = Path(prev[0]).name if prev and sep == "|" else ""
    if name in ("echo", "printf"):
        return [" ".join(w for w in prev[1:] if not re.fullmatch(r"-[neE]+", w)).replace("\\n", "\n")]
    return [data] if name == "cat" and len(prev) == 1 and data is not None else []


def _shape(text: str, depth: int) -> str | None:
    cmds, subs = _parse(text)
    for i, (words, sep, _) in enumerate(cmds):
        into = _peel(cmds[i + 1][0])[:1] if sep == "|" and i + 1 < len(cmds) else []
        if why := _unbounded(words, Path(into[0]).name if into else ""):
            return why
        if sep == "&" and not any(_peel(w)[:1] == ["wait"] for w, _, _ in cmds[i + 1:]):
            return "a `&` with no later `wait` leaves work running after the call returns"
        subs += _scripts(cmds, i)
    for script in subs if depth < 8 else []:
        if why := _shape(script, depth + 1):
            return why
    return None


def _bounds(text: str, depth: int = 0) -> str | None:
    """Why a background call's list holds a command no `timeout` head bounds, or a deadline past CEILING; a
    `$(...)` runs before the head it sits in, so it is read as a list of its own."""
    cmds, subs = _parse(text)
    for words, _, _ in cmds:
        limit = timeout_head(words)
        if words and limit is None and _peel(words)[:1] != ["wait"]:
            return ("a background call must start with `timeout <duration>`, so it ends by a deadline, and so must "
                    f"every command in its list, each side of a pipe and each `$(...)` included (`{words[0]}` does "
                    "not); or run the whole call as one `timeout <duration> sh -c '...'`")
        if limit and limit > CEILING:
            return f"a `timeout` of {limit / 3600:g}h is past the {CEILING // 3600}h ceiling a background call may set"
    for script in subs if depth < 8 else []:
        if why := _bounds(script, depth + 1):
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
    except ValueError as err:
        return (f"Refused: the command does not parse as shell words ({err}), so the guard cannot tell whether "
                "it leaves work running. Close the quote or substitution and run it again.")
    if not why and tool_input.get("run_in_background"):
        why = _bounds(command)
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
