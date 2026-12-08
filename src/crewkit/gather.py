# `<crew> workspace import`: fold records kept elsewhere into a workspace. Each `--from <dir>[=<into>]` is copied
# in; a day's journal joins that day's file under "From <source>", and any other collision is kept beside the
# original as `<stem>.from-<source><suffix>` for the owner to reconcile. Commits nothing; without `apply`, a plan.
import os
import re
import shutil
from pathlib import Path

DROP = re.compile(r"(^|/)node_modules/.*$|^CLAUDE\.md$")
JOURNAL = re.compile(r"journal/\d{4}-\d{2}-\d{2}\.md")


def tag_of(folder: Path) -> str:
    """A folder's name as the source a collision and a journal note name: kebab case."""
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", folder.name).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def _files(d: Path) -> list[str]:
    return sorted(str(p.relative_to(d)) for p in d.rglob("*")
                  if (p.is_file() or p.is_symlink()) and ".git" not in p.relative_to(d).parts)


def plan(ws: Path, sources: list[str]) -> dict:
    """{ws, steps, review}: a step per file to copy (`aggregate`) or a journal day to join (`append`)."""
    ws = Path(ws).resolve()
    steps, review = [], []
    for spec in sources:
        name, _, into = spec.partition("=")
        src = Path(name).expanduser().resolve()
        if not src.is_dir():
            review.append(f"--from {spec}: no such folder")
            continue
        tag = tag_of(src)
        for rel in _files(src):
            if DROP.search(rel):
                continue
            to = str(Path(into) / rel) if into else rel
            if not os.path.lexists(ws / to):
                steps.append({"kind": "aggregate", "from": src / rel, "to": ws / to})
            elif JOURNAL.fullmatch(rel):
                steps.append({"kind": "append", "from": src / rel, "to": ws / to, "note": f"From {tag}"})
            else:
                kept = (ws / to).with_name(f"{Path(to).stem}.from-{tag}{Path(to).suffix}")
                steps.append({"kind": "aggregate", "from": src / rel, "to": kept})
                review.append(f"{ws / to} collides with {src / rel}; the incoming copy is {kept}")
    return {"ws": ws, "steps": steps, "review": review}


def apply(planned: dict) -> list[str]:
    """Carry out the plan in order."""
    done = []
    for s in planned["steps"]:
        dst = s["to"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if s["kind"] == "append":
            with dst.open("a") as f:
                f.write(f"\n## {s['note']}\n\n" + re.sub(r"^# .*\n+", "", s["from"].read_text()))
        else:
            shutil.copy2(s["from"], dst, follow_symlinks=False)
        done.append(f"{s['kind']}: {s['from']} -> {dst.relative_to(planned['ws'])}")
    return done


def summary(planned: dict) -> str:
    counts: dict[str, int] = {}
    for s in planned["steps"]:
        counts[s["kind"]] = counts.get(s["kind"], 0) + 1
    lines = [f"import into {planned['ws']}", *(f"  {k}: {n}" for k, n in counts.items())]
    return "\n".join(lines + [f"  review: {r}" for r in planned["review"]] + ([] if counts else ["  nothing to import"]))
