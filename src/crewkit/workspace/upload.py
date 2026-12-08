"""Stage a file outside the clone and any synced folder, where a browser upload can read it. Help: upload.md."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from crewkit.machine.home import crew_name
from crewkit.machine.spec import cache_dir as base


def cache_dir(crew: str) -> Path:
    return base() / crew / "upload"


def _folder(crew: str, name: str) -> Path:
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        raise SystemExit(f"upload: not a folder name: {name!r}")
    return cache_dir(crew) / name


def stage(crew: str, file: str | Path, name: str) -> Path:
    src = Path(file)
    if not src.is_file():
        raise SystemExit(f"upload: no such file: {file}")
    dest = _folder(crew, name)
    dest.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy2(src, dest / src.name))


def clear(crew: str, name: str) -> None:
    shutil.rmtree(_folder(crew, name), ignore_errors=True)


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    crew = crew_name(Path(root)) or Path(root).name
    if len(argv) == 3 and argv[0] == "stage":
        print(stage(crew, argv[1], argv[2]))
    elif len(argv) == 2 and argv[0] == "clear":
        clear(crew, argv[1])
    else:
        print(Path(__file__).with_suffix(".md").read_text().replace("<crew> ", f"{prog or crew} "), file=sys.stderr)
        return 2
    return 0
