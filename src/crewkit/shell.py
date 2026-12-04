# How a Bash line runs, read the way the shell reads it, for a guard that matches permission rules against each
# command the line would run rather than against its text: operators split outside quotes, comments and heredoc
# bodies dropped, command substitutions run as commands of their own, and wrappers (`env`, `timeout`, `xargs`,
# `sh -c`, git's global options) peeled off. Standard library only; a guard imports it on every Bash call.
import re
import shlex

# A word that runs the rest of its command, with the short options that take a value; and the shell's keywords.
WRAPPERS = {"env": "uCP", "nohup": "", "time": "", "timeout": "sk", "command": "", "xargs": "IPnLdEsaJ"}
KEYWORDS = {"!", "{", "if", "then", "elif", "else", "do", "while", "until"}
GIT_VALUED = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\?([^\s;&|<>()'\"]+))")


def flatten(text: str, i: int = 0, close: str = "") -> tuple:
    """(flat, bodies, end): text from i to the unquoted `close`, with comments and heredoc bodies dropped and each
    command substitution, $(...) or `...`, replaced by `$_` and its own flattened body added to bodies."""
    out, bodies, quote, heredocs, depth = [], [], "", [], 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            out.append(text[i:i + 2])
            i += 2
            continue
        if quote != "'" and (c == "`" or text.startswith("$(", i)):
            inner, more, end = substitution(text, i)
            bodies += [inner, *more]
            out.append("$_")
            i = end + 1
            continue
        if c in "'\"" and quote in ("", c):
            quote = "" if quote else c
        elif quote:
            pass
        elif close and c in "()":
            if c == ")" and not depth:
                return "".join(out), bodies, i
            depth += 1 if c == "(" else -1
        elif c == "#" and (not out or out[-1][-1] in " \t\n;&|()"):
            i = text.find("\n", i) if "\n" in text[i:] else len(text)
            continue
        elif (m := HEREDOC.match(text, i)) and not text.startswith("<<<", i):
            heredocs.append((next(w for w in m.groups()[1:] if w is not None), m[1] == "-"))
            out.append(text[i:m.end()])
            i = m.end()
            continue
        elif c == "\n" and heredocs:
            i, heredocs = past_bodies(text, i, heredocs), []
        out.append(c)
        i += 1
    return "".join(out), bodies, i


def substitution(text: str, i: int) -> tuple:
    """(body, nested bodies, end) of the $(...) or `...` that opens at i."""
    if text[i] == "`":
        end = next((j for j in range(i + 1, len(text)) if text[j] == "`" and text[j - 1] != "\\"), len(text))
        return (*flatten(text[i + 1:end])[:2], end)
    return flatten(text, i + 2, ")")


def past_bodies(text: str, i: int, heredocs: list) -> int:
    """From the newline at i, the index past the heredoc bodies opened on its line: each runs to its word alone
    on a line, or to the end."""
    for word, tabs in heredocs:
        while i < len(text):
            j = text.find("\n", i + 1) % (len(text) + 1)
            line, i = text[i + 1:j], j
            if (line.lstrip("\t") if tabs else line) == word:
                break
    return i


def commands(text: str, depth: int = 0) -> list:
    """Each simple command in a Bash line as the shell runs it: split on its operators outside quotes, comments
    and heredoc bodies left out, command substitutions run as their own commands, wrappers, `sh -c` and git's
    global options peeled off, and each output redirect as its own `> <target>`. A line it can't read is
    returned whole, as crewkit would split it."""
    try:
        flat, bodies, _ = flatten(text)
        lex = shlex.shlex(flat.replace("\\\n", " "), posix=True, punctuation_chars="();<>|&\n")
        lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
        tokens = list(lex)
    except (ValueError, RecursionError):
        return [text]
    out = [c for body in bodies for c in commands(body, depth + 1)] if depth < 8 else []
    words: list = []
    target: bool | str = False
    for t in tokens + [";"]:
        op = t != "" and set(t) <= set("();<>|&\n")
        if target and not op:
            out += [f"> {t}"] if target == ">" else []
            target = False
        elif op and ("<" in t or ">" in t) and "(" not in t:
            words = words[:-1] if words and words[-1].isdigit() else words
            target = ">" if ">" in t else "<"
        elif op:
            out += simple(words, depth) if words else []
            words, target = [], False
        else:
            words.append(t)
    return out


def simple(words: list, depth: int) -> list:
    """One simple command as matching text, or the commands it runs; a word's spaces and operators become \0."""
    words = [f for w in words for f in (["-" + c for c in w[1:]] if re.fullmatch(r"-[A-Za-z]{2,}", w) else [w])]
    while words:
        while words and re.match(r"[A-Za-z_]\w*=", words[0]):
            words = words[1:]
        if not words:
            return []
        m = re.fullmatch(r"\$\{?([A-Za-z]\w*)_BIN\}?", words[0])
        name, rest = m[1].lower() if m else words[0].rsplit("/", 1)[-1], words[1:]
        if name in ("sh", "bash", "zsh") and "-c" in rest:
            script = rest[rest.index("-c") + 1:]
            return commands(script[0], depth + 1) if script and depth < 8 else []
        if name == "doppler" and rest[:1] == ["run"]:
            if "--" not in rest:
                break
            rest = rest[rest.index("--") + 1:]
        elif name == "git":
            while rest and rest[0].startswith("-") and rest[0] != "--":
                rest = rest[2:] if rest[0] in GIT_VALUED else rest[1:]
            words = ["git", *rest]
            break
        elif name in WRAPPERS and not (name == "command" and rest[:1] in (["-v"], ["-V"])):
            while rest and rest[0].startswith("-") and rest[0] != "-":
                rest = rest[2:] if len(rest[0]) == 2 and rest[0][1] in WRAPPERS[name] else rest[1:]
            rest = rest[1:] if name == "timeout" else rest
        elif name not in KEYWORDS:
            break
        words = rest
    return [" ".join([name, *(re.sub(r"[\s;&|()<>`]", "\0", w) for w in words[1:])])] if words else []
