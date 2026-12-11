#!/usr/bin/env python3
"""leobot: start, stop and look after Leo Bot. Python standard library only."""
import argparse
import contextlib
import datetime
import fcntl
import hmac
import json
import os
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

from core import datadir, migrations, paths, service, version

DEFAULT_PORT = 8765
START_WAIT = 20
STOP_WAIT = 10


# ---------------------------------------------------------------- server state

def _pid_record() -> dict:
    try:
        rec = json.loads(paths.PID_FILE.read_text())
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def _lock_held() -> bool:
    """The server holds an exclusive flock on its pid file for its whole life."""
    try:
        fd = os.open(paths.PID_FILE, os.O_RDONLY)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def status_info() -> dict:
    running = _lock_held()
    rec = _pid_record() if running else {}
    return {"running": running, "pid": _int(rec.get("pid")), "port": _int(rec.get("port")),
            "version": version.current(), "home": str(paths.HOME), "data": str(paths.DATA),
            "installed": paths.is_installed()}


def _token() -> str:
    try:
        return paths.TOKEN_FILE.read_text().strip()
    except OSError:
        return ""


def _healthz(port):
    """The server's /healthz answer when the server on `port` proves it holds our token
    (HMAC over a fresh nonce), else None."""
    token = _token()
    if not token or not port:
        return None
    nonce = secrets.token_hex(8)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via HTTP(S)_PROXY
        with opener.open(f"http://127.0.0.1:{port}/healthz?nonce={nonce}", timeout=1) as r:
            body = json.loads(r.read().decode())
    except (OSError, ValueError):
        return None
    want = hmac.new(token.encode(), b"leobot-healthz:" + nonce.encode(), "sha256").hexdigest()
    if not isinstance(body, dict):
        return None
    try:  # bytes: a str compare raises on non-ASCII input
        ok = hmac.compare_digest(str(body.get("proof", "")).encode(), want.encode())
    except (TypeError, ValueError):
        return None
    return body if ok else None


def _proof_ok(port) -> bool:
    """True when the server on `port` proves it holds our token."""
    return _healthz(port) is not None


def _cmdline(pid) -> str:
    try:
        r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _wait_stopped(timeout) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not _lock_held():
            return True
        time.sleep(0.1)
    return not _lock_held()


def _url(port) -> str:
    return f"http://127.0.0.1:{port}"


def _login_url(port) -> str:
    token = _token()
    return f"{_url(port)}/?token={token}" if token else _url(port)


# ------------------------------------------------------------------- commands

def cmd_start(args) -> int:
    explicit = args.port is not None
    args.port = args.port or DEFAULT_PORT
    info = status_info()
    if info["running"]:
        print(f"Leo Bot is already running at {_url(info['port'] or args.port)}")
        return 0
    if not getattr(args, "own_lock", False):
        # An update, rollback, restore or data move stops the server and starts it again itself;
        # a server started in between would run during its backup or checkout.
        from core import updater
        if updater.is_updating():
            print(f"{updater.busy_text()}, so Leo Bot was not started: it starts again on its own "
                  f"when that finishes. See {paths.UPDATE_LOG}", file=sys.stderr)
            return 1
    paths.ensure_dirs()
    if service.installed():  # the service manager owns the server: never spawn a second one
        return _start_service(args, explicit)
    proc = _spawn(args.port)
    end = time.monotonic() + START_WAIT
    while time.monotonic() < end:
        if _proof_ok(args.port):
            print(f"Leo Bot is running at {_url(args.port)}")
            return 0
        if proc.poll() is not None:
            break
        time.sleep(0.25)
    if proc.poll() is None:
        proc.terminate()
    print(f"Leo Bot did not start. See {paths.SERVER_LOG}", file=sys.stderr)
    return 1


