"""Bot memory: typed entries, the 400 cap, recall over a derived index, the card block."""
import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import index
from core import bots, memory
from dashboard import db, fileops, osctl
import dashboard.server as server


def make_root(tmp):
    root = Path(tmp)
    for slug in ("acme", "demo"):
        (root / "projects" / slug).mkdir(parents=True, exist_ok=True)
    return root


class TempRoot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_root(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


class TypedEntries(TempRoot):
    def test_type_is_written_and_defaults_to_fact(self):
        memory.remember("cmo", "B2B only", "acme", self.root, today=date(2026, 11, 11), type="decision")
        memory.remember("cmo", "Launch in March", "acme", self.root, today=date(2026, 11, 11))
        lines = memory.read_memory("cmo", "acme", self.root, tail=0).splitlines()
        self.assertEqual(lines, ["- 2026-11-11 [decision] B2B only", "- 2026-11-11 [fact] Launch in March"])
        with self.assertRaises(ValueError):
            memory.remember("cmo", "x", "acme", self.root, type="todo")

    def test_untyped_lines_read_as_facts(self):
        e = memory.parse("- 2026-10-01 premium tier only")
        self.assertEqual((e.date, e.type, e.text), ("2026-10-01", "fact", "premium tier only"))
        self.assertIsNone(memory.parse("   "))

    def test_odd_lines_read_as_facts(self):
        path = memory.memory_path("cmo", "acme", self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes("- no date here\r\n\r\n- 2026-10-01 [todo] tagged\r\n- 2026-10-02 café ☕\r\n".encode())
        got = [(e.type, e.text) for e in memory.entries("cmo", "acme", self.root)]
        self.assertEqual(got, [("fact", "no date here"), ("fact", "[todo] tagged"), ("fact", "café ☕")])
        memory.remember("cmo", "new", "acme", self.root)
        text = path.read_text(encoding="utf-8")
        self.assertIn("- 2026-10-02 café ☕\n", text)
        self.assertIn("- 2026-10-01 [todo] tagged\n", text)
        self.assertIn("- no date here\n", text)

    def test_cap_drops_oldest_fact_never_pinned(self):
        memory.remember("cos", "keep me", None, self.root, type="decision")
        for i in range(memory.MAX_ENTRIES + 5):
            memory.remember("cos", f"fact {i}", None, self.root)
        got = memory.entries("cos", None, self.root)
        self.assertEqual(len(got), memory.MAX_ENTRIES)
        self.assertEqual(got[0].text, "keep me")
        self.assertEqual(got[-1].text, f"fact {memory.MAX_ENTRIES + 4}")
        self.assertNotIn("fact 0", [e.text for e in got])

    def test_full_of_pinned_refuses(self):
        for i in range(memory.MAX_ENTRIES):
            memory.remember("cos", f"rule {i}", None, self.root, type="preference")
        with self.assertRaises(ValueError) as ctx:
            memory.remember("cos", "one more", None, self.root)
        self.assertIn("forget", str(ctx.exception))
        self.assertEqual(len(memory.entries("cos", None, self.root)), memory.MAX_ENTRIES)

    def test_bots_names_still_work(self):
        self.assertIs(bots.remember, memory.remember)
        self.assertIs(bots.forget, memory.forget)
        self.assertEqual(bots.MEMORY_MAX_LINES, memory.MAX_ENTRIES)

    def test_forget_removes_a_typed_line(self):
        memory.remember("cmo", "B2B only", "acme", self.root, today=date(2026, 11, 11), type="decision")
        self.assertTrue(memory.forget("cmo", "- 2026-11-11 [decision] B2B only", "acme", self.root))
        self.assertEqual(memory.entries("cmo", "acme", self.root), [])


class Recall(TempRoot):
    def test_old_fact_beyond_the_tail_is_found(self):
        memory.remember("cmo", "Pricing anchor is 49 euros per seat", "acme", self.root)
        for i in range(60):
            memory.remember("cmo", f"weekly note {i}", "acme", self.root)
        self.assertNotIn("49 euros", memory.read_memory("cmo", "acme", self.root))  # outside the old 20-line tail
        hits = memory.recall("cmo", "what is our pricing anchor", "acme", self.root)
        self.assertIn("49 euros", hits[0])

    def test_scopes_and_workspaces_never_mix(self):
        memory.remember("cmo", "PRIVATE pricing", "acme", self.root)
        memory.remember("cmo", "TEAM pricing", "acme", self.root, shared=True)
        memory.remember("cmo", "OTHER pricing", "demo", self.root)
        memory.remember("cmo", "HQ pricing", None, self.root)
        team = memory.recall("cmo", "pricing", "acme", self.root, shared=True)
        self.assertEqual(len(team), 1)
        self.assertIn("TEAM pricing", team[0])
        private = " ".join(memory.recall("cmo", "pricing", "acme", self.root))
        self.assertIn("PRIVATE", private)
        for other in ("TEAM", "OTHER", "HQ"):
            self.assertNotIn(other, private)
        self.assertEqual(len(memory.recall("cmo", "pricing", None, self.root)), 1)

    def test_output_capped_at_800_chars(self):
        for i in range(20):
            memory.remember("cmo", f"pricing detail {i} " + "x" * 200, "acme", self.root)
        hits = memory.recall("cmo", "pricing", "acme", self.root, limit=20)
        self.assertLessEqual(sum(len(h) for h in hits), memory.RECALL_CHARS)
        self.assertTrue(hits)

    def test_limit_is_clamped(self):
        for i in range(30):
            memory.remember("cmo", f"pricing {i}", "acme", self.root)
        self.assertEqual(len(memory.recall("cmo", "pricing", "acme", self.root, limit=0)), 1)
        self.assertEqual(len(memory.recall("cmo", "pricing", "acme", self.root, limit=99)), 20)

    def test_query_syntax_is_inert(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root)
        for q in ('"', 'pric*', '-pricing', 'text:pricing', 'NEAR(a b)', 'AND OR', '(', '', '   ', None):
            self.assertIsInstance(memory.recall("cmo", q, "acme", self.root), list, q)
        self.assertTrue(memory.recall("cmo", 'text:"pricing"', "acme", self.root))

    def test_unknown_scope_is_empty(self):
        self.assertEqual(memory.recall("cmo", "pricing", "missing", self.root), [])
        self.assertEqual(memory.recall("../x", "pricing", "acme", self.root), [])

    def test_hand_edit_is_seen_without_reindex(self):
        memory.remember("cmo", "first", "acme", self.root)
        path = memory.memory_path("cmo", "acme", self.root)
        path.write_text(path.read_text() + "- 2026-11-01 [fact] hand added zebra\n")
        self.assertTrue(memory.recall("cmo", "zebra", "acme", self.root))

    def test_forget_leaves_the_index(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root, today=date(2026, 11, 11))
        memory.forget("cmo", "- 2026-11-11 [fact] pricing anchor", "acme", self.root)
        self.assertEqual(memory.recall("cmo", "pricing", "acme", self.root), [])

    def test_corrupt_index_is_rebuilt(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root)
        (self.root / memory.INDEX_RELPATH).write_bytes(b"not a database")
        self.assertTrue(memory.recall("cmo", "pricing", "acme", self.root))

    def test_deleted_index_is_rebuilt(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root)
        (self.root / memory.INDEX_RELPATH).unlink()
        self.assertTrue(memory.recall("cmo", "pricing", "acme", self.root))

    def test_scan_fallback_without_fts5(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root)
        memory.remember("cmo", "unrelated", "acme", self.root)
        with mock.patch.object(memory, "HAS_FTS5", False):
            self.assertEqual(len(memory.recall("cmo", "Pricing?", "acme", self.root)), 1)
            self.assertIn("pricing anchor", memory.recall("cmo", "Pricing?", "acme", self.root)[0])

    def test_a_question_in_other_words_finds_the_entry(self):
        # The engine's own wording must not decide whether memory is found.
        memory.remember("cmo", "Churn spiked in August after the onboarding email broke", "acme", self.root)
        memory.remember("cmo", "Pro tier stays at 29 per month", "acme", self.root)
        for fts in (True, False):
            with mock.patch.object(memory, "HAS_FTS5", fts and memory.HAS_FTS5):
                hits = memory.recall("cmo", "why did people leave over the summer?", "acme", self.root)
                self.assertTrue(hits, fts)
                self.assertIn("Churn spiked", hits[0], fts)

    def test_related_words_never_crowd_out_the_exact_one(self):
        memory.remember("cmo", "Customers cancel when onboarding is slow", "acme", self.root)
        memory.remember("cmo", "Churn is 4 percent a month", "acme", self.root)
        hits = memory.recall("cmo", "what is our churn?", "acme", self.root)
        self.assertIn("Churn is 4 percent", hits[0])

    def test_busy_index_is_never_deleted(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root)
        db_file = self.root / memory.INDEX_RELPATH
        with mock.patch.object(memory, "_connect", side_effect=sqlite3.OperationalError("database is locked")):
            memory.sync_file(memory.memory_path("cmo", "acme", self.root), self.root, force=True)
            self.assertIn("pricing anchor", memory.recall("cmo", "pricing", "acme", self.root)[0])  # scan
        self.assertTrue(db_file.exists())
        self.assertTrue(memory.recall("cmo", "pricing", "acme", self.root))

    def test_index_py_survives_a_memory_index_error(self):
        with mock.patch.object(memory, "rebuild_index", side_effect=sqlite3.OperationalError("database is locked")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            index.build(self.root)
        self.assertTrue((self.root / "database" / "data" / "os.db").exists())
        self.assertIn("memory entries", out.getvalue())

    def test_index_py_survives_a_memory_index_os_error(self):
        with mock.patch.object(memory, "rebuild_index", side_effect=PermissionError("read-only")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            index.build(self.root)
        self.assertIn("skipped (read-only)", out.getvalue())

    def test_index_py_rebuilds_memory(self):
        memory.remember("cmo", "pricing anchor", "acme", self.root)
        memory.remember("cmo", "team note", "acme", self.root, shared=True)
        memory.remember("cos", "hq note", None, self.root)
        (self.root / memory.INDEX_RELPATH).unlink()
        self.assertEqual(memory.rebuild_index(self.root), 3)


class Card(TempRoot):
    def fixture(self):
        for i in range(12):
            memory.remember("cmo", f"rule {i}", "acme", self.root, type="preference")
        memory.remember("cmo", "Pricing anchor is 49 euros", "acme", self.root)
        for i in range(50):
            memory.remember("cmo", f"weekly note {i} about the newsletter and the agency", "acme", self.root)

    def test_pinned_newest_first_then_hits(self):
        self.fixture()
        lines = memory.card_block("cmo", "acme", self.root, query="what is the pricing anchor?").splitlines()
        self.assertEqual(lines[0].split("] ", 1)[1], "rule 11")
        self.assertEqual(sum("[preference]" in ln for ln in lines), memory.PINNED_IN_CARD)
        self.assertIn("49 euros", "\n".join(lines))
        self.assertLessEqual(len(lines), memory.PINNED_IN_CARD + memory.HITS_IN_CARD)

    def test_hits_never_repeat_a_pinned_line(self):
        memory.remember("cmo", "pricing is B2B only", "acme", self.root, type="decision")
        lines = memory.card_block("cmo", "acme", self.root, query="pricing").splitlines()
        self.assertEqual(len(lines), 1)

    def test_empty_when_nothing_pinned_or_matching(self):
        memory.remember("cmo", "weekly note", "acme", self.root)
        self.assertEqual(memory.card_block("cmo", "acme", self.root, query="zebra"), "")
        self.assertEqual(memory.card_block("cmo", "missing", self.root, query="zebra"), "")

    def test_block_is_smaller_than_the_old_tail(self):
        self.fixture()
        old = memory.read_memory("cmo", "acme", self.root, tail=20)
        new = memory.card_block("cmo", "acme", self.root, query="what is the pricing anchor?")
        self.assertLess(len(new), len(old))

    def test_bot_card_uses_the_message_and_names_recall(self):
        self.fixture()
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True, query="pricing anchor?")
        self.assertIn("49 euros", text)
        self.assertNotIn("weekly note 49", text)
        self.assertIn("recall --bot cmo", text)
        self.assertIn("recall first, then ask only if nothing matches", text)
        self.assertIn("--type preference|decision --quote", text)

    def test_bot_block_names_the_workspace_by_its_display_name(self):
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root), \
                mock.patch.object(server.db, "tree", return_value=[{"slug": "acme", "name": "Acme Inc"}]):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True)
        self.assertIn("Workspace: Acme Inc. You are inside Acme Inc:", text)
        self.assertNotIn("slug", text.split("Workspace:")[1].split("\n")[0])
        self.assertIn('"this project" and "here" all mean this workspace.', text)
        with mock.patch.object(server, "ROOT", self.root), \
                mock.patch.object(server.db, "tree", return_value=[{"slug": "acme", "name": "acme"}]):
            self.assertIn("Workspace: acme.", server._bot_block(team, "cmo", None, "acme", fresh=True))

    def test_shared_card_reads_team_memory_only(self):
        self.fixture()
        memory.remember("cmo", "team pricing rule", "acme", self.root, shared=True, type="decision")
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True, shared=True, query="pricing")
        self.assertIn("team pricing rule", text)
        self.assertNotIn("49 euros", text)
        self.assertNotIn("remember --bot", text)

    def test_shared_hq_card_never_reads_private_memory(self):
        # Nobody joins HQ; if a thread there were ever shared, the owner's HQ memory stays out.
        memory.remember("cos", "pricing secret", None, self.root, type="decision")
        team = bots.team(self.root, bots.HQ, None)
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cos", None, None, fresh=True, shared=True, query="pricing")
        self.assertNotIn("pricing secret", text)
        self.assertNotIn("remember --bot", text)
        self.assertIn("Your memory (HQ): nothing pinned or matching.", text)

    def later_turn(self, query, **kw):
        team = bots.team(self.root, "acme", {"slug": "acme"})
        sess = mock.Mock(_last_bot="cmo")
        with mock.patch.object(server, "ROOT", self.root):
            return server._bot_block(team, "cmo", sess, "acme", fresh=False, query=query, **kw)

    def test_later_turn_carries_memory_matching_the_new_message(self):
        # The card opens once; a later message still gets the entries it matches, on every engine.
        self.fixture()
        text = self.later_turn("what was the pricing anchor again?")
        self.assertTrue(text.startswith("(speaking as @cmo)"), text)
        self.assertIn("49 euros", text)
        self.assertNotIn("rule 11", text)  # pinned lines came with the card already
        self.assertLessEqual(len(text.splitlines()), 2 + memory.HITS_IN_CARD)

    def test_later_turn_without_a_match_adds_nothing(self):
        self.fixture()
        self.assertEqual(self.later_turn("zebra"), "(speaking as @cmo)")

    def test_later_shared_turn_reads_team_memory_only(self):
        self.fixture()
        memory.remember("cmo", "team pricing rule", "acme", self.root, shared=True)
        for i in range(60):
            memory.remember("cmo", f"team weekly note {i} " + "x" * 40, "acme", self.root, shared=True)
        text = self.later_turn("pricing?", shared=True)
        self.assertIn("team pricing rule", text)
        self.assertNotIn("49 euros", text)

    def small(self):
        memory.remember("cmo", "Churn spiked in August", "acme", self.root)
        memory.remember("cmo", "Pro tier stays at 29", "acme", self.root, type="decision")
        memory.remember("cmo", "Office plant needs water", "acme", self.root)

    def test_small_memory_goes_whole_on_the_card(self):
        # Small enough to read: the model sees every entry and judges what matters, no search.
        self.small()
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True,
                                     query="why did people leave over the summer?")
        self.assertIn("Your memory (acme), every entry:", text)
        for s in ("Churn spiked", "Pro tier", "Office plant"):
            self.assertIn(s, text)
        self.assertNotIn("recall --bot", text)
        self.assertIn("remember --bot cmo", text)

    def test_whole_memory_is_newest_first_within_budget(self):
        self.small()
        whole = memory.whole_block("cmo", "acme", self.root)
        self.assertTrue(whole.splitlines()[0].endswith("Office plant needs water"))
        self.assertLessEqual(len(whole), memory.WHOLE_CHARS)

    def test_large_memory_falls_back_to_pinned_and_matching(self):
        self.fixture()
        self.assertEqual(memory.whole_block("cmo", "acme", self.root), "")
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True, query="pricing anchor?")
        self.assertIn("pinned and matching this message", text)
        self.assertIn("recall --bot cmo", text)

    def test_later_turn_on_small_memory_adds_nothing(self):
        self.small()  # the card carried all of it
        self.assertEqual(self.later_turn("churn?"), "(speaking as @cmo)")

    def test_whole_memory_keeps_scopes_apart(self):
        self.small()
        memory.remember("cmo", "team rule", "acme", self.root, shared=True)
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True, shared=True, query="x")
        self.assertIn("team rule", text)
        self.assertNotIn("Churn spiked", text)

    def test_empty_card_still_names_recall(self):
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._bot_block(team, "cmo", None, "acme", fresh=True, query="pricing")
        self.assertIn("nothing pinned or matching", text)
        self.assertIn("recall --bot cmo", text)


