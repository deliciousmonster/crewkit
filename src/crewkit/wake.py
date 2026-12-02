"""What a Lead has in flight in the background, and whether anything is armed to wake it (crewkit.agents.LEAD_WAKE).

`stop <crew>` is a Claude Code Stop hook. It reads the session's transcript once, forward, and when background
work is in flight with no wake cron armed it blocks the end of the turn once, naming the CronCreate to arm:

    {"decision": "block", "reason": "1 in flight (Docker: run 2, agent, 5h13m) and nothing will wake you: ..."}

When nothing is in flight and a wake cron lives, it prints a systemMessage naming the CronDelete. It prints
nothing and exits 0 on every error, under stop_hook_active, and past its alarm. With `--workspace REL` it speaks
only in a session whose cwd is at or under a folder holding REL. `check --session ID` prints one row per task in
flight and exits 1 while any is silent or overdue. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

from crewkit import guard, stopline, usage
from crewkit.agents import QUIET_MINUTES, WAKE_CRON

COMMAND = "{crew_path}/.venv/bin/python -I -m crewkit.wake stop {crew} || true"
ALARM = 3.0
GRACE = 60  # seconds past a shell's deadline before it is overdue
LABEL, SHOWN = 60, 5  # the block reason cuts each label to LABEL characters and names SHOWN tasks
FINAL = {"completed", "failed", "killed", "stopped"}
NOTE = re.compile(r"<task-notification>(.*?)</task-notification>", re.S)
# Claude Code's words for an agent that stopped while its own background work runs: it notifies again later.
INTERIM = re.compile(r"background work of its own still running|may be interim|waiting on its own background work")
OUTPUT = re.compile(r"Output is being written to: (\S+?\.output)")
EXPIRES = re.compile(r"Auto-expires after (\d+) days")
WAKE = re.compile(r"\bwake check\b")  # any crew's `<cmd> wake check --session <id>`, or the module's own


def _tag(body: str, name: str) -> str | None:
    m = re.search(rf"<{name}>(.*?)</{name}>", body, re.S)
    return m.group(1).strip() if m else None


def _when(r: dict) -> float | None:
    try:
        return datetime.fromisoformat(str(r.get("timestamp"))).timestamp()
    except ValueError:
        return None


def _texts(r: dict) -> list[str]:
    """The text a user row, or a notification queued mid-turn, carries."""
    if r.get("type") == "attachment":
        att = r.get("attachment") or {}
        return [att["prompt"]] if att.get("type") == "queued_command" and isinstance(att.get("prompt"), str) else []
    if r.get("type") != "user":
        return []
    c = (r.get("message") or {}).get("content")
    if isinstance(c, str):
        return [c]
    return [b.get("text") or "" for b in c or [] if isinstance(b, dict) and b.get("type") == "text"]


def _blocks(r: dict, kind: str) -> list[dict]:
    c = (r.get("message") or {}).get("content")
    return [b for b in c if isinstance(b, dict) and b.get("type") == kind] if isinstance(c, list) else []


def _result_text(b: dict) -> str:
    c = b.get("content")
    return c if isinstance(c, str) else " ".join(x.get("text") or "" for x in c or [] if isinstance(x, dict))


def _launch(res: dict, use: dict, text: str, at: float, sub: Path) -> dict | None:
    """The task a tool result starts in the background, or None."""
    if res.get("backgroundTaskId"):
        inp = use.get("input") or {}
        command = str(inp.get("command") or "")
        limit = guard.deadline(command)
        out = OUTPUT.search(text)
        return {"id": str(res["backgroundTaskId"]), "kind": "shell", "label": inp.get("description") or command[:60],
                "started": at, "deadline": at + limit if limit else None, "path": out.group(1) if out else None}
    if res.get("status") == "async_launched" and (res.get("agentId") or res.get("taskId")):
        if res.get("agentId"):
            aid = str(res["agentId"])
            return {"id": aid, "kind": "agent", "label": res.get("description") or aid, "started": at,
                    "deadline": None, "path": str(sub / f"agent-{aid}.jsonl")}
        tid = str(res["taskId"])
        return {"id": tid, "kind": "workflow", "label": res.get("summary") or res.get("workflowName") or tid,
                "started": at, "deadline": None, "path": res.get("transcriptDir")}
    return None


class _Scan:
    """One forward pass over a transcript: the tasks still open and the wake crons still live."""

    def __init__(self, transcript: Path, *, follow: bool = True):
        self.tasks: dict = {}
        self.crons: dict = {}  # id to {"end": expiry or None, "recurring", "durable"}
        self.uses: dict = {}
        self.sub = transcript.with_suffix("") / "subagents"
        self.sid = transcript.stem
        self.cwd: str | None = None  # the last cwd a row recorded
        fd = stopline._open(transcript)
        self.read = fd is not None
        if fd is None:
            return
        try:
            for at, buf in stopline._windows(fd, 0, os.fstat(fd).st_size):
                for _, r in stopline._rows(buf, at):
                    self.row(r)
        finally:
            os.close(fd)
        if follow:  # one level: a subagent's own scan closes none of its interim agents
            for tid in [t["id"] for t in self.tasks.values() if t.get("interim") and _settled(t["path"])]:
                del self.tasks[tid]

    def row(self, r: dict) -> None:
        kind = r.get("type")
        if isinstance(r.get("cwd"), str):
            self.cwd = r["cwd"]
        if kind == "cost-state":  # Claude Code writes it as it exits, ending session crons and tasks
            self.tasks.clear()
            self.crons = {i: c for i, c in self.crons.items() if c["durable"]}
        elif kind == "assistant":
            for b in _blocks(r, "tool_use"):
                self.uses[b.get("id")] = {"name": b.get("name"), "input": b.get("input") or {}}
                if b.get("name") == "CronDelete":
                    self.crons.pop(str((b.get("input") or {}).get("id")), None)
        elif kind == "system" and r.get("subtype") == "scheduled_task_fire":
            if not self.crons.get(str(r.get("taskId")), {"recurring": True})["recurring"]:
                del self.crons[str(r.get("taskId"))]
        elif kind == "user":
            for b in _blocks(r, "tool_result"):
                self.result(r, b)
        self.notes(r)

    def result(self, r: dict, b: dict) -> None:
        at, res = _when(r) or 0.0, r.get("toolUseResult")
        use, text = self.uses.get(b.get("tool_use_id")) or {}, _result_text(b)
        if not isinstance(res, dict):
            return
        if task := _launch(res, use, text, at, self.sub):
            self.tasks[task["id"]] = task
        elif res.get("success") and res.get("resumedAgentId"):
            aid = str(res["resumedAgentId"])
            self.tasks[aid] = dict(self.tasks.get(aid) or {"id": aid, "kind": "agent", "label": aid, "deadline": None,
                                                            "path": str(self.sub / f"agent-{aid}.jsonl")}, started=at)
            self.tasks[aid].pop("interim", None)
        elif use.get("name") == "TaskStop" and res.get("task_id"):
            self.tasks.pop(str(res["task_id"]), None)
        elif use.get("name") == "CronCreate" and res.get("id") and self.wake(str(use["input"].get("prompt"))):
            days, ms = EXPIRES.search(text), res.get("maxAgeMs")
            life = ms / 1000 if isinstance(ms, (int, float)) and ms else int(days.group(1)) * 86400 if days else None
            self.crons[str(res["id"])] = {"end": at + life if life else None, "recurring": res.get("recurring", True),
                                          "durable": bool(res.get("durable"))}

    def wake(self, prompt: str) -> bool:
        """Whether a cron prompt wakes this session: it names the session and a `wake check`, for any crew."""
        return self.sid in prompt and WAKE.search(prompt) is not None

    def notes(self, r: dict) -> None:
        for text in _texts(r):
            for body in NOTE.findall(text):
                tid, status = _tag(body, "task-id"), _tag(body, "status")
                said = f"{_tag(body, 'summary') or ''} {_tag(body, 'note') or ''}"
                if tid not in self.tasks or status not in FINAL:
                    continue
                if not INTERIM.search(said):
                    del self.tasks[tid]
                elif self.tasks[tid]["kind"] == "agent":
                    self.tasks[tid]["interim"] = True


def _settled(path: str) -> bool:
    """Whether an agent's meta says finished, written no earlier than its transcript, which holds nothing in flight."""
    p = Path(path)
    try:
        meta = json.loads(p.with_suffix(".meta.json").read_text(encoding="utf-8"))
        if not isinstance(meta, dict) or meta.get("finished") is not True \
                or p.stat().st_mtime > p.with_suffix(".meta.json").stat().st_mtime:
            return False
    except (OSError, ValueError):
        return False
    own = _Scan(p, follow=False)
    return own.read and not own.tasks


