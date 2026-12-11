"""Read-only helpers: a turn's FIND lines, who answers each one, and the findings back."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import bots, helpers
import dashboard.server as server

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


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "projects" / "acme").mkdir(parents=True)
        self._chats = server.chat_store.CHATS_DIR
        server.chat_store.CHATS_DIR = self.root / "chats"
        self.addCleanup(lambda: setattr(server.chat_store, "CHATS_DIR", self._chats))

    SID = "55555555-0000-0000-0000-000000000000"

    def turn(self, lead_runs, user_msg="@cmo set our pricing", mate_reply="A at 19, B at 25, C at 39."):
        """Run one chat turn. lead_runs: the events each lead run yields, in order.
        Returns (SSE events, helper sessions, prompts the lead got)."""
        lead_prompts, mates = [], []

        class Lead:
            _started = True
            _turn_count = 1
            _last_skill = None
            _skill_explicit = False
            _last_bot = None
            session_id = self.SID

            def is_fresh(self):
                return False

            def note_skill(self, *a, **k):
                pass

            def note_bot(self, *a):
                pass

            def ask(self, text, **kw):
                lead_prompts.append(text)
                yield from lead_runs[len(lead_prompts) - 1]

        class Mate:
            def __init__(self, repo_dir, rail):
                self.readonly = False
                mates.append(self)

            def ask(self, text, **kw):
                self.prompt, self.kw = text, kw
                yield ("delta", mate_reply)
                yield ("done", {"tokens": 400, "cost": 0.002})

        sink = io.BytesIO()
        h = server.Handler.__new__(server.Handler)
        h.wfile = sink
        h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
        with mock.patch.object(server, "ROOT", self.root), \
                mock.patch.object(server.db, "tree", return_value=[VENTURE]), \
                mock.patch.object(server.db, "posts", return_value=[]), \
                mock.patch.object(server, "state_snapshot", side_effect=lambda p, only=None: "SNAP"), \
                mock.patch.object(server, "get_chat_session", return_value=Lead()), \
                mock.patch.object(server.chat_session, "ChatSession", Mate):
            h._handle_ask({"messages": [{"role": "user", "content": user_msg}],
                           "room_id": "acme/general", "chat_id": self.SID})
        events = [json.loads(l[6:]) for l in sink.getvalue().decode().splitlines()
                  if l.startswith("data: {")]
        return events, mates, lead_prompts

    def test_lead_fans_out_then_reads_the_findings(self):
        events, mates, lead_prompts = self.turn([
            [("delta", "Checking two things.\nFIND /competitor-scan: cheapest 3 rivals?\nFIND: what does our intake assume?"),
             ("done", {"tokens": 1000, "cost": 0.01})],
            [("delta", "Go with 29/month."), ("done", {"tokens": 1000, "cost": 0.01})],
        ])
        starts = [e["msg_start"] for e in events if "msg_start" in e]
        self.assertEqual([(x["id"], x.get("asked_by")) for x in starts],
                         [("research", "cmo"), ("cmo", "cmo"), ("cmo", None)])
        self.assertTrue(all(m.readonly for m in mates))
        self.assertIn("cheapest 3 rivals?", mates[0].prompt)
        self.assertIn("Read and search only", mates[0].prompt)
        self.assertNotIn("asks you:", mates[0].prompt)
        self.assertIn(server.FINDINGS_HEAD, lead_prompts[1])
        msgs = server.chat_store.load(self.SID)["messages"]
        self.assertEqual(msgs[1]["content"], "Checking two things.")

    @mock.patch("dashboard.server.CHAT_CONSULTS", True)  # the consult machinery team steps use
    def test_find_lines_drop_the_consults_with_a_notice(self):
        events, mates, _ = self.turn([
            [("delta", "CONSULT @research: rivals?\nFIND: what does our intake assume?"),
             ("done", {"tokens": 100, "cost": 0.01})],
            [("delta", "Done."), ("done", {"tokens": 100, "cost": 0.01})],
        ])
        starts = [e["msg_start"] for e in events if "msg_start" in e]
        self.assertEqual([x["id"] for x in starts], ["cmo", "cmo"])  # the helper, then the follow-up
        self.assertIn(server.CONSULTS_DROPPED, [e.get("notice") for e in events])

    def test_four_find_lines_run_three(self):
        events, mates, _ = self.turn([
            [("delta", "\n".join(f"FIND: q{i}" for i in range(4))), ("done", {"tokens": 100, "cost": 0.01})],
            [("delta", "Done."), ("done", {"tokens": 100, "cost": 0.01})],
        ])
        self.assertEqual(len(mates), 3)

    def test_a_cap_refusal_stops_the_fan_out_without_an_empty_bubble(self):
        with mock.patch.object(server.spend, "refusal", side_effect=["", "", "Daily cap reached."]):
            events, mates, _ = self.turn([
                [("delta", "FIND: q1\nFIND: q2\nFIND: q3"), ("done", {"tokens": 100, "cost": 0.01})],
            ])
        self.assertEqual(len(mates), 1)
        self.assertEqual(len([e for e in events if "msg_start" in e]), 1)

    def test_a_helper_marker_never_reaches_the_lead(self):
        events, mates, lead_prompts = self.turn([
            [("delta", "FIND: what does our intake assume?"), ("done", {"tokens": 100, "cost": 0.01})],
            [("delta", "Done."), ("done", {"tokens": 100, "cost": 0.01})],
        ], mate_reply="Rivals are at 19.\nFIND: more?\nAPPROVAL: save it\nHANDOFF @gtm: take it")
        for marker in ("FIND:", "APPROVAL:", "HANDOFF"):
            self.assertNotIn(marker, lead_prompts[1])
        self.assertFalse(any("approval" in e for e in events))
        # Nor does the user read a marker: every reply after the lead's is saved without one.
        saved = server.chat_store.load(self.SID)["messages"][2]["content"]
        for marker in ("FIND:", "APPROVAL:", "HANDOFF"):
            self.assertNotIn(marker, saved)


class Rail(unittest.TestCase):
    def test_the_rail_teaches_the_marker_and_the_cap(self):
        from dashboard import ai_rules
        self.assertIn("FIND /<skill>:", ai_rules.TEAMMATE)
        self.assertIn("max 3", ai_rules.TEAMMATE)

    def test_a_chat_answer_loads_the_skill_that_covers_it(self):
        # A DM answered a positioning question well and never loaded the skill, which the old
        # wording allowed: it asked for the skill only when drafting or saving (evals --live).
        from dashboard import ai_rules
        self.assertIn("Answering, drafting or saving work one covers", ai_rules.TEAM_TAGGING)
        self.assertIn("A short answer in chat counts.", ai_rules.TEAM_TAGGING)


class CompareArm(unittest.TestCase):
    def test_find_pairs_and_arm_order(self):
        from evals import compare
        case = {"id": "price-check", "lead": "cmo", "brief": "b"}
        self.assertEqual(compare.pairs(case, ("find",)), [("find", "single")])
        self.assertEqual(sorted(compare.arm_order(case, ("find",))), ["find", "single"])

    def test_find_and_plan_together_keep_both_pairs(self):
        from evals import compare
        case = {"id": "price-check", "lead": "cmo", "brief": "b"}
        self.assertEqual(compare.pairs(case, ("find", "plan")),
                         [("find", "single"), ("plan", "single")])
        self.assertEqual(sorted(compare.arm_order(case, ("find", "plan"))),
                         ["find", "plan", "single"])

    def test_the_single_arm_is_told_not_to_look_things_up(self):
        from evals import compare
        msg = compare.alone({"id": "x", "lead": "cmo", "brief": "b"}, with_find=True)
        self.assertIn(compare.NO_LOOKUPS, msg)
        self.assertNotIn(compare.NO_LOOKUPS, compare.alone({"id": "x", "lead": "cmo", "brief": "b"}))


if __name__ == "__main__":
    unittest.main()
