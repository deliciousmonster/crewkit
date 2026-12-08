"""Read the owner's Gmail mailbox over IMAP, read-only, with an app password kept in the macOS Keychain: for any crew
whose workflow reads mail, instead of a Claude Gmail connector.

    <crew> mail [--ws <path>] setup --address A [--host H] | setup --stdin
                     record the account in the workspace settings' `mail:` block, ask for its app password in a macOS
                     dialog and keep it in the Keychain, then log in once to check it. The owner types the password
                     into the dialog; it never reaches an argument, a file, this program's output or the agent's
                     session. With --stdin it reads {"address": ..., "password": ...} as JSON: the console's Connect
                     email form, where the owner types both into the page and the console hands them to this alone.
    <crew> mail test           log in and report how many messages the mailbox holds; reads no message
    <crew> mail search QUERY [--limit N]
                               Gmail search syntax (X-GM-RAW); one JSON line per message, newest last: id, thread,
                               date, sender, to, subject, snippet
    <crew> mail status         {"set": ..., "summary": ...}: whether this workspace reads mail directly, for the console
    <crew> mail disconnect     remove the password from the Keychain and the account from the settings
    <crew> mail forget         remove the password from the Keychain alone

A crew adds its own commands over the same mailbox (a matcher over the inbox, say) by calling `main` with
`extra`. No secret is ever written to a file: the settings hold the address alone, so the workspace can be committed
or synced as it is. The mailbox is opened with EXAMINE and every body fetched with BODY.PEEK, so no message is marked
read, moved or labelled. The Keychain item's service is `<crew>-mail`, its account the address. The app password is
a Google account setting (2-Step Verification on, then Security > App passwords); remove it there to revoke access.
"""
from __future__ import annotations

import argparse
import contextlib
import email
import email.policy
import email.utils
import html
import imaplib
import json
import re
import shutil
import ssl
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from crewkit import rebuild
from crewkit.home import crew_name
from crewkit.workspace import read_yaml, set_block


@dataclass(frozen=True)
class Box:
    """Whose mailbox: the crew (it names the Keychain service and every message) and the workspace's settings file,
    relative to the workspace (the layout's `settings` path). crew_main builds one from the crew's clone."""
    crew: str
    settings: Path = Path("state") / "workspace.yaml"

    @property
    def service(self) -> str:
        return f"{self.crew}-mail"

    def settings_file(self, ws: Path) -> Path:
        return Path(ws) / self.settings


HOST, PORT = "imap.gmail.com", 993
LIMIT = 200  # messages one search returns at most, newest kept
PEEK = 32768  # bytes of each message read: its headers and the start of its body, enough for a snippet
SNIPPET = 240
FETCHED = re.compile(rb"X-GM-MSGID (\d+)|X-GM-THRID (\d+)|INTERNALDATE \"([^\"]+)\"")


class MailError(Exception):
    """Something the owner or operator has to fix; the message says what."""


# ---- the account and its password

def settings(box: Box, ws: Path) -> dict:
    """workspace.yaml's `mail:`: source, address, host, port. MailError when it names none."""
    cfg = read_yaml(box.settings_file(ws)).get("mail") or {}
    if cfg.get("source") != "imap" or not cfg.get("address"):
        raise MailError(f"this workspace reads no mail over IMAP; run `{box.crew} mail setup --ws <ws> --address <address>`")
    return {"address": str(cfg["address"]), "host": str(cfg.get("host") or HOST), "port": int(cfg.get("port") or PORT)}


def write_settings(box: Box, ws: Path, address: str, host: str = HOST, port: int = PORT) -> None:
    """Set workspace.yaml's `mail:` block, keeping every other line of the file as it was."""
    block = f"mail:\n  source: imap\n  address: {address}\n  host: {host}\n  port: {port}\n"
    intro = ("\n# How the crew reads the owner's mail: over IMAP with an app password kept in the Keychain\n"
             f"# ({box.crew} mail setup), instead of a Claude Gmail connector.\n")
    try:
        set_block(box.settings_file(ws), "mail", block, intro)
    except ValueError as e:
        raise MailError(str(e)) from None


