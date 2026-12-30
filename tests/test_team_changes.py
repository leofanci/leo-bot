"""core/team_changes.py: extract, parse and check a TEAM: block."""
import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from core import bot_store, bots, memory, rooms, team_changes as tc
from dashboard.engines import config
from dashboard.engines.claude_code import ClaudeCodeEngine

EXAMPLE = """TEAM: Add a data analyst
why: The owner wants numbers work off the research bot
1. create: data-analyst | name: Data Analyst | reports_to: research | skills: market-sizing | model: strong | instructions: Runs the numbers.
2. update: cmo | model: fast | instructions+: Keep posts short.
3. access: data-analyst | level: ask
4. switch: support | on: no
5. channel: t-launch | lead: gtm | members: gtm, social, data-analyst"""


def one(line, title="T"):
    return tc.parse(f"TEAM: {title}\nwhy: w\n1. {line}")


class Base(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(ClaudeCodeEngine, "status", lambda self: {"ok": True})
        p.start()
        self.addCleanup(p.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "projects" / "acme").mkdir(parents=True)

    def team(self):
        defs = bots.load_defs(data=self.root)
        state = {b: True for b in defs}
        state["support"] = True
        return bots.Team(defs, state)

    def check(self, change, proposer="cos", outside=False, access_of=lambda b: "full", ws="acme"):
        if isinstance(change, str):
            change = tc.parse(change)
        return tc.problems(change, proposer, self.team(), ws, outside, access_of, root=self.root)

    def block(self, *lines):
        return "TEAM: t\nwhy: w\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1))


class Parse(unittest.TestCase):
    def test_parse_spec_example(self):
        c = tc.parse(EXAMPLE)
        self.assertEqual(c.title, "Add a data analyst")
        self.assertEqual([o.kind for o in c.ops], ["create", "update", "access", "switch", "channel"])
        self.assertEqual(c.ops[0].target, "data-analyst")
        self.assertEqual(c.ops[0].fields["skills"], ["market-sizing"])
        self.assertEqual(c.ops[0].fields["body"], "Runs the numbers.")
        self.assertEqual(c.ops[1].fields, {"model": "fast", "body_append": "Keep posts short."})
        self.assertEqual(c.ops[2].fields, {"level": "ask"})
        self.assertEqual(c.ops[3].fields, {"on": False})
        self.assertEqual(c.ops[4].target, "t-launch")
        self.assertEqual(c.ops[4].fields, {"lead": "gtm", "members": ["gtm", "social", "data-analyst"]})

    def test_pipe_inside_role_text_kept(self):
        o = one("create: demo | name: Demo | instructions: Use a | b when needed. Then stop.").ops[0]
        self.assertEqual(o.fields["body"], "Use a | b when needed. Then stop.")

    def test_scope_every(self):
        self.assertEqual(one("access: demo | level: edits | scope: every").ops[0].fields["scope"], "every")
        self.assertEqual(one("update: cmo | model: fast | scope: every").ops[0].fields["scope"], "every")
        for bad in ("update: cmo | scope: every | name: X", "access: demo | level: ask | scope: here"):
            with self.assertRaises(ValueError):
                one(bad)

    def test_decorated_head_and_fence(self):
        c = tc.parse("**TEAM: Move**\n**why:** w\n1. switch: support | on: yes")
        self.assertEqual((c.title, c.why, c.ops[0].fields), ("Move", "w", {"on": True}))

    def test_bad_blocks(self):
        for bad, why in (("TEAM: \n1. switch: x | on: no", "title"),
                         ("TEAM: t\nwhy: w", "operations"),
                         ("TEAM: t\n1. fly: x", "start with"),
                         ("TEAM: t\n1. create: | name: A", "names no bot"),
                         ("TEAM: t\n1. switch: x", "needs on"),
                         ("TEAM: t\n1. access: x", "needs a level"),
                         ("TEAM: t\n1. channel: launch | lead: gtm", "t-<name>"),
                         ("TEAM: t\n1. update: cmo", "changes nothing"),
                         ("TEAM: t\n1. update: cmo | colour: red", "no field"),
                         ("TEAM: t\n1. update: cmo | name: A | name: B", "twice"),
                         ("TEAM: t\n1. update: cmo | instructions: a | instructions+: b", "together")):
            with self.assertRaises(ValueError) as cm:
                tc.parse(bad)
            self.assertIn(why, str(cm.exception), bad)
            self.assertNotIn("\n", str(cm.exception))


class Extract(unittest.TestCase):
    def test_extract_block_at_end(self):
        clean, block = tc.extract("Done, see card.\n\n" + EXAMPLE + "\n")
        self.assertEqual(clean, "Done, see card.")
        self.assertTrue(block.startswith("TEAM: Add a data analyst"))
        self.assertEqual(len(tc.parse(block).ops), 5)

    def test_extract_only_at_end(self):
        clean, block = tc.extract("Here:\n```\nTEAM: x\n1. switch: support | on: no\n```\nmore text after")
        self.assertIsNone(block)
        self.assertIn("more text after", clean)
        clean, block = tc.extract("TEAM: x\n1. switch: support | on: no\nand then I said more")
        self.assertIsNone(block)

    def test_fenced_block_cut_with_fence(self):
        clean, block = tc.extract("Plan:\n\n```\nTEAM: x\nwhy: y\n1. switch: support | on: no\n```\n")
        self.assertEqual(clean, "Plan:")
        self.assertIn("switch: support", block)

    def test_no_block(self):
        self.assertEqual(tc.extract("just text"), ("just text", None))
        self.assertEqual(tc.extract(None), ("", None))


class Checks(Base):
    def test_valid_example(self):
        self.assertEqual(self.check(EXAMPLE), [])

    def test_does_not_mutate_team(self):
        t = self.team()
        before = {k: (b.skills, b.reports_to, b.name) for k, b in t.bots.items()}
        tc.problems(tc.parse(EXAMPLE), "cos", t, "acme", False, lambda b: "full", root=self.root)
        self.assertEqual(before, {k: (b.skills, b.reports_to, b.name) for k, b in t.bots.items()})
        self.assertNotIn("data-analyst", t.bots)

    def test_too_many_ops_and_creates(self):
        many = self.block(*[f"create: bot-{i} | name: B{i}" for i in range(5)])
        out = self.check(many)
        self.assertTrue(any("at most 4 new bots" in p for p in out), out)
        many = self.block(*["switch: support | on: no"] * 13)
        self.assertTrue(any("at most 12 operations" in p for p in self.check(many)))

    def test_non_cos_changing_other_bot_refused(self):
        out = self.check(self.block("update: cmo | model: fast"), proposer="gtm")
        self.assertEqual(len(out), 1)
        self.assertIn("only itself", out[0])
        for line in ("create: demo | name: D", "channel: t-x | lead: gtm", "access: gtm | level: ask",
                     "switch: support | on: no"):
            self.assertTrue(self.check(self.block(line), proposer="gtm"), line)

    def test_self_change_allowed_fields_only(self):
        ok = self.block("update: gtm | name: Growth | icon: x | title: t | instructions: new | model: fast"
                        " | scope: every")
        self.assertEqual(self.check(ok, proposer="gtm"), [])
        self.assertEqual(self.check(self.block("update: gtm | instructions+: more"), proposer="gtm"), [])
        for line in ("update: gtm | skills: market-sizing", "update: gtm | reports_to: cmo",
                     "update: gtm | engine: claude-code", "update: gtm | default_skill: launch-plan",
                     "access: gtm | level: edits", "switch: gtm | on: no"):
            self.assertTrue(self.check(self.block(line), proposer="gtm"), line)

    def test_cos_self_change_follows_the_same_keys(self):
        self.assertTrue(self.check(self.block("update: cos | engine: claude-code")))
        self.assertEqual(self.check(self.block("update: cos | model: strong")), [])

    def test_access_above_proposer_refused(self):
        out = self.check(self.block("access: gtm | level: full"), access_of=lambda b: "edits")
        self.assertTrue(any("above" in p for p in out), out)
        self.assertEqual(self.check(self.block("access: gtm | level: edits"), access_of=lambda b: "edits"), [])
        self.assertTrue(self.check(self.block("access: gtm | level: root")))
        self.assertTrue(self.check(self.block("access: nobody | level: ask")))

    def test_outside_refuses_access_body_and_create(self):
        change = tc.parse(self.block("create: demo | name: Demo"))
        bad = tc.problems(change, "cos", self.team(), "acme", True, lambda b: "full", root=self.root)
        self.assertIn(tc.FRESH_THREAD, bad)
        for line in ("access: gtm | level: ask", "update: cmo | instructions: x",
                     "update: cmo | instructions+: x", "update: cmo | skills: market-sizing",
                     "update: cmo | reports_to: ceo"):
            self.assertIn(tc.FRESH_THREAD, self.check(self.block(line), outside=True), line)
        for line in ("update: cmo | model: fast", "switch: support | on: no"):
            self.assertEqual(self.check(self.block(line), outside=True), [], line)
        self.assertEqual(self.check(self.block("update: cmo | model: fast")), [])

    def test_unknown_skill_engine_model_refused(self):
        self.assertTrue(self.check(self.block("update: cmo | model: gpt-x")))
        self.assertTrue(self.check(self.block("update: cmo | skills: no-such-skill")))
        self.assertTrue(self.check(self.block("update: cmo | engine: api:nope")))
        self.assertEqual(self.check(self.block("update: cmo | engine: claude-code")), [])
        for model in ("auto", "fast", "strong"):
            self.assertEqual(self.check(self.block(f"update: cmo | model: {model}")), [], model)
        config.upsert_provider({"id": "acme", "format": "openai", "base_url": "https://example.com/v1",
                                "key": "k", "models": {"fast": "a", "strong": "b"}}, self.root)
        self.assertEqual(self.check(self.block("update: cmo | engine: api:acme")), [])

    def test_engine_configured_but_not_ready_refused(self):
        config.upsert_provider({"id": "acme", "format": "openai", "base_url": "https://example.com/v1",
                                "key": "k", "models": {"fast": "a", "strong": "b"}}, self.root)
        with mock.patch.object(ClaudeCodeEngine, "status", lambda self: {"ok": False}):
            out = self.check(self.block("update: cmo | engine: claude-code"))
        self.assertTrue(any("not set up" in p for p in out), out)

    def test_access_every_capped_in_every_workspace(self):
        line = self.block("access: gtm | level: edits | scope: every")
        # full here, but only ask machine-wide: refused
        config.set_choice("access", "ask", "*/cos", self.root)
        out = self.check(line, access_of=lambda b: "full")
        self.assertTrue(any("some workspace" in p for p in out), out)
        config.set_choice("access", "edits", "*/cos", self.root)
        self.assertEqual(self.check(line, access_of=lambda b: "full"), [])
        config.set_choice("access", "ask", "acme/cos", self.root)  # an override below
        (self.root / "projects" / "acme").mkdir(exist_ok=True)
        out = self.check(line, access_of=lambda b: "full")
        self.assertTrue(out)
        # without scope every only this workspace counts
        self.assertEqual(self.check(self.block("access: gtm | level: edits"), access_of=lambda b: "edits"), [])

    def test_unclosed_fence_not_left_in_clean(self):
        text = "```\ncode line\nTEAM: x\nwhy: y\n1. switch: support | on: no\n```\n"
        clean, block = tc.extract(text)
        self.assertIsNotNone(block)
        self.assertEqual(clean.count("```") % 2, 0, clean)

    def test_unknown_workspace_checked_once(self):
        out = self.check(self.block("switch: support | on: no", "channel: t-x | lead: gtm"), ws="nowhere")
        self.assertEqual([p for p in out if "unknown workspace" in p], ["unknown workspace: nowhere"])
        self.assertEqual(self.check(self.block("update: cmo | name: X"), ws="nowhere"), [])
        self.assertTrue(self.check(self.block("update: cmo | model: fast"), ws="nowhere"))
        self.assertEqual(self.check(self.block("update: cmo | model: fast | scope: every"), ws="nowhere"), [])

    def test_parse_caps_lines(self):
        with self.assertRaises(ValueError):
            tc.parse("TEAM: t\n" + "\n".join(f"{i}. switch: support | on: no" for i in range(1, 50)))

    def test_create_checks(self):
        self.assertTrue(self.check(self.block("create: cos | name: X")))
        self.assertTrue(self.check(self.block("create: positioning | name: X")))
        self.assertTrue(self.check(self.block("create: gtm | name: X")))
        self.assertTrue(self.check(self.block("create: Bad_Id | name: X")))
        self.assertTrue(self.check(self.block("create: demo | name: X | reports_to: nobody")))
        self.assertTrue(self.check(self.block("create: demo | name: X | instructions: " + "x" * 8001)))
        out = self.check(self.block("create: demo | name: X", "create: demo | name: Y"))
        self.assertEqual(len(out), 1)

    def test_skill_shared_across_ops(self):
        out = self.check(self.block("create: a-one | name: A | skills: market-sizing",
                                    "create: a-two | name: B | skills: market-sizing"))
        self.assertEqual(out, [])
        # a move from a shipped card needs no source change
        self.assertEqual(self.check(self.block("create: a-one | name: A | skills: market-sizing")), [])

    def test_channel_member_created_in_same_block_ok(self):
        ok = self.block("create: data-analyst | name: DA", "channel: t-launch | lead: gtm | members: gtm, data-analyst")
        self.assertEqual(self.check(ok), [])
        out = self.check(self.block("channel: t-launch | members: gtm, data-analyst"))
        self.assertTrue(any("@data-analyst" in p for p in out), out)

    def test_channel_member_switched_off(self):
        out = self.check(self.block("switch: social | on: no", "channel: t-x | members: social"))
        self.assertTrue(any("switched off" in p for p in out), out)
        self.assertEqual(self.check(self.block("switch: social | on: yes", "channel: t-x | members: social")), [])

    def test_channel_unknown_workspace(self):
        self.assertTrue(self.check(self.block("channel: t-x | lead: gtm"), ws="nowhere"))

    def test_reports_to_loop_refused(self):
        out = self.check(self.block("update: research | reports_to: cmo", "update: cmo | reports_to: research"))
        self.assertTrue(any("loop" in p for p in out), out)
        out = self.check(self.block("create: a-one | name: A", "update: cos | reports_to: a-one"))
        self.assertTrue(out)

    def test_default_skill_must_stay_in_skills(self):
        out = self.check(self.block("update: gtm | skills: market-sizing | default_skill: launch-plan"))
        self.assertTrue(any("default skill" in p for p in out), out)

    def test_cos_switch_off_refused(self):
        self.assertTrue(self.check(self.block("switch: cos | on: no")))

    def test_problems_name_the_operation(self):
        out = self.check(self.block("switch: support | on: no", "update: cmo | model: nope"))
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("op 2:"), out)


