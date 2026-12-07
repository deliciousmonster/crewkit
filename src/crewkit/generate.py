"""A crew from its spec, the same bytes every time; and the spec from a crew that was written by hand.

A crew spec at version 2 is the one source of a crew's configuration. It holds what the /crewkit interview learns
(name, skill, purpose) and, under `config:`, each of crewkit.schema's files whole, in the shape the crew's
`src/<package>/config/<file>.yaml` holds it:

    version: 2
    name: employmentcrew          the crew's name, repository and package
    skill: employ                 its slash command
    command: employmentcrew       the command install puts on PATH (default: the name)
    purpose: >                    what it does and for whom
    config:
      agents:                     src/<package>/config/agents.yaml, comments and all
        ...
      tasks: ...                  and crew, tools, models, layout, ui

`crewkit spec extract <crew>` writes the spec from a crew's config folder, copying each file's text under its key
so every comment comes along. `crewkit spec generate <crew>` writes each config file back from the spec: the text
of its section when the section is text (so the comments survive), YAML from the data when it isn't (a spec the
interview expanded). `--check` fails on any file that differs. A compact spec (version 1, the interview's) is
expanded through crewkit.crewspec.config first, so a new crew and a rewritten one come out of the same function.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

from crewkit import crewspec, schema

SPEC = "crew.spec.yaml"
INDENT = 4  # a config file's text sits under `config:` and its own key
HEADER = "# Generated from crew.spec.yaml by `crewkit spec generate`; edit the spec, then generate.\n"
SECTIONS = (*schema.FILES, *schema.OPTIONAL)


class SpecError(Exception):
    pass


def package_of(root: Path, name: str) -> str:
    pkg = name.replace("-", "_")
    if (root / "src" / pkg).is_dir():
        return pkg
    found = [p.parent.parent.name for p in (root / "src").glob("*/config/agents.yaml")]
    if len(found) == 1:
        return found[0]
    raise SpecError(f"no src/<package>/config/ in {root}")


def config_dir(root: Path, spec: dict) -> Path:
    return root / "src" / str(spec.get("package") or spec["name"].replace("-", "_")) / "config"


# ---- extract -----------------------------------------------------------------------------------------------------------

def _pyproject(root: Path) -> dict:
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        return {}
    p = root / "pyproject.toml"
    return tomllib.loads(p.read_text()) if p.exists() else {}


def _scalar(key: str, value: str) -> str:
    return yaml.safe_dump({key: value}, sort_keys=False, allow_unicode=True, width=116).rstrip("\n")


def _head(name: str, pkg: str) -> list[str]:
    return [f"# {name}'s crew spec: the one source of its config and its frame. Edit it, then `crewkit spec generate`,",
            f"# which writes src/{pkg}/config/, main.py, guard.py and the install tables from it; `crewkit spec generate",
            "# --check` (and the crew's contract test) fail when they differ.", "version: 2"]


def _install_lines(install: dict | None) -> list[str]:
    """The spec's `install:` mapping: the crew's own install entries; crewkit writes the rest."""
    return yaml.safe_dump({"install": install or {}}, sort_keys=False, allow_unicode=True,
                          width=116).rstrip("\n").split("\n")


def install_mapping(kit: dict, skill: str) -> dict:
    """A hand-kept [tool.crewkit] table as the spec's `install:` mapping: what is the crew's own, less what crewkit
    writes for every crew (its guard, stopline and wake hooks, and the flows table)."""
    out = {k: kit[k] for k in ("repo", "hook", "permissions") if kit.get(k)}
    own = [h for h in kit.get("hooks") or []
           if not any(w in str(h.get("command")) for w in ("guard.py", "crewkit.stopline", "crewkit.wake"))]
    if own:
        out["hooks"] = [{k: h[k] for k in ("event", "matcher", "command") if h.get(k)} for h in own]
    if kit.get("prerequisites"):
        out["prerequisites"] = list(kit["prerequisites"])
    return out


def _section_lines(section: str, text: str) -> list[str]:
    return [f"  {section}:", *[(" " * INDENT + line) if line.strip() else "" for line in text.rstrip("\n").split("\n")]]


def from_compact(spec: dict, install: dict | None = None) -> str:
    """The text of a version-2 spec for a compact (version-1) spec, the interview's: its config as crewspec makes it."""
    problems = crewspec.check(spec)
    if problems:
        raise SpecError("; ".join(problems))
    pkg = spec["name"].replace("-", "_")
    lines = [*_head(spec["name"], pkg), _scalar("name", spec["name"]), _scalar("skill", spec["skill"]),
             _scalar("purpose", " ".join(str(spec["purpose"]).split())), *_install_lines(install), "config:"]
    for section, data in crewspec.config(spec).items():
        lines += _section_lines(section, yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110))
    out = "\n".join(lines) + "\n"
    check_text(out)
    return out


