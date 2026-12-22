"""The helper app that reads the owner's browser address when macOS refuses Python: what the server
accepts from it, how often it runs, and (on a Mac with swiftc) the real helper on a made-up home."""
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from dashboard import browser_access as ba
from dashboard import browser_upstream as bu

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "LeoBot.app" / "Contents" / "Resources"
TOKEN = "t" * 43
CHROME, BRAVE = "Google/Chrome", "BraveSoftware/Brave-Browser"
TEXT = "9222\n/devtools/browser/abc-1"


def answer(port, nonce, body, token=TOKEN):
    """What the helper does, from Python: check the listener's proof, then answer `body`."""
    def run():
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
                seen.append(c.recv(200).decode().strip())
                c.sendall(f"{ba._mac(token, f'leobot-browser-reply:{port}:{nonce}:{body}')} {body}\n".encode())
        except OSError:
            pass  # the listener already has its answer
    seen = []
    threading.Thread(target=run, daemon=True).start()
    return seen


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.token = self.home / "auth-token"
        self.token.write_text(TOKEN + "\n")
        for p in (mock.patch.object(ba.paths, "TOKEN_FILE", self.token),
                  mock.patch.dict(ba._KNOWN, clear=True), mock.patch.dict(ba._REFUSED, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def port_file(self, folder=CHROME, text=TEXT):
        f = self.home / ba.SUPPORT / folder / "DevToolsActivePort"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        return f


class Ask(Base):
    def test_takes_an_answer_that_holds_the_token(self):
        body = json.dumps({CHROME: {"text": TEXT}})
        got = ba.ask("app", launch=lambda app, port, nonce: answer(port, nonce, body))
        self.assertEqual(got, {CHROME: {"text": TEXT}})

    def test_another_program_cannot_answer(self):
        body = json.dumps({CHROME: {"text": TEXT}})
        with mock.patch.object(ba, "ASK_SECONDS", 0.6):
            self.assertEqual(ba.ask("app", launch=lambda a, port, nonce: answer(port, nonce, body, token="x" * 43)), {})

    def test_a_false_answer_first_does_not_block_the_helper(self):
        body = json.dumps({CHROME: {"text": TEXT}})

        def launch(app, port, nonce):
            answer(port, nonce, body, token="x" * 43)
            answer(port, nonce, body)
        self.assertEqual(ba.ask("app", launch=launch), {CHROME: {"text": TEXT}})

    def test_the_listener_proves_itself_for_its_own_port(self):
        got = {}

        def launch(app, port, nonce):
            got.update(port=port, nonce=nonce, seen=answer(port, nonce, "{}"))
        ba.ask("app", launch=launch)
        self.assertEqual(got["seen"], [ba._mac(TOKEN, f"leobot-browser-ask:{got['port']}:{got['nonce']}")])

    def test_no_token_or_no_launch_gives_nothing(self):
        self.assertEqual(ba.ask("app", launch=mock.Mock(side_effect=subprocess.CalledProcessError(1, "open"))), {})
        self.token.unlink()
        launch = mock.Mock()
        self.assertEqual(ba.ask("app", launch=launch), {})
        launch.assert_not_called()


class Read(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(ba, "helper", return_value=Path("/helper.app"))
        p.start()
        self.addCleanup(p.stop)

    def test_runs_once_until_the_browser_writes_a_new_address(self):
        f = self.port_file()
        with mock.patch.object(ba, "ask", return_value={CHROME: {"text": TEXT}}) as ask:
            self.assertEqual(ba.read(f, home=self.home), TEXT)
            self.assertEqual(ba.read(f, home=self.home), TEXT)
            self.assertEqual(ask.call_count, 1)
            f.write_text(TEXT + "2")  # the browser started again
            ask.return_value = {CHROME: {"text": TEXT + "2"}}
            self.assertEqual(ba.read(f, home=self.home), TEXT + "2")
            self.assertEqual(ask.call_count, 2)

    def test_refused_is_a_permission_error_and_not_asked_at_once_again(self):
        f = self.port_file(BRAVE)
        with mock.patch.object(ba, "ask", return_value={BRAVE: {"refused": True}}) as ask:
            for _ in range(3):
                self.assertRaises(PermissionError, ba.read, f, self.home)
            self.assertEqual(ask.call_count, 1)

    def test_only_an_address_is_taken(self):
        f = self.port_file()
        for bad in ("9222", "9222\n/etc/passwd", TEXT + "\nmore", 7, None):
            ba._REFUSED.clear()
            with mock.patch.object(ba, "ask", return_value={CHROME: {"text": bad}}):
                self.assertRaises(PermissionError, ba.read, f, self.home)

    def test_a_closed_browser_is_off_and_not_blocked(self):
        with mock.patch.object(ba, "ask") as ask:
            self.assertRaises(FileNotFoundError, ba.read, self.home / ba.SUPPORT / CHROME / "DevToolsActivePort", self.home)
            ask.assert_not_called()

    def test_no_helper_is_refused(self):
        with mock.patch.object(ba, "helper", return_value=None):
            self.assertRaises(PermissionError, ba.read, self.port_file(), self.home)


class Lookup(unittest.TestCase):
    """browser_upstream uses the helper for the owner's real home only, after a refused read."""
    REFUSED = PermissionError(1, "Operation not permitted")

    def test_refused_read_goes_through_the_helper(self):
        with mock.patch.object(bu.Path, "read_text", side_effect=self.REFUSED), \
                mock.patch.object(bu.browser_access, "read", return_value=TEXT) as read, \
                mock.patch.object(bu.socket, "create_connection"), mock.patch.object(bu, "_debug_path", return_value=None):
            self.assertEqual(bu.find_chrome_debug_url(platform="darwin"),
                             "ws" + "://127.0.0.1:9222/devtools/browser/abc-1")
            self.assertFalse(bu.chrome_blocked(platform="darwin"))
            read.reset_mock()
            self.assertIsNone(bu.find_chrome_debug_url(home="/x", platform="darwin"))
            read.assert_not_called()

    def test_helper_refused_too_is_blocked(self):
        with mock.patch.object(bu.Path, "read_text", side_effect=self.REFUSED), \
                mock.patch.object(bu.browser_access, "read", side_effect=self.REFUSED):
            self.assertIsNone(bu.find_chrome_debug_url(platform="darwin"))
            self.assertTrue(bu.chrome_blocked(platform="darwin"))


class Helper(Base):
    def test_only_the_helper_built_for_this_home(self):
        app = self.home / ba.APP / "Contents"
        with mock.patch.object(ba.sys, "platform", "darwin"), mock.patch.object(ba.paths, "HOME", self.home / "lb"):
            self.assertIsNone(ba.helper(self.home))
            for d in ("MacOS", "Resources"):
                (app / d).mkdir(parents=True)
            (app / "MacOS" / "BrowserAccess").write_text("")
            self.assertIsNone(ba.helper(self.home))  # built for ~/.leobot
            (app / "Resources" / "leobot-home").write_text(f"{self.home / 'lb'}\n")
            self.assertEqual(ba.helper(self.home), self.home / ba.APP)
            with mock.patch.object(ba.sys, "platform", "linux"):
                self.assertIsNone(ba.helper(self.home))

    def test_steps_open_the_settings_page(self):
        run = mock.Mock(return_value=mock.Mock(returncode=0))
        with mock.patch.object(ba, "helper", return_value=Path("/helper.app")):
            self.assertTrue(ba.show_steps(run=run))
            self.assertEqual([c.args[0][1:] for c in run.call_args_list], [[ba.FILES_PANE]])
            run.reset_mock()
            self.assertTrue(ba.show_steps(full=True, run=run))
            self.assertEqual([c.args[0][1:] for c in run.call_args_list], [["-R", "/helper.app"], [ba.FULL_PANE]])
            self.assertFalse(ba.show_steps(run=mock.Mock(side_effect=OSError)))
        with mock.patch.object(ba, "helper", return_value=None):
            self.assertFalse(ba.show_steps(run=run))

    def test_the_helper_is_no_part_of_another_app(self):
        # macOS counts an app inside LeoBot.app as LeoBot: the permission would be the window's.
        self.assertEqual([p for p in ba.APP.parts if p.endswith(".app")], [ba.APP.name])

    def test_reads_the_same_folders_as_the_server(self):
        src = (RES / "browser-access.swift").read_text(encoding="utf-8")
        for rel in bu.CHROME_DIRS["darwin"]:
            self.assertIn(f'"{Path(rel).relative_to(ba.SUPPORT)}"', src)
        info = plistlib.loads((RES / "browser-access.plist").read_bytes())
        self.assertTrue(info["LSBackgroundOnly"])
        self.assertEqual(info["CFBundleName"] + ".app", ba.APP.name)


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "needs a Mac with swiftc")
class RealHelper(Base):
    """The compiled helper, run directly (no `open`, no real browser folder)."""

    def test_answers_its_own_server_and_nobody_else(self):
        exe = self.home / "BrowserAccess"
        r = subprocess.run(["swiftc", "-o", str(exe), str(RES / "browser-access.swift")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        (self.home / ".leobot" / "run").mkdir(parents=True)
        token = self.home / ".leobot" / "run" / "auth-token"
        token.write_text(TOKEN)
        token.chmod(0o600)
        self.port_file(CHROME, TEXT + "\n")
        self.port_file("Chromium", "9222\nnot an address\n")
        env = {**os.environ, "CFFIXED_USER_HOME": str(self.home)}  # what NSHomeDirectory answers
        codes = []

        def launch(app, port, nonce):
            threading.Thread(target=lambda: codes.append(subprocess.run(
                [str(exe), str(port), nonce], env=env, timeout=20).returncode), daemon=True).start()
        self.assertEqual(ba.ask("app", launch=launch), {CHROME: {"text": TEXT}})
        self.token.write_text("x" * 43)  # a listener without this home's token
        with mock.patch.object(ba, "ASK_SECONDS", 2):
            self.assertEqual(ba.ask("app", launch=launch), {})
        for _ in range(50):
            if len(codes) == 2:
                break
            threading.Event().wait(0.1)
        self.assertEqual(sorted(codes), [0, 5])


if __name__ == "__main__":
    unittest.main()
