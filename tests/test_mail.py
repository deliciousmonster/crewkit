import email.message
import imaplib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from crewkit.workspace import mail


def raw(sender, subject, body, html=False, to="pat@example.com"):
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, to, subject
    if html:
        m.set_content("")
        m.add_alternative(f"<html><style>p{{x:1}}</style><body><p>{body}</p></body></html>", subtype="html")
        m.get_payload().pop(0)  # html alone
    else:
        m.set_content(body)
    return m.as_bytes()


MESSAGES = {
    b"7": (1001, 9001, "03-Dec-2026 10:00:00 -0700", raw("Acme Recruiting <no-reply@mail.acme.example>",
                                                         "Thank you for applying to Acme", "We received your application for Staff Engineer.")),
    b"9": (1002, 9002, "04-Dec-2026 09:30:00 -0700", raw('"Globex" <jobs@globex.example.com>', "Next steps with Globex",
                                                         "We'd like to schedule an interview &amp; chat", html=True)),
}


class FakeImap:
    """Gmail's IMAP as this module uses it: LIST with an \\All folder, EXAMINE, UID SEARCH X-GM-RAW, UID FETCH."""

    def __init__(self, host, port, ssl_context=None, password="right"):
        self.calls, self.readonly, self.password = [], None, password

    def login(self, user, secret):
        if secret != self.password:
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"']

    def select(self, name, readonly=False):
        self.calls.append(("select", name, readonly))
        self.readonly = readonly
        return "OK", [str(len(MESSAGES)).encode()]

    def uid(self, command, *args):
        self.calls.append((command, *args))
        if command == "SEARCH":
            return "OK", [b" ".join(MESSAGES)]
        out = []
        for u in args[0].encode().split(b","):
            msgid, thrid, when, body = MESSAGES[u]
            meta = (f'1 (X-GM-MSGID {msgid} X-GM-THRID {thrid} INTERNALDATE "{when}" UID {u.decode()} '
                    f'BODY[]<0> {{{len(body)}}}').encode()
            out += [(meta, body), b")"]
        return "OK", out

    def logout(self):
        pass


class Reading(unittest.TestCase):
    def setUp(self):
        self.m = FakeImap("h", 993)

    def test_search_opens_all_mail_read_only_and_never_marks_a_message_read(self):
        out = mail.search(self.m, 'from:mail.acme.example "Acme Data"')
        self.assertEqual(self.m.calls[0], ("select", '"[Gmail]/All Mail"', True))
        self.assertEqual(self.m.calls[1], ("SEARCH", "X-GM-RAW", '"from:mail.acme.example \\"Acme Data\\""'))
        self.assertIn("BODY.PEEK[]<0.", self.m.calls[2][2])
        self.assertNotIn("BODY[", self.m.calls[2][2])
        self.assertEqual([r["id"] for r in out], [format(1001, "x"), format(1002, "x")])

    def test_each_message_comes_out_in_the_shape_inbox_match_reads(self):
        first, second = mail.search(self.m, "x")
        self.assertEqual(first, {"id": "3e9", "thread": format(9001, "x"), "date": "2026-12-03",
                                 "sender": "Acme Recruiting <no-reply@mail.acme.example>", "to": ["pat@example.com"],
                                 "subject": "Thank you for applying to Acme",
                                 "snippet": "We received your application for Staff Engineer."})
        self.assertEqual(second["snippet"], "We'd like to schedule an interview & chat")  # html, styles dropped

    def test_a_search_that_finds_nothing_fetches_nothing(self):
        with mock.patch.object(FakeImap, "uid", side_effect=lambda *a: ("OK", [b""])) as uid:
            self.assertEqual(mail.search(self.m, "x"), [])
        self.assertEqual(uid.call_count, 1)

    def test_a_wrong_password_says_what_to_check(self):
        cfg = {"address": "pat@example.com", "host": "h", "port": 993}
        with self.assertRaises(mail.MailError) as e:
            mail.connect(cfg, "wrong", imap=FakeImap)
        self.assertIn("check the app password, and that 2-Step Verification is on", str(e.exception))


