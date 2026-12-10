# Whether the owner has Claude in Chrome, asked once and recorded under `browser:` in state/workspace.yaml.
# The Lead checks it every session with `tabs_context_mcp`: an MCP tool of the session, so crewkit can't call it.
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from crewkit.workspace.workspace import read_yaml, set_block

AGENTS = ("claude-in-chrome", "none")
PROBE = "mcp__claude-in-chrome__tabs_context_mcp"


def recorded(settings: Path) -> str | None:
    return agent_of(read_yaml(Path(settings)))


def agent_of(doc: object) -> str | None:
    """The browser agent a parsed workspace.yaml records, or None; the guard reads it through this too."""
    found = doc.get("browser") if isinstance(doc, dict) else None
    value = found.get("agent") if isinstance(found, dict) else None
    return value if value in AGENTS else None


def record(settings: Path, agent: str, day: str | None = None) -> None:
    """Write the `browser:` block of workspace.yaml in place, keeping every other line."""
    if agent not in AGENTS:
        raise ValueError(f"browser: `{agent}` is not one of {', '.join(AGENTS)}")
    block = (f"browser:  # the browser the crew drives, checked at every session start (crewkit.workspace.browser)\n"
             f"  agent: {agent}\n  decided: {day or dt.date.today().isoformat()}\n")
    set_block(Path(settings), "browser", block)


def summary(settings: Path, crew: str = "<crew>") -> dict:
    """The `browser` field of `workspace resolve`: what is recorded, and the Lead's check for this session."""
    agent = recorded(settings)
    if agent is None:
        check = (f"Ask the owner whether the Claude in Chrome extension is installed in their Chrome (options: "
                 f"installed, not installed). Record it: `{crew} browser --ws <ws> set claude-in-chrome` or `... set "
                 f"none`; for claude-in-chrome, then run the check below.")
    elif agent == "claude-in-chrome":
        check = (f"Before any flow, load {PROBE} with ToolSearch and call it. A tab list means it is active. An error "
                 "or `not connected` means tell the owner it needs reconnecting (Chrome running, the extension signed "
                 "in to the same claude.ai account) and hold every flow that needs the browser until they say it is "
                 "back; never assume the extension is missing.")
    else:
        check = (f"No browser: a flow that needs one says so and stops at that step. If the owner installs Claude in "
                 f"Chrome, `{crew} browser --ws <ws> set claude-in-chrome`.")
    return {"agent": agent, "check": check}


def onboarded(ws: Path, answers: dict, settings: Path) -> list[str]:
    """Record the onboarding interview's `browser` answer."""
    agent = answers.get("browser")
    if agent not in AGENTS:
        return []
    record(settings, str(agent))
    return [f"browser: {agent}"]


def problems(data) -> list[str]:
    value = (data or {}).get("browser") if isinstance(data, dict) else None
    if value is None:
        return []
    if not isinstance(value, dict) or set(value) - {"agent", "decided"}:
        return ["browser: a mapping of `agent` and `decided`"]
    if value.get("agent") is not None and value["agent"] not in AGENTS:
        return [f"browser.agent: `{value['agent']}` is not one of {', '.join(AGENTS)}"]
    return []


def main(argv: list[str] | None = None, home_of=None, settings_of=None, prog: str = "crewkit browser") -> int:
    ap = argparse.ArgumentParser(prog=prog, description="The browser the crew drives, checked at every session start.")
    ap.add_argument("--ws", type=Path, help="the workspace (default: the one holding the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="what is recorded, and the Lead's check for this session")
    p = sub.add_parser("set", help="record the owner's answer")
    p.add_argument("agent", choices=AGENTS)
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    home = Path(home_of(a.ws)) if home_of else (a.ws or Path.cwd()).expanduser().resolve()
    settings = Path(settings_of(home)) if settings_of else home / "state" / "workspace.yaml"
    name = prog.removesuffix(" browser")
    if a.cmd == "set":
        record(settings, a.agent)
        print(f"browser: {a.agent}")
    else:
        s = summary(settings, name)
        print(f"browser: {s['agent'] or 'not asked yet'}\n{s['check']}")
    return 0


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    from crewkit.workspace import rebuild

    name = f"{prog} browser" if prog else "crewkit browser"
    try:
        spec = rebuild.crew_spec(Path(root), prog)
    except FileNotFoundError:
        return main(argv, prog=name)
    return main(argv, spec.root_of, lambda h: Path(h) / spec.path("settings"), prog=name)


if __name__ == "__main__":
    sys.exit(main())
