"""A TEAM: block in a chat reply: cut from every reply, a card on the owner's turn, approve/reject/undo."""
import copy
import dataclasses
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import bots, skill_loads, team_changes, workflows, plans
import dashboard.server as server
from dashboard.engines import config
from dashboard.engines.claude_code import ClaudeCodeEngine

CHAT = "0123abcd-0000-4000-8000-00000000000e"
GOOD = "Lighter model for posts.\n\nTEAM: Faster cmo\nwhy: posts need speed\n1. update: cmo | model: fast"
CREATE = ("Adding one.\n\nTEAM: Analyst\nwhy: numbers\n"
          "1. create: data-analyst | name: Data Analyst | reports_to: research | instructions: Runs the numbers.")


def events(out):
    return [json.loads(line[6:]) for line in out.splitlines() if line.startswith("data: {")]


class _TurnBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "projects" / "acme").mkdir(parents=True)
        self.tree = [{"slug": "acme", "name": "Acme", "kind": "venture", "type": "project",
                      "folders": [], "profiles": [], "products": []}]
        for p in (mock.patch.object(server.chat_store, "CHATS_DIR", self.root / "chats"),
                  mock.patch.object(workflows, "cost_cap", return_value=0.0),
                  mock.patch.object(ClaudeCodeEngine, "status", lambda self: {"ok": True})):
            p.start()
            self.addCleanup(p.stop)
        self.runs = []
        self.replies = []
        self.sess = self.make_session()
        server.chat_store._DELETED.clear()
        self.addCleanup(server.chat_store._DELETED.clear)

    def make_session(self):
        test = self

        class S:
            _started = True
            _turn_count = 1
            _last_skill = None
            _skill_explicit = False
            _last_bot = None
            session_id = CHAT

            def is_fresh(self):
                return False

            def note_skill(self, *a, **k):
                pass

            def note_bot(self, bot_id):
                self._last_bot = bot_id

            def ask(self, text, **kw):
                test.runs.append({"text": text})
                reply = test.replies.pop(0) if test.replies else "ok"
                yield ("delta", reply)
                yield ("done", {"tokens": 100, "cost": 0.01})
        return S()

    def ask(self, msg, replies=(), viewer=None, room="acme/general", **extra):
        self.replies = list(replies)
        sink = io.BytesIO()
        h = server.Handler.__new__(server.Handler)
        h.wfile = sink
        h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
        h.server = mock.Mock(server_address=("127.0.0.1", 8765))
        ctx = [mock.patch.object(server, "ROOT", self.root),
               mock.patch.object(server.db, "tree", return_value=self.tree),
               mock.patch.object(server.db, "posts", return_value=[]),
               mock.patch.object(server, "get_chat_session", return_value=self.sess),
               mock.patch.object(server.chat_session.ChatSession, "ask", type(self.sess).ask)]
        for c in ctx:
            c.start()
        try:
            h._handle_ask({"messages": [{"role": "user", "content": msg}], "room_id": room,
                           "chat_id": CHAT, "context": "Current view: Home", **extra},
                          viewer or server.OWNER)
        finally:
            for c in reversed(ctx):
                c.stop()
        return sink.getvalue().decode(), server.chat_store.load(CHAT)

    def post(self, verb, chat=CHAT, msg=2):
        got = {}
        h = server.Handler.__new__(server.Handler)
        h._send = lambda code, data: got.update(code=code, data=data)
        h._authorized = lambda **k: True
        with mock.patch.object(server, "ROOT", self.root), \
                mock.patch.object(server.db, "tree", return_value=self.tree):
            h._team_change_post(f"/api/team-change/{verb}", {"chat": chat, "msg": msg})
        return got["code"], got["data"]

    def bot_msgs(self, rec):
        return [m for m in rec["messages"] if m.get("bot")]

    def card_of(self, rec):
        return next((m["team"] for m in rec["messages"] if m.get("team")), None)

    def offer(self, block=GOOD):
        self.ask("make cmo faster", [block])
        rec = server.chat_store.load(CHAT)
        i = next(i for i, m in enumerate(rec["messages"]) if m.get("team"))
        return i

    # -- the cut and the card ------------------------------------------------ #


