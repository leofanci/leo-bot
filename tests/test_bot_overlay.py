"""Data-folder overlays and custom bots merge into load_defs()."""
import tempfile
import unittest
from pathlib import Path

from core import bots


class Overlay(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def custom(self, bot_id="data-analyst", skills="market-sizing", extra=""):
        self.write(f"team/bots/{bot_id}.md",
                   f"---\nname: Data Analyst\ncustom: yes\nreports_to: research\nskills: {skills}\n"
                   f"title: Numbers\n{extra}---\nRuns the numbers.")

    def test_shipped_only_when_no_data(self):
        d = bots.load_defs(data=self.root)
        self.assertFalse(d["cmo"].edited)
        self.assertFalse(d["cmo"].custom)

    def test_overlay_replaces_only_present_keys(self):
        self.write("team/bots/cmo.md", "---\nname: Brand Lead\n---\n")
        d = bots.load_defs(data=self.root)
        self.assertEqual(d["cmo"].name, "Brand Lead")
        self.assertIn("positioning", d["cmo"].skills)
        self.assertTrue(d["cmo"].edited)
        self.assertEqual(d["cmo"].body, bots.load_defs(data=self.root / "none")["cmo"].body)

    def test_overlay_body_replaces_body(self):
        self.write("team/bots/cmo.md", "---\nname: CMO\n---\nNew role text.")
        self.assertEqual(bots.load_defs(data=self.root)["cmo"].body, "New role text.")

    def test_overlay_ignores_custom_and_handle(self):
        self.write("team/bots/cmo.md", "---\ncustom: yes\nhandle: other\n---\n")
        c = bots.load_defs(data=self.root)["cmo"]
        self.assertFalse(c.custom)
        self.assertEqual(c.handle, "cmo")

    def test_custom_bot_loads(self):
        self.custom()
        d = bots.load_defs(data=self.root)
        b = d["data-analyst"]
        self.assertTrue(b.custom)
        self.assertEqual(b.title, "Numbers")
        self.assertEqual(b.handle, "data-analyst")
        self.assertEqual(b.skills, ("market-sizing",))

    def test_handle_is_always_id(self):
        self.custom(extra="handle: other\n")
        self.assertEqual(bots.load_defs(data=self.root)["data-analyst"].handle, "data-analyst")

    def test_custom_needs_flag(self):
        self.write("team/bots/data-analyst.md", "---\nname: X\n---\nbody")
        self.assertNotIn("data-analyst", bots.load_defs(data=self.root))

    def test_data_bot_wins_skill(self):
        self.custom()
        t = bots.Team(bots.load_defs(data=self.root), {"data-analyst": True, "research": True})
        self.assertEqual(t.owner("market-sizing"), "data-analyst")
        self.assertNotIn("market-sizing", t.skills_of("research"))
        self.assertIn("market-sizing", t.skills_of("data-analyst"))

    def test_overlay_skill_wins_over_shipped_owner(self):
        self.write("team/bots/cmo.md", "---\nskills: market-sizing, positioning\n---\n")
        t = bots.Team(bots.load_defs(data=self.root), {"cmo": True, "research": True})
        self.assertEqual(t.owner("market-sizing"), "cmo")
        self.assertNotIn("market-sizing", t.skills_of("research"))

    def test_two_data_bots_one_skill_lowest_id_wins(self):
        self.custom("data-analyst")
        self.custom("abacus")
        defs = bots.load_defs(data=self.root)
        t = bots.Team(defs, {"data-analyst": True, "abacus": True, "research": True})
        self.assertEqual(t.owner("market-sizing"), "abacus")
        lines = bots.skill_clashes(defs)
        self.assertEqual(len(lines), 1)
        for word in ("market-sizing", "abacus", "data-analyst"):
            self.assertIn(word, lines[0])
        self.assertEqual(bots.skill_clashes(bots.load_defs(data=self.root / "none")), [])

    def test_broken_overlay_ignored(self):
        self.write("team/bots/cmo.md", "no frontmatter at all \x00")
        d = bots.load_defs(data=self.root)
        self.assertEqual(d["cmo"].name, "CMO")
        self.assertFalse(d["cmo"].edited)

    def test_unknown_skill_ignored(self):
        self.write("team/bots/cmo.md", "---\nskills: ghost-skill, positioning\n---\n")
        self.custom("data-analyst", skills="ghost-skill")
        d = bots.load_defs(data=self.root)
        self.assertEqual(d["cmo"].skills, ("positioning",))
        self.assertEqual(d["data-analyst"].skills, ())
        t = bots.Team(d, {"cmo": True, "data-analyst": True})
        self.assertNotIn("ghost-skill", t.skills_of("data-analyst"))

    def test_reserved_ids_skipped(self):
        for i in ("ceo", "hq", "all", "plan", "market-sizing"):
            self.custom(i, skills="")
        d = bots.load_defs(data=self.root)
        for i in ("ceo", "hq", "all", "plan", "market-sizing"):
            self.assertNotIn(i, d)
        self.assertFalse(d["cos"].custom)

    def test_bad_slug_skipped(self):
        self.custom("Bad_Id", skills="")
        self.assertEqual(set(bots.load_defs(data=self.root)), set(bots.load_defs(data=self.root / "none")))

    def test_custom_takes_skill_from_off_addon(self):
        self.custom("data-analyst", skills="unit-economics")
        t = bots.Team(bots.load_defs(data=self.root), {"data-analyst": True, "finance": False})
        self.assertNotIn("unit-economics", t.hidden_skills())
        self.assertEqual(t.owner("unit-economics"), "data-analyst")
        self.assertIn("runway-plan", t.hidden_skills())

    def test_covering_ignores_bot_with_no_held_skills(self):
        all_skills = ", ".join(bots.load_defs(data=self.root / "none")["research"].skills)
        self.custom("data-analyst", skills=all_skills)
        t = bots.Team(bots.load_defs(data=self.root), {"research": False, "data-analyst": True})
        self.assertNotIn("research", t.bots["cos"].covering + t.bots["data-analyst"].covering)

    def test_empty_skills_overlay(self):
        self.write("team/bots/cmo.md", "---\nskills:\n---\n")
        d = bots.load_defs(data=self.root)
        self.assertEqual(d["cmo"].skills, ())
        self.assertEqual(bots.skill_clashes(d), [])
        self.assertEqual(d["cmo"].default_skill, "")

    def test_overlay_default_skill_not_held_ignored(self):
        self.write("team/bots/cmo.md", "---\ndefault_skill: ghost-skill\n---\n")
        c = bots.load_defs(data=self.root)["cmo"]
        self.assertIn(c.default_skill, c.skills)

    def test_overlay_unknown_reports_to_rolls_to_cos(self):
        self.write("team/bots/cmo.md", "---\nreports_to: nobody\n---\n")
        t = bots.Team(bots.load_defs(data=self.root), {})
        self.assertEqual(t.manager("cmo"), bots.ROOT_BOT)

    def test_empty_title_and_name_fall_back(self):
        self.write("team/bots/cmo.md", "---\ntitle:\nname:\n---\n")
        shipped = bots.load_defs(data=self.root / "none")["cmo"]
        c = bots.load_defs(data=self.root)["cmo"]
        self.assertEqual((c.title, c.name), (shipped.title, shipped.name))

    def test_workflow_name_reserved(self):
        from core import workflows
        wf = workflows.names()[0]
        self.custom(wf, skills="")
        self.assertNotIn(wf, bots.load_defs(data=self.root))

    def test_to_api_rows(self):
        self.custom()
        t = bots.Team(bots.load_defs(data=self.root), {})
        rows = {r["id"]: r for r in t.to_api()}
        self.assertEqual(rows["data-analyst"]["title"], "Numbers")
        self.assertEqual(rows["data-analyst"]["about"], "Numbers")
        self.assertTrue(rows["data-analyst"]["custom"])
        self.assertFalse(rows["cmo"]["edited"])
        self.assertEqual(rows["cmo"]["about"], t.bots["cmo"].body.split("\n", 1)[0])


if __name__ == "__main__":
    unittest.main()
