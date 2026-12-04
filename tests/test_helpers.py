"""Read-only helpers: a turn's FIND lines, who answers each one, and the findings back."""
import tempfile
import unittest
from pathlib import Path

from core import bots, helpers

VENTURE = {"slug": "acme", "name": "Acme", "kind": "venture", "type": "project",
           "profiles": [{"slug": "profile-a"}],
           "folders": [{"id": "f1", "path": "/tmp/acme-app", "name": "app", "access": "read"}],
           "products": []}


class Marker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / "projects" / "acme").mkdir(parents=True)
        self.team = bots.team(root, "acme", VENTURE)

    def test_extract_takes_skill_and_bare_lines_and_drops_them(self):
        text = ("Checking.\nFIND /competitor-scan: what do the 3 cheapest rivals charge?\n"
                "**FIND: which plan do our own notes assume?**\nFIND:   \n")
        clean, finds = helpers.extract(text)
        self.assertEqual(clean, "Checking.")
        self.assertEqual(finds, [("competitor-scan", "what do the 3 cheapest rivals charge?"),
                                 (None, "which plan do our own notes assume?")])

    def test_extract_caps_the_question(self):
        clean, finds = helpers.extract("FIND: " + "x" * 600)
        self.assertEqual((clean, len(finds[0][1])), ("", helpers.MAX_QUESTION))

    def test_plan_routes_by_skill_and_keeps_the_rest_with_the_lead(self):
        finds = [("competitor-scan", "q1"), ("pricing-strategy", "q2"), (None, "q3"),
                 ("made-up-skill", "q4")]
        self.assertEqual(helpers.plan(self.team, "gtm", finds),
                         [("research", "competitor-scan", "q1"), ("cmo", "pricing-strategy", "q2"),
                          ("gtm", None, "q3")])

    def test_plan_allows_the_same_bot_twice_and_the_lead_itself(self):
        finds = [("competitor-scan", "q1"), ("market-sizing", "q2")]
        self.assertEqual([p[0] for p in helpers.plan(self.team, "research", finds)],
                         ["research", "research"])

    def test_known_skills_include_a_switched_off_addon(self):
        self.assertIn("unit-economics", helpers.known_skills(self.team))


if __name__ == "__main__":
    unittest.main()
