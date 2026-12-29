"""Approval execution and custom bot deletion share a lifecycle boundary."""
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from core import approvals, bot_store, bots, jobs
from dashboard import browser_relay, server
from dashboard.engines import registry


class ApprovalDeletion(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        bot_store.create("demo", {"name": "Demo", "skills": ["positioning"]}, self.root)
        bots.set_active("demo", True, self.root, bots.HQ)

    def card(self, proposer="cos", **job):
        return approvals.add_job(self.root, ws=bots.HQ, room="hq/dm-cos", chat=None, bot=proposer,
                                 job=job, summary="Demo", preview={})

    def test_bot_delete_refuses_claimed_create_for_target_bot(self):
        card = self.card(op="create", fields={"bot": "demo", "skill": "positioning", "name": "Demo",
                                              "message": "Check demo.", "schedule": "daily 09:00",
                                              "stop": "Check complete."})
        entered, resume = threading.Event(), threading.Event()
        create = jobs.create

        def pause_create(*args, **kwargs):
            entered.set()
            if not resume.wait(5):
                raise TimeoutError("job create not resumed")
            return create(*args, **kwargs)

        with (mock.patch.object(server, "ROOT", self.root), mock.patch.object(server.db, "tree", return_value=[]),
              mock.patch.object(registry, "pick"), mock.patch.object(registry, "metered", return_value=True),
              mock.patch.object(jobs, "create", pause_create), ThreadPoolExecutor(max_workers=1) as pool):
            running = pool.submit(server._approve_job_card, card["id"])
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(ValueError, "approval.*running"):
                    server._bots_owner_write("/api/bots/demo/delete", {})
                self.assertIn("demo", bots.load_defs(data=self.root))
                self.assertEqual(approvals.get(card["id"], self.root)["status"], "running")
            finally:
                resume.set()
            self.assertEqual(running.result(timeout=5)["status"], "done")
            self.assertEqual([j["bot"] for j in jobs.load(self.root)], ["demo"])
            server._bots_owner_write("/api/bots/demo/delete", {})

        bot_store.create("demo", {"name": "Demo", "skills": ["positioning"]}, self.root)
        self.assertEqual(jobs.load(self.root), [])

    def test_a_live_approval_does_not_expire_while_its_effect_is_running(self):
        card = self.card(op="create", fields={"bot": "demo", "skill": "positioning", "name": "Demo",
                                              "message": "Check demo.", "schedule": "daily 09:00",
                                              "stop": "Check complete."})
        entered, resume = threading.Event(), threading.Event()
        apply = server.job_cards.apply

        def pause_apply(*args, **kwargs):
            entered.set()
            if not resume.wait(5):
                raise TimeoutError("job apply not resumed")
            return apply(*args, **kwargs)

        with (mock.patch.object(server, "ROOT", self.root), mock.patch.object(server.db, "tree", return_value=[]),
              mock.patch.object(registry, "pick"), mock.patch.object(registry, "metered", return_value=True),
              mock.patch.object(server.job_cards, "apply", pause_apply), ThreadPoolExecutor(max_workers=1) as pool):
            running = pool.submit(server._approve_job_card, card["id"])
            try:
                self.assertTrue(entered.wait(5))
                with mock.patch.object(approvals, "RUNNING_STALE", 0):
                    approvals.pending(self.root)
                with self.assertRaisesRegex(ValueError, "approval.*running"):
                    bot_store.delete("demo", self.root)
            finally:
                resume.set()
            self.assertEqual(running.result(timeout=5)["status"], "done")

    def test_claimed_browser_plan_blocks_deletion_even_after_stale_timeout(self):
        page, text = "https://demo.example/messages", "Check demo."
        card, = approvals.add_send_plan(self.root, ws=bots.HQ, room=None, chat=None, bot="demo", person=None,
                                        items=[{"url": page, "text": text, "site": "demo.example"}])
        approvals.approve_send(card["id"], self.root)
        entered, resume = threading.Event(), threading.Event()

        def forward(frame, sid):
            entered.set()
            if not resume.wait(5):
                raise TimeoutError("browser send not resumed")
            return {"result": {}}, sid

        upstream = mock.Mock(forward=forward)
        with ThreadPoolExecutor(max_workers=1) as pool:
            running = pool.submit(browser_relay._send, 1, "press", {}, None, {"ws": bots.HQ, "bot": "demo"},
                                  upstream, "demo", {}, text, page, {"level": "write"}, "bot", self.root)
            try:
                self.assertTrue(entered.wait(5))
                with mock.patch.object(approvals, "RUNNING_STALE", 0):
                    approvals.pending(self.root)
                    with self.assertRaisesRegex(ValueError, "approval.*running"):
                        bot_store.delete("demo", self.root)
            finally:
                resume.set()
            self.assertTrue(browser_relay._ok(running.result(timeout=5)[0]))
        self.assertEqual(approvals.get(card["id"], self.root)["status"], "done")