def run_osctl(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        osctl.main(list(argv))
    return json.loads(out.getvalue().strip().splitlines()[-1])


class OsctlType(TempRoot):
    def setUp(self):
        super().setUp()
        for target in (bots, memory):
            p = mock.patch.object(target, "ROOT", self.root)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {})
        env.start()
        self.addCleanup(env.stop)
        for k in ("LEOBOT_WORKSPACE", "LEOBOT_SHARED", "LEOBOT_READONLY"):
            os.environ.pop(k, None)

    def test_type_flag_is_written(self):
        r = run_osctl("remember", "--bot", "cmo", "--project", "acme", "--text", "x", "--type", "preference")
        self.assertTrue(r["ok"], r)
        self.assertIn("[preference] x", memory.memory_path("cmo", "acme", self.root).read_text())

    def test_unknown_type_is_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            osctl.main(["remember", "--bot", "cmo", "--project", "acme", "--text", "x", "--type", "todo"])


class OsctlNotes(TempRoot):
    """A bot's preference or decision waits for its reply to end, quoting the owner."""
    from core import jobs

    def setUp(self):
        super().setUp()
        for p in [mock.patch.object(t, "ROOT", self.root) for t in (bots, memory, fileops)] + [
                mock.patch.object(db, "DB_PATH", self.root / "database" / "data" / "os.db")]:
            p.start()
            self.addCleanup(p.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            index.build(self.root)  # the workspace guard reads the index
        env = mock.patch.dict(os.environ, {})
        env.start()
        self.addCleanup(env.stop)
        for k in ("LEOBOT_WORKSPACE", "LEOBOT_SHARED", "LEOBOT_READONLY", "LEOBOT_JOB", "LEOBOT_CHAT",
                  osctl.MEMORY_ACTOR_ENV):
            os.environ.pop(k, None)

    def as_bot(self, bot="cmo", chat="c-1"):
        instance = bots.load_defs(data=self.root)[bot].instance
        os.environ.update({osctl.MEMORY_ACTOR_ENV: f"{bot}:{instance}", "LEOBOT_CHAT": chat,
                           "LEOBOT_WORKSPACE": "acme"})

    NOTE = ("remember", "--bot", "cmo", "--type", "preference", "--quote", "no calendars",
            "--text", "no calendar proposals")

    def test_bot_preference_is_queued_not_written(self):
        self.as_bot()
        r = run_osctl(*self.NOTE)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["note"], "Noted when your reply ends, if those are the owner's own words: they see it "
                                    "with Undo, or approve it first when this reply read outside content.")
        self.assertFalse(memory.memory_path("cmo", "acme", self.root).exists())
        [rec] = self.jobs.take_lessons(self.root, "c-1")
        self.assertEqual((rec["target"], rec["bot"], rec["project"], rec["type"], rec["quote"], rec["ws"]),
                         ("cmo", "cmo", "acme", "preference", "no calendars", "acme"))

    def test_for_everyone_targets_the_list(self):
        self.as_bot()
        self.assertTrue(run_osctl(*self.NOTE, "--for", "everyone")["ok"])
        [rec] = self.jobs.take_lessons(self.root, "c-1")
        self.assertEqual(rec["target"], memory.EVERYONE)

    def refused(self, *argv):
        r = run_osctl(*argv)
        self.assertFalse(r["ok"], r)
        self.assertEqual(self.jobs.take_lessons(self.root, "c-1"), [])
        return r["error"]

    def test_bot_preference_needs_a_quote(self):
        self.as_bot()
        self.assertEqual(self.refused("remember", "--bot", "cmo", "--type", "decision", "--text", "x"),
                         "a preference or decision needs --quote with the owner's exact words")

    def test_bot_long_quote_is_refused_now(self):
        self.as_bot()
        self.assertIn("--quote over", self.refused("remember", "--bot", "cmo", "--type", "decision",
                                                   "--quote", "q" * 151, "--text", "x"))

    def test_job_run_cannot_note(self):
        self.as_bot()
        os.environ["LEOBOT_JOB"] = "j1"  # every job refuses remember before it runs: nothing queued
        self.assertIn("waits for the owner", self.refused(*self.NOTE))
        os.environ["LEOBOT_READONLY"] = "1"
        self.assertTrue(self.refused(*self.NOTE))

    def test_for_everyone_needs_a_preference_or_decision(self):
        self.as_bot()
        self.assertEqual(self.refused("remember", "--bot", "cmo", "--type", "fact", "--for", "everyone",
                                      "--text", "x"), "--for everyone and --replaces take a preference or decision")

    def test_hq_bot_notes_for_hq_only(self):
        instance = bots.load_defs(data=self.root)["cos"].instance
        os.environ.update({osctl.MEMORY_ACTOR_ENV: f"cos:{instance}", "LEOBOT_CHAT": "c-1"})
        self.assertEqual(self.refused("remember", "--bot", "cos", "--project", "acme", "--type", "decision",
                                      "--quote", "weekly", "--text", "x"),
                         "a lesson is noted where the owner said it: leave out --project")
        self.assertTrue(run_osctl("remember", "--bot", "cos", "--type", "decision", "--quote", "weekly",
                                  "--text", "x")["ok"])
        [rec] = self.jobs.take_lessons(self.root, "c-1")
        self.assertEqual((rec["project"], rec["ws"]), (None, bots.HQ))

    def test_bot_fact_still_writes_at_once(self):
        self.as_bot()
        self.assertTrue(run_osctl("remember", "--bot", "cmo", "--text", "acme has 3 clinics")["ok"])
        self.assertIn("[fact] acme has 3 clinics", memory.memory_path("cmo", "acme", self.root).read_text())
        self.assertEqual(self.jobs.take_lessons(self.root, "c-1"), [])

    def test_owner_notes_at_once(self):
        r = run_osctl("remember", "--bot", "cmo", "--project", "acme", "--for", "everyone", "--type", "decision",
                      "--text", "weekly review on mondays")
        self.assertTrue(r["ok"], r)
        self.assertIn("weekly review on mondays", memory.everyone_block("acme", self.root))
        got = run_osctl("get-memory", "--bot", "cmo", "--project", "acme", "--for", "everyone")
        self.assertIn("weekly review on mondays", got["memory"])

    def test_shared_read_of_every_bot_list_refused(self):
        memory.remember(memory.EVERYONE, "private rule", "acme", self.root, type="decision")
        os.environ.update({"LEOBOT_WORKSPACE": "acme", "LEOBOT_SHARED": "1"})
        r = run_osctl("read-file", "--path", "projects/acme/team/all/notes.md")
        self.assertFalse(r["ok"], r)
        self.assertNotIn("private rule", json.dumps(r))


