"""Web search for engines with none of their own: the owner's Tavily or Brave key."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dashboard.engines import api, config, web_search


class FakeOpener:
    def __init__(self, reply):
        self.reply, self.requests = reply, []

    def open(self, req, timeout=None):
        self.requests.append(req)
        return io.BytesIO(json.dumps(self.reply).encode())


class Providers(unittest.TestCase):
    def test_tavily_answer_and_links(self):
        op = FakeOpener({"answer": "About 4,000.", "results": [
            {"title": "Shops", "url": "https://a.example/x", "content": "Italy has   4,000 shops."},
            {"title": "Bad", "url": "javascript:alert(1)", "content": "x"}]})
        text = web_search.tavily("widget shops", "tk", op)
        self.assertTrue(text.startswith("About 4,000."))
        self.assertIn("https://a.example/x", text)
        self.assertIn("Italy has 4,000 shops.", text)
        self.assertNotIn("javascript:", text)
        req = op.requests[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer tk")
        self.assertEqual(json.loads(req.data)["query"], "widget shops")

    def test_brave_links(self):
        op = FakeOpener({"web": {"results": [{"title": "B", "url": "https://b.example", "description": "d"}]}})
        self.assertIn("https://b.example", web_search.brave("q", "bk", op))
        self.assertEqual(op.requests[0].get_header("X-subscription-token"), "bk")

    def test_service_failure_reads_as_a_tool_error(self):
        class Down:
            def open(self, req, timeout=None):
                raise OSError("down")
        with self.assertRaises(ValueError):
            web_search.tavily("q", "k", Down())


class Setting(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_saved_key_is_never_shown(self):
        config.set_search("tavily", "tvly-secret-9876", self.root)
        self.assertEqual(config.public(self.root)["search"], {"provider": "tavily", "key_hint": "9876"})
        config.set_search("tavily", "", self.root)  # empty keeps the key
        self.assertEqual(config.search(self.root)["key"], "tvly-secret-9876")
        config.set_search("", "", self.root)
        self.assertEqual(config.search(self.root), {})

    def test_bad_input_refused(self):
        with self.assertRaises(ValueError):
            config.set_search("google", "k", self.root)
        with self.assertRaises(ValueError):
            config.set_search("brave", "", self.root)

    def test_keys_without_their_own_search_use_it(self):
        local = {"id": "local", "name": "Local", "format": "openai", "base_url": "http://127.0.0.1:11434/v1",
                 "key": "", "models": {"fast": "m", "strong": "m"}}
        engine = api.ApiEngine(local, self.root)
        self.assertIsNone(engine.web_searcher("m"))
        config.set_search("brave", "bk", self.root)
        with mock.patch.object(web_search, "brave", return_value="found") as run:
            self.assertEqual(engine.web_searcher("m")("q"), ("found", {}))
        run.assert_called_once_with("q", "bk")


if __name__ == "__main__":
    unittest.main()
