# `crewkit new <dir> [--name <crew>] [--skill <word>]`: a new crew on crewkit, ready to install. The scaffold is
# templates/crew/: one Lead and one subagent role, a flow, the six config files crewkit's schema checks, a CLI, a
# renderer and a guard that are each a few lines over crewkit, and tests that hold it to the contract. It then
# renders the role files, so the crew it writes passes its own tests before its owner changes a line.
import argparse
import re
import sys
from importlib import metadata
from pathlib import Path

TEMPLATE = Path(__file__).parent / "templates" / "crew"


def version() -> str:
    try:
        return metadata.version("crewkit")
    except metadata.PackageNotFoundError:
        return "0.0.0"


def values(name: str, skill: str) -> dict:
    """The placeholders a template file or path holds, filled for a crew called `name` whose skill is `/skill`."""
    pkg = re.sub(r"\W", "_", name.lower())
    return {"__NAME__": name, "__PKG__": pkg, "__PROG__": name, "__SKILL__": skill, "__PREFIX__": f"{skill}-",
            "__TITLE__": name[:1].upper() + name[1:], "__CREWKIT__": version()}


def fill(text: str, vals: dict) -> str:
    for k, v in vals.items():
        text = text.replace(k, v)
    return text


def plan(name: str, skill: str) -> dict:
    """{relative path: text} for every file the scaffold writes, before the rendered ones."""
    vals = values(name, skill)
    return {fill(str(f.relative_to(TEMPLATE)), vals): fill(f.read_text(), vals)
            for f in sorted(TEMPLATE.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}


def create(target: Path, name: str, skill: str) -> list[str]:
    """Write the scaffold into `target` (which must be empty or absent), then its rendered files and its workspace
    map. Returns every path written, relative to `target`."""
    from crewkit import render, schema
    from crewkit.layout import WorkspaceLayout

    target = Path(target)
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"crewkit new: {target} is not empty")
    files = plan(name, skill)
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text)
    vals = values(name, skill)
    config = target / "src" / vals["__PKG__"] / "config"
    rendered = render.standard(schema.load(config), prog=name, skill=skill, prefix=vals["__PREFIX__"],
                               workspace="state/state.md", sources=f"src/{vals['__PKG__']}/config/")
    render.sync(rendered, target, [".claude/agents", f"skills/{skill}/roles"], f"{name} render", echo=lambda _: None)
    WorkspaceLayout.load(config / "layout.yaml", by=f"{name} workspace init", map_key="agents").write_map(
        target / "templates" / "workspace")
    return sorted([*files, *rendered])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit new", description="Make a new crew on crewkit.")
    ap.add_argument("dir", type=Path, help="the folder to make it in (empty or absent)")
    ap.add_argument("--name", help="the crew's name and command (default: the folder's name)")
    ap.add_argument("--skill", help="the slash command, /<skill> (default: the name less a trailing 'crew')")
    a = ap.parse_args(argv)
    name = a.name or a.dir.resolve().name
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        print(f"crewkit new: `{name}` is not a crew name (lowercase letters, digits and dashes)", file=sys.stderr)
        return 2
    skill = a.skill or (name[:-4] if name.endswith("crew") and len(name) > 4 else name)
    written = create(a.dir, name, skill)
    print(f"crewkit new: {len(written)} files in {a.dir}")
    print(f"next: cd {a.dir} && uv run {name} lint && uv run python -m unittest discover -s tests && uv run {name} install")
    return 0


if __name__ == "__main__":
    sys.exit(main())