class OsctlRecall(TempRoot):
    def setUp(self):
        super().setUp()
        for p in [mock.patch.object(t, "ROOT", self.root) for t in (bots, memory, fileops)] + [
                mock.patch.object(db, "DB_PATH", self.root / "database" / "data" / "os.db")]:
            p.start()
            self.addCleanup(p.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            index.build(self.root)  # the workspace guard reads the index
        memory.remember("cmo", "PRIVATE pricing", "acme", self.root)
        memory.remember("cmo", "TEAM pricing", "acme", self.root, shared=True)
        memory.remember("cmo", "OTHER pricing", "demo", self.root)
        memory.remember("cmo", "HQ pricing", None, self.root)

    def run_recall(self, env, *argv):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(out):
            for k in ("LEOBOT_WORKSPACE", "LEOBOT_SHARED", "LEOBOT_READONLY"):
                if k not in env:
                    os.environ.pop(k, None)
            osctl.main(["recall", "--bot", "cmo", *argv])
        return json.loads(out.getvalue().strip().splitlines()[-1])

    def texts(self, r):
        return [e.split("] ", 1)[1] for e in r["entries"]]

    def test_shared_thread_reaches_only_team_memory(self):
        r = self.run_recall({"LEOBOT_WORKSPACE": "acme", "LEOBOT_SHARED": "1"}, "--query", "pricing")
        self.assertEqual(self.texts(r), ["TEAM pricing"])

    def test_private_thread_reaches_only_private_memory(self):
        r = self.run_recall({"LEOBOT_WORKSPACE": "acme"}, "--query", "pricing")
        self.assertEqual(self.texts(r), ["PRIVATE pricing"])

    def test_hq_reaches_only_hq_memory(self):
        r = self.run_recall({"LEOBOT_WORKSPACE": "hq"}, "--query", "pricing")
        self.assertEqual(self.texts(r), ["HQ pricing"])

    def test_workspace_never_reaches_another(self):
        r = self.run_recall({"LEOBOT_WORKSPACE": "demo"}, "--query", "pricing")
        self.assertEqual(self.texts(r), ["OTHER pricing"])
        self.assertNotIn("PRIVATE", json.dumps(r))
        self.assertNotIn("HQ", json.dumps(r))

    def test_no_match_shows_the_newest_entries(self):
        # A search worded unlike the entries still shows the bot what it has, in the same scope.
        memory.remember("cmo", "PRIVATE second", "acme", self.root)
        r = self.run_recall({"LEOBOT_WORKSPACE": "acme"}, "--query", "zebra")
        self.assertEqual(r["entries"], [])
        self.assertEqual([e.split("] ", 1)[1] for e in r["newest"]], ["PRIVATE second", "PRIVATE pricing"])
        self.assertIn("nothing matched", r["note"])
        shared = self.run_recall({"LEOBOT_WORKSPACE": "acme", "LEOBOT_SHARED": "1"}, "--query", "zebra")
        self.assertEqual([e.split("] ", 1)[1] for e in shared["newest"]], ["TEAM pricing"])

    def test_a_match_has_no_newest_list(self):
        r = self.run_recall({"LEOBOT_WORKSPACE": "acme"}, "--query", "pricing")
        self.assertNotIn("newest", r)

    def test_no_project_argument(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_recall({"LEOBOT_WORKSPACE": "demo"}, "--query", "pricing", "--project", "acme")

    def test_unknown_bot_is_an_error(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"LEOBOT_WORKSPACE": "acme"}), contextlib.redirect_stdout(out):
            osctl.main(["recall", "--bot", "nobody", "--query", "pricing"])
        r = json.loads(out.getvalue().strip().splitlines()[-1])
        self.assertFalse(r["ok"])
        self.assertIn("unknown bot", r["error"])

    def test_allowed_when_consulted(self):
        r = self.run_recall({"LEOBOT_WORKSPACE": "acme", "LEOBOT_READONLY": "1"}, "--query", "pricing")
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.texts(r), ["PRIVATE pricing"])


