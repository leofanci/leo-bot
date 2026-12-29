"""Regression tests for bot deletion and workspace skill Undo."""
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from core import approvals, bot_store, bots, browser, integrations, jobs, memory, rooms, team_changes
from dashboard import server
from dashboard.engines import config


class DeletionAudit(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "projects" / "acme").mkdir(parents=True)

    def skill(self, card, members):
        change = team_changes.parse(
            f"TEAM: Demo\n1. skill: demo-check | members: {members} | instructions: Check demo."
        )
        result = team_changes.apply(change, bots.ROOT_BOT, "acme", self.root,
                                    False, lambda _: "ask", card=card)
        self.assertIsInstance(result, list, result)

    def test_undo_cannot_restore_deleted_skill_member_to_replacement(self):
        bot_store.create("demo", {"name": "Demo"}, self.root)
        bots.set_active("demo", True, self.root, "acme", {})
        self.skill("assign", "demo, cos")
        self.skill("remove", "cos")

        bot_store.delete("demo", self.root, ["acme"])
        bot_store.create("demo", {"name": "Replacement"}, self.root)
        bots.set_active("demo", True, self.root, "acme", {})
        refusal = team_changes.undo("remove", self.root)

        skill = bots.private_skills("acme", self.root)["demo-check"]
        self.assertEqual(skill["members"], ["cos"])
        self.assertIsNotNone(refusal)
        self.assertIn("Cannot undo", refusal)
        self.assertNotIn("undone", bot_store.history(self.root)[-1])

        self.skill("new-assign", "demo, cos")
        self.assertIsNone(team_changes.undo("new-assign", self.root))
        self.assertEqual(bots.private_skills("acme", self.root)["demo-check"]["members"], ["cos"])

    def deletion_fixture(self):
        bot_store.create("demo", {"name": "Demo", "body": "Check demo."}, self.root)
        bot_store.create("profile-a", {"reports_to": "demo"}, self.root)
        bots.set_active("demo", True, self.root, bots.HQ)
        bots.set_active("demo", True, self.root, "acme", {})
        bots.set_lead("demo", self.root, "acme", {})
        self.skill("assign", "demo")
        bots.set_active("cos", False, self.root, "acme", {})
        rooms._save_topics("acme", self.root, [{"name": "demo", "members": ["demo"], "lead": "demo"}])
        bots.set_instructions("acme/demo", "Check demo.", self.root)
        config.set_choice("access", "ask", "acme/demo", self.root)
        for project, shared in [(None, False), ("acme", False), ("acme", True)]:
            path = memory.memory_path("demo", project, self.root, shared=shared)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("- 2026-01-01 [fact] Demo fact.\n", encoding="utf-8")

    def state(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                if p.is_file() and p.suffix != ".lock"}

    def test_late_delete_failure_preserves_prior_state(self):
        self.deletion_fixture()
        before = self.state()
        profile = bot_store._file(self.root, "demo")
        unlink = Path.unlink

        def fail_profile_unlink(path, *args, **kwargs):
            if path == profile:
                raise OSError("demo profile failure")
            return unlink(path, *args, **kwargs)

        for patch, message in [
            (mock.patch.object(config, "save", side_effect=OSError("demo settings failure")),
             "demo settings failure"),
            (mock.patch.object(Path, "unlink", fail_profile_unlink), "demo profile failure"),
        ]:
            with self.subTest(message=message):
                with patch, self.assertRaisesRegex(OSError, message):
                    bot_store.delete("demo", self.root, ["acme"])
                self.assertEqual(self.state(), before)

    def test_unreadable_assignments_abort_deletion(self):
        self.deletion_fixture()
        before = self.state()
        read_text = Path.read_text
        for filename in ("rooms.json", "state.json", "bot_instructions.json", "engines.json"):
            def fail_read(path, *args, **kwargs):
                if path.name == filename:
                    raise OSError("demo read failure")
                return read_text(path, *args, **kwargs)

            with self.subTest(filename=filename), mock.patch.object(Path, "read_text", fail_read):
                with self.assertRaisesRegex(OSError, "demo read failure"):
                    bot_store.delete("demo", self.root)
                self.assertEqual(self.state(), before)

    def test_owner_delete_cleans_existing_project_missing_from_index(self):
        self.deletion_fixture()
        with mock.patch.object(server, "ROOT", self.root), mock.patch.object(server.db, "tree", return_value=[]):
            server._bots_owner_write("/api/bots/demo/delete", {})

        self.assertFalse(memory.memory_path("demo", "acme", self.root).exists())
        self.assertFalse(memory.memory_path("demo", "acme", self.root, shared=True).exists())
        self.assertEqual(bots.private_skills("acme", self.root)["demo-check"]["members"], [])
        self.assertEqual(rooms._load_topics("acme", self.root)[0]["members"], [])
        bot_store.create("demo", {"name": "Replacement"}, self.root)
        self.assertFalse(bots.team(self.root, "acme", {}).get("demo").active)

    def test_delete_refuses_linked_project_without_touching_its_target(self):
        bot_store.create("demo", {"name": "Demo"}, self.root)
        with tempfile.TemporaryDirectory() as other:
            folder = Path(other) / "team"
            folder.mkdir()
            memory_file = folder / "demo.md"
            memory_file.write_text("Other fact", encoding="utf-8")
            (self.root / "projects" / "demo").symlink_to(other, target_is_directory=True)

            with self.assertRaisesRegex(ValueError, "linked folder"):
                bot_store.delete("demo", self.root)

            self.assertEqual(memory_file.read_text(encoding="utf-8"), "Other fact")
        self.assertIn("demo", bots.load_defs(data=self.root))

    def test_waiting_remember_cannot_write_to_replacement_bot(self):
        bot_store.create("demo", {"name": "Demo"}, self.root)
        waiting, resume = threading.Event(), threading.Event()
        locked = memory.locked
        owner = threading.current_thread()

        @contextmanager
        def delayed(path):
            if threading.current_thread() is not owner:
                waiting.set()
                if not resume.wait(5):
                    raise TimeoutError("memory write was not resumed")
            with locked(path):
                yield

        with (mock.patch.object(bots, "ROOT", self.root), mock.patch.object(memory, "locked", delayed),
              ThreadPoolExecutor(max_workers=1) as pool):
            pending = pool.submit(memory.remember, "demo", "Old fact", "acme", self.root)
            try:
                self.assertTrue(waiting.wait(5))
                bot_store.delete("demo", self.root)
                bot_store.create("demo", {"name": "Replacement"}, self.root)
            finally:
                resume.set()
            with self.assertRaises(ValueError):
                pending.result(timeout=5)

        self.assertFalse(memory.memory_path("demo", "acme", self.root).exists())
        memory.remember("demo", "New fact", "acme", self.root)
        self.assertEqual([e.text for e in memory.entries("demo", "acme", self.root)], ["New fact"])

    def test_delete_removes_consolidation_backup_for_only_deleted_bot(self):
        self.deletion_fixture()
        folder = memory.memory_path("demo", "acme", self.root).parent
        backup, unrelated = folder / "demo.md.bak", folder / "profile-a.md.bak"
        backup.write_text("Old fact", encoding="utf-8")
        unrelated.write_text("Other fact", encoding="utf-8")

        bot_store.delete("demo", self.root)

        self.assertFalse(backup.exists())
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "Other fact")

    def add_bot_access_and_job(self, bot):
        integrations.note_known([{"id": "ca_demo1", "toolkit": "gmail", "label": "Demo"}], self.root)
        for ws in (bots.HQ, "acme"):
            integrations.set_access(ws, bot, "ca_demo1", "act", self.root)
            browser.set_bot(ws, bot, "act", "bot", self.root)
        return jobs.create(self.root, ws="acme", bot=bot, skill="demo-check", name="Demo",
                           message="Check demo.", schedule="daily 09:00", cap=None)

    def test_delete_revokes_access_and_jobs_without_affecting_other_bots(self):
        self.deletion_fixture()
        old = self.add_bot_access_and_job("demo")
        keep = self.add_bot_access_and_job("profile-a")
        browser.set_site("example.com", "bot", 10, self.root)
        with mock.patch.object(server, "ROOT", self.root), mock.patch.object(server.db, "tree", return_value=[]):
            server._bots_owner_write("/api/bots/demo/delete", {})
        bot_store.create("demo", {"name": "Replacement"}, self.root)

        for ws in (bots.HQ, "acme"):
            self.assertEqual(integrations.access(ws, "demo", self.root), {})
            self.assertEqual(browser.bot_setting(ws, "demo", self.root)["level"], "off")
            self.assertEqual(integrations.access(ws, "profile-a", self.root), {"ca_demo1": "act"})
            self.assertEqual(browser.bot_setting(ws, "profile-a", self.root)["level"], "act")
        self.assertIsNone(jobs.get(self.root, old["id"]))
        self.assertEqual(jobs.get(self.root, keep["id"]), keep)
        self.assertIn("example.com", browser.sites(self.root))

    def test_delete_revokes_app_access_stored_before_it_was_per_account(self):
        self.deletion_fixture()
        integrations._path(self.root).write_text(json.dumps({
            "known": {"ca_demo1": {"toolkit": "gmail", "label": "Demo"}},
            "accounts": {"acme": {"gmail": ["ca_demo1"]}},
            "grants": {"acme": {"demo": {"gmail": "act"}, "profile-a": {"gmail": "read"}}}}), encoding="utf-8")
        self.assertEqual(integrations.access("acme", "demo", self.root), {"ca_demo1": "act"})

        bot_store.delete("demo", self.root)

        self.assertEqual(integrations.access("acme", "demo", self.root), {})
        self.assertEqual(integrations.access("acme", "profile-a", self.root), {"ca_demo1": "read"})

    def test_delete_revokes_pending_jobs_and_receipt_that_can_restore_job(self):
        self.deletion_fixture()
        old = self.add_bot_access_and_job("demo")
        pending = approvals.add_job(self.root, ws="acme", room="acme/dm-cos", chat="demo", bot="cos",
                                    job={"op": "create", "fields": {"bot": "demo", "name": "Demo"}},
                                    summary="Check demo.", preview={})
        receipt = approvals.add_job_receipt(self.root, ws="acme", room="acme/dm-cos", chat="demo",
                                            bot="cos", job_id=old["id"], summary="Demo", result="Deleted",
                                            undo={"op": "restore", "job": old})
        jobs.delete(self.root, old["id"])
        untouched = approvals.add(self.root, ws="acme", room="acme/dm-cos", chat="acme", bot="cos",
                                  summary="Check demo.")

        bot_store.delete("demo", self.root)

        self.assertEqual(approvals.get(pending["id"], self.root)["status"], "rejected")
        self.assertFalse(approvals.get(receipt["id"], self.root).get("undo"))
        self.assertNotIn(receipt["id"], [r["id"] for r in approvals.receipts(self.root)])
        self.assertEqual(approvals.get(untouched["id"], self.root), untouched)

    def test_invalid_skill_catalog_aborts_delete_without_state_loss(self):
        self.deletion_fixture()
        (bots.ws_dir("acme", self.root) / "skills.json").write_text("[]", encoding="utf-8")
        before = self.state()

        with self.assertRaisesRegex(ValueError, "invalid workspace skills"):
            bot_store.delete("demo", self.root, ["acme"])

        self.assertEqual(self.state(), before)

    def test_owner_delete_rolls_back_if_history_write_fails(self):
        self.deletion_fixture()
        self.add_bot_access_and_job("demo")
        before = self.state()
        with (mock.patch.object(server, "ROOT", self.root),
              mock.patch.object(server.db, "tree", return_value=[]),
              mock.patch.object(server, "_workspaces", return_value=[{"id": "acme"}]),
              mock.patch.object(bot_store, "record", side_effect=OSError("demo history failure")),
              self.assertRaisesRegex(OSError, "demo history failure")):
            server._bots_owner_write("/api/bots/demo/delete", {})

        self.assertEqual(self.state(), before)

    def test_undo_create_rolls_back_if_history_write_fails(self):
        change = team_changes.parse("TEAM: Demo\n1. create: demo | name: Demo")
        result = team_changes.apply(change, bots.ROOT_BOT, "acme", self.root,
                                    False, lambda _: "ask", card="create")
        self.assertIsInstance(result, list, result)
        self.skill("assign", "demo")
        before = self.state()
        with mock.patch.object(bot_store, "mark_undone", side_effect=OSError("demo history failure")):
            result = team_changes.undo("create", self.root)

        self.assertIsInstance(result, str)
        self.assertIn("Not undone", result)
        self.assertEqual(self.state(), before)

    def test_undo_create_refuses_bot_with_grants_or_jobs(self):
        change = team_changes.parse("TEAM: Demo\n1. create: demo | name: Demo")
        result = team_changes.apply(change, bots.ROOT_BOT, "acme", self.root,
                                    False, lambda _: "ask", card="create")
        self.assertIsInstance(result, list, result)
        self.add_bot_access_and_job("demo")
        before = self.state()

        result = team_changes.undo("create", self.root)

        self.assertIn("Delete it in Settings, All bots", result or "")
        self.assertEqual(self.state(), before)