def extract(root: Path) -> str:
    """The text of a version-2 spec for the crew at `root`, from its pyproject and config folder."""
    root = Path(root).resolve()
    meta = _pyproject(root)
    project, kit = meta.get("project") or {}, ((meta.get("tool") or {}).get("crewkit") or {})
    name = kit.get("name") or project.get("name") or root.name
    skills = kit.get("skills") or [crewspec_skill(name)]
    pkg = package_of(root, name)
    lines = [*_head(name, pkg),
             _scalar("name", name),
             _scalar("skill", skills[0])]
    if pkg != name.replace("-", "_"):
        lines.append(_scalar("package", pkg))
    command = (kit.get("bin") or [name])[0]
    if command != name:
        lines.append(_scalar("command", command))
    lines.append(_scalar("purpose", project.get("description") or name))
    lines += _install_lines(install_mapping(kit, skills[0]))
    lines.append("config:")
    folder = root / "src" / pkg / "config"
    for section in SECTIONS:
        path = folder / f"{section}.yaml"
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if text.startswith(HEADER):
            text = text[len(HEADER):]
        if "\t" in text:
            raise SpecError(f"{path}: a tab; YAML config is indented with spaces")
        lines += _section_lines(section, text)
    out = "\n".join(lines) + "\n"
    check_text(out)
    return out


def crewspec_skill(name: str) -> str:
    from crewkit.new import default_skill

    return default_skill(name)


# ---- the spec's text ----------------------------------------------------------------------------------------------------

def section_text(text: str, section: str) -> str | None:
    """The text under `config: <section>:`, dedented, or None when the spec doesn't hold it as text (a flow mapping,
    or no such section)."""
    lines = text.split("\n")
    try:
        start = lines.index("config:")
    except ValueError:
        return None
    head = f"  {section}:"
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line and not line.startswith(" ") and not line.startswith("#"):
            return None  # the config block ended
        if line.rstrip() == head:
            body = []
            for line in lines[i + 1:]:
                if line.strip() and len(line) - len(line.lstrip(" ")) < INDENT:
                    break
                body.append(line[INDENT:] if line.strip() else "")
            while body and not body[-1]:
                body.pop()
            return "\n".join(body) + "\n" if body else None
    return None


def check_text(text: str) -> dict:
    """The spec parsed, refusing one whose text and data disagree for any config section."""
    spec = yaml.safe_load(text)
    if not isinstance(spec, dict):
        raise SpecError("a crew spec is a mapping")
    for section, data in (spec.get("config") or {}).items():
        body = section_text(text, section)
        if body is not None and (yaml.safe_load(body) or {}) != (data or {}):
            raise SpecError(f"config.{section}: its text doesn't parse to its data (indentation?)")
    return spec


# ---- generate ------------------------------------------------------------------------------------------------------------

def expand(spec: dict) -> dict:
    """A version-1 spec (the interview's) as version 2: its config generated by crewspec."""
    if spec.get("version", 1) >= 2:
        return spec
    problems = crewspec.check(spec)
    if problems:
        raise SpecError("; ".join(problems))
    return {"version": 2, "name": spec["name"], "skill": spec["skill"], "purpose": spec["purpose"],
            "config": crewspec.config(spec)}