def _spawn(port):
    """Start a detached server on `port` (its own session, output to the server log)."""
    fd = os.open(paths.SERVER_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        log = os.fdopen(fd, "ab")
    except BaseException:
        os.close(fd)
        raise
    with log:
        return subprocess.Popen([sys.executable, str(paths.CODE / "dashboard" / "server.py"),
                                 "--port", str(port)],
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                cwd=str(paths.CODE), start_new_session=True, env=_child_env())


def _child_env() -> dict:
    """The environment for a server or indexer this command starts: the same home folder as
    this process, spelled out (absolute), whatever the shell's LEOBOT_HOME said."""
    return {**os.environ, "LEOBOT_HOME": str(paths.HOME)}


def _launch(port):
    """Start the server without waiting for it: through the service when one is installed
    (returns None), else as a detached child (returns the process)."""
    paths.ensure_dirs()
    if service.installed():
        service.start()
        return None
    return _spawn(port)


def _wait_ready(fallback_port):
    """Wait for the server to answer with proof; returns its port, or None."""
    end = time.monotonic() + START_WAIT
    while time.monotonic() < end:
        info = status_info()
        port = info["port"] or fallback_port
        if info["running"] and _proof_ok(port):
            return port
        time.sleep(0.25)
    return None


def _start_service(args, explicit=False) -> int:
    sp = service.port()
    if explicit and isinstance(sp, int) and sp != args.port:
        print(f"Note: the background service uses port {sp}, not {args.port}. "
              f"Change it with: leobot service install --port {args.port}", file=sys.stderr)
    try:
        service.start()
    except Exception as e:  # noqa: BLE001
        print(f"Could not start the background service ({e}). See {paths.SERVER_LOG}", file=sys.stderr)
        return 1
    port = _wait_ready(sp if isinstance(sp, int) else args.port)
    if port:
        print(f"Leo Bot is running at {_url(port)}")
        return 0
    print(f"Leo Bot did not start. See {paths.SERVER_LOG}", file=sys.stderr)
    return 1


def cmd_stop(args=None) -> int:
    info = status_info()
    if service.installed():  # a KeepAlive service would respawn a killed server at once
        try:
            service.stop()
        except Exception as e:  # noqa: BLE001
            print(f"Could not stop the background service ({e}).", file=sys.stderr)
            return 1
        if info["running"] and _wait_stopped(STOP_WAIT):
            paths.PID_FILE.unlink(missing_ok=True)
            until = ("`leobot start` or your next login" if service.kind() == "launchd"
                     else "`leobot start` or a reboot")
            print(f"Leo Bot stopped. It stays stopped until {until}.")
            return 0
        info = status_info()
    if not info["running"]:
        print("Leo Bot is not running.")
        return 0
    pid = info["pid"]
    if not pid:
        print("Leo Bot looks busy but its pid is unreadable. Not signalling anything.", file=sys.stderr)
        return 1
    if not (_proof_ok(info["port"]) or "dashboard/server.py" in _cmdline(pid)):
        print(f"Pid {pid} does not look like Leo Bot. Not signalling it.", file=sys.stderr)
        return 1
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except PermissionError:
        print(f"Not allowed to stop pid {pid}. Stop it as the user that started it.", file=sys.stderr)
        return 1
    if not _wait_stopped(STOP_WAIT):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            print(f"Not allowed to force-stop pid {pid}.", file=sys.stderr)
            return 1
        _wait_stopped(STOP_WAIT)
    if not _lock_held():
        paths.PID_FILE.unlink(missing_ok=True)
        print("Leo Bot stopped.")
        return 0
    print("Leo Bot did not stop.", file=sys.stderr)
    return 1


def _stop_if_running():
    """Stop the server if it runs. Returns the port it ran on, or None when it was not running."""
    info = status_info()
    if not info["running"]:
        return None
    if cmd_stop() != 0:
        raise SystemExit("Could not stop Leo Bot. Nothing was changed.")
    return info["port"] or DEFAULT_PORT


def _restart(port) -> None:
    """Start the server again after a data operation, which still holds the update lock."""
    if port:
        cmd_start(argparse.Namespace(port=port, own_lock=True))


def cmd_open(args=None) -> int:
    if not status_info()["running"]:
        rc = cmd_start(argparse.Namespace(port=None))
        if rc:
            return rc
    port = status_info()["port"] or DEFAULT_PORT
    if sys.platform == "darwin":
        app = Path.home() / "Applications" / "LeoBot.app"
        r = subprocess.run(["open", str(app)] if app.exists() else ["open", _login_url(port)])
        if r.returncode != 0:
            print("Could not open Leo Bot. Try: leobot status", file=sys.stderr)
            return 1
    elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):  # a Linux desktop
        import webbrowser
        url = _login_url(port)
        try:
            opened = webbrowser.open(url)
        except Exception:  # noqa: BLE001
            opened = False
        if not opened:
            print(url)
    else:  # no screen (a server): the link to open from a browser elsewhere
        print(_login_url(port))
    return 0


def _service_state() -> str:
    try:
        st = service.status()
    except Exception:  # noqa: BLE001
        return "unknown"
    if not st.get("installed"):
        return "not installed"
    return f"{'running' if st.get('running') else 'installed, stopped'} ({st.get('kind')})"


def cmd_status(args) -> int:
    info = status_info()
    info["service"] = _service_state()
    if args.json:
        print(json.dumps(info))
        return 0
    print(f"running: {'yes' if info['running'] else 'no'}")
    for k in ("pid", "port", "version", "installed", "home", "data", "service"):
        v = info.get(k)
        if v is not None:
            print(f"{k}: {('yes' if v else 'no') if isinstance(v, bool) else v}")
    return 0


def cmd_version(args=None) -> int:
    print(version.current())
    return 0


def _mode(p: Path):
    try:
        return p.stat().st_mode & 0o777
    except OSError:
        return None


def _port_free(port) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


