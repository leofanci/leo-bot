"""core/bot_store.py: the owner-side writer for custom bots, overlays and change history."""
import json
import stat
import tempfile
import unittest
from pathlib import Path

from core import bot_store, bots
from dashboard.engines import config


class Store(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def defs(self):
        return bots.load_defs(data=self.root)

    def make(self, bot_id="data-analyst", **kw):
        fields = {"name": "Data Analyst", "reports_to": "research", "title": "Numbers",
                  "body": "Runs the numbers.", "skills": []}
        fields.update(kw)
        bot_store.create(bot_id, fields, self.root)

    def test_create_then_load(self):
        self.make(skills=["market-sizing"])
        b = self.defs()["data-analyst"]
        self.assertTrue(b.custom)
        self.assertEqual((b.name, b.reports_to, b.title, b.body), ("Data Analyst", "research", "Numbers", "Runs the numbers."))
        self.assertEqual(b.skills, ("market-sizing",))
        self.assertIn("custom: yes", (self.root / "team/bots/data-analyst.md").read_text())

    def test_id_rules(self):
        self.make()
        d = self.defs()
        for bad in ("cos", "ceo", "plan", "positioning", "Bad Id", "data-analyst", "", "-x"):
            self.assertTrue(bot_store.id_problem(bad, d), bad)
        self.assertIsNone(bot_store.id_problem("analyst-two", d))

    def test_create_refuses_bad_id(self):
        with self.assertRaises(ValueError):
            bot_store.create("cos", {"name": "X"}, self.root)

    def test_reports_to_loop_refused(self):
        self.make()
        d = self.defs()
        self.assertTrue(bot_store.field_problems("research", {"reports_to": "data-analyst"}, d))
        self.assertTrue(bot_store.field_problems("research", {"reports_to": "research"}, d))
        self.assertFalse(bot_store.field_problems("research", {"reports_to": "cmo"}, d))
        self.assertTrue(bot_store.field_problems("cos", {"reports_to": "cmo"}, d))
        self.assertTrue(bot_store.field_problems("data-analyst", {"reports_to": "nobody"}, d))

    def test_skill_rules(self):
        self.make(skills=["market-sizing"])
        d = self.defs()
        self.assertTrue(bot_store.field_problems("other", {"skills": ["market-sizing"]}, d))  # data owner
        self.assertTrue(bot_store.field_problems("other", {"skills": ["no-such-skill"]}, d))
        self.assertFalse(bot_store.field_problems("cmo", {"skills": ["positioning"]}, d))
        self.assertTrue(bot_store.field_problems("cmo", {"default_skill": "icp-research"}, d))

    def test_update_shipped_writes_overlay_and_returns_before(self):
        before = bot_store.update("cmo", {"name": "Brand Lead", "title": "Brand"}, self.root)
        self.assertEqual(before, {"name": None, "title": None})
        b = self.defs()["cmo"]
        self.assertEqual((b.name, b.title, b.edited), ("Brand Lead", "Brand", True))
        self.assertIn("positioning", b.skills)
        again = bot_store.update("cmo", {"name": "Lead"}, self.root)
        self.assertEqual(again, {"name": "Brand Lead"})
        text = (self.root / "team/bots/cmo.md").read_text()
        self.assertNotIn("custom", text)
        self.assertIn("title: Brand", text)

    def test_update_none_removes_key_and_empty_overlay_goes(self):
        bot_store.update("cmo", {"name": "Brand Lead"}, self.root)
        bot_store.update("cmo", {"name": None}, self.root)
        self.assertFalse((self.root / "team/bots/cmo.md").exists())

    def test_update_custom_rewrites_full_file(self):
        self.make(skills=["market-sizing"])
        before = bot_store.update("data-analyst", {"skills": ["icp-research"], "body": "New."}, self.root)
        self.assertEqual(before, {"skills": "market-sizing", "body": "Runs the numbers."})
        b = self.defs()["data-analyst"]
        self.assertEqual((b.skills, b.body, b.custom, b.name), (("icp-research",), "New.", True, "Data Analyst"))

    def test_update_refused_on_problem(self):
        with self.assertRaises(ValueError):
            bot_store.update("cmo", {"reports_to": "cmo"}, self.root)
        with self.assertRaises(ValueError):
            bot_store.update("ghost", {"name": "X"}, self.root)

    def test_reset_removes_overlay(self):
        bot_store.update("cmo", {"name": "Brand Lead"}, self.root)
        bot_store.reset("cmo", self.root)
        self.assertFalse(self.defs()["cmo"].edited)

    def test_reset_refused_for_custom(self):
        self.make()
        with self.assertRaises(ValueError):
            bot_store.reset("data-analyst", self.root)

    def test_delete_shipped_refused(self):
        with self.assertRaises(ValueError):
            bot_store.delete("cmo", self.root, [])

    def test_delete_cleans_memory_settings_and_channels(self):
        proj = self.root / "projects" / "acme"
        proj.mkdir(parents=True)
        self.make()
        mem_hq = bots.memory_path("data-analyst", None, self.root)
        mem_ws = bots.memory_path("data-analyst", "acme", self.root)
        mem_sh = bots.memory_path("data-analyst", "acme", self.root, shared=True)
        for p in (mem_hq, mem_ws, mem_sh):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("- fact\n")
        bots.set_instructions("*/data-analyst", "be brief", self.root)
        bots.set_instructions("acme/data-analyst", "acme only", self.root)
        bots.set_instructions("*/cmo", "keep", self.root)
        config.set_choice("bots", "claude", "acme/data-analyst", self.root)
        config.set_choice("access", "edits", "*/data-analyst", self.root)
        config.set_choice("models", "fast", "acme/data-analyst", self.root)
        config.set_choice("access", "edits", "*/cmo", self.root)
        bots.set_active("data-analyst", True, self.root, "acme")
        (proj / "team").mkdir(exist_ok=True)
        (proj / "team" / "rooms.json").write_text(json.dumps({"topics": [
            {"name": "launch", "members": ["data-analyst", "cmo"], "lead": "data-analyst"},
            {"name": "plain", "members": ["cmo"], "lead": "cmo"}]}))
        bot_store.delete("data-analyst", self.root, ["acme"])
        self.assertNotIn("data-analyst", self.defs())
        for p in (mem_hq, mem_ws, mem_sh):
            self.assertFalse(p.exists())
        self.assertEqual(list(bots.load_instructions(self.root)), ["*/cmo"])
        data = config.load(self.root)
        self.assertEqual((data["bots"], data["models"], data["access"]), ({}, {}, {"*/cmo": "edits"}))
        state = json.loads((proj / "team" / "state.json").read_text())["active"]
        self.assertNotIn("data-analyst", state)
        topics = {t["name"]: t for t in json.loads((proj / "team" / "rooms.json").read_text())["topics"]}
        self.assertEqual((topics["launch"]["lead"], topics["launch"]["members"]), ("cos", ["cmo"]))
        self.assertEqual(topics["plain"]["lead"], "cmo")

    def test_duplicate_has_no_skills(self):
        self.make(skills=["market-sizing"])
        bot_store.duplicate("data-analyst", "analyst-two", self.root)
        b = self.defs()["analyst-two"]
        self.assertEqual((b.skills, b.body, b.custom, b.reports_to), ((), "Runs the numbers.", True, "research"))
        bot_store.duplicate("cmo", "brand-two", self.root)
        self.assertEqual(self.defs()["brand-two"].skills, ())

    def test_body_over_8000_refused(self):
        self.assertTrue(bot_store.field_problems("cmo", {"body": "x" * 8001}, self.defs()))
        self.assertFalse(bot_store.field_problems("cmo", {"body": "x" * 8000}, self.defs()))
        with self.assertRaises(ValueError):
            self.make(body="x" * 8001)

    def test_single_line_fields(self):
        self.assertTrue(bot_store.field_problems("cmo", {"name": "a\nb"}, self.defs()))

    def test_history_filter_and_order(self):
        bot_store.record("c1", [{"op": "update", "target": "cmo"}], self.root)
        bot_store.record("c2", [{"op": "create", "target": "x"}, {"op": "update", "target": "cmo"}], self.root)
        bot_store.record("c3", [{"op": "update", "target": "other"}], self.root)
        self.assertEqual([h["card"] for h in bot_store.history(self.root)], ["c1", "c2", "c3"])
        self.assertEqual([h["card"] for h in bot_store.history(self.root, "cmo")], ["c1", "c2"])
        self.assertIn("at", bot_store.history(self.root)[0])

    def test_history_trimmed_to_500(self):
        for i in range(bot_store.HISTORY_MAX + 5):
            bot_store.record(f"c{i}", [{"target": "cmo"}], self.root)
        h = bot_store.history(self.root)
        self.assertEqual(len(h), 500)
        self.assertEqual(h[-1]["card"], f"c{bot_store.HISTORY_MAX + 4}")
        self.assertEqual(h[0]["card"], "c5")

    def test_files_are_0600(self):
        self.make()
        bot_store.update("cmo", {"name": "B"}, self.root)
        bot_store.record("c1", [{"target": "cmo"}], self.root)
        for rel in ("data-analyst.md", "cmo.md", "history.jsonl"):
            mode = stat.S_IMODE((self.root / "team/bots" / rel).stat().st_mode)
            self.assertEqual(mode, 0o600, rel)

    def test_templates_broken_by_move(self):
        wf = self.root / "team" / "workflows"
        wf.mkdir(parents=True)
        (wf / "launch-x.md").write_text(
            "---\nname: launch-x\nkind: workflow\n---\n\n## Steps\n"
            "1. skill: market-sizing | bot: research | output: size | gate: no\n")
        (wf / "other-x.md").write_text(
            "---\nname: other-x\nkind: workflow\n---\n\n## Steps\n"
            "1. skill: positioning | bot: cmo | output: pos | gate: no\n"
            "2. bot: research | output: notes | gate: no\n")
        (wf / "broken.md").write_text("not a workflow")
        self.assertEqual(bot_store.templates_broken_by_move("market-sizing", "research", self.root), ["launch-x"])
        self.assertEqual(bot_store.templates_broken_by_move("market-sizing", "cmo", self.root), [])
        self.assertEqual(bot_store.templates_broken_by_move("positioning", "cmo", self.root), ["other-x"])


if __name__ == "__main__":
    unittest.main()
