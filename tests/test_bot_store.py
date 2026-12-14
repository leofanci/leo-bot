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
            self.assertTrue(bot_store.id_problem(bad, d, self.root), bad)
        self.assertIsNone(bot_store.id_problem("analyst-two", d, self.root))

    def test_id_refuses_saved_workflow_name_of_its_own_root(self):
        wf = self.root / "team" / "workflows"
        wf.mkdir(parents=True)
        (wf / "launch-x.md").write_text("---\nname: launch-x\n---\n")
        d = self.defs()
        self.assertTrue(bot_store.id_problem("launch-x", d, self.root))
        self.assertIsNone(bot_store.id_problem("launch-x", d, self.root / "elsewhere"))
        with self.assertRaises(ValueError):
            self.make("launch-x")

    def test_wrong_types_give_problems(self):
        d = self.defs()
        for fields in ({"reports_to": 5}, {"reports_to": ["cmo"]}, {"skills": 5}, {"skills": [1]},
                       {"skills": {"a": 1}}, {"default_skill": 3}, {"name": 4}, {"body": 4}):
            self.assertTrue(bot_store.field_problems("cmo", fields, d), fields)

    def test_avatar_is_one_of_the_shipped_pictures(self):
        pics = sorted(bots.avatar_names())
        self.assertTrue(pics)
        for name in pics:  # every picture is a small file the dashboard serves
            self.assertLess((bots.AVATAR_DIR / f"{name}.webp").stat().st_size, 40_000, name)
        d = self.defs()
        for bad in ("nope", "../app", 5, ["x"]):
            self.assertTrue(bot_store.field_problems("cmo", {"avatar": bad}, d), bad)
        self.make(avatar=pics[0])
        self.assertEqual(self.defs()["data-analyst"].avatar, pics[0])
        bot_store.update("cmo", {"avatar": pics[1]}, self.root)  # a shipped bot's overlay
        self.assertEqual(self.defs()["cmo"].avatar, pics[1])
        rows = {r["id"]: r for r in bots.team(self.root).to_api()}
        self.assertEqual((rows["data-analyst"]["avatar"], rows["cmo"]["avatar"]), (pics[0], pics[1]))
        bot_store.update("data-analyst", {"avatar": ""}, self.root)
        self.assertEqual(self.defs()["data-analyst"].avatar, "")
        with self.assertRaises(ValueError):
            bot_store.update("data-analyst", {"avatar": "nope"}, self.root)

    def test_default_skill_checked_against_effective_skills(self):
        self.make(skills=["market-sizing", "icp-research"], default_skill="market-sizing")
        with self.assertRaises(ValueError):  # narrowed, stored default stays
            bot_store.update("data-analyst", {"skills": ["icp-research"]}, self.root)
        with self.assertRaises(ValueError):  # cleared
            bot_store.update("data-analyst", {"skills": []}, self.root)
        bot_store.update("data-analyst", {"skills": ["icp-research"], "default_skill": "icp-research"}, self.root)
        bot_store.update("data-analyst", {"skills": [], "default_skill": ""}, self.root)
        self.assertEqual(self.defs()["data-analyst"].skills, ())
        with self.assertRaises(ValueError):  # default alone against current skills
            bot_store.update("data-analyst", {"default_skill": "market-sizing"}, self.root)

    def test_implicit_default_follows_skills(self):
        self.make(skills=["market-sizing"])
        bot_store.update("data-analyst", {"skills": ["icp-research"]}, self.root)
        self.assertEqual(self.defs()["data-analyst"].default_skill, "icp-research")

    def test_update_round_trip_restores_file(self):
        self.make(skills=["market-sizing"], default_skill="market-sizing")
        f = self.root / "team/bots/data-analyst.md"
        orig = f.read_text()
        fields = {"name": "Other", "body": "New.", "title": "T2", "icon": "X", "reports_to": "cmo",
                  "skills": ["icp-research"], "default_skill": "icp-research"}
        back = bot_store.update("data-analyst", fields, self.root)
        self.assertNotEqual(f.read_text(), orig)
        bot_store.update("data-analyst", back, self.root)
        self.assertEqual(f.read_text(), orig)
        o = self.root / "team/bots/cmo.md"
        back = bot_store.update("cmo", {"name": "B", "body": "Role.", "skills": ["positioning"]}, self.root)
        bot_store.update("cmo", back, self.root)
        self.assertFalse(o.exists())
        o.write_text("---\nname: Brand\n---\nOwn role.\n")
        orig = o.read_text()
        back = bot_store.update("cmo", {"name": "B2", "body": "Role.", "title": "T"}, self.root)
        bot_store.update("cmo", back, self.root)
        self.assertEqual(o.read_text(), orig)

    def test_delete_repoints_children_and_keeps_file_until_last(self):
        self.make()
        self.make("analyst-kid", reports_to="data-analyst", name="Kid")
        bot_store.update("cmo", {"reports_to": "data-analyst"}, self.root)
        bot_store.update("data-analyst", {"reports_to": "research"}, self.root)
        bot_store.delete("data-analyst", self.root, [])
        d = self.defs()
        self.assertEqual((d["analyst-kid"].reports_to, d["cmo"].reports_to), ("research", "research"))
        self.make()  # same id again adopts nobody
        self.assertEqual(self.defs()["analyst-kid"].reports_to, "research")

    def test_delete_failure_leaves_bot_present(self):
        from unittest import mock
        self.make()
        with mock.patch.object(config, "save", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                bot_store.delete("data-analyst", self.root, [])
        self.assertIn("data-analyst", self.defs())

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

    def test_path_traversal_id_refused_everywhere(self):
        evil = "../../../../tmp/evil"
        for call in (lambda: bot_store.create(evil, {}, self.root),
                     lambda: bot_store.update(evil, {"name": "x"}, self.root),
                     lambda: bot_store.reset(evil, self.root),
                     lambda: bot_store.delete(evil, self.root, []),
                     lambda: bot_store.duplicate(evil, "fresh", self.root),
                     lambda: bot_store.duplicate("cmo", evil, self.root)):
            with self.assertRaises(ValueError):
                call()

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
