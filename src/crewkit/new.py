# `crewkit new <name | folder> [--spec crew.spec.yaml]`: a new crew on crewkit, generated from a crew spec. Without
# --spec it uses the example spec (a three-role research desk) under the new name. The crew is the scaffold in
# templates/crew/ (a CLI, a renderer and a guard, each a few lines over crewkit, and tests that hold it to the
# contract) plus what the spec generates (crewkit.crewspec: the six config files, the crew's skill and its flows),
# then rendered. A bare name goes in the crews folder; the crew is a new git repository with one commit.
# `crewkit new --guide` prints the spec format and the example, for the /crewkit interview.
import argparse
import os
import re
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from crewkit import crewspec

TEMPLATE = Path(__file__).parent / "templates" / "crew"


def version() -> str:
    try:
        return metadata.version("crewkit")
    except metadata.PackageNotFoundError:
        return "0.0.0"


def values(name: str, skill: str) -> dict:
    """The placeholders a template file or path holds, filled for a crew called `name` whose skill is `/skill`."""
    pkg = re.sub(r"\W", "_", name.lower())
    return {'"__CREWKIT_SOURCE__"': source(), "__NAME__": name, "__PKG__": pkg, "__PROG__": name, "__SKILL__": skill, "__PREFIX__": f"{skill}-",
            "__TITLE__": name[:1].upper() + name[1:], "__CREWKIT__": version()}


def source() -> str:
    """Where the new crew gets crewkit: this release's tag on GitHub, or with CREWKIT_SOURCE=<folder>, that checkout
    (for testing crewkit itself before its release is tagged)."""
    local = os.environ.get("CREWKIT_SOURCE")
    if local:
        return f'{{ path = "{Path(local).expanduser().resolve()}", editable = true }}'
    return f'{{ git = "https://github.com/deliciousmonster/crewkit", tag = "v{version()}" }}'


def fill(text: str, vals: dict) -> str:
    for k, v in vals.items():
        text = text.replace(k, v)
    return text


def default_skill(name: str) -> str:
    return name[:-4] if name.endswith("crew") and len(name) > 4 else name


def example(name: str = "examplecrew", skill: str | None = None) -> dict:
    return crewspec.load(crewspec.EXAMPLE) | {"name": name, "skill": skill or default_skill(name)}


def plan(spec: dict) -> dict:
    """{relative path: text} for every file the crew starts with, before the rendered ones: the scaffold, the skill
    and flows the compact spec writes (the owner's from then on), the version-2 spec, and what it generates."""
    from crewkit import generate

    vals = values(spec["name"], spec["skill"]) | {"__PURPOSE__": " ".join(str(spec.get("purpose") or "").split())}
    # a crew whose record sits in agents/ looks for a project's own knowledge in the project, not beside the record
    project = spec.get("record") == "project"
    vals["__FOUND_SOURCES__"] = "{fn: found_sources, args: {up: true}}" if project else "{fn: found_sources}"
    for key, fn in (("__VCS_DEFAULT__", "vcs_default"), ("__VCS_BASE_DEFAULT__", "vcs_base_default"),
                    ("__VCS_MERGE_DEFAULT__", "vcs_merge_default"),
                    ("__ACCOUNT_AUTHOR_DEFAULT__", "account_author_default")):
        vals[key] = f"{{fn: {fn}, args: {{up: true}}}}" if project else f"{{fn: {fn}}}"
    out = {fill(str(f.relative_to(TEMPLATE)), vals): fill(f.read_text(), vals)
           for f in sorted(TEMPLATE.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}
    out |= {k: v for k, v in crewspec.files(spec).items() if k.startswith("skills/")}
    text = generate.from_compact(spec, {})  # crewkit writes every install table a new crew has
    out["crew.spec.yaml"] = text
    return out | generate.files(text, pyproject=out["pyproject.toml"])


def create(target: Path, spec: dict) -> list[str]:
    """Write the crew into `target` (which must be empty or absent), then its rendered files and its workspace map.
    Returns every path written, relative to `target`. The spec must pass crewspec.check."""
    from crewkit import render, schema
    from crewkit.layout import WorkspaceLayout

    if problems := crewspec.check(spec):
        raise SystemExit("crewkit new: the spec is not complete:\n" + "\n".join(f"  {p}" for p in problems))
    target = Path(target)
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"crewkit new: {target} is not empty")
    files = plan(spec)
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text)
    vals = values(spec["name"], spec["skill"])
    config = target / "src" / vals["__PKG__"] / "config"
    rendered = render.standard(schema.load(config), prog=spec["name"], skill=spec["skill"], prefix=vals["__PREFIX__"],
                               sources=f"src/{vals['__PKG__']}/config/")
    render.sync(rendered, target, [".claude/agents", f"skills/{spec['skill']}/roles"], f"{spec['name']} render",
                echo=lambda _: None)
    WorkspaceLayout.load(config / "layout.yaml", by=f"{spec['name']} workspace init").write_map(
        target / "templates" / "workspace")
    return sorted([*files, *rendered, *sources(target, spec.get("knowledge") or [])])