def cmd_doctor(args) -> int:
    lines = []

    def ok(msg):
        lines.append(f"OK   {msg}")

    def fix(msg, cmd):
        lines.append(f"FIX  {msg}. Run: {cmd}")

    if sys.version_info >= (3, 10):
        ok(f"python {sys.version_info.major}.{sys.version_info.minor}")
    else:
        fix("python is older than 3.10", "install Python 3.10 or newer")
    for tool, how in (("git", "install git (Xcode command line tools on macOS)"),
                      ("claude", "install Claude Code and put `claude` on PATH")):
        (ok(f"{tool} on PATH") if shutil.which(tool) else fix(f"{tool} not found", how))
    for label, p in (("home folder", paths.HOME), ("data folder", paths.DATA)):
        m = _mode(p)
        if m is None:
            fix(f"{label} missing", "leobot start")
        elif m == 0o700:
            ok(f"{label} is private")
        else:
            fix(f"{label} is mode {m:o}, not 700", f"chmod 700 {p}")
    rec = migrations.read_marker(paths.DATA)
    if not rec:
        fix("data marker missing", "leobot start")
    else:
        schema = rec.get("schema")
        if type(schema) is int and schema == migrations.LATEST:
            ok(f"data schema {schema}")
        elif type(schema) is int and schema > migrations.LATEST:
            fix(f"data schema {schema} is newer than this app ({migrations.LATEST})",
                "leobot update" if paths.is_installed() else "git pull (this is a development checkout)")
        else:
            fix(f"data schema {schema} is older than {migrations.LATEST}", "leobot start")
    journal = datadir.read_journal(paths.DATA)
    if journal is not None:
        if journal.get("_bad"):
            fix(f"the note about an unfinished data move is damaged; its backup is "
                f"{journal.get('backup') or 'a legacy-*.tar.gz in ' + str(paths.BACKUPS)}",
                f"leobot backup --restore <that backup> --yes")
        elif datadir._same_folder(journal["source"], paths.CODE):
            fix("a data move did not finish", "leobot start")
        else:
            fix("a data move did not finish", f"leobot move-data --from {journal['source']}")
    else:
        ok("no unfinished data move")
    sources = [Path(args.source)] if getattr(args, "source", None) else [paths.CODE]
    legacy_home = Path.home() / "leo-bot"
    if not getattr(args, "source", None) and legacy_home.is_dir() and legacy_home.resolve() != paths.CODE.resolve():
        sources.append(legacy_home)
    for src in sources:
        found = datadir.legacy_items(src)
        q = shlex.quote(str(src))
        if not found:
            ok(f"no old data in {src}")
        elif all(i in datadir.DROPPED for i in found) or datadir.data_is_empty(paths.DATA):
            fix(f"old data found in {src} ({', '.join(found)})", f"leobot move-data --from {q}")
        else:  # both places hold data: the two ways out, each a command that ends the refusal
            lines.append(f"FIX  old data found in {src} ({', '.join(found)}), and {paths.DATA} has data "
                         f"too. Choose one. Keep the home folder and archive the old copy. Run: "
                         f"leobot move-data --from {q} --archive. Or use the old copy instead (the home "
                         f"folder is backed up first). Run: leobot move-data --from {q} --replace")
    dupes = _duplicate_ids()
    for problem in dupes:
        lines.append(f"FIX  {problem}. Give one of them a new id in its plan file, then: leobot start")
    if not dupes:
        ok("no duplicate ids")
    info = status_info()
    if info["running"]:
        ok(f"port {info['port']} is Leo Bot")
    elif _port_free(DEFAULT_PORT):
        ok(f"port {DEFAULT_PORT} is free")
    else:
        fix(f"port {DEFAULT_PORT} is used by something else", f"leobot start --port {DEFAULT_PORT + 1}")
    from core import updater
    cfg = updater.settings()
    latest = cfg.get("latest")
    if isinstance(latest, str) and updater.cached_available(cfg, version.current(),
                                                            lambda: updater._head(paths.CODE)):
        what = f"main {latest[:12]}" if cfg.get("channel") == "main" else f"version {latest}"
        fix(f"{what} is available (you have {version.current()})", "leobot update")
    else:
        ok(f"version {version.current()}")
    print("\n".join(lines))
    return 1 if any(l.startswith("FIX") for l in lines) else 0


def _duplicate_ids() -> list:
    """Composed ids shared by two things in the data folder (posts from the plan files; every
    other kind from the index, when there is one). Empty when clean."""
    from core.ids import find_duplicate_ids, find_duplicate_post_ids
    try:
        from dashboard import db
        own = paths.DATA / "database" / "data" / "os.db"  # only this data folder's own index
        if own.is_file() and Path(db.DB_PATH).resolve() == own.resolve():
            return find_duplicate_ids(paths.DATA, db.tree(), db.posts())
    except Exception:  # noqa: BLE001  an unreadable index: the plan files still say enough
        pass
    return [f"duplicate post id '{pid}' in: {', '.join(files)}"
            for pid, files in sorted(find_duplicate_post_ids(paths.DATA).items())]


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def _confirm(question, yes) -> bool:
    if yes:
        return True
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _tar_data(dest: Path) -> Path:
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with datadir.NoLinkTar.open(dest, "w:gz") as t:
            for child in sorted(paths.DATA.iterdir()):
                t.add(child, arcname=child.name)
        dest.chmod(0o600)
        datadir._fsync_path(dest, strict=True)
        datadir._fsync_path(dest.parent)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest


