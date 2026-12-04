"""The coding agents a crew runs under. A host is the agent the owner talks to (Claude Code, Codex, Gemini CLI, ...);
each one keeps skills, subagents, hooks and settings in its own place and format. A Host adapter knows that place
and format, so `crewkit install` and `crewkit new` write a crew's skill, its role agents and its guard hook for
whichever agent the owner uses, and say plainly what that agent can't enforce.

    class Host(Protocol):
        name: str                     # `claude-code`, the value of --host
        label: str                    # what the owner calls it
        binary: str                   # its CLI, for doctor and for the plan backend's headless runs
        def detect(env) -> bool       # whether a shell this agent started is running crewkit
        def enforcement() -> str      # `enforced`: its hook can deny a tool call; `advisory`: the rules are prose
        def plan(spec) -> list[str]   # what install would add, one line each, changing nothing
        def install(spec, force) -> list[str]
        def uninstall(name) -> list[str]
        def headless(prompt, model) -> list[str]   # the argv of one non-interactive run on the owner's sign-in
        def invoke(skill) -> str      # how the owner starts a skill in this agent: `/crewkit`, `$crewkit`, ...
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Protocol

from pathlib import Path

from crewkit.spec import Spec, home


class Host(Protocol):
    name: str
    label: str
    binary: str

    def detect(self, env: Mapping[str, str]) -> bool: ...

    def enforcement(self) -> str: ...

    def plan(self, spec: Spec) -> list[str]: ...

    def install(self, spec: Spec, force: bool = False) -> list[str]: ...

    def uninstall(self, name: str) -> list[str]: ...

    def headless(self, prompt: str, model: str | None = None) -> list[str]: ...

    def invoke(self, skill: str) -> str: ...


class ClaudeCode:
    """Skills in ~/.claude/skills/<skill>/SKILL.md, subagents in ~/.claude/agents/<name>.md, hooks and permissions
    in ~/.claude/settings.json. Its PreToolUse hook can deny any tool call, so the guard is enforced."""

    name, label, binary = "claude-code", "Claude Code", "claude"

    def detect(self, env: Mapping[str, str]) -> bool:
        """CLAUDECODE=1 is set in the agent's own shell commands; CLAUDE_CODE_ENTRYPOINT is the fallback, for a
        command the owner runs with `!` should that leave CLAUDECODE out."""
        return env.get("CLAUDECODE") == "1" or bool(env.get("CLAUDE_CODE_ENTRYPOINT"))

    def invoke(self, skill: str) -> str:
        return f"`/{skill}`"

    def enforcement(self) -> str:
        return "enforced"

    def plan(self, spec: Spec) -> list[str]:
        from crewkit.install import _hook_groups, _planned

        claude = home() / ".claude"
        links, files = _planned(spec, claude)
        agents = [dest.stem for dest, _, _ in files if dest.parent.name == "agents"]
        out = [f"skill /{link.name}, linked from {short(target)}" for target, link in links]
        if agents:
            out.append(f"{len(agents)} role agent{'s' * (len(agents) != 1)} in {short(claude / 'agents')}: "
                       f"{', '.join(agents)}")
        out += [f"launcher {short(dest)}" for dest, _, _ in files if dest.parent.name != "agents"]
        out += [f"hook {event}{' on ' + g['matcher'] if g.get('matcher') else ''}: {short(g['hooks'][0]['command'])}"
                for event, g in _hook_groups(spec)]
        out += [f"permission allow {p}" for p in spec.permissions]
        return out

    def install(self, spec: Spec, force: bool = False) -> list[str]:
        from crewkit.install import install

        return install(spec, force=force)

    def uninstall(self, name: str) -> list[str]:
        from crewkit.install import uninstall

        return uninstall(name)

    def headless(self, prompt: str, model: str | None = None) -> list[str]:
        return [self.binary, "-p", prompt, *(["--model", model] if model else [])]


def short(path) -> str:
    """A path, or text holding paths, with the home folder written as ~."""
    text, h = str(path), home()
    for prefix in sorted({str(h.resolve()), str(h)}, key=len, reverse=True):
        text = text.replace(prefix + "/", "~/")
    return text


HOSTS: dict[str, Host] = {h.name: h for h in (ClaudeCode(),)}


def detect(env: Mapping[str, str] | None = None) -> Host | None:
    """The agent whose shell this is, from the variables it sets; None outside any agent we know."""
    env = os.environ if env is None else env
    return next((h for h in HOSTS.values() if h.detect(env)), None)


def get(name: str | None) -> Host | None:
    return HOSTS.get(name) if name else None


# ---- hosts that read the Agent Skills folder ---------------------------------------------------------------------------
# Codex, Gemini CLI, Cursor, opencode and Grok all read SKILL.md folders from ~/.agents/skills. They differ in subagent
# format and in their hooks. Until a host's tool names are checked against the guard's (which denies a tool it does
# not know), crewkit installs no hook there, and says the guard is advisory.

def _frontmatter(text: str) -> tuple[dict, str]:
    import yaml

    if not text.startswith("---\n"):
        return {}, text
    head, _, body = text[4:].partition("\n---\n")
    return yaml.safe_load(head) or {}, body


def _toml_string(text: str) -> str:
    return '"""\n' + text.replace("\\", "\\\\").replace('"""', '\\"\\"\\"') + '"""' if "\n" in text else \
        '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


