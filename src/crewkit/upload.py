"""Stage a file where a browser's file upload can read it: outside the crew's clone and any synced folder.

    <crew> upload stage <file> <folder name>     copy the file to <cache>/<folder name>/ and print the copy's path
    <crew> upload clear <folder name>            delete that folder

<cache> is ~/Library/Caches/<crew>/upload on macOS and $XDG_CACHE_HOME/<crew>/upload (default ~/.cache/<crew>/upload)
elsewhere. Chrome's file_upload can't read a cloud-synced folder such as Google Drive, so a crew stages there first.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def cache_dir(crew: str) -> Path:
    home = Path(os.environ.get("HOME") or Path.home())
    base = home / "Library" / "Caches" if sys.platform == "darwin" else Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache")
    return base / crew / "upload"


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
    out = dest / src.name
    shutil.copy2(src, out)
    return out


def clear(crew: str, name: str) -> None:
    shutil.rmtree(_folder(crew, name), ignore_errors=True)


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    from crewkit.home import crew_name

    crew = crew_name(Path(root)) or Path(root).name
    if len(argv) == 3 and argv[0] == "stage":
        print(stage(crew, argv[1], argv[2]))
    elif len(argv) == 2 and argv[0] == "clear":
        clear(crew, argv[1])
    else:
        print(__doc__.replace("<crew> ", f"{prog or crew} "), file=sys.stderr)
        return 2
    return 0
