"""A reply being written shows no bot until the server names the one answering.

The page used to label the new reply with the room's lead (else the Chief of Staff) and
repaint it when the server's first event named the real bot: a tag, the last bot to speak
in the thread or a skill's owner showed the wrong face for an instant."""
import re
import unittest
from pathlib import Path

DASH = Path(__file__).resolve().parents[1] / "dashboard"
JS = (DASH / "app.js").read_text(encoding="utf-8")
CSS = (DASH / "app.css").read_text(encoding="utf-8").replace(" ", "")


def _body(start, end="\n  }\n"):
    i = JS.index(start)
    return JS[i:JS.index(end, i)]


class TestReplyWaitsForItsBot(unittest.TestCase):
    def test_new_reply_row_guesses_no_bot(self):
        body = _body("const startReply = info => {", "\n    };\n")
        self.assertNotIn('addMsg("assistant", "", null', body)
        self.assertIn('room.lead : false', body)

    def test_a_dm_names_its_bot_at_once(self):
        # A DM answers only as its own bot (server _route_dm): no wait there.
        body = _body("const startReply = info => {", "\n    };\n")
        self.assertRegex(body, r'kind === "dm" \? room\.lead : false')

    def test_pending_row_is_marked_and_left_unlabelled(self):
        body = _body("function addMsg(role, text, bot")
        self.assertIn("bot === false", body)
        self.assertIn('classList.add("unnamed")', body)

    def test_naming_the_bot_clears_the_mark(self):
        body = _body("function botLabel(div, bot")
        self.assertIn('classList.remove("unnamed")', body)

    def test_a_reply_no_bot_was_named_for_gets_the_room_lead_at_the_end(self):
        # A zero-model line (_sse_message) or an early error sends no bot event.
        body = _body("async function send(override")
        fin = body[body.index("} finally {"):]
        self.assertRegex(fin, r'contains\("unnamed"\)\) botLabel\(row, roomById\(activeRoomId\)\?\.lead \|\| "cos"\)')

    def test_pending_face_and_name_are_hidden_without_moving_the_row(self):
        self.assertIn(".msg.unnamed>.av,.msg.unnamed.mh{visibility:hidden}", CSS)


if __name__ == "__main__":
    unittest.main()