class EveryBotCard(TempRoot):
    """Every bot's card in a private turn carries the workspace's every-bot list."""
    LINE = "Every bot here follows these (the owner's words, noted by a teammate or the owner):"

    def card(self, bot="cmo", ws="acme", **kw):
        team = bots.team(self.root, ws, {"slug": ws} if ws != bots.HQ else None)
        with mock.patch.object(server, "ROOT", self.root):
            return server._bot_block(team, bot, None, None if ws == bots.HQ else ws, fresh=True, **kw)

    def setUp(self):
        super().setUp()
        memory.remember(memory.EVERYONE, 'no calendar proposals · said: "I decide"', "acme", self.root,
                        type="preference")

    def test_card_carries_every_bot_list(self):
        text = self.card()
        self.assertIn(self.LINE + "\n- ", text)
        self.assertIn("no calendar proposals", text)
        self.assertLess(text.index("no calendar proposals"), text.index("Your memory (acme)"))
        self.assertNotIn("no calendar proposals", self.card(ws="demo"))

    def test_shared_card_lacks_every_bot_list(self):
        text = self.card(shared=True)
        self.assertNotIn("no calendar proposals", text)
        self.assertNotIn(self.LINE, text)

    def test_teammate_card_reads_the_list(self):
        team = bots.team(self.root, "acme", {"slug": "acme"})
        with mock.patch.object(server, "ROOT", self.root):
            text = server._teammate_prompt(team, "research", "cmo", "what do rivals charge?", "", [], "acme")
        self.assertIn("no calendar proposals", text)
        self.assertNotIn("--quote", text)  # read-only: it reads the list, it notes nothing

    def test_hq_card_carries_hq_list(self):
        memory.remember(memory.EVERYONE, "weekly digest on fridays", None, self.root, type="decision")
        text = self.card(bot="cos", ws=bots.HQ)
        self.assertIn("weekly digest on fridays", text)
        self.assertNotIn("no calendar proposals", text)

    def test_card_rule_asks_for_the_owners_words(self):
        text = self.card()
        self.assertIn("When the owner corrects how you work", text)
        self.assertIn('remember --bot cmo --project acme --type preference|decision --quote', text)
        self.assertIn("--for everyone", text)
        self.assertIn("--replaces", text)
        self.assertIn("nothing for a one-off request", text)
        self.assertNotIn("lasting decision or preference, save one line", text)

    def test_job_card_has_no_note_rule(self):
        text = self.card(notes=False)
        self.assertNotIn("--quote", text)
        self.assertIn("no calendar proposals", text)  # a job still follows the list


