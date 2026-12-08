# How a Bash line runs, read the way the shell reads it: words with their quotes removed, operators outside quotes,
# comments dropped, a here-document's body kept as the text its command reads, and the scripts that command
# substitutions, `sh -c`, `eval` and a piped-in shell run. The guard reads a call's shape from it (crewkit.guard),
# the hook matches permission rules against each command it runs (commands), and the credentials check reads the
# paths it names (crewkit.credentials.touched). Standard library only; a guard imports it on every Bash call.
import re
from itertools import dropwhile
from pathlib import Path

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
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
SHELL_ARG = {"-o", "+o", "-O", "+O"}
TIMEOUTS = {"timeout", "gtimeout"}
GIT_VALUED = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
ASSIGN = re.compile(r"\w+=.*", re.S)
DURATION = re.compile(r"(\d+(?:\.\d+)?)([smhd]?)")
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
DEPTH = 8  # how deep substitutions and scripts are followed


def seconds(text: str) -> float | None:
    """A `timeout` or `sleep` duration (`45m`, `2h`, `90`) in seconds, or None."""
    m = DURATION.fullmatch(text or "")
    return float(m.group(1)) * UNITS[m.group(2)] if m else None


def close(text: str, i: int, depth: int) -> int:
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
            i = bodies(text, i + 1, docs)[1] - 1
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


def span(text: str, i: int, subs: list) -> tuple[str, int]:
    """(the literal, the index past it) for the quote or substitution at text[i]; a script run in `$(...)`
    or backticks goes on subs."""
    c, n = text[i], len(text)
    if text.startswith("$((", i):
        j = close(text, i + 3, 2)
        return text[i:j], j
    if text.startswith("$(", i):
        j = close(text, i + 2, 1)
        subs.append(text[i + 2:j - 1])
        return text[i:j], j
    stop = {"'": "'", "`": "`", "$": "}", '"': '"'}[c]
    out, j = [], i + (2 if c == "$" else 1)
    while j < n and text[j] != stop:
        if text[j] == "\\" and c in '"`' and j + 1 < n:
            out.append("" if text[j + 1] == "\n" else text[j + 1] if text[j + 1] in '$`"\\' else text[j:j + 2])
            j += 2
        elif c == '"' and (text[j] == "`" or text.startswith(("$(", "${"), j)):
            lit, j = span(text, j, subs)
            out.append(lit)
        else:
            out.append(text[j])
            j += 1
    if j >= n:
        raise ValueError(f"unclosed {c}")
    if c == "`":
        subs.append("".join(out))
    return ("".join(out) if c in "'\"" else text[i:j + 1]), j + 1


def bodies(text: str, i: int, docs: list) -> tuple[list, int]:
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


def lex(text: str) -> tuple[list, list]:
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
                    found, i = bodies(text, i, [d[1:] for d in docs])
                    for (k, _, _), body in zip(docs, found, strict=True):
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
            lit, i = span(text, i, subs)
            word.append(lit)
            started = True
        else:
            word.append(c)
            started, i = True, i + 1
    for k, _, _ in docs:
        toks[k] = ("", False)
    return toks, subs


def parse(text: str) -> tuple[list, list]:
    """(commands, scripts): each simple command as (words, the separator after it, the text on its stdin or None,
    its other redirects as (operator, target)), and the scripts its substitutions run. A digit written before a
    redirect (`2>&1`) is its descriptor, not a word."""
    toks, subs = lex(text)
    cmds: list = []
    words: list = []
    redirects: list = []
    stdin, target = None, None
    for tok, op in [*toks, ("\n", True)]:
        if target and not op:
            if target in HERE:
                stdin = tok
            elif not (target.endswith("&") and re.fullmatch(r"\d+|-", tok)):
                redirects.append((target, tok))
            target = None
        elif op and tok in BREAKS:
            if words or tok == "&":
                cmds.append((words, tok, stdin, redirects))
            words, redirects, stdin, target = [], [], None, None
        elif op:
            words = words[:-1] if words and words[-1].isdigit() and tok not in HERE else words
            target = tok
        else:
            words.append(tok)
    return cmds, subs


def timeout(words: list) -> tuple[float | None, list]:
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
    return timeout(list(dropwhile(ASSIGN.fullmatch, words)))[0]