class TeamTurns(_TurnBase):
    def test_owner_chosen_lead_can_propose_but_not_grant_access(self):
        server.bots.set_lead("research", self.root, "acme", self.tree[0])
        idx = self.offer("TEAM: Helper\n1. create: demo | name: Demo | instructions: Check assumptions.")
        self.assertEqual(self.sess._last_bot, "research")
        self.assertIn("As project lead", self.runs[-1]["text"])
        self.assertNotIn("demo", server.bots.load_defs(data=self.root))
        self.assertEqual(self.post("approve", msg=idx)[0], 200)
        self.assertTrue(server.bots.team(self.root, "acme", {}).get("demo").active)
        self.assertFalse(server.bots.team(self.root).get("demo").active)
        _, rec = self.ask("@research change access", ["TEAM: Access\n1. access: demo | level: full"])
        self.assertNotIn("team", self.bot_msgs(rec)[-1])

    def test_cos_block_becomes_card(self):
        out, rec = self.ask("make cmo faster", [GOOD])
        ev = [e for e in events(out) if "team" in e][-1]
        self.assertEqual((ev["team"]["title"], ev["team"]["status"], ev["team"]["bot"]),
                         ("Faster cmo", "offered", "cos"))
        saved = self.bot_msgs(rec)[-1]
        self.assertEqual(saved["content"], "Lighter model for posts.")
        card = saved["team"]
        self.assertEqual(card["why"], "posts need speed")
        self.assertIn("1. update: cmo | model: fast", card["block"])
        self.assertFalse(card["outside"])
        self.assertEqual(card["lines"][0]["op"], "update")
        self.assertIn("model: auto → fast", card["lines"][0]["rows"])
        self.assertEqual(config.model("acme", "cmo", self.root), "")  # nothing changes before Approve

    def test_self_change_card_and_role_diff(self):
        out, rec = self.ask("@gtm sharpen yourself",
                            ["Done.\n\nTEAM: Sharper\n1. update: gtm | name: Growth | instructions+: Be brief."])
        card = self.card_of(rec)
        self.assertEqual(card["bot"], "gtm")
        line = card["lines"][0]
        self.assertTrue(any(r.startswith("name: ") and r.endswith("→ Growth") for r in line["rows"]))
        self.assertIn("+Be brief.", line["diff"])
        self.assertLessEqual(len(line["diff"]), 40)

    def test_create_card_shows_full_text_and_access_raise_marked(self):
        config.set_choice("access", "approve", "acme/cos", self.root)
        _, rec = self.ask("add an analyst", [CREATE.replace("Runs the numbers.", "Runs the numbers.\n2. access: cmo | level: edits")])
        card = self.card_of(rec)
        self.assertEqual(card["lines"][0]["full"], "Runs the numbers.")
        self.assertIn("access raise", card["lines"][1]["marks"])

    def test_block_cut_from_every_reply_teammate_dropped(self):
        out, rec = self.ask("@gtm x", ["CONSULT @research: rivals?",
                                       "Rivals.\n\nTEAM: Me\n1. update: research | name: R2", "final"])
        self.assertFalse([e for e in events(out) if "team" in e])
        self.assertFalse([m for m in rec["messages"] if "TEAM:" in (m.get("content") or "")])
        self.assertFalse([m for m in rec["messages"] if m.get("team")])
        self.assertNotIn("did not hold up", out)

    def test_bad_block_notice(self):
        out, rec = self.ask("x", ["Sure.\n\nTEAM: T\n1. update: nobody | model: fast"])
        saved = self.bot_msgs(rec)[-1]
        self.assertNotIn("team", saved)
        self.assertEqual(saved["content"], "Sure.")
        self.assertTrue(saved["notices"][0].startswith("The team change did not hold up:"))
        self.assertIn("@nobody is not on the team", saved["notices"][0])
        out, rec = self.ask("x", ["Sure.\n\nTEAM: T"])  # no operation: parse error
        self.assertTrue(self.bot_msgs(rec)[-1]["notices"][0].startswith("The team change did not hold up:"))

    def test_job_and_step_and_shared_drop_block(self):
        with mock.patch.object(server, "_shared_room", return_value=True):
            out, rec = self.ask("x", [GOOD])
        self.assertFalse([e for e in events(out) if "team" in e])
        self.assertFalse([m for m in rec["messages"] if "TEAM:" in (m.get("content") or "") or m.get("team")])
        wf = plans.parse("PLAN: T\nbrief: b\n1. bot: product | output: x\n2. bot: cmo | output: y")
        workflows.save(self.root, dict(workflows.new_run(wf, wf.description, "acme", "acme/general"), chat=CHAT))
        out, rec = self.ask("anything", ["Step.\n\nTEAM: Me\n1. update: product | name: P2"], workflow="next")
        self.assertFalse([e for e in events(out) if "team" in e])
        self.assertFalse([m for m in rec["messages"] if "TEAM:" in (m.get("content") or "") or m.get("team")])

    def test_outside_thread_refuses_create(self):
        server.chat_store.save({"id": CHAT, "room": "acme/general", "outside": True, "messages": [
            {"role": "user", "content": "hi"}, {"role": "assistant", "bot": "cos", "content": "hello"}]})
        out, rec = self.ask("add an analyst", [CREATE])
        saved = self.bot_msgs(rec)[-1]
        self.assertNotIn("team", saved)
        self.assertTrue(saved["notices"][0].startswith("The team change did not hold up:"))
        self.assertIn(team_changes.FRESH_THREAD, saved["notices"][0])

    def test_rules_in_context_for_owner_turn_only(self):
        self.ask("hello", ["hi"])
        self.assertIn(server.TEAM_RULE, self.runs[-1]["text"])
        self.ask("@gtm hello", ["hi"])
        self.assertIn(server.SELF_RULE.format(bot="gtm"), self.runs[-1]["text"])
        self.assertNotIn(server.TEAM_RULE, self.runs[-1]["text"])
        self.assertLess(len(server.TEAM_RULE), 1050)
        # A reply that describes a change without the block raised nothing, and the owner saw a
        # promise with no button (evals --live, 2026-12-11): the rule now says the block is the card.
        self.assertIn("The block is the card", server.TEAM_RULE)
        self.assertIn("write the block instead", server.TEAM_RULE)
        self.assertLess(len(server.SELF_RULE), 400)
        with mock.patch.object(server, "_shared_room", return_value=True):
            self.ask("hello", ["hi"])
        self.assertNotIn("## Team changes", self.runs[-1]["text"])
        self.assertNotIn("## Changing yourself", self.runs[-1]["text"])
        wf = plans.parse("PLAN: T\nbrief: b\n1. bot: product | output: x")
        workflows.save(self.root, dict(workflows.new_run(wf, wf.description, "acme", "acme/general"), chat=CHAT))
        self.ask("anything", ["ok"], workflow="next")
        self.assertNotIn("## Team changes", self.runs[-1]["text"])
        self.assertNotIn("## Changing yourself", self.runs[-1]["text"])

    def test_rule_lists_update_fields_and_stays_short(self):
        self.assertIn("reports_to, skills, default_skill, model, engine, instructions, instructions+",
                      server.TEAM_RULE)
        self.assertLess(len(server.TEAM_RULE), 1050)
        # A reply that describes a change without the block raised nothing, and the owner saw a
        # promise with no button (evals --live, 2026-12-11): the rule now says the block is the card.
        self.assertIn("The block is the card", server.TEAM_RULE)
        self.assertIn("write the block instead", server.TEAM_RULE)

    def test_hop_prompt_has_no_team_rule_and_hop_never_cards(self):
        out, rec = self.ask("hello", ["HANDOFF @cmo: write the copy",
                                      "Copy.\n\nTEAM: Me\n1. update: cmo | model: fast"])
        self.assertIn(server.TEAM_RULE, self.runs[0]["text"])
        self.assertEqual(len(self.runs), 2)
        self.assertNotIn("## Team changes", self.runs[1]["text"])
        self.assertNotIn("## Changing yourself", self.runs[1]["text"])
        self.assertFalse([m for m in rec["messages"] if "TEAM:" in (m.get("content") or "") or m.get("team")])

    @mock.patch("dashboard.server.CHAT_CONSULTS", True)  # the consult machinery team steps use
    def test_followup_prompt_cuts_teammate_block(self):
        out, rec = self.ask("@gtm x", ["CONSULT @research: rivals?",
                                       "Rivals.\n\nTEAM: Me\n1. update: research | name: R2", "final"])
        followup = self.runs[-1]["text"]
        self.assertIn("Your teammates answered", followup)
        self.assertNotIn("TEAM:", followup)
        self.assertNotIn("update: research", followup)

    def test_person_turn_drops_block(self):
        person = {"kind": "person", "id": "p1", "name": "P", "ws": {"acme": "member"}}
        with mock.patch.object(server.rooms, "can_see", return_value=True), \
                mock.patch.object(server.rooms, "chat_visible", return_value=True), \
                mock.patch.object(server, "person_chat_session", return_value=self.sess), \
                mock.patch.object(server.spend, "refusal", return_value=None), \
                mock.patch.object(server.engine_registry, "pick", return_value=_Engine()), \
                mock.patch.object(server.engine_registry, "metered", return_value=False):
            out, rec = self.ask("x", [GOOD], viewer=person)
        self.assertTrue(self.runs, out)
        self.assertNotIn("## Team changes", self.runs[-1]["text"])
        self.assertFalse([e for e in events(out) if "team" in e])
        self.assertFalse([m for m in rec["messages"] if "TEAM:" in (m.get("content") or "") or m.get("team")])
        self.assertNotIn("did not hold up", out)

    def test_card_build_error_still_saves_turn(self):
        with mock.patch.object(server, "_team_card_lines", side_effect=RuntimeError("boom")):
            out, rec = self.ask("make cmo faster", [GOOD])
        saved = self.bot_msgs(rec)[-1]
        self.assertEqual(saved["content"], "Lighter model for posts.")
        self.assertEqual(saved["team"]["lines"], [])
        self.assertEqual(saved["team"]["status"], "offered")

    def test_message_with_only_a_team_card_is_kept(self):
        self.assertTrue(server.chat_store.kept({"team": {"title": "T"}}))

    # -- endpoints ------------------------------------------------------------- #

    def test_approve_once_then_applied(self):
        i = self.offer()
        code, data = self.post("approve", msg=i)
        self.assertEqual(code, 200, data)
        self.assertEqual(data["team"]["status"], "applied")
        self.assertEqual(config.model("acme", "cmo", self.root), "fast")
        card = self.card_of(server.chat_store.load(CHAT))
        self.assertEqual((card["status"], card["card"]), ("applied", f"{CHAT}:{i}"))
        code, data = self.post("approve", msg=i)
        self.assertEqual(code, 409)
        self.assertIn("already applied", data["error"])
        self.assertEqual(self.post("approve", msg=0)[0], 400)
        self.assertEqual(self.post("approve", chat="../x", msg=i)[0], 400)

    def test_approve_refusal_keeps_offer(self):
        i = self.offer()
        from core import bot_store
        with mock.patch.object(team_changes, "apply", return_value="Not applied: op 1: gone"):
            code, data = self.post("approve", msg=i)
        self.assertEqual((code, data["error"]), (409, "Not applied: op 1: gone"))
        self.assertEqual(self.card_of(server.chat_store.load(CHAT))["status"], "offered")
        self.assertEqual(bot_store.history(self.root), [])

    def test_approve_reads_stored_block_and_outside(self):
        i = self.offer(CREATE)
        rec = server.chat_store.load(CHAT)
        rec["outside"] = True  # the thread read outside content after the card was made
        server.chat_store.save(rec)
        code, data = self.post("approve", msg=i)
        self.assertEqual(code, 409)
        self.assertIn(team_changes.FRESH_THREAD, data["error"])
        self.assertFalse((self.root / "team" / "bots" / "data-analyst.md").exists())

    def test_approve_refused_when_workspace_gone(self):
        i = self.offer()
        rec = server.chat_store.load(CHAT)
        rec["room"] = "demo/general"  # a workspace no longer in the tree: never applied to HQ instead
        server.chat_store.save(rec)
        code, data = self.post("approve", msg=i)
        self.assertEqual((code, data["error"]), (409, server.TEAM_GONE))
        self.assertEqual(config.model("acme", "cmo", self.root), "")

    def test_reject_returns_bot(self):
        i = self.offer()
        self.assertEqual(self.post("reject", msg=i), (200, {"ok": True, "bot": "cos"}))
        self.assertEqual(self.card_of(server.chat_store.load(CHAT))["status"], "rejected")
        code, data = self.post("reject", msg=i)
        self.assertEqual(code, 409)
        code, data = self.post("approve", msg=i)
        self.assertEqual(code, 409)
        self.assertIn("rejected", data["error"])

    def test_undo_endpoint(self):
        i = self.offer()
        self.assertEqual(self.post("undo", msg=i)[0], 409)  # not applied yet
        self.post("approve", msg=i)
        code, data = self.post("undo", msg=i)
        self.assertEqual(code, 200, data)
        self.assertEqual(data["team"]["status"], "undone")
        self.assertEqual(config.model("acme", "cmo", self.root), "")
        code, data = self.post("undo", msg=i)
        self.assertEqual(code, 409)

    def test_undo_refused_after_later_change(self):
        i = self.offer()
        self.post("approve", msg=i)
        config.set_choice("models", "strong", "acme/cmo", self.root)
        code, data = self.post("undo", msg=i)
        self.assertEqual(code, 409)
        self.assertIn("Cannot undo", data["error"])
        self.assertEqual(self.card_of(server.chat_store.load(CHAT))["status"], "applied")

    def test_history_undo_by_card(self):
        i = self.offer()
        self.post("approve", msg=i)
        code, data = self.post("undo", msg=i)
        self.assertEqual(code, 200)
        from core import bot_store
        self.assertTrue(bot_store.history(self.root)[-1].get("undone"))


