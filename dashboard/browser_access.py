"""browser_access.py: DevToolsActivePort of the owner's browser, when macOS refuses this process.

macOS guards the folders of Chrome and Brave and gives access per app. Allowing Python would let
every script of that Python (and what the bots run) read them, so a small app of its own, "Leo Bot
Browser Access" (LeoBot.app/Contents/Resources/browser-access.swift), reads that one file and hands
it over. It is started through `open`, so macOS sees the app and not Python, and it sits next to
LeoBot.app: inside it, macOS would count it as LeoBot and the permission would be the window's.

The address stays in memory. Each side proves it holds this home's login token: the helper answers
nobody else, and nothing else can answer in its place. The file's own stamp (its folder is guarded,
its size and time are not) says when the browser wrote a new address, so the helper runs once per
browser start and not once per browser call.
"""
import hmac
import json
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from core import paths

APP = Path("Applications/Leo Bot Browser Access.app")
SUPPORT = Path("Library/Application Support")
ASK_SECONDS = 8  # from starting the helper to its answer
REFUSED_SECONDS = 3  # a refusal is asked again only after this
MAX_REPLY = 4096
FILES_PANE = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_FilesAndFolders"
FULL_PANE = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_AllFiles"
_TEXT = re.compile(r"[0-9]{1,5}\n/devtools/browser/[A-Za-z0-9-]+")

_LOCK = threading.Lock()
_KNOWN: dict = {}  # path: (stamp, text), as the helper read it
_REFUSED: dict = {}  # path: when the helper was refused or gave nothing


def helper(home=None):
    """The helper app of THIS Leo Bot home, or None: not on a Mac, not built, or built for another
    home (it would refuse this one's token)."""
    if sys.platform != "darwin":
        return None
    app = (Path.home() if home is None else Path(home)) / APP
    if not (app / "Contents/MacOS/BrowserAccess").is_file():
        return None
    try:
        built_for = Path((app / "Contents/Resources/leobot-home").read_text(encoding="utf-8").strip())
    except OSError:
        built_for = Path.home() / ".leobot"
    return app if built_for == paths.HOME else None


def _mac(token, text):
    return hmac.new(token.encode(), text.encode(), "sha256").hexdigest()


def _launch(app, port, nonce):
    # -n: its own run each time. -g: the owner's window stays in front.
    subprocess.run(["/usr/bin/open", "-g", "-n", str(app), "--args", str(port), nonce], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=ASK_SECONDS)


def _line(conn, deadline):
    data = b""
    while b"\n" not in data:
        conn.settimeout(max(0.05, deadline - time.monotonic()))
        got = conn.recv(1024)
        if not got or len(data) + len(got) > MAX_REPLY:
            return ""
        data += got
    return data.split(b"\n", 1)[0].decode("utf-8", "replace")


def ask(app, launch=_launch):
    """{browser folder: {"text": ...} or {"refused": True}} from the helper, {} when it gives none."""
    try:
        token = paths.TOKEN_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return {}
    if not token:
        return {}
    nonce, deadline = secrets.token_hex(16), time.monotonic() + ASK_SECONDS
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(4)
        port = srv.getsockname()[1]
        try:
            launch(app, port, nonce)
            while time.monotonic() < deadline:
                srv.settimeout(max(0.05, deadline - time.monotonic()))
                conn, _ = srv.accept()
                with conn:
                    try:
                        conn.settimeout(1)
                        conn.sendall((_mac(token, f"leobot-browser-ask:{port}:{nonce}") + "\n").encode())
                        proof, _, body = _line(conn, deadline).partition(" ")
                    except OSError:
                        continue
                    if hmac.compare_digest(proof.encode(), _mac(token, f"leobot-browser-reply:{port}:{nonce}:{body}").encode()):
                        found = json.loads(body)
                        return found if isinstance(found, dict) else {}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return {}


def _stamp(path):
    st = path.stat()
    return st.st_ino, st.st_mtime_ns, st.st_size


def read(path, home=None):
    """The text of a DevToolsActivePort this process may not read. Raises PermissionError when the
    helper may not either, or there is no helper; any other OSError as a plain read would."""
    path = Path(path)
    refused = PermissionError(1, "Operation not permitted")
    app = helper(home)
    if app is None:
        raise refused
    with _LOCK:
        stamp = _stamp(path)
        known = _KNOWN.get(path)
        if known and known[0] == stamp:
            return known[1]
        if time.monotonic() - _REFUSED.get(path, float("-inf")) < REFUSED_SECONDS:
            raise refused
        got = ask(app).get(str(path.parent.relative_to((Path.home() if home is None else Path(home)) / SUPPORT)))
        text = got.get("text") if isinstance(got, dict) else None
        if not isinstance(text, str) or not _TEXT.fullmatch(text):
            _REFUSED[path] = time.monotonic()
            raise refused
        _REFUSED.pop(path, None)
        _KNOWN[path] = (stamp, text)
        return text


def show_steps(full=False, run=subprocess.run):
    """Open System Settings where the owner can allow the helper; True when it opened. Nothing here
    can turn it on. Files & Folders lists the helper once it was refused, so there is nothing to
    drag. `full`: the way round when it is not listed, Full Disk Access with the app shown in
    Finder to drag there (Finder first: Settings then ends up in front)."""
    app = helper()
    if app is None:
        return False
    steps = [["/usr/bin/open", "-R", str(app)], ["/usr/bin/open", FULL_PANE]] if full else [["/usr/bin/open", FILES_PANE]]
    for args in steps:
        try:
            if run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=10).returncode != 0:
                return False
        except (OSError, subprocess.SubprocessError):
            return False
    return True