def _unsafe_member(m: tarfile.TarInfo):
    p = Path(m.name)
    if m.name.startswith("/") or p.is_absolute() or ".." in p.parts:
        return f"unsafe path {m.name!r}"
    if not (m.isfile() or m.isdir() or m.issym()):
        return f"unsupported entry {m.name!r}"
    return None


def _check_members(members) -> None:
    for m in members:
        bad = _unsafe_member(m)
        if bad:
            raise ValueError(bad)


def _ensure_dirs(dest: Path, parts) -> Path:
    """Create `parts` under dest one step at a time, refusing to go through any symbolic link."""
    cur = dest
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"{cur.relative_to(dest)} is a symbolic link; refusing to write through it")
        if not cur.exists():
            cur.mkdir(mode=0o700)
    real_dest = os.path.realpath(dest)
    if os.path.commonpath([real_dest, os.path.realpath(cur)]) != real_dest:
        raise ValueError("path leaves the data folder")
    return cur


def _safe_extract(archive: Path, dest: Path) -> None:
    """Extract directories, regular files and symbolic links only, never writing through a link.
    Links are created as they are and never followed, so a backup that links to a folder outside
    the data restores faithfully."""
    with tarfile.open(archive) as t:
        members = t.getmembers()
        _check_members(members)
        for m in members:
            parts = Path(m.name).parts
            if not parts:
                continue
            parent = _ensure_dirs(dest, parts[:-1])
            target = parent / parts[-1]
            if m.isdir():
                if target.is_symlink():
                    raise ValueError(f"{m.name} is a symbolic link; refusing to write through it")
                if not target.exists():
                    target.mkdir()
                os.chmod(target, (m.mode & 0o755) | 0o700)
            elif m.issym():
                if os.path.lexists(target):
                    raise ValueError(f"{m.name} appears twice")
                os.symlink(m.linkname, target)
            else:
                if os.path.lexists(target):
                    target.unlink()
                src = t.extractfile(m)
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                             (m.mode & 0o755) | 0o600)
                with os.fdopen(fd, "wb") as f:
                    shutil.copyfileobj(src, f)


def _empty_data() -> None:
    for p in paths.DATA.iterdir():
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        else:
            p.unlink()


class Busy(Exception):
    """A data operation did not start because an update or a server holds its lock."""