def clear_settings(box: Box, ws: Path) -> bool:
    """Empty workspace.yaml's `mail:`, keeping every other line; whether there was an account to remove."""
    if not read_yaml(box.settings_file(ws)).get("mail"):
        return False
    try:
        set_block(box.settings_file(ws), "mail", "mail:\n")
    except ValueError as e:
        raise MailError(str(e)) from None
    return True


def has_password(box: Box, address: str) -> bool:
    return subprocess.run([_security(), "find-generic-password", "-s", box.service, "-a", address],
                          capture_output=True).returncode == 0


def status(box: Box, ws: Path) -> dict:
    """Whether the crew reads this workspace's mail directly: an account in workspace.yaml and its password in the
    Keychain. Logs in to nothing."""
    try:
        cfg = settings(box, ws)
    except MailError:
        return {"set": False, "summary": "Not connected: the crew reads mail through a Claude Gmail connector, if one is on."}
    if not has_password(box, cfg["address"]):
        return {"set": False, "summary": f"{cfg['address']} has no app password on this Mac; connect it again."}
    return {"set": True, "summary": f"Connected: the crew reads mail at {cfg['address']} directly, read-only."}


def _security() -> str:
    found = shutil.which("security")
    if sys.platform != "darwin" or not found:
        raise MailError("the app password is kept in the macOS Keychain, and this isn't macOS")
    return found


