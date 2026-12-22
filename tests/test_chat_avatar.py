"""A reply still streaming shows the bot's own picture, not a stand-in glyph."""
import unittest
from pathlib import Path

APP_JS = Path(__file__).resolve().parents[1] / "dashboard" / "app.js"


class TestStreamingReplyAvatar(unittest.TestCase):
    def test_streamed_bot_record_is_completed_from_the_known_bot(self):
        # The stream sends a short bot record (id, name, handle) with no picture: the label must
        # take the full record the page already holds, or the avatar falls back to the glyph.
        js = APP_JS.read_text(encoding="utf-8")
        body = js[js.index("function botLabel(div, bot"):]
        body = body[:body.index("\n  }\n")]
        self.assertIn('typeof bot === "string" ? botById(bot) : { ...bot, ...botById(bot?.id) }', body)


if __name__ == "__main__":
    unittest.main()
