"""A lesson a bot noted (osctl remember --quote) is checked against the owner's own words when
its reply ends, saved, and shown with Undo."""
import io
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from core import approvals, bots, jobs, memory
import dashboard.server as server
from tests import test_jobs_server as job_tests
from tests import test_server_people as http

WS = job_tests.WS


class NoteTurn(unittest.TestCase):
    setUp = job_tests.JobTurn.setUp  # its throwaway data folder and fake engine, not its tests

    def lesson(self, **kw):
        return {"bot": "cmo", "instance": bots.load_defs(data=self.root)["cmo"].instance, "target": "cmo",
                "project": WS, "type": "preference", "text": "no calendar proposals",
                "quote": "I decide what goes out", "replaces": None, **kw}

    def owner_ask(self, msg, lessons=(), room=f"{WS}/dm-cmo", **body):
        """An owner turn whose bot ran `osctl remember --quote` (simulated: queued lessons)."""
        test = self

        def ask(sess, text, **kw):
            for rec in lessons:
                jobs.add_lesson(test.root, {"chat": sess.session_id, "ws": WS, **rec})
            yield ("delta", "Understood.")
            yield ("done", {"cost": 0.01})
        h = server.Handler.__new__(server.Handler)
        h.wfile = io.BytesIO()
        h.server = self.srv
        h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
        made = []

        def session(*a, **k):
            made.append(server.chat_session.ChatSession(repo_dir=".", rail=""))
            return made[-1]
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask), \
                mock.patch.object(server, "get_chat_session", side_effect=session):
            h._handle_ask({"messages": [{"role": "user", "content": msg}], "room_id": room, **body})
        return made[-1].session_id, h.wfile.getvalue().decode()

    def thread(self, *messages):
        """A saved thread holding `messages` ((role, content, extra) tuples); its id."""
        chat = str(uuid.uuid4())
        server.chat_store.save({"id": chat, "title": "t", "created": 0, "shared": False, "room": f"{WS}/dm-cmo",
                                "messages": [{"role": r, "content": c, "ts": 0, **x} for r, c, x in messages]})
        return chat

    def collect(self, chat, user_msg, *lessons, allowed=True, outside=False, since=0.0, held=None):
        for rec in lessons:
            jobs.add_lesson(self.root, {"chat": chat, "ws": WS, **rec})
        said = []
        cards, waiting = server._note_receipts_for_turn(chat, WS, {"id": f"{WS}/dm-cmo"}, "cmo", allowed,
                                                        said.append, user_msg, outside=outside, since=since)
        if held is not None:
            held.extend(waiting)
        else:
            self.assertEqual(waiting, [])
        return cards, said

    def cmo_lines(self):
        return memory.read_memory("cmo", WS, self.root, tail=0, replaced=True).splitlines()

    def test_lesson_is_saved_at_turn_end_with_an_undo(self):
        chat, out = self.owner_ask("stop proposing a calendar, I decide what goes out", [self.lesson()])
        [line] = self.cmo_lines()
        self.assertTrue(line.endswith('[preference] no calendar proposals · said: "I decide what goes out"'))
        [rec] = approvals.receipts(self.root, WS)
        self.assertEqual((rec["kind"], rec["chat"], rec["bot"], rec["note"]),
                         (approvals.NOTE, chat, "cmo", {"for": "cmo", "quote": "I decide what goes out"}))
        self.assertEqual(rec["preview"]["title"], "Noted for @cmo")
        self.assertEqual(rec["result"], "@cmo reads this from now on.")
        self.assertIn(["You said", '"I decide what goes out"'], rec["preview"]["fields"])
        self.assertIn('"job_receipts"', out)
        self.assertEqual(jobs.take_lessons(self.root, chat), [])
        done = approvals.undo_receipt(rec["id"], server._undo_apply, self.root)
        self.assertEqual((done["status"], done["result"]), ("undone", "Undone: no longer noted."))
        self.assertEqual(self.cmo_lines(), [])

    def test_every_bot_lesson_goes_to_the_list(self):
        self.owner_ask("none of you should propose calendars. I decide what goes out",
                       [self.lesson(target=memory.EVERYONE)])
        self.assertIn("no calendar proposals", memory.everyone_block(WS, self.root))
        self.assertEqual(self.cmo_lines(), [])
        [rec] = approvals.receipts(self.root, WS)
        self.assertEqual(rec["preview"]["title"], f"Noted for every bot in {WS}")
        self.assertEqual(rec["result"], "Every bot here reads this from now on.")
        self.assertEqual(rec["note"]["for"], "everyone")

    def test_quote_from_a_bot_reply_is_not_noted(self):
        chat = self.thread(("user", "what should we post?", {}),
                           ("assistant", "Maybe: I decide what goes out", {"bot": "cmo"}))
        cards, said = self.collect(chat, "ok thanks", self.lesson())
        self.assertEqual((cards, self.cmo_lines()), ([], []))
        self.assertEqual(said, ["Not noted: those words are not in your messages."])

    def test_auto_messages_are_not_sources(self):
        chat = self.thread(("user", "/review I decide what goes out", {"auto": True}),
                           ("user", "from a guest: I decide what goes out", {"by": "p1"}))
        cards, said = self.collect(chat, "ok", self.lesson())
        self.assertEqual(cards, [])
        self.assertEqual(said, ["Not noted: those words are not in your messages."])

    def test_earlier_owner_message_counts(self):
        chat = self.thread(("user", "stop it. I decide what goes out", {}), ("assistant", "ok", {"bot": "cmo"}))
        cards, said = self.collect(chat, "and remember that", self.lesson())
        self.assertEqual((len(cards), said), (1, []))

    def test_same_lesson_twice_is_one_receipt(self):
        self.owner_ask("I decide what goes out", [self.lesson(), self.lesson()])
        self.assertEqual(len(self.cmo_lines()), 1)
        self.assertEqual(len(approvals.receipts(self.root, WS)), 1)

    def test_replaces_shows_and_undo_restores(self):
        memory.remember("cmo", "post every day", WS, self.root, type="decision")
        chat = self.thread()
        [rec], _ = self.collect(chat, "I decide what goes out", self.lesson(replaces="every day"))
        self.assertIn("post every day", dict(rec["preview"]["fields"])["Replaces"])
        approvals.undo_receipt(rec["id"], server._undo_apply, self.root)
        self.assertEqual([ln.split("] ", 1)[1] for ln in self.cmo_lines()], ["post every day"])

    def test_old_note_receipt_points_to_memory(self):
        [rec], _ = self.collect(self.thread(), "I decide what goes out", self.lesson())
        with self.assertRaises(ValueError) as old:
            approvals.undo_receipt(rec["id"], server._undo_apply, self.root, now=rec["created"] + approvals.RECEIPT_TTL + 1)
        self.assertEqual(str(old.exception), "too old to undo: forget it in Settings, the bot's Memory")
        self.assertEqual(len(self.cmo_lines()), 1)

    def test_outside_turn_holds_the_lesson_for_approval(self):
        held = []
        cards, said = self.collect(self.thread(), "I decide what goes out", self.lesson(), outside=True, held=held)
        self.assertEqual((cards, said, self.cmo_lines()), ([], [], []))  # nothing saved before Approve
        [card] = held
        self.assertEqual((card["kind"], card["status"], card["preview"]["title"]),
                         (approvals.LESSON, "pending", "Note for @cmo?"))
        self.assertEqual(dict(card["preview"]["fields"])["Read outside content"], "yes")
        self.assertEqual([a["id"] for a in approvals.pending(self.root, WS)], [card["id"]])
        out = server._approve_lesson_card(card["id"])
        self.assertEqual((out["status"], out["result"]), ("done", "Noted for @cmo. Forget it in Settings, the bot's Memory."))
        [line] = self.cmo_lines()
        self.assertTrue(line.endswith('no calendar proposals · said: "I decide what goes out"'))
        with self.assertRaises(server._AppRefused):
            server._approve_lesson_card(card["id"])  # once
        self.assertEqual(len(self.cmo_lines()), 1)

    def test_held_lesson_skipped_saves_nothing(self):
        held = []
        self.collect(self.thread(), "I decide what goes out", self.lesson(target=memory.EVERYONE), outside=True,
                     held=held)
        self.assertEqual(held[0]["preview"]["title"], f"Note for every bot in {WS}?")
        approvals.reject(held[0]["id"], self.root)
        self.assertEqual(memory.everyone_block(WS, self.root), "")

    def test_held_lesson_quote_is_still_checked(self):
        held = []
        cards, said = self.collect(self.thread(), "ok", self.lesson(), outside=True, held=held)
        self.assertEqual((cards, held), ([], []))
        self.assertEqual(said, [server.NOT_SAID])

    def test_a_lesson_an_earlier_turn_left_is_held(self):
        chat, held = self.thread(), []
        jobs.add_lesson(self.root, {"chat": chat, "ws": WS, **self.lesson()}, now=time.time() - 100)
        cards, said = self.collect(chat, "I decide what goes out", since=time.time() - 50, held=held)
        self.assertEqual((cards, said, self.cmo_lines()), ([], [], []))
        self.assertEqual(len(held), 1)

    def test_turns_that_may_not_note_say_so(self):
        chat = self.thread()
        cards, said = self.collect(chat, "I decide what goes out", self.lesson(), allowed=False)
        self.assertEqual((cards, said, self.cmo_lines()), ([], [server.NOT_HERE], []))
        self.assertEqual(jobs.take_lessons(self.root, chat), [])

    def test_canned_messages_are_not_the_owners_words(self):
        for body in ({"canned": True}, {"approval": "approved"}):
            approvals_before = len(approvals.receipts(self.root, WS))
            chat, out = self.owner_ask("Yes, approved. I decide what goes out", [self.lesson()], **body)
            self.assertEqual(self.cmo_lines(), [], body)
            self.assertEqual(len(approvals.receipts(self.root, WS)), approvals_before)
            self.assertIn("Not noted: those words are not in your messages.", out)
            [asked] = [m for m in server.chat_store.load(chat)["messages"] if m["role"] == "user"]
            self.assertTrue(asked.get("auto"), body)

    def test_client_sends_bot_written_text_as_canned(self):
        js = (Path(__file__).resolve().parents[1] / "dashboard" / "app.js").read_text(encoding="utf-8")
        for part in ("send(task, { canned: true });",  # Ask @teammate: a bot's HANDOFF text
                     "done, I logged in to ${host}`, { canned: true });",
                     '{ reply_in_thread: true, ...(note ? {} : { canned: true }) }',
                     '["app_action", "job", "contradiction", "verdict", "lesson"].includes(a.kind)',
                     "So does a lesson a bot noted after reading outside content."):  # Approvals intro
            self.assertTrue(part in js, part)

    def test_full_list_is_a_notice(self):
        path = memory.memory_path(memory.EVERYONE, WS, self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("- 2026-12-01 [decision] " + "x" * (memory.ALL_CHARS - 30) + "\n")
        cards, said = self.collect(self.thread(), "I decide what goes out", self.lesson(target=memory.EVERYONE))
        self.assertEqual(cards, [])
        self.assertEqual(said, [f"Not noted: {memory.ALL_FULL}"])

    def test_a_bot_changed_since_is_not_noted(self):
        cards, said = self.collect(self.thread(), "I decide what goes out", self.lesson(instance="old"))
        self.assertEqual(cards, [])
        self.assertTrue(said[0].startswith("Not noted: bot changed"))

    def test_record_turn_marks_auto_messages(self):
        sess = server.chat_session.ChatSession(repo_dir=".", rail="")
        sess.session_id = str(uuid.uuid4())
        server.chat_store._record_turn(sess, (WS,), "/review the week", "ok", bot="cmo", auto=True)
        server.chat_store._record_turn(sess, (WS,), "thanks", "ok", bot="cmo")
        asked = [m for m in server.chat_store.load(sess.session_id)["messages"] if m["role"] == "user"]
        self.assertEqual([m.get("auto") for m in asked], [True, None])



class EveryBotListApi(http.Base):
    """Settings reads and edits the list every bot in a workspace reads (scope=all)."""

    def call(self, method, path, body=None):
        with mock.patch.object(server.memory_consolidate, "maybe_start") as start:
            code, got, _ = http.request(method, path, body, owner=True)
        self.assertFalse(start.called)  # the list is never consolidated
        return code, got

    def test_memory_api_reads_and_writes_the_list(self):
        code, got = self.call("POST", "/api/memory", {"ws": "acme", "bot": "cmo", "scope": "all",
                                                      "text": "weekly review on mondays", "type": "decision"})
        self.assertEqual(code, 200, got)
        [line] = got["lines"]
        self.assertTrue(line.endswith("[decision] weekly review on mondays"))
        self.assertIn("weekly review on mondays", memory.everyone_block("acme", self.root))
        self.assertEqual(memory.read_memory("cmo", "acme", self.root, tail=0), "")
        code, got = self.call("GET", "/api/memory?ws=acme&bot=cmo&scope=all")
        self.assertEqual((code, got["lines"]), (200, [line]))
        code, got = self.call("POST", "/api/memory/delete", {"ws": "acme", "bot": "cmo", "scope": "all", "line": line})
        self.assertEqual((code, got["lines"]), (200, []))

    def test_memory_api_list_takes_a_preference_or_decision(self):
        code, got = self.call("POST", "/api/memory", {"ws": "acme", "bot": "cmo", "scope": "all",
                                                      "text": "acme has 3 clinics", "type": "fact"})
        self.assertEqual(code, 400, got)
        self.assertEqual(memory.everyone_block("acme", self.root), "")

    def test_memory_api_hq_list(self):
        code, got = self.call("POST", "/api/memory", {"ws": "hq", "bot": "cos", "scope": "all",
                                                      "text": "weekly digest on fridays", "type": "decision"})
        self.assertEqual(code, 200, got)
        self.assertIn("weekly digest on fridays", memory.everyone_block(None, self.root))

    def test_memory_api_shows_replaced_lines(self):
        memory.remember("cmo", "post every day", "acme", self.root, type="decision")
        memory.note("cmo", "post twice a week", "acme", self.root, type="decision", quote="twice a week",
                    replaces="every day")
        code, got = self.call("GET", "/api/memory?ws=acme&bot=cmo")
        self.assertEqual(code, 200, got)
        self.assertEqual(len(got["lines"]), 2)
        self.assertRegex(got["lines"][0], r"post every day · replaced \d{4}-\d{2}-\d{2}$")
        code, got = self.call("POST", "/api/memory/delete", {"ws": "acme", "bot": "cmo", "line": got["lines"][0]})
        self.assertEqual((code, len(got["lines"])), (200, 1))


if __name__ == "__main__":
    unittest.main()
