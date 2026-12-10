"""The survey rule as a Stop hook: a turn whose last reply leaves the owner a call in prose, with no AskUserQuestion
anywhere in the turn, is blocked once and told to survey. Standard library only; it prints nothing on any error."""
from __future__ import annotations

import json
import os
import re
import signal
import sys
from pathlib import Path

from crewkit.hooks import stopline, wake

COMMAND = "{crew_path}/.venv/bin/python -I -m crewkit.hooks.survey stop || true"
ASK = "AskUserQuestion"
ALARM = 3.0
SHOWN = 80  # characters of the matched words the block reason quotes
I = re.I | re.M

# Signals anywhere in the reply: a heading or lead-in that hands the owner a decision, or a list of options.
ANYWHERE = {
    "decision for you": re.compile(r"\b(?:decisions?|choices?)\s+(?:for|needed from|from)\s+(?:you|the owner)\b", I),
    "owner call:": re.compile(r"\b(?:the\s+)?owner(?:'s)?\s+(?:call|decision|choice)s?(?:\s+needed)?\s*:", I),
    "your call": re.compile(r"(?:(?:^|(?<=[.!?])\s)\W*your\s+(?:call|decision|choice)\b(?!\s+to\b)"
                            r"|\b(?:it'?s|that'?s|is|are)\s+your\s+(?:call|decision|choice)\b(?!\s+to\b))", I),
    "options list": re.compile(r"^\W*(?:options?|choices?)\s*:?\s*\n(?:\s*\n)?\s*(?:[-*+]|\d+[.)]|\(?[a-z]\))\s", I),
}
# Signals in the final paragraph only: an offer or a question put to the reader.
LAST = {
    "want me to": re.compile(r"\b(?:want|would you like|do you want)\s+me\s+to\b", I),
    "do you want": re.compile(r"\b(?:do|would)\s+you\s+(?:want|prefer|like)\b", I),
    "should I": re.compile(r"\b(?:should|shall)\s+(?:I|we)\b", I),
    "say if": re.compile(r"\bsay\s+(?:if|whether|which|the word)\b", I),
    "let me know": re.compile(r"(?:\blet me know|(?:^|(?<=[.!?])\s)tell me)\s+(?:if|whether|which|what|how)\b", I),
    "which do you prefer": re.compile(r"\bwhich\b[^.?!\n]*\byou\b[^.?!\n]*\b(?:prefer|rather|choose|pick|want|like)\b", I),
}
ASKED = re.compile(r"(?:\byou(?:r)?\b|^\W*(?:should|shall|can|may)\s+(?:I|we)\b)[^?]*\?\W*$", I)
FENCE = re.compile(r"^\s*(```|~~~).*?^\s*\1[^\n]*$", re.M | re.S)
QUOTED = re.compile(r"`[^`\n]*`|\"[^\"\n]*\"|“[^”\n]*”|^\s*>.*$", re.M)


def clean(text: str) -> str:
    """The reply as the reader is addressed: no code, no quoted words or blockquotes, no emphasis marks."""
    text = QUOTED.sub("", FENCE.sub("", text))
    return re.sub(r"[*_]{1,3}", "", text)


def final_paragraph(text: str) -> str:
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return parts[-1] if parts else ""


def signal_of(text: str) -> str | None:
    """The name of the first signal that the reply hands the owner a call, or None."""
    body = clean(text)
    for name, rx in ANYWHERE.items():
        if rx.search(body):
            return name
    last = final_paragraph(body)
    for name, rx in LAST.items():
        if rx.search(last):
            return name
    sentence = re.split(r"(?<=[.!])\s+", last)[-1] if last else ""
    return "question to the reader" if ASKED.search(sentence) else None


def starts_turn(r: dict) -> bool:
    """A row the turn begins after: a prompt or a notification, not a tool result or the hook's own feedback."""
    if r.get("type") != "user" or r.get("isSidechain") or r.get("isMeta"):
        return False
    c = (r.get("message") or {}).get("content")
    if isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return False
        c = " ".join(b.get("text", "") for b in c if isinstance(b, dict))
    return not str(c or "").lstrip().startswith("Stop hook feedback")


def turn(transcript: Path) -> list[dict]:
    """The assistant rows since the turn began, oldest first, read backward from the end."""
    fd = stopline._open(transcript)
    if fd is None:
        return []
    out: list[dict] = []
    try:
        for lo, buf in stopline._back(fd, stopline._end(fd, os.fstat(fd).st_size)):
            rows = [r for _, r in stopline._rows(buf, lo)]
            for r in reversed(rows):
                if starts_turn(r):
                    return out[::-1]
                if r.get("type") == "assistant":
                    out.append(r)
    finally:
        os.close(fd)
    return out[::-1]


def _content(r: dict, kind: str) -> list[dict]:
    c = (r.get("message") or {}).get("content")
    return [b for b in c if isinstance(b, dict) and b.get("type") == kind] if isinstance(c, list) else []


def asked(rows: list[dict]) -> bool:
    return any(b.get("name") == ASK for r in rows for b in _content(r, "tool_use"))


def last_text(rows: list[dict]) -> str:
    for r in reversed(rows):
        if texts := [b.get("text") or "" for b in _content(r, "text")]:
            return "\n".join(texts)
    return ""


def reason(name: str) -> str:
    return (f"Survey rule: a call the owner has to make goes to them with {ASK}, never as prose at the end of a "
            f"reply, and this reply leaves one in prose ({name[:SHOWN]}). Put it to the owner now with {ASK}: "
            "concrete options, the one you prefer first, its label ending \"(Recommended)\". If nothing here is "
            "the owner's call, end the turn as it stands.")


def stop(raw: str, *, markers: tuple[str, ...] = ()) -> str | None:
    """The Stop hook's output for one event, or None; with `markers`, None outside the crew's workspace."""
    ev = json.loads(raw)
    if not isinstance(ev, dict) or ev.get("hook_event_name") != "Stop" or ev.get("stop_hook_active"):
        return None
    t = ev.get("transcript_path")
    if not isinstance(t, str) or not t.endswith(".jsonl") or not wake.ours(ev.get("cwd"), markers):
        return None
    rows = turn(Path(t))
    if asked(rows):
        return None
    last = ev.get("last_assistant_message")
    name = signal_of(last if isinstance(last, str) and last.strip() else last_text(rows))
    return json.dumps({"decision": "block", "reason": reason(name)}) if name else None


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] != ["stop"] or (markers := wake.markers(argv[1:])) is None:
        print("usage: survey stop [--workspace REL]...", file=sys.stderr)
        return 2
    try:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
        signal.signal(signal.SIGALRM, lambda *_: os._exit(0))
        signal.setitimer(signal.ITIMER_REAL, ALARM)
        text = stop(sys.stdin.read(), markers=markers)
        signal.setitimer(signal.ITIMER_REAL, 0)
        if text:
            sys.stdout.write(text + "\n")
            sys.stdout.flush()
    except BaseException:  # a hook that fails says nothing and lets the turn end
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