@contextlib.contextmanager
def _pid_lock():
    """Hold the exclusive flock every server holds on the pid file for its whole life, so no
    server can start meanwhile. Yields False when a server (or another command) has it."""
    paths.RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(paths.PID_FILE, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        os.ftruncate(fd, 0)  # no server runs: a pid left by a killed one must not be signalled
        yield True
    finally:
        os.close(fd)


@contextlib.contextmanager
def _data_operation(what: str, purpose: str):
    """Restore and move-data change the data folder under two locks: the update lock (so the
    app's watcher and the Settings button stand back), then, with the server stopped, the pid
    file lock (so nothing can start a server) for the whole operation. On the way out the pid
    lock goes first, the server starts again if it was running (unless the body set
    op["port"] to None), then the update lock goes. Raises Busy, with nothing changed, when an
    update runs or a server came back."""
    from core import updater
    with updater._update_lock(purpose) as mine:
        if not mine:
            raise Busy(f"{updater.busy_text()}, so {what} did not start. Nothing was changed. "
                       f"Try again when it has finished (see {paths.UPDATE_LOG}).")
        op = {"port": _stop_if_running()}
        try:
            with _pid_lock() as held:
                if not held:
                    raise Busy(f"Leo Bot started again, so {what} did not start. Nothing was changed. "
                               f"Stop it with `leobot stop`, then try again.")
                yield op
        finally:
            _restart(op["port"])


def cmd_backup(args) -> int:
    paths.ensure_dirs()
    if not args.restore:
        dest = _tar_data(paths.BACKUPS / f"manual-{_stamp()}.tar.gz")
        print(f"Backup saved: {dest}")
        return 0
    src = Path(args.restore)
    try:
        with tarfile.open(src) as t:
            _check_members(t.getmembers())
    except (OSError, tarfile.TarError, ValueError) as e:
        print(f"Cannot restore {src}: {e}. Nothing was changed.", file=sys.stderr)
        return 1
    if paths.DATA.is_symlink():
        print(f"{paths.DATA} is a symbolic link to {os.readlink(paths.DATA)}. Restore will not replace "
              f"a linked data folder. Restore by hand into the target. Nothing was changed.", file=sys.stderr)
        return 1
    if not _confirm(f"Replace your data with {src.name}? Current data is saved first.", args.yes):
        print("Cancelled.", file=sys.stderr)
        return 1
    try:
        with _data_operation("the restore", "restore") as op:
            try:
                snap = _replace_data(src, paths.BACKUPS / f"pre-restore-{_stamp()}.tar.gz")
            except RestoreFailed as e:
                print(str(e), file=sys.stderr)
                if not e.data_back:
                    op["port"] = None  # starting now would create an empty data folder
                    print("Leo Bot was not started.", file=sys.stderr)
                return 1
            notes = []
            try:
                _reindex()
            except Exception as e:  # noqa: BLE001
                notes.append(f"Re-index failed ({e}). Start Leo Bot to rebuild it.")
            print(f"Restored. Previous data saved: {snap}")
            for n in notes:
                print(n, file=sys.stderr)
            return 0
    except Busy as e:
        print(str(e), file=sys.stderr)
        return 1


class RestoreFailed(Exception):
    """A restore did not happen; the message says where the data is.

    `data_back` True: DATA is as it was. False: the old folder could not be put back, so DATA
    is gone and the old data sits in `aside`. Then nothing may start the server (it would
    create a fresh, empty data folder); the message carries the command that puts it back."""

    def __init__(self, msg, data_back=True, aside=None):
        super().__init__(msg)
        self.data_back = data_back
        self.aside = aside


def _put_back_command(aside: Path) -> str:
    """Shell command that moves the set-aside data folder back. Whatever is at DATA (a
    half-extracted folder) is moved out of the way, never deleted."""
    d = shlex.quote(str(paths.DATA))
    partial = shlex.quote(f"{paths.DATA}.partial-{_stamp()}")
    return f"{{ [ ! -e {d} ] || mv {d} {partial}; }} && mv {shlex.quote(str(aside))} {d}"


def _replace_data(src: Path, snap_path: Path) -> Path:
    """Replace DATA with the archive `src`. The server must be stopped. First saves DATA to
    `snap_path`, then moves DATA aside, extracts with _safe_extract and deletes the old folder;
    if the extraction fails the old folder is put back. Returns the snapshot path.
    Raises RestoreFailed with a message naming the snapshot. Its `data_back` is True when DATA
    is unchanged, False when the old folder could not be put back (it is then in `aside`, DATA
    is missing, and the server must not be started)."""
    if paths.DATA.is_symlink():
        raise RestoreFailed(f"{paths.DATA} is a symbolic link to {os.readlink(paths.DATA)}. Restore will "
                            f"not replace a linked data folder. Restore {src} by hand into the target. "
                            f"Nothing was replaced.")
    stamp = _stamp()
    snap = None
    kept = None
    try:
        real_data = paths.DATA.resolve()
        if real_data == src.resolve() or real_data in src.resolve().parents:
            kept = paths.BACKUPS / f"restore-source-{stamp}.tar.gz"  # the restore would delete it
            shutil.copy2(src, kept)
            src = kept
        try:
            snap = _tar_data(snap_path)
        except BaseException:
            if kept:
                kept.unlink(missing_ok=True)  # the copy was only for this restore
            raise
        aside = paths.HOME / f"data.pre-restore-{stamp}"
        os.rename(paths.DATA, aside)
    except Exception as e:
        raise RestoreFailed(f"Restore failed ({e}). Nothing was replaced."
                            + (f" Snapshot: {snap}" if snap else "")) from e
    try:
        paths.DATA.mkdir(mode=0o700)
        _safe_extract(src, paths.DATA)
        os.chmod(paths.DATA, 0o700)
    except BaseException as e:
        shutil.rmtree(paths.DATA, ignore_errors=True)
        data_back = True
        try:
            os.rename(aside, paths.DATA)
            back = "Your previous data is back."
        except OSError:
            data_back = False
            back = (f"Could not put it back: your data is in {aside} (and in {snap}). Do not start "
                    f"Leo Bot until it is back. Put it back with: {_put_back_command(aside)}")
        msg = (f"Restore failed ({e}). {back} Snapshot: {snap}"
               + (f" Restore source kept: {kept}" if kept else ""))
        if not isinstance(e, Exception):
            print(msg, file=sys.stderr)
            raise
        raise RestoreFailed(msg, data_back=data_back, aside=None if data_back else aside) from e
    try:
        shutil.rmtree(aside)
    except OSError as e:
        print(f"Could not delete {aside} ({e}); remove it by hand.", file=sys.stderr)
    if kept:
        kept.unlink(missing_ok=True)
    return snap


REINDEX_TIMEOUT = 600


def _reindex() -> None:
    """Rebuild the index from the data folder. Raises RuntimeError when index.py fails."""
    try:
        r = subprocess.run([sys.executable, str(paths.CODE / "index.py"), str(paths.DATA)],
                           capture_output=True, text=True, env=_child_env(), timeout=REINDEX_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(f"index.py did not run: {e}") from e
    if r.returncode != 0:
        lines = (r.stderr or r.stdout or "").strip().splitlines()
        raise RuntimeError(lines[-1] if lines else f"index.py exited with {r.returncode}")


def cmd_move_data(args) -> int:
    archive = getattr(args, "archive", False)
    try:
        with _data_operation("moving the data", "move-data"):
            if archive:
                res = datadir.archive_legacy(Path(args.source))
            else:
                res = datadir.move_legacy(Path(args.source), replace=args.replace)
            if res.refused:
                print(res.refused, file=sys.stderr)
                return 1
            if archive:
                if res.moved:
                    print(f"Archived and removed from {args.source}: {', '.join(res.moved)}")
                    print(f"Archive: {res.backup}")
                else:
                    print("Nothing to archive.")
                return 0
            if res.moved:
                print(f"Moved: {', '.join(res.moved)}")
                if res.backup:
                    print(f"Backup: {res.backup}")
            else:
                print("Nothing to move.")
            try:
                _reindex()
            except RuntimeError as e:
                print(f"Re-index failed ({e}). Start Leo Bot to rebuild it.", file=sys.stderr)
            return 0
    except Busy as e:
        print(str(e), file=sys.stderr)
        return 1


def _rm(p: Path) -> None:
    if p.is_symlink() or p.is_file():
        p.unlink(missing_ok=True)
    elif p.is_dir():
        shutil.rmtree(p)


_HOME_ENTRIES = {"app", "data", "run", "logs", "backups", "leobot.json", ".DS_Store"}


def _home_problem():
    """Why paths.HOME must not be deleted, or None."""
    h = paths.HOME.resolve()
    user = Path.home().resolve()
    code = paths.CODE.resolve()
    if h == Path(h.anchor) or h == user or h in user.parents:
        return f"{h} is or contains your own home folder"
    if (h == code or h in code.parents) and code != (h / "app").resolve():
        return f"{h} is or contains the Leo Bot code folder"
    if not any((h / n).exists() for n in ("data", "run", "leobot.json")):
        return f"{h} does not look like a Leo Bot home"
    extra = sorted(p.name for p in h.iterdir()
                   if p.name not in _HOME_ENTRIES and not p.name.startswith("data.pre-restore-"))
    if extra:
        return f"{h} holds other things ({', '.join(extra[:5])})"
    return None


def _is_checkout(p: Path) -> bool:
    try:
        if p.resolve() == paths.CODE.resolve():
            return True
        return (p / "dashboard" / "server.py").is_file() and (p / "leobot.py").is_file() and (p / ".git").exists()
    except OSError:
        return False


def _is_ours(link: Path) -> bool:
    """Our launcher: a symlink to leobot.py in the app/code folder, or a script naming leobot.py."""
    try:
        if link.is_symlink():
            tgt = link.resolve()
            return tgt.name == "leobot.py" and tgt.parent in (paths.CODE.resolve(), (paths.HOME / "app").resolve())
        return link.is_file() and "leobot.py" in link.read_text(errors="replace")
    except OSError:
        return False


def cmd_uninstall(args) -> int:
    home = paths.HOME.resolve()
    what = "the app, the command and the launcher" + (f" AND all your data in {home}" if args.data else " (data is kept)")
    if args.data:
        problem = _home_problem()
        if problem:
            print(f"Refusing to delete everything: {problem}.", file=sys.stderr)
            return 1
    if not _confirm(f"Uninstall Leo Bot: remove {what}?", args.yes):
        print("Cancelled.", file=sys.stderr)
        return 1
    user = Path.home().resolve()
    if home == user or home in user.parents:
        print(f"Refusing: {home} is or contains your own home folder.", file=sys.stderr)
        return 1
    try:  # before stopping, so the service cannot bring the server back
        service.uninstall()
    except Exception as e:  # noqa: BLE001
        print(f"Could not remove the background service ({e}). Continuing.", file=sys.stderr)
    _stop_if_running()
    link = Path.home() / ".local" / "bin" / "leobot"
    if _is_ours(link):
        _rm(link)
    app = paths.HOME / "app"
    if app.exists() or app.is_symlink():
        if _is_checkout(app):
            _rm(app)
        else:
            print(f"Left {app} alone: it does not look like a Leo Bot checkout.", file=sys.stderr)
    _rm(Path.home() / "Applications" / "LeoBot.app")
    if args.data:
        _rm(paths.HOME)
    print("Leo Bot uninstalled." + (f" Removed {home}." if args.data else f" Your data is still in {paths.DATA}."))
    return 0


def cmd_service(args) -> int:
    try:
        if args.action == "install":
            if not service.installed():
                _stop_if_running()  # a loose detached server would hold the pid lock
            print(service.install(port=args.port, server=args.server))
            if not _wait_ready(args.port):
                print(f"The service is installed but Leo Bot did not answer. See {paths.SERVER_LOG}",
                      file=sys.stderr)
                return 1
        elif args.action == "uninstall":
            service.uninstall()
            print("Background service removed.")
        else:
            st = service.status()
            print(f"installed: {'yes' if st['installed'] else 'no'}")
            print(f"running: {'yes' if st['running'] else 'no'}")
            if st.get("kind"):
                print(f"kind: {st['kind']}")
    except (RuntimeError, SystemExit) as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


def cmd_update(args) -> int:
    from core import updater
    if getattr(args, "auto_check", None):
        on = args.auto_check == "on"
        try:
            updater.save_settings({"auto_check": on})
        except OSError as e:
            print(f"Could not save the setting ({e}).", file=sys.stderr)
            return 1
        print("Leo Bot checks for updates once a day." if on
              else "Leo Bot no longer checks for updates on its own. Check by hand: leobot update --check")
        return 0
    if args.channel:
        reason = updater.refuse_reason(paths.CODE)  # a refused update must not switch the channel
        if reason:
            print(reason, file=sys.stderr)
            return 1
        try:
            updater.save_settings({"channel": args.channel})
        except OSError as e:
            print(f"Could not save the channel ({e}).", file=sys.stderr)
            return 1
    if args.rollback:
        return updater.rollback(args.yes)
    if args.check:
        if not paths.is_installed():
            print("This is a development checkout. Update it with git.", file=sys.stderr)
            return 1
        res = updater.check()
        if res["latest"] is None:
            print("Could not check for updates. Is the network up?", file=sys.stderr)
            return 1
        if res["available"]:
            notes = f" What's new: {res['notes_url']}" if res.get("notes_url") else ""
            print(f"Leo Bot {res['latest']} is available (you have {res['current']}). "
                  f"Run: leobot update.{notes}")
        else:
            print(f"Leo Bot is up to date ({res['current']}, {res['channel']}).")
        return 0
    return updater.apply(args.version, channel=args.channel, yes=args.yes)


def cmd_eval(args) -> int:
    """Behavior evals: the offline scorecard (free), --live on a real engine, or --compare (a
    workflow against a single bot, judged blind). Both of those spend."""
    cmd = [sys.executable, "-m", "evals"]
    if args.live and args.compare:
        print("Pick one: --live or --compare.", file=sys.stderr)
        return 2
    if args.cases_file and not args.compare:
        print("--cases-file goes with --compare.", file=sys.stderr)
        return 2
    if getattr(args, "rail_base", "off") != "off" and not (args.compare and args.rail):
        print("--rail-base goes with --compare --rail.", file=sys.stderr)
        return 2
    arms = [a for a in ("plan", "find", "auto", "best2", "xcheck", "revise", "criteria", "rail") if getattr(args, a, False)]
    if (arms or args.repeat != 1) and not args.compare:
        print(f"{', '.join('--' + a for a in arms) or '--repeat'} goes with --compare.", file=sys.stderr)
        return 2
    if args.compare and args.engine == "all":
        print("--compare runs on one engine: name it, or leave --engine out for your default.", file=sys.stderr)
        return 2
    if args.live or args.compare:
        cmd.append("--live" if args.live else "--compare")
        cmd += [f"--{a}" for a in arms]
        if getattr(args, "rail_base", "off") != "off":
            cmd += ["--rail-base", args.rail_base]
        if args.repeat != 1:
            cmd += ["--repeat", str(args.repeat)]
        if args.cases_file:
            cmd += ["--cases-file", str(Path(args.cases_file).resolve())]
        if args.engine:
            cmd += ["--engine", args.engine]
        for case in args.case or ():
            cmd += ["--case", case]
        if args.yes:
            cmd.append("--yes")
    elif args.engine or args.case or args.yes:
        print("--engine, --case and --yes go with --live or --compare.", file=sys.stderr)
        return 2
    return subprocess.call(cmd, cwd=str(paths.CODE))


def cmd_halt(args) -> int:
    """Stop everything (core/halt.py): works with the server up or down. The running server sees
    the flag within seconds and ends every bot run in flight; a stopped server starts stopped."""
    from core import action_log, halt
    was = halt.state(paths.DATA)
    halt.halt(paths.DATA, by="cli")
    if was is None:
        action_log.record(paths.DATA, "stop_everything", by="cli")
    print("Stopped: no bot runs and no job starts until `leobot resume` (or Resume in the top bar).")
    return 0


def cmd_resume(args) -> int:
    from core import action_log, halt
    if halt.halted(paths.DATA):
        halt.resume(paths.DATA)
        action_log.record(paths.DATA, "resume", by="cli")
        print("Resumed: bots and jobs run again.")
    else:
        print("Leo Bot is not stopped.")
    return 0


def cmd_actions(args) -> int:
    """The action log (core/action_log.py): the newest entries, or --verify the whole chain."""
    from core import action_log
    if args.verify:
        ok, n, where = action_log.verify(paths.DATA)
        print(f"{n} entries checked: " + ("the log is whole." if ok else f"BROKEN at {where}"))
        return 0 if ok else 1
    for row in action_log.entries(paths.DATA, limit=args.limit):
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row.get("ts") or 0))
        rest = {k: v for k, v in row.items() if k not in ("ts", "kind", "prev", "h")}
        print(when, row.get("kind"), json.dumps(rest, ensure_ascii=False)[:300])
    return 0


