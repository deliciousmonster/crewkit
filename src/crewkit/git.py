# One way crewkit runs git: output captured, a deadline on every call, and a failure that names the command and
# git's last line. A source fetch that carries a credential runs git its own way (crewkit.workspace.knowledge).
import subprocess
from pathlib import Path


class GitError(OSError):
    """A git call that failed, with git's own last line."""


def git(*args: str, cwd: Path | None = None, check: bool = True, timeout: float = 300) -> str:
    """git's stdout, stripped. A failure raises GitError, or with check=False gives ""."""
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode:
        if check:
            said = (r.stderr or r.stdout).strip().splitlines()
            raise GitError(f"git {' '.join(args[:2])}{f' in {cwd}' if cwd else ''}: {said[-1] if said else 'failed'}")
        return ""
    return r.stdout.strip()