def _mtime(path: str | None) -> float | None:
    """A file's mtime, or for a folder the newest mtime of anything under it."""
    if not path:
        return None
    try:
        p = Path(path)
        if not p.is_dir():
            return p.stat().st_mtime
        return max([p.stat().st_mtime] + [f.stat().st_mtime for f in p.rglob("*") if f.is_file()])
    except OSError:
        return None


def _live(crons: dict, now: float) -> list[str]:
    return [i for i, c in crons.items() if c["end"] is None or c["end"] > now]


def rows(transcript: Path) -> list[dict]:
    """Each background task in flight: id, kind, label, started, deadline (or None) and last_write."""
    return [{k: t[k] for k in ("id", "kind", "label", "started", "deadline")}
            | {"last_write": _mtime(t.get("path")) or t["started"]} for t in _Scan(transcript).tasks.values()]


def armed(transcript: Path, now: float | None = None) -> str | None:
    """The id of the last wake cron scheduled and not since deleted or expired, or None."""
    live = _live(_Scan(transcript).crons, time.time() if now is None else now)
    return live[-1] if live else None


def age(sec: float) -> str:
    sec = max(0, int(sec))
    if sec < 60:
        return f"{sec}s"
    h, m = divmod(sec // 60, 60)
    if h >= 24:
        return f"{h // 24}d{h % 24:02d}h"
    return f"{h}h{m:02d}m" if h else f"{m}m"


def _short(label: str) -> str:
    return label if len(label) <= LABEL else label[:LABEL - 3] + "..."


def flag(row: dict, now: float, quiet: float) -> str:
    if row["deadline"] is not None:  # a bounded shell's deadline is its liveness, so it is never silent
        return "overdue" if now > row["deadline"] + GRACE else ""
    return "silent" if now - row["last_write"] > quiet else ""


def ours(cwd: object, markers: tuple[str, ...]) -> bool:
    """Whether a session at `cwd` is the crew's: no markers, or a marker file at cwd or above. Unknown is not."""
    if not markers:
        return True
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        return False
    p = Path(cwd)
    return any((d / m).is_file() for d in (p, *p.parents) for m in markers)


def stop(raw: str, crew: str, now: float | None = None, *, markers: tuple[str, ...] = ()) -> str | None:
    """The Stop hook's output for one event, or None; with `markers`, None outside the crew's workspace."""
    now = time.time() if now is None else now
    ev = json.loads(raw)
    if not isinstance(ev, dict) or ev.get("hook_event_name") != "Stop" or ev.get("stop_hook_active"):
        return None
    sid, t = ev.get("session_id"), ev.get("transcript_path")
    if not isinstance(sid, str) or not usage.SESSION_ID.fullmatch(sid) or not isinstance(t, str) \
            or not t.endswith(".jsonl") or not re.fullmatch(r"[\w-]+", crew or ""):
        return None
    scan = _Scan(Path(t))
    if not ours(ev.get("cwd") or scan.cwd, markers):
        return None
    tasks, live = scan.tasks, _live(scan.crons, now)
    if tasks and not live:
        shown = [f"{_short(x['label'])}, {x['kind']}, {age(now - x['started'])}" for x in tasks.values()]
        what = "; ".join(shown[:SHOWN] + ([f"and {len(shown) - SHOWN} more"] if len(shown) > SHOWN else []))
        return json.dumps({"decision": "block", "reason": (
            f"{len(tasks)} in flight ({what}) and nothing will wake you: CronCreate cron '{WAKE_CRON}', "
            f"prompt '{crew} wake check --session {sid}', then end the turn.")})
    if not tasks and live:
        return json.dumps({"systemMessage": f"nothing in flight: CronDelete {live[-1]}"})
    return None


def check(argv: list[str]) -> int:
    """`wake check --session ID [--quiet-after 30m] [--json]`: the tasks in flight, exit 1 while any is flagged."""
    ap = argparse.ArgumentParser(prog="wake check")
    ap.add_argument("--session", required=True)
    ap.add_argument("--quiet-after", default=f"{QUIET_MINUTES}m")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    quiet = guard.seconds(a.quiet_after)
    if quiet is None:
        ap.error(f"--quiet-after takes a duration such as 30m, not {a.quiet_after!r}")
    path = usage.session_path(a.session)
    if path is None:
        print(f"wake check: no single transcript for session {a.session!r}", file=sys.stderr)
        return 2
    now = time.time()
    found = [dict(r, flag=flag(r, now, quiet)) for r in rows(path)]
    if a.json:
        print(json.dumps(found))
    elif not found:
        print("nothing in flight")
    for r in [] if a.json else found:
        due = f"deadline in {age(r['deadline'] - now)}" if r["deadline"] and r["deadline"] > now else \
            (f"deadline passed {age(now - r['deadline'])} ago" if r["deadline"] else "no deadline")
        print(f"{r['id']}  {r['label']}  ({r['kind']})  age {age(now - r['started'])}  "
              f"last write {age(now - r['last_write'])} ago  {due}  {r['flag'] or 'ok'}")
    return 1 if any(r["flag"] for r in found) else 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["check"]:
        return check(argv[1:])
    flags = argv[2:]
    markers = tuple(flags[1::2])
    if argv[:1] != ["stop"] or len(argv) < 2 or len(flags) % 2 or set(flags[::2]) - {"--workspace"} \
            or not all(m and not os.path.isabs(m) and ".." not in Path(m).parts for m in markers):
        print("usage: wake stop <crew> [--workspace REL]... | wake check --session ID [--quiet-after 30m] [--json]",
              file=sys.stderr)
        return 2
    try:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        signal.signal(signal.SIGALRM, lambda *_: os._exit(0))
        signal.setitimer(signal.ITIMER_REAL, ALARM)
        text = stop(sys.stdin.read(), argv[1], markers=markers)
        signal.setitimer(signal.ITIMER_REAL, 0)
        if text:
            sys.stdout.write(text + "\n")
            sys.stdout.flush()
    except BaseException:  # noqa: BLE001, S110  # a hook that fails says nothing and lets the turn end
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