def files(text: str, root: Path | None = None, pyproject: str | None = None) -> dict[str, str]:
    """{path relative to the crew's root: text} for every file the spec generates. The install tables are spliced
    into `pyproject` (the text of the crew's pyproject.toml), or into `root`'s when that is given."""
    spec = check_text(text)
    spec = expand(spec)
    pkg = str(spec.get("package") or spec["name"].replace("-", "_"))
    if pyproject is None and root is not None and (Path(root) / "pyproject.toml").is_file():
        pyproject = (Path(root) / "pyproject.toml").read_text(encoding="utf-8")
    out = frame(spec, pkg, pyproject)
    for section, data in (spec.get("config") or {}).items():
        if section not in SECTIONS:
            raise SpecError(f"config.{section}: not one of crewkit's config files ({', '.join(SECTIONS)})")
        body = section_text(text, section) if spec.get("version", 1) >= 2 and text else None
        if body is None:
            body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=116)
        out[f"src/{pkg}/config/{section}.yaml"] = HEADER + body
    return out


# ---- the frame: the code every crew has the same shape of ---------------------------------------------------------

PY_HEADER = "# Generated from crew.spec.yaml by `crewkit spec generate`; edit the spec, then generate.\n"


def _target(ref: str) -> tuple[str, str]:
    mod, _, attr = ref.partition(":")
    if not mod or not attr:
        raise SpecError(f"`{ref}`: a function is module:name")
    return mod, attr


def commands_of(spec: dict, pkg: str) -> dict:
    cli = spec.get("cli") or {}
    out = dict(cli.get("commands") or {})
    if render_kind(spec) == "standard":
        out.setdefault("render", f"{pkg}.render:main")
    out.setdefault("path", f"{pkg}.main:path")
    return out


def render_kind(spec: dict) -> str:
    r = spec.get("render") or "standard"
    return "standard" if r == "standard" else "command"


def main_py(spec: dict, pkg: str) -> str:
    cli = spec.get("cli") or {}
    prog = str(spec.get("command") or spec["name"])
    rows = "\n".join(f"    {json_str(k)}: {json_str(v)}," for k, v in commands_of(spec, pkg).items())
    run = cli.get("run")
    lines = [PY_HEADER + f"# `{prog} <command>`: crewkit's installer, `sdlc`, `wake` and `console`, then this crew's commands",
             "# (crewkit.app)." + (" Arguments that name no command are the headless run." if run and cli.get("default") else ""),
             "import sys", "from pathlib import Path", "", "from crewkit import app", "",
             "ROOT = Path(__file__).resolve().parents[2]", "INSTALLER = app.INSTALLER", "COMMANDS = {", rows, "}", "", "",
             "def path(argv=None) -> int:", '    """This crew\'s clone, for a skill to read its flows from."""',
             "    print(ROOT)", "    return 0", ""]
    if run:
        mod, attr = _target(run)
        lines += ["", "def headless(args: list, dry: bool = False):",
                  f'    """The headless run: {run}."""', f"    from {mod} import {attr}", "",
                  f"    return {attr}(list(args), dry=dry)", "", "",
                  "def run() -> None:", "    headless(sys.argv[1:])", "", "",
                  "def dry_run() -> None:", "    headless(sys.argv[1:], dry=True)", ""]
    default = ", default=headless" if run and cli.get("default") else ""
    lines += ["", "def main(argv=None):", f"    sys.exit(app.main({json_str(prog)}, ROOT, COMMANDS, argv{default}))", "", "",
              'if __name__ == "__main__":', "    main()", ""]
    return "\n".join(lines)


