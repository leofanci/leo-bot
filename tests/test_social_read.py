import contextlib
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dashboard.fileops as fileops
import dashboard.osctl as osctl

FAKE_ROUTER = """#!/usr/bin/env python3
import json, sys
open(sys.argv[0] + ".argv", "w").write(json.dumps(sys.argv[1:]))
print(json.dumps({"ok": False, "platform": sys.argv[2], "action": sys.argv[3], "served_by": None,
                  "cached": False, "items": [], "coverage": [{"path": "demo", "state": "blocked"}],
                  "note": "demo blocked"}))
sys.exit(2)
"""


def run_cli(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = osctl.main(argv)
    return code, json.loads(buf.getvalue().strip().splitlines()[-1])


class Last30daysLookupTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.backends = self.home / ".agents/backends/last30days/scripts/last30days.py"
        self.skills = self.home / ".agents/skills/last30days/scripts/last30days.py"

    def _touch(self, p):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# stub\n")

    def test_lookup_prefers_env(self):
        env_script = self.home / "custom.py"
        self._touch(env_script)
        self._touch(self.backends)
        with mock.patch.dict(os.environ, {"LEOBOT_LAST30DAYS": str(env_script)}), \
                mock.patch.object(Path, "home", lambda: self.home):
            self.assertEqual(fileops.last30days_script(), env_script)

    def test_lookup_backends_then_skills(self):
        with mock.patch.dict(os.environ, {"LEOBOT_LAST30DAYS": ""}), \
                mock.patch.object(Path, "home", lambda: self.home):
            self.assertIsNone(fileops.last30days_script())
            self._touch(self.skills)
            self.assertEqual(fileops.last30days_script(), self.skills)
            self._touch(self.backends)
            self.assertEqual(fileops.last30days_script(), self.backends)


class SocialReadTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.router = self.dir / "social"
        self.router.write_text(FAKE_ROUTER)
        self.router.chmod(self.router.stat().st_mode | stat.S_IXUSR)
        self.env = mock.patch.dict(os.environ, {"SOCIAL_ROUTER": str(self.router)})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def argv(self):
        return json.loads(Path(str(self.router) + ".argv").read_text())

    def test_social_read_not_installed(self):
        with mock.patch.dict(os.environ, {"SOCIAL_ROUTER": str(self.dir / "missing")}):
            with self.assertRaises(fileops.ActionError) as cm:
                fileops.social_read("reddit", "search", q="demo")
        self.assertIn("social router not installed", str(cm.exception))

    def test_social_read_always_caller_bot(self):
        out = fileops.social_read("reddit", "search", q="demo topic", limit=5)
        argv = self.argv()
        self.assertEqual(argv[:3], ["read", "reddit", "search"])
        self.assertEqual(argv[argv.index("--caller") + 1], "bot")
        self.assertIn("--q=demo topic", argv)
        self.assertIn("--limit=5", argv)
        self.assertFalse(out["ok"])
        self.assertEqual(out["coverage"][0]["state"], "blocked")

    def test_values_after_flags(self):
        fileops.social_read("web", "read", url="--path=agentreach-login")
        argv = self.argv()
        self.assertIn("--url=--path=agentreach-login", argv)
        self.assertNotIn("--path", argv)

    def test_bad_platform_or_action_refused(self):
        for plat, act in (("--path", "search"), ("reddit", "--fresh"), ("Reddit;rm", "search")):
            with self.assertRaises(fileops.ActionError):
                fileops.social_read(plat, act, q="x")

    def test_needs_a_target(self):
        with self.assertRaises(fileops.ActionError):
            fileops.social_read("reddit", "search")

    def test_osctl_social_read_command(self):
        code, out = run_cli(["social-read", "youtube", "comments", "--id", "demo-video"])
        # the command ran (exit 0); the router's own ok: false (every path blocked) reaches the bot
        self.assertEqual(code, 0)
        self.assertFalse(out["ok"])
        self.assertEqual(out["platform"], "youtube")
        self.assertEqual(out["coverage"][0]["state"], "blocked")
        self.assertIn("--id=demo-video", self.argv())

    def test_social_read_blocked_in_shared_threads(self):
        self.assertIn("social-read", osctl._SHARED_BLOCKED)
        self.assertNotIn("social-read", osctl._SHARED_ALLOWED)

    def test_social_read_is_network_cmd(self):
        self.assertIn("social-read", osctl._NETWORK_CMDS)
        self.assertIn("social-read", osctl._READ_ONLY_CMDS)


if __name__ == "__main__":
    unittest.main()