def cmd_rotate_token(args) -> int:
    """A new owner login token: every browser signed in with the old one is signed out. On a
    Mac the token is new on every start already; on a server it is kept until this runs."""
    if not args.yes:
        print("This signs out every browser logged in as the owner (Leo Bot restarts). "
              "Run again with --yes to go ahead.")
        return 1
    port = _stop_if_running()
    (paths.DATA / "team" / "owner-token").unlink(missing_ok=True)
    print("Owner token removed: a new one is made on the next start.")
    if port:
        return cmd_start(argparse.Namespace(port=port))
    return 0


# ----------------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="leobot", description="Start and look after Leo Bot.")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("open", help="start if needed, then open Leo Bot (default)")
    p = sub.add_parser("start", help="start the server")
    p.add_argument("--port", type=int, default=None)
    sub.add_parser("stop", help="stop the server")
    p = sub.add_parser("status", help="show server and folders")
    p.add_argument("--json", action="store_true")
    sub.add_parser("version", help="print the version")
    p = sub.add_parser("doctor", help="check the setup")
    p.add_argument("--from", dest="source", help="also look for old data in this folder")
    p = sub.add_parser("backup", help="back up or restore your data")
    p.add_argument("--restore", metavar="FILE")
    p.add_argument("--yes", action="store_true")
    p = sub.add_parser("move-data", help="move old data into the home folder")
    p.add_argument("--from", dest="source", required=True)
    how = p.add_mutually_exclusive_group()
    how.add_argument("--replace", action="store_true",
                     help="use the old data instead of the home folder's (backed up first)")
    how.add_argument("--archive", action="store_true",
                     help="keep the home folder's data; archive the old copy into backups, then remove it")
    p = sub.add_parser("uninstall", help="remove Leo Bot")
    p.add_argument("--data", action="store_true", help="also delete all your data")
    p.add_argument("--yes", action="store_true")
    p = sub.add_parser("service", help="run Leo Bot as a background service")
    p.add_argument("action", choices=("install", "uninstall", "status"))
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--server", action="store_true", help="server deployment mode (Linux)")
    p = sub.add_parser("update", help="update Leo Bot (backs up your data first)")
    p.add_argument("--check", action="store_true", help="only check whether an update is out")
    p.add_argument("--channel", choices=("stable", "main"), help="follow releases or main (remembered)")
    p.add_argument("--version", metavar="vX.Y.Z", help="move to this release")
    p.add_argument("--rollback", action="store_true", help="go back to the previous version")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.add_argument("--auto-check", choices=("on", "off"),
                   help="the daily check for a new release (on by default; asks origin only)")
    sub.add_parser("halt", help="stop everything: end every bot run now, start none until resume")
    sub.add_parser("resume", help="let bots and jobs run again after halt")
    p = sub.add_parser("actions", help="what bots did (the action log), newest last")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--verify", action="store_true", help="check that no entry was removed or changed")
    p = sub.add_parser("rotate-token", help="new owner login token: signs every owner browser out")
    p.add_argument("--yes", action="store_true")
    p = sub.add_parser("eval", help="check bot behavior: offline (free), or --live on a real engine")
    p.add_argument("--live", action="store_true", help="send the live cases to a real engine (spends)")
    p.add_argument("--engine", help="with --live: engine id, or all: every ready engine (default: your default engine)")
    p.add_argument("--case", action="append", help="with --live: run only this case (repeatable)")
    p.add_argument("--compare", action="store_true",
                   help="run a workflow and its maker bot alone on the same cases, judged blind (spends)")
    p.add_argument("--plan", action="store_true",
                   help="with --compare: also judge a plan the lead drafts against the single bot and the workflow")
    p.add_argument("--find", action="store_true",
                   help="with --compare: also judge the lead's read-only lookups against the lead alone")
    p.add_argument("--auto", action="store_true",
                   help="with --compare: also ask each lead case as you would, the lead picking its route")
    p.add_argument("--best2", action="store_true",
                   help="with --compare: also judge a second draft, the checker bot picking one, against the lead alone")
    p.add_argument("--xcheck", action="store_true",
                   help="with --compare: also judge the lead's draft checked on Codex against the lead alone")
    p.add_argument("--revise", action="store_true",
                   help="with --compare: also judge the lead revising its own draft once against the lead alone")
    p.add_argument("--criteria", action="store_true",
                   help="with --compare: also judge one answer asked with the judge's criteria in the message")
    p.add_argument("--rail", action="store_true",
                   help="with --compare: also judge the same answer asked with the answer rail on")
    p.add_argument("--rail-base", choices=("off", "list"), default="off",
                   help="with --compare --rail: what the other arms answer with (default: no answer rail)")
    p.add_argument("--repeat", type=int, default=1,
                   help="with --compare: run every case this many times, 1 to 3 (default 1)")
    p.add_argument("--cases-file", help="with --compare: a cases JSON of your own (default: the shipped ones)")
    p.add_argument("--yes", action="store_true", help="with --live or --compare: do not ask before spending")
    return ap


COMMANDS = {"open": cmd_open, "start": cmd_start, "stop": cmd_stop, "status": cmd_status,
            "version": cmd_version, "doctor": cmd_doctor, "backup": cmd_backup,
            "move-data": cmd_move_data, "uninstall": cmd_uninstall,
            "service": cmd_service, "update": cmd_update, "eval": cmd_eval,
            "rotate-token": cmd_rotate_token, "halt": cmd_halt, "resume": cmd_resume, "actions": cmd_actions}


def main(argv=None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    return COMMANDS[args.cmd or "open"](args)


if __name__ == "__main__":
    sys.exit(main())