def guard_py(spec: dict, pkg: str) -> str:
    g = spec.get("guard") or {}
    checks = [_target(c) for c in g.get("checks") or []]
    stop = _target(g["stop"]) if g.get("stop") else None
    imports = sorted({m for m, _ in checks} | ({stop[0]} if stop else set()))
    lines = [PY_HEADER + f"# Claude Code's hooks for /{spec['skill']}, over the .claude/roles.json `render` writes: crewkit.hook's guard",
             "# (the never-lists, each role held to its capabilities, the guarded acts), then this crew's own checks.",
             "import sys", "from pathlib import Path", "", "from crewkit import hook", ""]
    for m in imports:
        names = sorted({a for mm, a in checks if mm == m} | ({stop[1]} if stop and stop[0] == m else set()))
        lines.append(f"from {m} import {', '.join(names)}")
    lines += ["", 'ROLES = Path(__file__).resolve().parents[2] / ".claude" / "roles.json"',
              "CHECKS = (" + ", ".join(a for _, a in checks) + ("," if len(checks) == 1 else "") + ")", "", "",
              "def pre(event: dict, policy: dict) -> str | None:",
              '    """The reason to deny this call, or None."""', "    return hook.pre(event, policy, CHECKS)", "", "",
              "def main(argv=None) -> int:",
              f"    return hook.main(ROLES, argv or ['pre'], checks=CHECKS{', stop=' + stop[1] if stop else ''})",
              "", "", 'if __name__ == "__main__":', "    sys.exit(main(sys.argv[1:]))", ""]
    return "\n".join(lines)


def render_py(spec: dict, pkg: str) -> str:
    prog, skill = str(spec.get("command") or spec["name"]), spec["skill"]
    prefix = f"{skill}-"
    return "\n".join([
        PY_HEADER + f"# `{prog} render [--check]`: the role briefs, their agents and .claude/roles.json from config/, by crewkit's",
        "# standard renderer.", "from pathlib import Path", "", "from crewkit import render, schema", "",
        "ROOT = Path(__file__).resolve().parents[2]", f'CONFIG = ROOT / "src" / "{pkg}" / "config"', "", "",
        "def files() -> dict:",
        f'    return render.standard(schema.load(CONFIG), prog="{prog}", skill="{skill}", prefix="{prefix}",',
        f'                           sources="src/{pkg}/config/")',
        "", "", "def main(argv=None) -> int:",
        f'    return render.sync(files(), ROOT, [".claude/agents", "skills/{skill}/roles"], "{prog} render",',
        '                       check="--check" in (argv or []))', ""])


def contract_py(spec: dict, pkg: str) -> str:
    prog = str(spec.get("command") or spec["name"])
    check = (spec.get("render_check") or ["--check"]) if render_kind(spec) == "command" else ["--check"]
    return "\n".join([
        PY_HEADER + "# The crew holds crewkit's contract: its spec generates its files, its config holds crewkit's schema, its",
        "# rendered files are current, its guard denies its never-list, its skills teach every command it has, and a",
        "# workspace it starts rebuilds to a fixed point (crewkit.rebuild).",
        "import io", "import json", "import re", "import tempfile", "import unittest", "from contextlib import redirect_stdout",
        "from pathlib import Path", "", "from crewkit import app, generate, rebuild, schema, tool, workspace", "",
        f"from {pkg}.main import COMMANDS", "", "ROOT = Path(__file__).resolve().parents[1]", "", "",
        "class Contract(unittest.TestCase):", "    def test_the_spec_generates_the_crew(self):",
        "        code, lines = generate.generate(ROOT, check=True)", '        self.assertEqual(code, 0, "\\n".join(lines))', "",
        "    def test_the_config_holds_crewkits_schema(self):",
        f'        self.assertEqual(schema.check(schema.load(ROOT / "src" / "{pkg}" / "config")), [])', "",
        "    def test_the_rendered_files_are_current(self):", "        out = io.StringIO()", "        with redirect_stdout(out):",
        f'            code = app.run("{prog}", "render", COMMANDS["render"], {check!r})',
        "        self.assertEqual(code, 0, out.getvalue())", "",
        "    def test_the_guard_denies_every_rule_on_the_never_list(self):",
        f"        from {pkg} import guard", "",
        "        policy = json.loads(guard.ROLES.read_text())",
        '        agent = next(iter(policy["agents"]))',
        f'        deny = (schema.load(ROOT / "src" / "{pkg}" / "config")["tools"].get("never") or {{}}).get("claude_code") or {{}}',
        '        for rule in deny.get("deny") or []:',
        "            if re.search(r\"\\bgit (-C|-c|--git-dir|--work-tree) \\*\", rule):",
        "                continue  # settings.json's form: the guard reads past `git -C <dir>` and matches the plain rule",
        '            if rule.startswith("Bash("):',
        '                event = {"tool_name": "Bash", "tool_input": {"command": rule[5:-1].replace("*", "x")}}',
        "            else:",
        '                event = {"tool_name": rule, "tool_input": {}}',
        '            self.assertIsNotNone(guard.pre(event | {"agent_type": agent}, policy), rule)', "",
        "    def test_every_command_is_taught_and_every_taught_command_exists(self):",
        "        self.assertEqual(tool.check(ROOT), [])", "",
        "    def test_a_fresh_workspace_rebuilds_to_a_fixed_point(self):",
        "        spec = rebuild.crew_spec(ROOT)",
        "        with tempfile.TemporaryDirectory() as t:",
        "            for rel, text in workspace.skeleton(spec.template, \"none\").items():",
        "                (Path(t) / rel).parent.mkdir(parents=True, exist_ok=True)",
        "                (Path(t) / rel).write_text(text)",
        "            first, second = rebuild.verify(Path(t), spec)",
        '        self.assertEqual([p for p, (s, _) in first.items() if s == "unclassified"], [])',
        "        self.assertEqual({p: s for p, (s, _) in second.items() if s not in rebuild.KEEP}, {})", "", "",
        'if __name__ == "__main__":', "    unittest.main()", ""])


