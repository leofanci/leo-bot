"""Lifecycle regressions for team cards that refer to a bot by ID."""

from unittest import mock

from core import bot_store, bots, team_changes
from dashboard import server
from tests.test_team_change_turns import CHAT, _TurnBase


class SkillLifecycle(_TurnBase):
    def apply_create(self, card):
        change = team_changes.parse("TEAM: Demo\n1. create: demo | name: Demo")
        result = team_changes.apply(change, bots.ROOT_BOT, "acme", self.root,
                                    False, lambda _: "ask", card=card)
        self.assertIsInstance(result, list, result)

    def test_old_create_undo_does_not_delete_an_identical_replacement(self):
        self.apply_create("original")
        bot_store.delete("demo", self.root, ["acme"])
        self.apply_create("replacement")

        result = team_changes.undo("original", self.root)
        self.assertIn("demo", bots.load_defs(data=self.root))
        self.assertIsNotNone(result)
        self.assertIn("Cannot undo", result)
        self.assertNotIn("undone", bot_store.history(self.root)[0])

        bot_store.update("demo", {"title": "Demo helper"}, self.root)
        self.assertIsNone(team_changes.undo("replacement", self.root))
        self.assertNotIn("demo", bots.load_defs(data=self.root))

    def test_create_history_without_instance_cannot_delete_a_bot(self):
        self.create_recipient()
        bot_store.record("old", [{"op": "create", "target": "demo", "key": "create",
                                  "file": "team/bots/demo.md", "before": None, "after": "created"}],
                         self.root)

        result = team_changes.undo("old", self.root)
        self.assertIn("demo", bots.load_defs(data=self.root))
        self.assertIn("cannot be verified", result)

    def test_legacy_skill_undo_cannot_restore_an_unverified_member(self):
        self.create_recipient()
        folder = bots.ws_dir("acme", self.root)
        before = {"body": "Demo instructions", "members": ["demo"]}
        after = {"body": "Demo instructions", "members": ["cos"]}
        bots._write_private(folder / "skills.json", {"demo-check": after})
        bot_store.record("old", [{"op": "skill", "target": "demo-check", "key": "skill",
                                  "file": str((folder / "skills.json").relative_to(self.root)),
                                  "before": before, "after": after}], self.root)

        self.assertIn("cannot be verified", team_changes.undo("old", self.root) or "")
        self.assertEqual(bots.private_skills("acme", self.root)["demo-check"], after)

    def create_recipient(self):
        bot_store.create("demo", {"name": "Demo"}, self.root)
        bots.set_active("demo", True, self.root, "acme", self.tree[0])

    def offer_skill(self, proposer="cos", recipient="demo"):
        _, rec = self.ask(f"@{proposer} propose a skill", [
            f"TEAM: Demo\n1. skill: demo-check | members: {recipient} | instructions: Check demo."
        ])
        idx = len(rec["messages"]) - 1
        self.assertEqual(rec["messages"][idx]["team"]["bot"], proposer)
        return idx

    def replace_recipient(self):
        bot_store.delete("demo", self.root, ["acme"])
        self.create_recipient()

    def test_pending_skill_approval_does_not_grant_to_replacement(self):
        self.create_recipient()
        idx = self.offer_skill()
        self.replace_recipient()

        status, body = self.post("approve", msg=idx)
        self.assertNotIn("demo-check", bots.private_skills("acme", self.root))
        self.assertEqual(status, 409, body)
        self.assertEqual(server.chat_store.load(CHAT)["messages"][idx]["team"]["status"], "offered")

        fresh = self.offer_skill()
        bot_store.update("demo", {"title": "Demo helper"}, self.root)
        self.assertEqual(self.post("approve", msg=fresh)[0], 200)
        self.assertEqual(bots.private_skills("acme", self.root)["demo-check"]["members"], ["demo"])

    def test_pending_skill_approval_does_not_accept_replacement_proposer(self):
        self.create_recipient()
        idx = self.offer_skill(proposer="demo", recipient="cos")
        self.replace_recipient()

        status, body = self.post("approve", msg=idx)
        self.assertNotIn("demo-check", bots.private_skills("acme", self.root))
        self.assertEqual(status, 409, body)

    def test_bot_replaced_during_turn_is_not_bound_to_its_skill_offer(self):
        self.create_recipient()
        ask = type(self.sess).ask

        def replace_before_reply(session, *args, **kwargs):
            self.replace_recipient()
            yield from ask(session, *args, **kwargs)

        with mock.patch.object(type(self.sess), "ask", replace_before_reply):
            idx = self.offer_skill()

        self.assertEqual(self.post("approve", msg=idx)[0], 409)
        self.assertNotIn("demo-check", bots.private_skills("acme", self.root))

    def test_legacy_custom_bot_can_receive_a_fresh_skill_approval(self):
        path = self.root / "team" / "bots" / "demo.md"
        path.parent.mkdir(parents=True)
        path.write_text("---\nname: Demo\ncustom: yes\nreports_to: cos\n---\n", encoding="utf-8")
        bots.set_active("demo", True, self.root, "acme", self.tree[0])
        idx = self.offer_skill()

        self.assertEqual(self.post("approve", msg=idx)[0], 200)
        self.assertEqual(bots.private_skills("acme", self.root)["demo-check"]["members"], ["demo"])

    def test_skill_offer_without_instance_snapshot_must_be_reproposed(self):
        self.create_recipient()
        idx = self.offer_skill()
        rec = server.chat_store.load(CHAT)
        rec["messages"][idx]["team"].pop("skill_instances")
        server.chat_store.save(rec)

        self.assertEqual(self.post("approve", msg=idx)[0], 409)
        self.assertNotIn("demo-check", bots.private_skills("acme", self.root))