class SkillsFolder:
    """Any agent that reads ~/.agents/skills: the crew's skills are linked there, and nothing else is written."""

    name, label, binary = "agents", "an Agent Skills host (Gemini CLI, Cursor, opencode, Grok)", ""
    subagents = False

    def detect(self, env: Mapping[str, str]) -> bool:
        return env.get("GEMINI_CLI") == "1"

    def enforcement(self) -> str:
        return "advisory"

    def skills_dir(self):
        return home() / ".agents" / "skills"

    def agent_files(self, spec: Spec) -> list[tuple[Path, str]]:
        return []

    def plan(self, spec: Spec) -> list[str]:
        out = [f"skill /{s}, linked into {short(self.skills_dir())} from {short(spec.root / spec.skills_dir / s)}"
               for s in spec.skills]
        files = self.agent_files(spec)
        if files:
            out.append(f"{len(files)} role agent{'s' * (len(files) != 1)}: "
                       f"{', '.join(p.stem for p, _ in files)}")
        if spec.hooks or spec.hook:
            out.append(f"no hooks: {self.label} gets the role rules as instructions; the guard does not run here")
        return out

    def install(self, spec: Spec, force: bool = False) -> list[str]:
        import json

        from crewkit.install import InstallError, _write_json
        from crewkit.spec import config_dir

        record = config_dir(spec.name) / f"install-{self.name}.json"
        made = json.loads(record.read_text()) if record.is_file() else {"links": [], "files": []}
        said = []
        for s in spec.skills:
            target, link = spec.root / spec.skills_dir / s, self.skills_dir() / s
            if not (target / "SKILL.md").is_file():
                raise InstallError(f"{target} has no SKILL.md")
            if link.is_symlink() and link.resolve() == target.resolve():
                said.append(f"already linked {short(link)}")
                continue
            if link.exists() or link.is_symlink():
                if not force:
                    raise InstallError(f"{link} exists; pass --force to move it aside")
                link.rename(link.with_name(f"{link.name}.bak"))
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
            made["links"] = sorted(set(made["links"]) | {str(link)})
            said.append(f"linked {short(link)}")
        for path, text in self.agent_files(spec):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            made["files"] = sorted(set(made["files"]) | {str(path)})
            said.append(f"wrote {short(path)}")
        record.parent.mkdir(parents=True, exist_ok=True)
        (config_dir(spec.name) / "crew-path").write_text(str(spec.root) + "\n")
        _write_json(record, made)
        return said

    def uninstall(self, name: str) -> list[str]:
        import json

        from crewkit.spec import config_dir

        record = config_dir(name) / f"install-{self.name}.json"
        if not record.is_file():
            return [f"{name} is not installed for {self.label}"]
        made, said = json.loads(record.read_text()), []
        for p in map(Path, made.get("links", []) + made.get("files", [])):
            if p.is_symlink() or p.is_file():
                p.unlink()
                said.append(f"removed {short(p)}")
        record.unlink()
        return said

    def invoke(self, skill: str) -> str:
        return f"`/{skill}` in Cursor, `@{skill}` in opencode, or by asking the agent to use the {skill} skill"

    def headless(self, prompt: str, model: str | None = None) -> list[str]:
        raise NotImplementedError(f"crewkit runs no headless work through {self.label} yet")


class Codex(SkillsFolder):
    """Codex: skills from ~/.agents/skills, invoked as $<skill>; each role agent as TOML in ~/.codex/agents."""

    name, label, binary = "codex", "Codex", "codex"

    def detect(self, env: Mapping[str, str]) -> bool:
        return bool(env.get("CODEX_HOME") or env.get("CODEX_SANDBOX") or env.get("CODEX_MANAGED_BY_NPM"))

    def agent_files(self, spec: Spec) -> list[tuple[Path, str]]:
        """Each rendered Claude Code agent file as a Codex agent: its name, description and body; Codex picks the
        model, since a crew's model ids are Anthropic's."""
        src = spec.root / spec.agents_dir if spec.agents_dir else None
        out = []
        for f in sorted(src.glob("*.md")) if src and src.is_dir() else []:
            meta, body = _frontmatter(f.read_text().replace("{crew_path}", str(spec.root)))
            name = meta.get("name") or f.stem
            out.append((home() / ".codex" / "agents" / f"{name}.toml",
                        f"name = {_toml_string(name)}\ndescription = {_toml_string(meta.get('description', ''))}\n"
                        f"developer_instructions = {_toml_string(body.strip() + chr(10))}\n"))
        return out

    def invoke(self, skill: str) -> str:
        return f"`${skill}`"

    def headless(self, prompt: str, model: str | None = None) -> list[str]:
        return [self.binary, "exec", prompt, *(["--model", model] if model else [])]


HOSTS.update({h.name: h for h in (Codex(), SkillsFolder())})