def deadline(command: str) -> float | None:
    """The seconds a command's `timeout` head allows, or None when it has none or does not parse."""
    try:
        return timeout_head(next((w for w, _, _, _ in parse(command)[0] if w), []))
    except ValueError:
        return None


def options(words: list, takes: set) -> list:
    """The words past a wrapper's options, where an option in `takes` consumes the word after it."""
    i = 0
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "--":
            return words[i + 1:]
        i += 2 if words[i] in takes else 1
    return words[i:]


def peel(words: list[str]) -> list[str]:
    """The words from the command itself on: past `while`, `do`, VAR=, env, sudo and the like with their
    options, and a `timeout <duration>` head."""
    while words:
        head = Path(words[0]).name
        if head == "command" and words[1:2] in (["-v"], ["-V"]):
            return words  # `command -v x` asks where x is and runs nothing
        if words[0] in LEADERS or ASSIGN.fullmatch(words[0]):
            words = words[1:]
        elif head in WRAPPERS:
            words = options(words[1:], WRAPPERS[head])
        elif timeout(words)[0]:
            words = timeout(words)[1]
        else:
            return words
    return words


def shell_script(words: list[str]) -> tuple[str | None, bool]:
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


def scripts(cmds: list, i: int) -> list[str]:
    """The scripts command i runs: an `sh -c` or `eval` body, and what a shell reads from a here-document,
    a here-string or an `echo`, `printf` or `cat` piped into it."""
    words = peel(cmds[i][0])
    if words[:1] == ["eval"]:
        return [" ".join(words[1:])]
    body, stdin = shell_script(words)
    if body is not None or not stdin:
        return [body] if body is not None else []
    if cmds[i][2] is not None:
        return [cmds[i][2]]
    prev, sep, data, _ = cmds[i - 1] if i else ([], "", None, [])
    prev = peel(prev)
    name = Path(prev[0]).name if prev and sep == "|" else ""
    if name in ("echo", "printf"):
        return [" ".join(w for w in prev[1:] if not re.fullmatch(r"-[neE]+", w)).replace("\\n", "\n")]
    return [data] if name == "cat" and len(prev) == 1 and data is not None else []


def walk(text: str, depth: int = 0):
    """Each simple command a line runs, as (words, redirects, the scripts it runs), through its substitutions and
    the scripts its shells run. Raises ValueError for a line that does not parse."""
    cmds, subs = parse(text)
    for script in subs if depth < DEPTH else []:
        yield from walk(script, depth + 1)
    for i, (words, _, _, redirects) in enumerate(cmds):
        runs = scripts(cmds, i)
        yield words, redirects, runs
        for script in runs if depth < DEPTH else []:
            yield from walk(script, depth + 1)


def commands(text: str) -> list:
    """Each simple command in a Bash line as permission rules match it: wrappers, `timeout`, `nohup`, a launcher's
    `run ... --`, `sh -c` and git's global options peeled off, short flags written apart, a word's spaces and
    operators as \\0, and each output redirect as its own `> <target>`. A line it can't read is returned whole."""
    try:
        runs = list(walk(text))
    except (ValueError, RecursionError):
        return [text]
    out: list = []
    for words, redirects, ran in runs:
        out += [f"> {t}" for op, t in redirects if ">" in op]
        out += [] if ran else simple(words)
    return out


def simple(words: list) -> list:
    """One simple command as matching text: the command itself and its arguments."""
    while words:
        words = peel(words)
        if not words or Path(words[0]).name != "nohup":
            break
        words = words[1:]
    if not words:
        return []
    m = re.fullmatch(r"\$\{?([A-Za-z]\w*)_BIN\}?", words[0])
    name, rest = m[1].lower() if m else Path(words[0]).name, words[1:]
    if rest[:1] == ["run"] and "--" in rest and rest[1:2] and rest[1].startswith("-"):
        return simple(rest[rest.index("--") + 1:])  # a launcher's `run [options] -- <command>`, a secrets runner say
    if name == "git":
        while rest and rest[0].startswith("-") and rest[0] != "--":
            rest = rest[2:] if rest[0] in GIT_VALUED else rest[1:]
    rest = [f for w in rest for f in (["-" + c for c in w[1:]] if re.fullmatch(r"-[A-Za-z]{2,}", w) else [w])]
    return [" ".join([name, *(re.sub(r"[\s;&|()<>`]", "\0", w) for w in rest)])]