def password(box: Box, address: str) -> str:
    done = subprocess.run([_security(), "find-generic-password", "-s", box.service, "-a", address, "-w"],
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise MailError(f"no app password for {address} in the Keychain; run `{box.crew} mail setup`")
    return done.stdout.rstrip("\n")


DIALOG = ('text returned of (display dialog "Paste the app password for {address}.\\n\\nMake one in your Google '
          'account: Security, then App passwords. It is kept in this Mac\'s Keychain and nowhere else." '
          'default answer "" with hidden answer with title "{title}" '
          'buttons {{"Cancel", "Save"}} default button "Save")')


def ask_password(box: Box, address: str) -> str:
    """The owner types it into a macOS dialog; it comes back to this process alone. Google shows app passwords in
    groups of four, so spaces are dropped."""
    if sys.platform != "darwin" or not shutil.which("osascript"):
        raise MailError("setup asks for the app password in a macOS dialog, and this isn't macOS")
    script = DIALOG.format(address=address.replace("\\", "").replace('"', ""), title=f"{box.crew}: connect mail")
    done = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    secret = re.sub(r"\s+", "", done.stdout)
    if done.returncode != 0 or not secret:
        raise MailError("no app password given; nothing was changed")
    return secret


def from_stdin(text: str) -> tuple[str, str]:
    """(address, password) from the console's form, as JSON. Errors never repeat what was given."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise MailError("setup --stdin reads a JSON object with address and password") from None
    address = str((data or {}).get("address") or "").strip() if isinstance(data, dict) else ""
    secret = re.sub(r"\s+", "", str(data.get("password") or "")) if isinstance(data, dict) else ""
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        raise MailError("that doesn't look like an email address")
    if not secret:
        raise MailError("the app password is empty")
    return address, secret


def _arg(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def store_password(box: Box, address: str, secret: str) -> None:
    """Into the Keychain through `security -i`, which reads its command on stdin, so the password never appears
    in a process's arguments."""
    command = " ".join(["add-generic-password", "-U", "-s", _arg(box.service), "-a", _arg(address),
                        "-l", _arg(f"{box.crew} mail ({address})"), "-w", _arg(secret)])
    done = subprocess.run([_security(), "-i"], input=command + "\n", capture_output=True, text=True)
    if done.returncode != 0 or done.stderr.strip():
        raise MailError("the Keychain didn't store the password")


def forget(box: Box, address: str) -> bool:
    return subprocess.run([_security(), "delete-generic-password", "-s", box.service, "-a", address],
                          capture_output=True).returncode == 0


# ---- the mailbox

def connect(cfg: dict, secret: str, imap=imaplib.IMAP4_SSL):
    try:
        m = imap(cfg["host"], cfg["port"], ssl_context=ssl.create_default_context())
    except OSError as e:
        raise MailError(f"can't reach {cfg['host']}: {e}") from None
    try:
        m.login(cfg["address"], secret)
    except imaplib.IMAP4.error:
        raise MailError(f"{cfg['host']} refused the login for {cfg['address']}: check the app password, "
                        "and that 2-Step Verification is on") from None
    return m


def all_mail(m) -> str:
    """The folder holding every message (Gmail's All Mail, whatever its name in the account's language)."""
    _typ, rows = m.list()
    for row in rows or []:
        text = row.decode(errors="replace") if isinstance(row, bytes) else str(row)
        if "\\All" in text:
            name = re.search(r'"([^"]+)"\s*$|(\S+)\s*$', text)
            if name:
                return name.group(1) or name.group(2)
    return "INBOX"


def _quoted(query: str) -> str:
    return '"' + query.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _text(msg) -> str:
    plain = htm = ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() != "text" or part.get_filename():
            continue
        try:
            body = part.get_content()
        except (LookupError, ValueError, AssertionError):
            payload = part.get_payload(decode=True) or b""
            body = payload.decode("utf-8", errors="replace")
        if part.get_content_subtype() == "plain" and not plain:
            plain = body
        elif part.get_content_subtype() == "html" and not htm:
            htm = re.sub(r"(?is)<(script|style).*?</\1>|<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(plain or htm)).strip()


def _message(meta: bytes, raw: bytes) -> dict:
    found = {("msgid", "thrid", "date")[i]: g for m in FETCHED.finditer(meta)
                                for i, g in enumerate(m.groups()) if g}
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    when = found.get("date")
    try:
        day = datetime.strptime(when.decode(), "%d-%b-%Y %H:%M:%S %z").date().isoformat() if when else ""
    except ValueError:
        day = ""
    to = [a for _, a in email.utils.getaddresses([str(msg.get("To", "")), str(msg.get("Cc", ""))]) if a]
    return {"id": format(int(found["msgid"]), "x") if "msgid" in found else "",
            "thread": format(int(found["thrid"]), "x") if "thrid" in found else "",
            "date": day, "sender": str(msg.get("From", "")), "to": to, "subject": str(msg.get("Subject", "")),
            "snippet": _text(msg)[:SNIPPET]}


def search(m, query: str, limit: int = LIMIT) -> list[dict]:
    """The messages a Gmail search finds, newest `limit` of them, oldest first. Read-only."""
    typ, _ = m.select(f'"{all_mail(m)}"', readonly=True)
    if typ != "OK":
        raise MailError("couldn't open the mailbox read-only")
    typ, data = m.uid("SEARCH", "X-GM-RAW", _quoted(query))
    if typ != "OK":
        raise MailError(f"the search was refused: {query}")
    uids = (data[0] or b"").split()[-limit:]
    if not uids:
        return []
    typ, data = m.uid("FETCH", b",".join(uids).decode(), f"(X-GM-MSGID X-GM-THRID INTERNALDATE BODY.PEEK[]<0.{PEEK}>)")
    if typ != "OK":
        raise MailError("the messages couldn't be read")
    out = [_message(part[0], part[1]) for part in data or [] if isinstance(part, tuple) and len(part) == 2]
    return sorted(out, key=lambda r: r["date"])


def main(box: Box, argv: list | None = None, ws_of: Callable | None = None, extra: dict | None = None,
         prog: str | None = None) -> int:
    """`extra`: {command: (add_arguments(parser), run(m, ws, args) -> int)}, a crew's own commands over the mailbox."""
    extra = extra or {}
    ap = argparse.ArgumentParser(prog=prog or f"{box.crew} mail", description="Read the owner's mail over IMAP, read-only.")
    ap.add_argument("--ws", help="the workspace (default: found from the current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("setup")
    p.add_argument("--address")
    p.add_argument("--host", default=HOST)
    p.add_argument("--stdin", action="store_true", help="read the address and password as JSON from stdin")
    sub.add_parser("test")
    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=LIMIT)
    for name, (add_arguments, _) in extra.items():
        add_arguments(sub.add_parser(name))
    sub.add_parser("forget")
    sub.add_parser("status")
    sub.add_parser("disconnect")
    for sp in sub.choices.values():  # `--ws` after the command word too, as a flow writes it
        sp.add_argument("--ws", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    ws = (ws_of or (lambda w: Path(w or ".").expanduser().resolve()))(a.ws)
    m = None
    try:
        if a.cmd == "setup":
            if a.stdin:
                a.address, secret = from_stdin(sys.stdin.read())
            elif not a.address:
                raise MailError("setup needs --address, or --stdin")
            else:
                secret = ask_password(box, a.address)
            m = connect({"address": a.address, "host": a.host, "port": PORT}, secret)  # a wrong one is never kept
            store_password(box, a.address, secret)
            write_settings(box, ws, a.address, a.host)
            print(f"mail: {a.address} logs in; {box.settings.name} reads mail over IMAP from now on")
            return 0
        if a.cmd == "status":
            print(json.dumps(status(box, ws)))
            return 0
        if a.cmd == "disconnect":
            try:
                address = settings(box, ws)["address"]
            except MailError:
                print("mail: this workspace wasn't connected; nothing to do")
                return 0
            gone = forget(box, address)
            clear_settings(box, ws)
            print(f"mail: disconnected {address}; " + ("its password is gone from the Keychain. " if gone else "")
                  + "Revoke the app password in the Google account too, under Security, then App passwords.")
            return 0
        cfg = settings(box, ws)
        if a.cmd == "forget":
            print(f"mail: the password for {cfg['address']} " + ("is gone from the Keychain" if forget(box, cfg["address"])
                                                                   else "wasn't in the Keychain"))
            return 0
        m = connect(cfg, password(box, cfg["address"]))
        if a.cmd == "test":
            _typ, data = m.select(f'"{all_mail(m)}"', readonly=True)
            print(f"mail: {cfg['address']} logs in; {int((data or [b'0'])[0] or 0)} messages, read-only")
        elif a.cmd == "search":
            for r in search(m, a.query, a.limit):
                print(json.dumps(r, ensure_ascii=False))
        elif a.cmd in extra:
            return extra[a.cmd][1](m, ws, a) or 0
        return 0
    except (MailError, OSError, imaplib.IMAP4.error) as e:
        print(f"mail: {e}", file=sys.stderr)
        return 1
    finally:
        if m is not None:
            with contextlib.suppress(OSError, imaplib.IMAP4.error):
                m.logout()


def crew_main(argv: list[str], root: Path, prog: str | None = None) -> int:
    """`<crew> mail`: the mailbox, with the layout's `mail.commands` added, each naming a pair
    `(add_arguments(parser), run(m, ws, args) -> int)` (a crew's own words over its inbox)."""
    spec = rebuild.crew_spec(root, prog)
    box = Box(crew_name(Path(root)) or spec.crew, Path(spec.layout.paths.get("settings") or Box.settings))
    try:
        return main(box, argv, spec.root_of, rebuild.commands_of(spec.layout.data.get("mail")),
                    prog=f"{prog or spec.crew} mail")
    except MailError as e:
        raise SystemExit(f"mail: {e}") from None


if __name__ == "__main__":
    sys.exit("crewkit.mail runs through a crew: `<crew> mail ...`")