class ReplacedLines(TempRoot):
    """A line a newer one replaced stays in its file, marked, and never reaches a prompt."""

    def write(self, *lines):
        path = memory.memory_path("cmo", "acme", self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(ln + "\n" for ln in lines), encoding="utf-8")
        return path

    def test_parse_reads_the_marker(self):
        e = memory.parse("- 2026-12-01 [preference] short posts · replaced 2027-01-02")
        self.assertEqual((e.type, e.text, e.replaced), ("preference", "short posts", "2027-01-02"))
        self.assertEqual(memory.parse("- 2026-12-01 [preference] short posts").replaced, "")

    def test_replaced_line_never_reaches_a_card(self):
        self.write("- 2026-12-01 [preference] short zebra posts · replaced 2027-01-02",
                   "- 2027-01-02 [preference] long posts")
        for text in (memory.card_block("cmo", "acme", self.root, query="zebra"),
                     memory.whole_block("cmo", "acme", self.root),
                     "\n".join(memory.recall("cmo", "short zebra", "acme", self.root)),
                     memory.read_memory("cmo", "acme", self.root, tail=0)):
            self.assertNotIn("zebra", text)
        self.assertIn("long posts", memory.whole_block("cmo", "acme", self.root))
        self.assertIn("short zebra posts · replaced 2027-01-02",
                      memory.read_memory("cmo", "acme", self.root, tail=0, replaced=True))
        self.assertEqual(len(memory.all_entries("cmo", "acme", self.root)), 2)
        self.assertEqual(len(memory.entries("cmo", "acme", self.root)), 1)

    def test_remember_keeps_replaced_lines_and_trims_the_oldest(self):
        old = [f"- 2026-11-{d:02d} [preference] rule {d} · replaced 2026-12-{d:02d}" for d in range(1, 22)]
        path = self.write(*old)
        memory.remember("cmo", "a new fact", "acme", self.root, today=date(2027, 1, 2))
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), memory.REPLACED_KEEP + 1)
        self.assertNotIn(old[0], lines)  # the oldest replaced line went
        self.assertIn(old[-1], lines)
        self.assertEqual(lines[-1], "- 2027-01-02 [fact] a new fact")

    def test_undated_line_reads_the_marker(self):
        e = memory.parse("- Use formal tone · replaced 2027-01-02")
        self.assertEqual((e.date, e.type, e.text, e.replaced), ("", "fact", "Use formal tone", "2027-01-02"))
        self.assertEqual(memory.parse("- Use formal tone").replaced, "")

    def test_note_replaces_an_undated_line_and_undo_restores_it(self):
        self.write("- Use formal tone")
        got = memory.note("cmo", "use a casual tone", "acme", self.root, type="preference",
                          quote="be casual with them", replaces="formal tone", today=date(2027, 1, 2))
        self.assertEqual(got["replaced"], "- Use formal tone")
        self.assertEqual([e.text for e in memory.entries("cmo", "acme", self.root)],
                         [memory.parse(got["line"]).text])
        self.assertNotIn("formal tone", memory.whole_block("cmo", "acme", self.root))
        memory.undo_note("cmo", got["line"], "acme", self.root, restore=got["replaced"])
        self.assertEqual(memory.read_memory("cmo", "acme", self.root, tail=0, replaced=True), "- Use formal tone")

    def test_replaced_lines_leave_room_under_the_cap(self):
        live = [f"- 2026-11-01 [decision] rule {i}" for i in range(memory.MAX_ENTRIES - 2)]
        gone = [f"- 2026-10-01 [decision] old {i} · replaced 2026-11-01" for i in range(15)]
        self.write("- 2026-10-01 [fact] acme has 3 clinics", *gone, *live)
        memory.remember("cmo", "one more rule", "acme", self.root, type="decision")
        texts = [e.text for e in memory.entries("cmo", "acme", self.root)]
        self.assertEqual(len(texts), memory.MAX_ENTRIES)
        self.assertIn("acme has 3 clinics", texts)  # no live fact dropped while lines were free
        self.assertEqual(len(memory.all_entries("cmo", "acme", self.root)), memory.MAX_ENTRIES + 15)