class Settings(unittest.TestCase):
    def setUp(self):
        self.box = mail.Box("democrew", Path("state/workspace.yaml"))
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.ws = Path(d.name)
        (self.ws / "state").mkdir()
        (self.ws / "state" / "workspace.yaml").write_text("# How this folder is kept.\nvcs:\n  kind: drive\n\n"
                                                          "# Inbox rules.\ninbox:\n  archive: [confirmation]\n")

    def test_setup_writes_the_account_and_no_secret_and_keeps_the_rest(self):
        mail.write_settings(self.box, self.ws, "pat@example.com")
        text = (self.ws / "state" / "workspace.yaml").read_text()
        self.assertTrue(text.startswith("# How this folder is kept.\nvcs:\n  kind: drive\n\n# Inbox rules.\ninbox:\n"))
        self.assertEqual(mail.settings(self.box, self.ws), {"address": "pat@example.com", "host": "imap.gmail.com", "port": 993})
        mail.write_settings(self.box, self.ws, "sam@example.com")
        self.assertEqual(yaml.safe_load((self.ws / "state" / "workspace.yaml").read_text())["mail"]["address"],
                         "sam@example.com")
        self.assertEqual(len(re.findall(r"(?m)^mail:", (self.ws / "state" / "workspace.yaml").read_text())), 1)
        self.assertNotIn("password", (self.ws / "state" / "workspace.yaml").read_text().lower().replace("app password", ""))

    def test_setup_fills_the_templates_empty_mail_key_in_place(self):
        path = self.ws / "state" / "workspace.yaml"
        path.write_text("inbox:\n  archive: [code]\n\n# How the crew reads mail.\nmail:\n\n# Voice.\nvoice_directive:\n")
        mail.write_settings(self.box, self.ws, "pat@example.com")
        self.assertEqual(path.read_text(), "inbox:\n  archive: [code]\n\n# How the crew reads mail.\nmail:\n  source: imap\n"
                         "  address: pat@example.com\n  host: imap.gmail.com\n  port: 993\n\n# Voice.\nvoice_directive:\n")

    def test_status_and_disconnect(self):
        path = self.ws / "state" / "workspace.yaml"
        before = path.read_text()
        with mock.patch.object(mail, "has_password", return_value=True):
            self.assertFalse(mail.status(self.box, self.ws)["set"])
            mail.write_settings(self.box, self.ws, "pat@example.com")
            self.assertEqual(mail.status(self.box, self.ws), {"set": True, "summary": "Connected: the crew reads mail at "
                                                    "pat@example.com directly, read-only."})
        with mock.patch.object(mail, "has_password", return_value=False):
            self.assertFalse(mail.status(self.box, self.ws)["set"])
        self.assertTrue(mail.clear_settings(self.box, self.ws))
        self.assertIsNone(yaml.safe_load(path.read_text())["mail"])
        self.assertEqual(yaml.safe_load(path.read_text())["inbox"], yaml.safe_load(before)["inbox"])
        self.assertFalse(mail.clear_settings(self.box, self.ws))
        mail.write_settings(self.box, self.ws, "sam@example.com")  # connects again in the same place
        self.assertEqual(len(re.findall(r"(?m)^mail:", path.read_text())), 1)

    def test_disconnect_forgets_the_password_and_says_to_revoke_it(self):
        import contextlib
        import io
        mail.write_settings(self.box, self.ws, "pat@example.com")
        out = io.StringIO()
        with mock.patch.object(mail, "forget", return_value=True) as forget, \
                contextlib.redirect_stdout(out):
            self.assertEqual(mail.main(self.box, ["--ws", str(self.ws), "disconnect"]), 0)
        forget.assert_called_once_with(self.box, "pat@example.com")
        self.assertIn("Revoke the app password", out.getvalue())
        with self.assertRaises(mail.MailError):
            mail.settings(self.box, self.ws)

    def test_a_workspace_without_mail_settings_says_how_to_set_up(self):
        with self.assertRaises(mail.MailError) as e:
            mail.settings(self.box, self.ws)
        self.assertIn("democrew mail setup", str(e.exception))

    def test_the_password_never_reaches_an_argument(self):
        calls = []

        def run(argv, **k):
            calls.append((argv, k.get("input")))
            return mock.Mock(returncode=0, stdout="abcd efgh ijkl mnop\n" if argv[0] == "osascript" else "", stderr="")

        with mock.patch.object(mail, "_security", return_value="/usr/bin/security"), \
                mock.patch.object(mail.shutil, "which", return_value="/usr/bin/osascript"), \
                mock.patch.object(mail.sys, "platform", "darwin"), mock.patch.object(mail.subprocess, "run", side_effect=run):
            secret = mail.ask_password(self.box, 'pat"@example.com')
            mail.store_password(self.box, "pat@example.com", secret)
        self.assertEqual(secret, "abcdefghijklmnop")
        self.assertIn("with hidden answer", calls[0][0][2])
        self.assertEqual(calls[1][0], ["/usr/bin/security", "-i"])
        self.assertIn('-w "abcdefghijklmnop"', calls[1][1])
        self.assertTrue(all(secret not in " ".join(argv) for argv, _ in calls))

    def test_the_keychain_item_and_the_dialog_name_the_crew(self):
        self.assertEqual(self.box.service, "democrew-mail")
        calls = []
        with mock.patch.object(mail.shutil, "which", return_value="/usr/bin/osascript"), \
                mock.patch.object(mail.sys, "platform", "darwin"), \
                mock.patch.object(mail.subprocess, "run", side_effect=lambda argv, **k: calls.append(argv) or
                                  mock.Mock(returncode=0, stdout="x", stderr="")):
            mail.ask_password(self.box, "pat@example.com")
        self.assertIn('with title "democrew: connect mail"', calls[0][2])

    def test_a_cancelled_dialog_changes_nothing(self):
        with mock.patch.object(mail.shutil, "which", return_value="/usr/bin/osascript"), \
                mock.patch.object(mail.sys, "platform", "darwin"), \
                mock.patch.object(mail.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="", stderr="")), \
                self.assertRaises(mail.MailError):
            mail.ask_password(self.box, "pat@example.com")

    def test_the_console_form_sets_up_from_stdin_and_the_output_never_holds_the_password(self):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        form = json.dumps({"address": " pat@example.com ", "password": "abcd efgh ijkl mnop"})
        with mock.patch.object(mail, "ask_password") as dialog, \
                mock.patch.object(mail, "connect", return_value=FakeImap("h", 993)) as connect, \
                mock.patch.object(mail, "store_password") as store, \
                mock.patch.object(mail.sys, "stdin", io.StringIO(form)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(mail.main(self.box, ["--ws", str(self.ws), "setup", "--stdin"]), 0)
        dialog.assert_not_called()
        self.assertEqual(connect.call_args.args[1], "abcdefghijklmnop")
        store.assert_called_once_with(self.box, "pat@example.com", "abcdefghijklmnop")
        self.assertEqual(mail.settings(self.box, self.ws)["address"], "pat@example.com")
        self.assertNotIn("abcd", out.getvalue() + err.getvalue())

    def test_a_bad_form_says_what_is_wrong_without_repeating_it(self):
        for form, why in (('{"address": "nope", "password": "s3cret"}', "doesn't look like an email address"),
                          ('{"address": "pat@example.com", "password": " "}', "the app password is empty"),
                          ("s3cret", "reads a JSON object")):
            with self.subTest(form=form), self.assertRaises(mail.MailError) as e:
                mail.from_stdin(form)
            self.assertIn(why, str(e.exception))
            self.assertNotIn("s3cret", str(e.exception))

    def test_setup_keeps_nothing_when_the_password_is_wrong(self):
        with mock.patch.object(mail, "ask_password", return_value="wrong"), \
                mock.patch.object(mail, "connect", side_effect=mail.MailError("refused")), \
                mock.patch.object(mail, "store_password") as store, \
                mock.patch("sys.stderr"):
            self.assertEqual(mail.main(self.box, ["--ws", str(self.ws), "setup", "--address", "pat@example.com"]), 1)
        store.assert_not_called()
        self.assertNotIn("mail:", (self.ws / "state" / "workspace.yaml").read_text())

if __name__ == "__main__":
    unittest.main()
