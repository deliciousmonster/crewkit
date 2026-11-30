# Commands that start work which outlives the call by a flag of their own, standard library only: a container
# run detached, and a screen or tmux session started detached (crewkit.guard.background).
from pathlib import Path

SOAK = ("Docker work belongs to the soak procedure, which runs a container in the foreground with `--rm` "
        "(`timeout <duration> docker run --rm --name <name> ...`), or stops it by name (`docker stop <name>`) "
        "before its deadline")
# Options that take no value; any other option consumes the word after it unless it carries `=`.
DOCKER_PLAIN = {"-D", "--debug", "--tls", "--tlsverify", "-v", "--version", "--help", "-r", "--remote"}
COMPOSE_PLAIN = {"--dry-run", "--compatibility", "--all-resources", "--verbose", "--no-ansi"}
RUN_PLAIN = {"-d", "--detach", "-i", "--interactive", "-t", "--tty", "--rm", "--privileged", "--init", "-P",
             "--publish-all", "--read-only", "--sig-proxy", "--oom-kill-disable", "--no-healthcheck", "-q",
             "--quiet", "--help", "--disable-content-trust", "--use-api-socket", "--replace"}
RUN_LETTERS = set("ditPq")
TMUX_PLAIN = {"-2", "-C", "-CC", "-D", "-h", "-l", "-N", "-u", "-v", "-V"}


def _split(words: list, plain: set, letters: frozenset | set = frozenset()) -> tuple[list, list]:
    """(the options, the words from the first operand on), where an option outside `plain` and not a cluster
    of `letters` consumes the next word unless it carries `=`."""
    i, opts = 0, list[str]()
    while i < len(words) and words[i].startswith("-") and words[i] != "-":
        w = words[i]
        if w == "--":
            return opts, words[i + 1:]
        opts.append(w)
        cluster = w[1] != "-" and set(w[1:]) <= letters
        i += 1 if w in plain or cluster or "=" in w else 2
    return opts, words[i:]


def _detach(opts: list, short: str = "d") -> bool:
    """Whether options ask to detach: `-d`, `--detach`, `--detach=true`, or a short cluster holding `short`."""
    for w in opts:
        flag, _, value = w.partition("=")
        if flag in (f"-{short}", "--detach") and value.lower() not in ("false", "0"):
            return True
        if not value and w[1:2] != "-" and short in w[1:]:
            return True
    return False


def _container(words: list) -> str | None:
    name = Path(words[0]).name
    if name in ("docker-compose", "podman-compose"):
        rest = ["compose", *words[1:]]
    else:
        rest = _split(words[1:], DOCKER_PLAIN)[1]
    if rest[:1] == ["container"]:
        rest = rest[1:]
    if rest[:1] in (["run"], ["exec"]):
        if _detach(_split(rest[1:], RUN_PLAIN, RUN_LETTERS)[0]):
            return f"`{name} {rest[0]} -d` leaves work running in a container after the call returns. {SOAK}"
    elif rest[:1] == ["compose"]:
        sub = _split(rest[1:], COMPOSE_PLAIN)[1]
        after = [w for w in sub[1:] if w.startswith("-")]  # compose takes flags among the services
        if sub[:1] == ["up"] and (_detach(after) or any(w.partition("=")[0] == "--wait" for w in after)):
            label = name if name.endswith("-compose") else f"{name} compose"
            return f"`{label} up -d` leaves its containers running after the call returns. {SOAK}"
    return None


def _letters(word: str, takes: str) -> str:
    """The flags of a short cluster up to the first that takes a value (`-dmS name` gives `dm`)."""
    out = ""
    for c in word[1:] if word[:1] == "-" and word[1:2] != "-" else "":
        if c in takes:
            break
        out += c
    return out


def _tmux(words: list) -> str | None:
    rest = _split(words[1:], TMUX_PLAIN)[1]
    cmds: list[list[str]] = []
    cmd: list[str] = []
    for w in rest:
        if w in (";", "\\;"):
            cmds, cmd = cmds + [cmd], []
        else:
            cmd.append(w)
    for c in [*cmds, cmd]:
        flags = "".join(_letters(w, "cefFnstxy") for w in c[1:])
        if c[:1] in (["new"], ["new-session"]) and "d" in flags or \
                c[:1] in (["neww"], ["new-window"], ["splitw"], ["split-window"]):
            return f"`tmux {c[0]}` starts work in the tmux server, which outlives the call"
    return None


def detached(words: list) -> str | None:
    """Why a peeled simple command starts work that outlives the call by its own flags, or None."""
    name = Path(words[0]).name if words else ""
    if name in ("docker", "podman", "docker-compose", "podman-compose"):
        return _container(words)
    if name == "screen":
        flags = "".join(_letters(w, "SceEhpstTX") for w in _split(words[1:], set(), set("dDmRrxAaUOil"))[0])
        if "m" in flags and ("d" in flags or "D" in flags):
            return "`screen -dm` starts a detached session, which outlives the call"
    if name == "tmux":
        return _tmux(words)
    return None