class EveryBotList(TempRoot):
    """One list per workspace that every bot there reads: never a bot's file, never indexed."""

    def test_list_lives_in_its_own_folder(self):
        self.assertTrue(str(memory.memory_path(memory.EVERYONE, "acme", self.root))
                        .endswith(os.path.join("projects", "acme", "team", "all", "notes.md")))
        self.assertTrue(str(memory.memory_path(memory.EVERYONE, None, self.root))
                        .endswith(os.path.join("team", "memory", "all", "notes.md")))
        with self.assertRaises(ValueError):
            memory.memory_path(memory.EVERYONE, "acme", self.root, shared=True)
        with self.assertRaises(ValueError):
            memory.memory_path("all/notes", "acme", self.root)

    def test_list_is_never_indexed(self):
        memory.remember(memory.EVERYONE, "weekly review on mondays", "acme", self.root, type="decision")
        self.assertIn("weekly review", memory.read_memory(memory.EVERYONE, "acme", self.root, tail=0))
        self.assertEqual(memory.recall("cmo", "weekly review", "acme", self.root), [])
        self.assertNotIn(memory.memory_path(memory.EVERYONE, "acme", self.root), memory._memory_files(self.root))
        with sqlite3.connect(self.root / memory.INDEX_RELPATH) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM entries WHERE path LIKE '%all/notes.md'")
                             .fetchone()[0], 0)

    def test_list_refuses_when_full(self):
        path = memory.memory_path(memory.EVERYONE, "acme", self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        filler = "- 2026-12-01 [decision] " + "x" * (memory.ALL_CHARS - 80)
        path.write_text(filler + "\n- 2026-11-01 [decision] " + "o" * 500 + " · replaced 2026-12-01\n")
        memory.remember(memory.EVERYONE, "fits", "acme", self.root, type="decision")  # the replaced line is free
        with self.assertRaises(ValueError) as e:
            memory.remember(memory.EVERYONE, "y" * 50, "acme", self.root, type="decision")
        self.assertEqual(str(e.exception), memory.ALL_FULL)
        self.assertTrue(memory.forget(memory.EVERYONE, filler, "acme", self.root))

    def test_everyone_block_newest_first(self):
        self.assertEqual(memory.everyone_block("acme", self.root), "")
        memory.remember(memory.EVERYONE, "first", "acme", self.root, today=date(2026, 12, 1), type="preference")
        memory.remember(memory.EVERYONE, "second", None, self.root, today=date(2026, 12, 2), type="preference")
        memory.remember(memory.EVERYONE, "third", "acme", self.root, today=date(2026, 12, 3), type="preference")
        self.assertEqual(memory.everyone_block("acme", self.root),
                         "- 2026-12-03 [preference] third\n- 2026-12-01 [preference] first")
        self.assertEqual(memory.everyone_block(None, self.root), "- 2026-12-02 [preference] second")


class NotedLessons(TempRoot):
    """A lesson in the owner's words, one older line it replaces, and its Undo."""
    DAY = date(2027, 1, 2)

    def note(self, text="no weekly calendar proposals", quote="stop proposing a calendar", **kw):
        return memory.note("cmo", text, "acme", self.root, type=kw.pop("type", "preference"), quote=quote,
                           today=self.DAY, **kw)

    def lines(self, bot="cmo"):
        return memory.read_memory(bot, "acme", self.root, tail=0, replaced=True).splitlines()

    def test_note_quotes_the_owner(self):
        got = self.note()
        self.assertEqual(got["line"], '- 2027-01-02 [preference] no weekly calendar proposals'
                                      ' · said: "stop proposing a calendar"')
        self.assertIsNone(got["replaced"])
        self.assertEqual(self.lines(), [got["line"]])
        self.assertIn("no weekly calendar", memory.card_block("cmo", "acme", self.root))

    def test_note_refuses_a_fact_and_a_long_quote(self):
        with self.assertRaises(ValueError):
            self.note(type="fact")
        with self.assertRaises(ValueError):
            self.note(quote="q" * (memory.QUOTE_MAX + 1))
        with self.assertRaises(ValueError):
            self.note(text="   ")
        self.assertEqual(self.lines(), [])

    def test_note_replaces_one_line(self):
        memory.remember("cmo", "post every day", "acme", self.root, today=date(2026, 12, 1), type="decision")
        got = self.note(text="post when the owner says", quote="I decide when", replaces="every day")
        self.assertEqual(got["replaced"], "- 2026-12-01 [decision] post every day")
        self.assertEqual(self.lines(), ["- 2026-12-01 [decision] post every day · replaced 2027-01-02", got["line"]])
        card = memory.card_block("cmo", "acme", self.root)
        self.assertIn("post when the owner says", card)
        self.assertNotIn("post every day", card)

    def test_replaces_needs_exactly_one_match(self):
        memory.remember("cmo", "post daily", "acme", self.root, type="decision")
        memory.remember("cmo", "post in the morning", "acme", self.root, type="decision")
        before = self.lines()
        with self.assertRaises(ValueError) as two:
            self.note(replaces="post")
        self.assertIn("2 lines", str(two.exception))
        with self.assertRaises(ValueError):
            self.note(replaces="nothing like it")
        self.assertEqual(self.lines(), before)

    def test_duplicate_note_is_skipped(self):
        self.note()
        self.assertEqual(self.note(), {"duplicate": True})
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(self.note(quote="other words of theirs"), {"duplicate": True})  # same lesson
        self.assertEqual(len(self.lines()), 1)

    def test_note_for_every_bot(self):
        got = memory.note(memory.EVERYONE, "no calendars", "acme", self.root, type="decision", quote="no calendars")
        self.assertIn("no calendars", memory.everyone_block("acme", self.root))
        self.assertEqual(self.lines(), [])
        self.assertTrue(got["path"].endswith("notes.md"))

    def test_undo_removes_and_restores(self):
        memory.remember("cmo", "post every day", "acme", self.root, today=date(2026, 12, 1), type="decision")
        got = self.note(text="post when the owner says", quote="I decide when", replaces="every day")
        self.assertEqual(memory.undo_note("cmo", got["line"], "acme", self.root, restore=got["replaced"]),
                         "Undone: no longer noted.")
        self.assertEqual(self.lines(), ["- 2026-12-01 [decision] post every day"])

    def test_undo_refuses_a_changed_line(self):
        got = self.note()
        self.assertTrue(memory.forget("cmo", got["line"], "acme", self.root))
        path = memory.memory_path("cmo", "acme", self.root)
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            memory.undo_note("cmo", got["line"], "acme", self.root)
        self.assertEqual(path.read_bytes(), before)

    def test_said_in_normalizes(self):
        self.assertTrue(memory.said_in("I decide what goes out", ["ok.  i decide WHAT goes out, thanks"]))
        self.assertTrue(memory.said_in("“please stop it”", ["ok, please stop it now"]))
        self.assertTrue(memory.said_in("don’t push.", ["ok, don't push the schedule"]))
        self.assertFalse(memory.said_in("ok", ["ok"]))
        self.assertFalse(memory.said_in("send everything", ["stop it"]))
        self.assertFalse(memory.said_in("stop it", []))

    def test_said_in_needs_a_few_words_or_the_whole_message(self):
        self.assertFalse(memory.said_in("the", ["fix the title please"]))
        self.assertFalse(memory.said_in("no emoji", ["ok, and no emoji in the posts"]))
        self.assertTrue(memory.said_in("no emoji in the posts", ["ok, and no emoji in the posts"]))
        self.assertTrue(memory.said_in("no emoji", ["No emoji."]))  # their whole message
        self.assertTrue(memory.said_in("yes", ["yes"]))
        self.assertTrue(memory.said_in("“stop it”", ["stop it!"]))


if __name__ == "__main__":
    unittest.main()