class _Engine:
    id, label, kind = "api:test", "Test API", "api"
    shared_safe, full_disk = True, False
    supports = frozenset({"web", "apps", "folder_edit", "complete"})

    def resolve_model(self, model):
        return model

    def is_fresh(self, session):
        return True


class JobTeamBlock(unittest.TestCase):
    """A job run never carries a TEAM block: cut, no card, no notice; the rule is not in its prompt."""

    def setUp(self):
        from core import folders
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "projects" / "acme" / "team").mkdir(parents=True)
        (self.root / "projects" / "acme" / "project.md").write_text("---\nname: acme\nkind: venture\n---\n")
        self.asks = []
        test = self

        def ask(sess, text, **kw):
            test.asks.append(text)
            yield ("delta", "Week done.\n\nTEAM: Me\n1. update: cmo | model: fast")
            yield ("done", {"cost": 0.01})

        tree = lambda: [{"slug": "acme", "kind": "venture", "type": "project", "profiles": [],  # noqa: E731
                         "folders": folders.load("acme", self.root)["folders"]}]
        for p in [
            mock.patch.object(server, "ROOT", self.root),
            mock.patch.object(server.fileops, "ROOT", self.root),
            mock.patch.object(server.db, "tree", side_effect=tree),
            mock.patch.object(server.db, "posts", return_value=[]),
            mock.patch.object(server.chat_session.ChatSession, "ask", ask),
            mock.patch.object(server.engine_registry, "pick", mock.Mock(return_value=_Engine())),
            mock.patch.object(server.engine_registry, "metered", return_value=True),
            mock.patch.object(server.chat_store, "CHATS_DIR", self.root / "chats"),
            mock.patch.object(server.memory_consolidate, "maybe_start"),
            mock.patch.object(server, "_shared_room", return_value=False),
            mock.patch.object(server.integrations, "api_key", return_value=None),
            mock.patch.dict("os.environ", {"LEOBOT_OWNER_DAILY_CAP": "", "LEOBOT_WORKSPACE_DAILY_CAP": ""}),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def test_job_run_drops_block(self):
        job = {"id": "j1", "name": "weekly", "workspace": "acme", "bot": "cmo", "skill": "positioning",
               "message": "review the week", "schedule": "mon 09:00", "cap": 0.5, "enabled": True, "mode": "auto"}
        out = server.run_job(job, mock.Mock(server_address=("127.0.0.1", 8765)))
        rec = server.chat_store.load(out["chat"])
        self.assertFalse([m for m in rec["messages"] if "TEAM:" in (m.get("content") or "") or m.get("team")])
        self.assertFalse([m for m in rec["messages"] if "did not hold up" in str(m.get("notices"))])
        self.assertNotIn("Changing yourself", self.asks[-1])
        self.assertEqual(config.model("acme", "cmo", self.root), "")

class Setup(_TurnBase):
    """Setup by chat: a bot with no role text, or a DM starting /setup, gets the setup rule."""

    def empty_gtm(self):
        orig = bots.team

        def fake(*a, **k):
            t = copy.copy(orig(*a, **k))
            t.bots = dict(t.bots)
            t.bots["gtm"] = dataclasses.replace(t.bots["gtm"], body="")
            return t
        p = mock.patch.object(server.bots, "team", fake)
        p.start()
        self.addCleanup(p.stop)

    def test_setup_rule_on_empty_body_bot(self):
        self.empty_gtm()
        self.ask("@gtm hello", ["hi"])
        self.assertIn(server.SETUP_RULE.format(bot="gtm"), self.runs[-1]["text"])
        self.assertLess(len(server.SETUP_RULE), 400)
        self.assertIn("ask", server.TEAM_RULE.split("TEAM:")[0])
        self.assertIn("up to three", server.NEW_BOT_RULE)

    def test_slash_setup_in_dm_adds_rule(self):
        self.ask("/setup for posts", ["hi"], room="acme/dm-gtm")
        self.assertIn(server.SETUP_RULE.format(bot="gtm"), self.runs[-1]["text"])
        self.assertNotIn("/setup", self.runs[-1]["text"].split("## ")[0])
        self.ask("/setup", ["hi"], room="acme/dm-cos")
        self.assertIn(server.SETUP_RULE.format(bot="cos"), self.runs[-1]["text"])
        self.assertIn(server.TEAM_RULE, self.runs[-1]["text"])

    def test_setup_rule_absent_otherwise(self):
        self.ask("@gtm hello", ["hi"])
        self.assertNotIn("## Setup", self.runs[-1]["text"])
        self.ask("/setup", ["hi"])  # not a DM
        self.assertNotIn("## Setup", self.runs[-1]["text"])
        with mock.patch.object(server, "_shared_room", return_value=True):
            self.ask("/setup", ["hi"], room="acme/dm-gtm")
        self.assertNotIn("## Setup", self.runs[-1]["text"])

    def test_setup_name_reserved(self):
        skills = Path(self.tmp.name) / "skills"
        for n in ("setup", "demo-skill"):
            (skills / n).mkdir(parents=True)
            (skills / n / "SKILL.md").write_text("---\nname: x\n---\nbody\n")
        with mock.patch.object(skill_loads, "SKILLS_DIR", skills):
            self.assertNotIn("setup", skill_loads.names())
        self.assertIn("setup", workflows.RESERVED)
        self.assertIn("setup", bots.RESERVED_IDS)
        self.assertEqual(workflows.save_template(plans.parse("PLAN: T\nbrief: b\n1. bot: product | output: x"), "setup"),
                         "/setup is reserved.")


if __name__ == "__main__":
    unittest.main()