def json_str(v) -> str:
    import json

    return json.dumps(v, ensure_ascii=False)


TABLE = re.compile(r"^\[\[?([^\]]+)\]\]?\s*(#.*)?$")


def _region(lines: list[str]) -> tuple[int, int] | None:
    """[start, end) of pyproject's [tool.crewkit*] tables: from the first such header to the last line before the
    next other table, less the comments and blank lines that lead into that table."""
    start = end = None
    for i, line in enumerate(lines):
        m = TABLE.match(line.strip())
        if not m:
            continue
        name = m.group(1).strip()
        crewkit = name == "tool.crewkit" or name.startswith("tool.crewkit.")
        if crewkit and start is None:
            start = i
        elif not crewkit and start is not None and end is None:
            end = i
            break
    if start is None:
        return None
    end = len(lines) if end is None else end
    while end > start and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1
    return start, end


def splice(pyproject_text: str, install: str) -> str:
    lines = pyproject_text.split("\n")
    r = _region(lines)
    body = install.rstrip("\n").split("\n")
    if r is None:
        return pyproject_text.rstrip("\n") + "\n\n" + "\n".join(body) + "\n"
    return "\n".join([*lines[:r[0]], *body, *lines[r[1]:]])


# ---- the install tables ------------------------------------------------------------------------------------------------
# A spec's `install:` mapping names only what is the crew's own; crewkit writes the rest the same way for every
# crew: [tool.crewkit] from the name, skill and command, [tool.crewkit.flows] for `crewkit lint`, and the hooks every
# crew runs (the guard on PreToolUse, and on SubagentStop when the spec's `guard:` has a `stop`; the stopline; the wake
# check). It is the one form: a hand-kept table becomes one by `crewkit spec extract` (install_mapping).
#
#   install:
#     repo: owner/name              optional: where `crewkit install owner/name` and `update` find the crew
#     hook: <command>               optional: a SessionStart hook ({crew_path} is the clone)
#     permissions: [<rule>]         optional: settings.json permissions.allow entries install adds
#     hooks: [{event, matcher?, command}]          optional: the crew's own hooks, after crewkit's
#     prerequisites: [{name, level, binaries?, hint}]   optional: what `doctor` checks

# Every tool the guard reads a call of: the shell and the tools that write, reach out, spawn or schedule.
MATCHER = "Bash|Monitor|mcp__.*|WebFetch|WebSearch|Edit|Write|NotebookEdit|Agent|Task|Workflow|CronCreate|CronList|" \
          "CronDelete|TaskStop"
INSTALL_KEYS = ("repo", "hook", "permissions", "hooks", "prerequisites")


