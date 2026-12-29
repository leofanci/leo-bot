"""Process-crash regression for owner-side bot deletion."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import bot_store, bots, memory, paths
from dashboard import server
from dashboard.engines import config


class _TTY(io.StringIO):
    def isatty(self):
        return True


class _AtIndex(Exception):
    pass


class BotDeleteRecovery(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.root, self.run_dir = self.home / "data", self.home / "run"
        self.root.mkdir(mode=0o700)
        self.run_dir.mkdir(mode=0o700)
        (self.root / "projects" / "acme").mkdir(parents=True)
        bot_store.create("demo", {"name": "Demo"}, self.root)
        bot_store.create("profile-a", {"reports_to": "demo"}, self.root)
        bots.set_active("demo", True, self.root, "acme", {})
        config.set_choice("access", "ask", "acme/demo", self.root)
        fact = memory.memory_path("demo", "acme", self.root)
        fact.parent.mkdir(parents=True, exist_ok=True)
        fact.write_bytes(b"Demo fact\n")
        fact.chmod(0o640)
        fact.with_suffix(".md.bak").write_bytes(b"Old demo fact\n")

    def _state(self):
        return {p.relative_to(self.root): (p.read_bytes(), p.stat().st_mode)
                for p in self.root.rglob("*") if p.is_file() and p.suffix != ".lock"}

    def _child(self, program, code=0):
        child = subprocess.run([sys.executable, "-c", program], cwd=paths.CODE,
                               env={**os.environ, "LEOBOT_HOME": str(self.home)},
                               capture_output=True, text=True, timeout=10)
        self.assertEqual(child.returncode, code, child.stderr)

    def _crash_after_record(self):
        self._child("""
import os
from core import bot_store, paths
record = bot_store.record

def crash_after_record(*args):
    record(*args)
    os._exit(91)

bot_store.record = crash_after_record
bot_store.delete('demo', paths.DATA, record_owner=True)
""", 91)

    def _startup_to_index(self, inspect):
        def index(*args, **kwargs):
            inspect()
            raise _AtIndex

        with (mock.patch.object(sys, "stdout", _TTY()), mock.patch.object(sys, "stderr", _TTY()),
              mock.patch.object(sys, "argv", ["server.py"]),
              mock.patch.object(paths, "DATA", self.root), mock.patch.object(paths, "RUN", self.run_dir),
              mock.patch.object(paths, "ensure_dirs"), mock.patch.object(server, "ROOT", self.root),
              mock.patch.object(server, "restrict_new_files"), mock.patch.object(server.general, "apply_timezone"),
              mock.patch.object(server.chat_session, "sweep_stale_tmpdirs"),
              mock.patch.object(server, "acquire_pid_lock"), mock.patch.object(server, "release_pid_lock"),
              mock.patch.object(server.datadir, "prepare"), mock.patch.object(server.subprocess, "run", index)):
            with self.assertRaises(_AtIndex):
                server.main()

    def test_restart_restores_interrupted_delete_before_reindex(self):
        before = self._state()
        self._crash_after_record()
        self.assertNotIn("demo", bots.load_defs(data=self.root))
        self.assertNotEqual(self._state(), before)
        journal, = self.run_dir.iterdir()
        self.assertEqual(journal.stat().st_mode & 0o777, 0o600)

        self._startup_to_index(lambda: self.assertEqual(self._state(), before))
        self.assertEqual(list(self.run_dir.iterdir()), [])
        self._startup_to_index(lambda: self.assertEqual(self._state(), before))

    def test_restart_does_not_restore_over_replaced_data_directory(self):
        self._crash_after_record()
        self.root.rename(self.home / "data-old")
        self.root.mkdir()
        bot_store.create("demo", {"name": "Replacement"}, self.root)
        before = self._state()

        with self.assertRaisesRegex(ValueError, "data directory was replaced"):
            self._startup_to_index(lambda: self.fail("started without resolving the old journal"))
        self.assertEqual(self._state(), before)
        self.assertEqual(len(list(self.run_dir.iterdir())), 1)

    def test_recovery_resumes_after_process_exits_during_restore(self):
        before = self._state()
        self._crash_after_record()
        deleted = self._state()
        self._child("""
import os
from core import bot_store, paths
replace = os.replace

def crash_after_replace(src, dest):
    replace(src, dest)
    os._exit(92)

os.replace = crash_after_replace
bot_store.recover_deletions(paths.DATA)
""", 92)
        self.assertNotEqual(self._state(), deleted)
        self.assertNotEqual(self._state(), before)

        self._startup_to_index(lambda: self.assertEqual(self._state(), before))
        self.assertEqual(list(self.run_dir.iterdir()), [])

    def test_committed_delete_survives_restart(self):
        self._child("""
import os
from core import bot_store, paths
bot_store.delete('demo', paths.DATA, record_owner=True)
os._exit(93)
""", 93)
        deleted = self._state()
        self.assertNotIn("demo", bots.load_defs(data=self.root))
        self.assertEqual(list(self.run_dir.iterdir()), [])
        self._startup_to_index(lambda: self.assertEqual(self._state(), deleted))
