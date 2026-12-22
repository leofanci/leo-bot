"""While a reply runs, a new thread is refused out loud, and its buttons look unavailable."""
import re
import unittest
from pathlib import Path

DASH = Path(__file__).resolve().parents[1] / "dashboard"


class TestBusyNewThread(unittest.TestCase):
    def setUp(self):
        self.js = (DASH / "app.js").read_text(encoding="utf-8")
        self.css = (DASH / "app.css").read_text(encoding="utf-8")

    def test_refusal_is_a_toast_that_says_what_to_do(self):
        # The header status line alone went unseen: the button looked broken.
        m = re.search(r"function busyNote\(\)\{(.*?)\n  \}", self.js, re.S)
        self.assertIsNotNone(m)
        self.assertIn("toast(", m.group(1))
        self.assertIn("Esc", m.group(1))

    def test_buttons_dim_while_a_reply_runs(self):
        self.assertIn('classList.toggle("chat-busy", true)', self.js)
        self.assertIn('classList.toggle("chat-busy", false)', self.js)
        css = self.css.replace(" ", "")
        self.assertIn(".chat-busy:is(#rail-compose,#chat-new)", css)


class TestAskTeammateButton(unittest.TestCase):
    def test_a_dm_handoff_becomes_a_button_that_asks_the_teammate(self):
        js = (DASH / "app.js").read_text(encoding="utf-8")
        body = js[js.index("function decorateReply(div, m)"):]
        body = body[:body.index("\n  function ", 10)]
        self.assertIn("m.suggest", body)
        self.assertIn("Ask @", body)
        self.assertIn("if (obj.suggest)", js)


if __name__ == "__main__":
    unittest.main()