def _toml(value) -> str:
    """A TOML value: a string (JSON's escapes are TOML's), a bool, an int, or a list of those."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return json_str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    raise SpecError(f"`{value!r}`: install values are strings, booleans, numbers or lists of them")


def workspace_marker(spec: dict) -> str:
    """The file that marks a workspace, relative to the working folder: its settings file, under its `root`."""
    from crewkit.layout import place_of

    return place_of((spec.get("config") or {}).get("layout") or {})["settings"]


def install_toml(spec: dict, pkg: str) -> str:
    """The [tool.crewkit*] tables the spec's `install:` mapping writes."""
    inst = spec.get("install") or {}
    if not isinstance(inst, dict):
        raise SpecError("install: a mapping of the crew's own entries (repo, hook, permissions, hooks, "
                        "prerequisites)")
    extra = sorted(set(inst) - set(INSTALL_KEYS))
    if extra:
        raise SpecError(f"install: {', '.join(extra)}: not one of {', '.join(INSTALL_KEYS)}")
    name, skill, prog = spec["name"], spec["skill"], str(spec.get("command") or spec["name"])
    py = "{crew_path}/.venv/bin/python"
    out = ["[tool.crewkit]", "# Generated from crew.spec.yaml's `install:` by `crewkit spec generate`: what every crew installs,",
           "# then this crew's own hooks and prerequisites.", f"name = {_toml(name)}", f"skills = {_toml([skill])}"]
    if inst.get("repo"):
        out.append(f"repo = {_toml(inst['repo'])}")
    out += [f"bin = {_toml([prog])}", 'agents_dir = ".claude/agents"']
    if inst.get("hook"):
        out.append(f"hook = {_toml(inst['hook'])}")
    if inst.get("permissions"):
        out.append(f"permissions = {_toml(list(inst['permissions']))}")
    out += ["", "# `crewkit lint`: each flow a role runs declares its tools on a **Tools:** line, held to tools.yaml.",
            "[tool.crewkit.flows]", f'tools = "src/{pkg}/config/tools.yaml"', f'crew = "src/{pkg}/config/crew.yaml"',
            f"path = {_toml(f'skills/{skill}/flows/{{flow}}.md')}"]
    hooks = [("Hold each role to tools.yaml in any permission mode: crewkit.hook over the .claude/roles.json render "
              "writes, then the spec's `guard:` checks.",
              {"event": "PreToolUse", "matcher": MATCHER, "command": f"{py} {{crew_path}}/src/{pkg}/guard.py pre"})]
    if (spec.get("guard") or {}).get("stop"):
        hooks.append(("Send a subagent back when the spec's `guard: stop` finds its work unfinished.",
                      {"event": "SubagentStop", "command": f"{py} {{crew_path}}/src/{pkg}/guard.py stop"}))
    hooks += [("The cycle's tokens and API price after each reply (crewkit.stopline).",
               {"event": "Stop", "command": f"{py} -I -m crewkit.stopline {skill} || true"}),
              ("Block the end of a Lead's turn once while background work is in flight and no wake cron is armed "
               "(crewkit.wake).",
               {"event": "Stop", "command": f"{py} -I -m crewkit.wake stop {prog} --workspace {workspace_marker(spec)}"
                                            " || true"})]
    for i, h in enumerate(inst.get("hooks") or []):
        if not isinstance(h, dict) or not h.get("event") or not h.get("command") or set(h) - {"event", "matcher", "command"}:
            raise SpecError(f"install.hooks[{i}]: {{event, matcher?, command}}")
        hooks.append(("The crew's own." if i == 0 else "", h))
    for why, h in hooks:
        out += ["", *_wrap(why), "[[tool.crewkit.hooks]]", *(f"{k} = {_toml(h[k])}" for k in ("event", "matcher", "command")
                                                            if h.get(k))]
    for i, p in enumerate(inst.get("prerequisites") or []):
        if not isinstance(p, dict) or not p.get("name"):
            raise SpecError(f"install.prerequisites[{i}]: a mapping with a `name`")
        out += ["", "[[tool.crewkit.prerequisites]]", *(f"{k} = {_toml(v)}" for k, v in p.items())]
    return "\n".join(out) + "\n"