class ApplyUndo(Base):
    def run_card(self, *lines, card="c:1", proposer="cos"):
        change = tc.parse(self.block(*lines))
        return tc.apply(change, proposer, "acme", self.root, False, lambda b: "full", card=card)

    def hist(self):
        return bot_store.history(self.root)

    def test_apply_all_or_nothing(self):
        change = tc.parse(self.block("create: data-analyst | name: DA", "update: cmo | model: fast",
                                     "switch: support | on: no"))
        # the bot is gone between drafting and Approve: nothing is written
        change = tc.Change(change.title, change.why, change.ops + (tc.Op("update", "ghost", {"name": "X"}),))
        out = tc.apply(change, "cos", "acme", self.root, False, lambda b: "full", card="c:1")
        self.assertIsInstance(out, str)
        self.assertFalse((self.root / "team" / "bots" / "data-analyst.md").exists())
        self.assertFalse((self.root / "team" / "engines.json").exists())
        self.assertFalse((self.root / "projects" / "acme" / "team" / "state.json").exists())
        self.assertEqual(self.hist(), [])

    def test_write_error_restores_files(self):
        state = self.root / "projects" / "acme" / "team" / "state.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text('{"active": {"cmo": true}}\n')
        config.set_choice("models", "strong", "acme/gtm", self.root)
        eng = self.root / "team" / "engines.json"
        before = (state.read_bytes(), eng.read_bytes())
        with mock.patch.object(rooms, "_save_topics", side_effect=OSError("disk")):
            out = self.run_card("create: data-analyst | name: DA | model: fast", "switch: social | on: no",
                                "update: cmo | model: fast", "channel: t-launch | lead: gtm")
        self.assertIsInstance(out, str)
        self.assertFalse((self.root / "team" / "bots" / "data-analyst.md").exists())
        self.assertEqual((state.read_bytes(), eng.read_bytes()), before)
        self.assertEqual(self.hist(), [])

    def test_create_card_starts_active(self):
        self.run_card("create: data-analyst | name: DA", card="c:1")
        state = json.loads((self.root / "projects" / "acme" / "team" / "state.json").read_text())
        self.assertTrue(state["active"].get("data-analyst"))
        self.assertTrue(bots.team(self.root, "acme", {}).bots["data-analyst"].active)
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertFalse((self.root / "team" / "bots" / "data-analyst.md").exists())

    def test_empty_card_refused(self):
        self.assertIsInstance(self.run_card("switch: social | on: no", card=""), str)

    def test_undo_malformed_row_refused_not_crashed(self):
        # Owner-write history rows are shaped {"op","target","after"}, with no "file"/"key": if one
        # ever reached undo() (e.g. a stale card id), it must refuse cleanly, never raise.
        bot_store.record("owner", [{"op": "create", "target": "data-analyst", "after": {}}], self.root)
        self.assertEqual(tc.undo("owner", self.root), "Cannot undo: the history for this change is malformed.")

    def test_undo_rejects_path_traversal_in_history_file(self):
        bot_store.record("c:2", [{"op": "switch", "target": "cmo", "file": "../../etc/passwd",
                                  "key": "active:cmo", "before": True, "after": False}], self.root)
        self.assertEqual(tc.undo("c:2", self.root), "Cannot undo: the history for this change is malformed.")

    def test_undo_same_key_twice(self):
        self.run_card("update: cmo | model: fast", "update: cmo | model: strong", card="c:1")
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertEqual(config.load(self.root)["models"], {})

    def test_undo_two_role_text_appends(self):
        before = bots.load_defs(data=self.root)["cmo"].body
        self.run_card("update: cmo | instructions+: One.", "update: cmo | instructions+: Two.", card="c:1")
        self.assertTrue(bots.load_defs(data=self.root)["cmo"].body.endswith("Two."))
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertEqual(bots.load_defs(data=self.root)["cmo"].body, before)

    def test_undo_new_channel_then_second_op(self):
        self.run_card("channel: t-launch | lead: gtm", "channel: t-launch | members: gtm, cmo", card="c:1")
        self.assertEqual(rooms._load_topics("acme", self.root)[0]["members"], ["gtm", "cmo"])
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertEqual(rooms._load_topics("acme", self.root), [])

    def test_undo_midway_failure_restores(self):
        self.run_card("create: data-analyst | name: DA", "switch: social | on: no", card="c:1")
        state = self.root / "projects" / "acme" / "team" / "state.json"
        before = state.read_bytes()
        with mock.patch.object(bot_store, "delete", side_effect=OSError("disk")):
            out = tc.undo("c:1", self.root)
        self.assertIn("Not undone", out)
        self.assertEqual(state.read_bytes(), before)
        self.assertTrue((self.root / "team" / "bots" / "data-analyst.md").exists())

    def test_stale_second_card_refused(self):
        a = self.run_card("create: data-analyst | name: DA", card="c:1")
        self.assertIsInstance(a, list)
        b = self.run_card("create: data-analyst | name: Other", card="c:2")
        self.assertIsInstance(b, str)
        self.assertIn("already exists", b)
        self.assertEqual(len(self.hist()), 1)

    def test_undo_restores_each_store(self):
        before_body = bots.load_defs(data=self.root)["cmo"].body
        out = self.run_card("update: cmo | instructions+: Keep posts short.",
                            "update: cmo | model: fast",
                            "switch: social | on: no",
                            "channel: t-launch | lead: gtm | members: gtm, cmo")
        self.assertIsInstance(out, list)
        self.assertTrue(bots.load_defs(data=self.root)["cmo"].body.endswith("Keep posts short."))
        self.assertEqual(config.load(self.root)["models"], {"acme/cmo": "fast"})
        self.assertFalse(bots.load_state(self.root, "acme", {})["social"])
        self.assertEqual([r["name"] for r in rooms._load_topics("acme", self.root)], ["launch"])
        for o in out:
            self.assertEqual(set(o), {"op", "target", "file", "key", "before", "after"})
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertEqual(bots.load_defs(data=self.root)["cmo"].body, before_body)
        self.assertFalse((self.root / "team" / "bots" / "cmo.md").exists())
        self.assertEqual(config.load(self.root)["models"], {})
        self.assertEqual(rooms._load_topics("acme", self.root), [])
        raw = json.loads((self.root / "projects" / "acme" / "team" / "state.json").read_text())
        self.assertNotIn("social", raw["active"])
        self.assertIn("already", tc.undo("c:1", self.root))

    def test_undo_refused_after_later_change(self):
        self.run_card("update: cmo | model: fast", card="c:1")
        config.set_choice("models", "strong", "acme/cmo", self.root)
        out = tc.undo("c:1", self.root)
        self.assertIsInstance(out, str)
        self.assertIn("cmo", out)
        self.assertEqual(config.load(self.root)["models"], {"acme/cmo": "strong"})
        self.assertIsNone(bot_store.history(self.root)[0].get("undone"))

    def test_undo_create_only_while_unused(self):
        self.run_card("create: data-analyst | name: DA | model: fast", card="c:1")
        self.run_card("create: demo | name: Demo", card="c:2")
        self.assertIsNone(tc.undo("c:2", self.root))
        self.assertFalse((self.root / "team" / "bots" / "demo.md").exists())
        mem = memory.memory_path("data-analyst", "acme", self.root)
        mem.parent.mkdir(parents=True, exist_ok=True)
        mem.write_text("- fact: x\n")
        out = tc.undo("c:1", self.root)
        self.assertIn("Delete", out)
        self.assertTrue((self.root / "team" / "bots" / "data-analyst.md").exists())
        mem.unlink()
        chats = self.root / "chats"
        chats.mkdir()
        (chats / "a.json").write_text(json.dumps({"id": "a", "messages": [{"role": "assistant", "bot": "data-analyst", "content": "hi"}]}))
        self.assertIn("Delete", tc.undo("c:1", self.root))
        (chats / "a.json").unlink()
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertFalse((self.root / "team" / "bots" / "data-analyst.md").exists())
        self.assertEqual(config.load(self.root)["models"], {})

    def test_undo_new_channel_only_while_empty(self):
        self.run_card("channel: t-launch | lead: gtm | members: gtm, cmo",
                      "update: cmo | model: fast", card="c:1")
        chats = self.root / "chats"
        chats.mkdir()
        (chats / "a.json").write_text(json.dumps({"id": "a", "room": "acme/t-launch",
                                                  "messages": [{"role": "user", "content": "hi"}]}))
        out = tc.undo("c:1", self.root)
        self.assertIn("launch", out)
        self.assertEqual([r["name"] for r in rooms._load_topics("acme", self.root)], ["launch"])
        self.assertEqual(config.load(self.root)["models"], {})  # the other op still restored
        (chats / "a.json").unlink()
        self.run_card("channel: t-two | lead: gtm", card="c:2")
        self.assertIsNone(tc.undo("c:2", self.root))
        self.assertEqual([r["name"] for r in rooms._load_topics("acme", self.root)], ["launch"])

    def test_channel_update_undo(self):
        rooms.save_topic("acme", "launch", ["gtm"], "gtm", self.root)
        self.run_card("channel: t-launch | members: gtm, cmo", card="c:1")
        self.assertEqual(rooms._load_topics("acme", self.root)[0]["members"], ["gtm", "cmo"])
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertEqual(rooms._load_topics("acme", self.root)[0]["members"], ["gtm"])

    def test_skill_move_needs_no_source_overlay(self):
        owner = next(b.id for b in bots.load_defs(data=self.root).values() if "market-sizing" in b.skills)
        out = self.run_card("create: a-one | name: A | skills: market-sizing")
        self.assertIsInstance(out, list)
        self.assertFalse((self.root / "team" / "bots" / f"{owner}.md").exists())
        self.assertEqual(bots.load_defs(data=self.root)["a-one"].skills, ("market-sizing",))

    def test_access_scope_every_and_undo(self):
        # @cos holds the default, Full access, so it may lower cmo's level everywhere.
        out = self.run_card("access: cmo | level: edits | scope: every", card="c:1")
        self.assertIsInstance(out, list, out)
        self.assertEqual(config.load(self.root)["access"], {"*/cmo": "edits"})
        self.assertIsNone(tc.undo("c:1", self.root))
        self.assertEqual(config.load(self.root)["access"], {})


if __name__ == "__main__":
    unittest.main()