def sources(target: Path, known: list) -> list[str]:
    """Declare the spec's domain sources in the crew's knowledge/sources.yaml, unfetched (`crewkit knowledge --crew
    <clone> sync` fetches them); the file written, if any. From then on the file holds them, not the spec."""
    from crewkit import knowledge

    for k in known:
        knowledge.declare_entry(target, target / "knowledge", k)
    return [f"knowledge/{knowledge.FILE}"] if known else []


def commit(target: Path, name: str) -> str:
    """git init, then one commit of every file; on a machine with no git identity yet (a new laptop, a CI runner) the
    commit is authored as crewkit, as the home repository's are."""
    from crewkit import home

    subprocess.run(["git", "init", "--quiet"], cwd=target, check=True)
    if shutil.which("uv"):  # the lock belongs in the first commit; offline, the first `uv run` writes it
        subprocess.run(["uv", "lock", "--quiet"], cwd=target, check=False, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=target, check=True)
    return home._commit(target, f"{name}: generated by crewkit new {version()} from crew.spec.yaml") or ""


def guide() -> str:
    return (crewspec.__doc__ or "") + "\nThe example, which `crewkit new <name>` uses without --spec:\n\n" + \
        crewspec.EXAMPLE.read_text()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="crewkit new", description="Make a new crew on crewkit from a crew spec.")
    ap.add_argument("dir", nargs="?", help="a name (made in the crews folder) or a folder, empty or absent")
    ap.add_argument("--spec", type=Path, help="the crew spec the /crewkit interview wrote (default: the example)")
    ap.add_argument("--name", help="the crew's name and command (default: the spec's, else the folder's name)")
    ap.add_argument("--skill", help="the slash command, /<skill> (default: the spec's, else the name less 'crew')")
    ap.add_argument("--guide", action="store_true", help="print the spec format and the example, and exit")
    ap.add_argument("--no-git", action="store_true", help="write the files only, with no git repository")
    a = ap.parse_args(argv)
    if a.guide:
        print(guide())
        return 0
    if not a.dir and not a.spec:
        ap.error("name a crew or folder, or pass --spec")
    spec = crewspec.load(a.spec) if a.spec else None
    where = str(a.dir or (spec or {}).get("name"))
    if "/" in where or where.startswith((".", "~")):
        target = Path(where).expanduser()
    else:
        from crewkit import home

        target = home.crews_dir() / where
    name = a.name or (spec or {}).get("name") or target.resolve().name
    if not re.fullmatch(r"[a-z][a-z0-9-]*", name):
        print(f"crewkit new: `{name}` is not a crew name (lowercase letters, digits and dashes)", file=sys.stderr)
        return 2
    spec = (spec or example(name)) | {"name": name}
    if a.skill or not spec.get("skill"):
        spec["skill"] = a.skill or default_skill(name)
    written = create(target, spec)
    print(f"crewkit new: {len(written)} files in {target}")
    if not a.no_git:
        print(f"crewkit new: a git repository, first commit {commit(target, name)}")
        from crewkit import home

        if home.is_repo(home.crews_dir()) and target.resolve().parent == home.crews_dir().resolve():
            print(f"crewkit new: {name} joins the home repository once it has a GitHub repository "
                  "(`crewkit home sync` after `gh repo create`)")
    print(f"next: run `crewkit install {target}` and show the owner its plan; on their yes, `crewkit install {target} "
          "--yes`. Ask separately whether to create a GitHub repository for it (private unless they say otherwise)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