def _wrap(text: str, width: int = 118) -> list[str]:
    import textwrap

    return [f"# {line}" for line in textwrap.wrap(text, width - 2)] if text else []


def frame(spec: dict, pkg: str, pyproject: str | None) -> dict[str, str]:
    out = {f"src/{pkg}/main.py": main_py(spec, pkg), f"src/{pkg}/guard.py": guard_py(spec, pkg),
           "tests/test_contract.py": contract_py(spec, pkg)}
    if render_kind(spec) == "standard":
        out[f"src/{pkg}/render.py"] = render_py(spec, pkg)
    if pyproject is not None:
        out["pyproject.toml"] = splice(pyproject, install_toml(spec, pkg))
    return out


def generate(root: Path, check: bool = False) -> tuple[int, list[str]]:
    """Write (or with `check`, compare) every file the spec at `root` generates: (exit code, report lines)."""
    root = Path(root).resolve()
    path = root / SPEC
    if not path.is_file():
        return 2, [f"no {SPEC} in {root}; `crewkit spec extract {root}` writes one from the crew's config"]
    want = files(path.read_text(encoding="utf-8"), root)
    differ = [rel for rel, text in want.items() if not (root / rel).is_file() or (root / rel).read_text() != text]
    if check:
        return (1 if differ else 0), ([f"differs from the spec: {rel}" for rel in differ]
                                      or [f"spec: {len(want)} files current"])
    for rel in differ:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(want[rel], encoding="utf-8")
    return 0, [f"wrote {rel}" for rel in differ] or [f"spec: {len(want)} files current"]


def render_crew(root: Path, check: bool = False) -> int:
    """Run the crew's own renderer after its config is generated, so its role briefs, agents and roles.json follow
    the spec in the same step; a crew with none, or one whose package this Python can't import, is left alone."""
    import subprocess

    found = sorted(Path(root).resolve().glob("src/*/render.py"))
    if not found:
        return 0
    pkg = found[0].parent.name
    r = subprocess.run([sys.executable, "-c", f"import sys; import {pkg}.render as r; sys.exit(r.main(sys.argv[1:]))",
                        *(["--check"] if check else [])], cwd=root, capture_output=True, text=True)
    if "ModuleNotFoundError" in r.stderr:
        print(f"render: run `{pkg.replace('_', '-')} render` in the crew's environment")
        return 0
    print((r.stdout or r.stderr).strip())
    return r.returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit spec", description="A crew's spec: extract it, generate from it.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("extract", help="write crew.spec.yaml from a crew's config folder")
    p.add_argument("root", type=Path, nargs="?", default=Path.cwd())
    p.add_argument("--force", action="store_true", help="replace an existing crew.spec.yaml")
    p = sub.add_parser("generate", help="write the crew's config from its spec, then its rendered files")
    p.add_argument("root", type=Path, nargs="?", default=Path.cwd())
    p.add_argument("--check", action="store_true", help="change nothing; fail when a file differs")
    p = sub.add_parser("check", help="check a spec without writing anything: the interview's, or a crew's version 2")
    p.add_argument("file", type=Path)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "extract":
            target = a.root.resolve() / SPEC
            if target.exists() and not a.force:
                print(f"crewkit spec: {target} exists; --force replaces it", file=sys.stderr)
                return 1
            text = extract(a.root)
            target.write_text(text, encoding="utf-8")
            print(f"wrote {target} ({len(text.splitlines())} lines)")
            return 0
        if a.cmd == "check":
            data = yaml.safe_load(a.file.read_text())
            if isinstance(data, dict) and data.get("version") == 2:
                files(a.file.read_text())
                problems: list[str] = []
            else:
                problems = crewspec.check(data if isinstance(data, dict) else {})
            print("\n".join(problems) or f"spec: {a.file} holds its shape")
            return 1 if problems else 0
        code, lines = generate(a.root, a.check)
        print("\n".join(lines))
        if code == 0:
            code = render_crew(a.root, a.check)
        return code
    except (SpecError, OSError, yaml.YAMLError) as e:
        print(f"crewkit spec: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
