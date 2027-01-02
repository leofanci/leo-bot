import io, json, os, subprocess, tempfile, unittest, contextlib
from unittest import mock
from pathlib import Path

import dashboard.fileops as fileops
import dashboard.osctl as osctl


def run_cli(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = osctl.main(argv)
    line = buf.getvalue().strip().splitlines()[-1]
    return code, json.loads(line)


# The engine lists clusters best match first; engagement is only one input to that order.
MOCK_ENGINE_JSON = json.dumps({
    "query": "demo topic",
    "generated_at": "2026-07-20T00:00:00Z",
    "clusters": [
        {"title": "Best match", "summary": "people describe the problem", "sources": ["reddit"],
         "engagement_total": 3},
        {"title": "Popular but loose", "summary": "Popular but loose", "sources": ["hackernews"],
         "engagement_total": 120},
        {"title": "Mid match", "summary": "some chatter", "sources": ["github"], "engagement_total": 40},
    ],
    "results": [
        {"cluster": "0", "title": "Best match", "url": "https://example.com/a",
         "published_at": "2026-07-18", "relevance_score": 0.81},
        {"cluster": "0", "title": "Best match, second item", "url": "https://example.com/a2",
         "published_at": "2026-07-17", "relevance_score": 0.62},
        {"cluster": "1", "title": "Popular but loose", "url": "https://example.com/b",
         "published_at": "2026-07-10", "relevance_score": 0.31},
    ],
    "source_status": {"reddit": "ok", "hackernews": "rate-limited"},
})


class ResearchSignalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.script = Path(self.tmp.name) / "last30days.py"
        self.script.write_text("# stub\n", encoding="utf-8")
        self._env = mock.patch.dict(os.environ, {"LEOBOT_LAST30DAYS": str(self.script)})
        self._env.start()
        self._orig_run = subprocess.run

    def tearDown(self):
        self._env.stop()
        subprocess.run = self._orig_run
        self.tmp.cleanup()

    def _mock_success(self, stdout=MOCK_ENGINE_JSON, returncode=0, stderr=""):
        class R:
            pass
        r = R()
        r.returncode = returncode
        r.stdout = stdout
        r.stderr = stderr

        def mock_run(cmd, **kw):
            return r
        subprocess.run = mock_run

    def test_keeps_the_engine_relevance_order(self):
        # Re-sorting by engagement put popular off-topic posts above the ones on the problem.
        self._mock_success()
        result = fileops.research_signal("demo topic")
        titles = [c["title"] for c in result["clusters"]]
        self.assertEqual(titles, ["Best match", "Popular but loose", "Mid match"])
        self.assertEqual(result["query"], "demo topic")
        self.assertEqual(result["generated_at"], "2026-07-20T00:00:00Z")

    def test_each_cluster_carries_its_best_link_and_date(self):
        self._mock_success()
        first = fileops.research_signal("demo topic")["clusters"][0]
        self.assertEqual(first["url"], "https://example.com/a")
        self.assertEqual(first["published_at"], "2026-07-18")
        self.assertEqual(first["relevance"], 0.81)

    def test_summary_left_out_when_it_only_repeats_the_title(self):
        self._mock_success()
        clusters = fileops.research_signal("demo topic")["clusters"]
        self.assertNotIn("summary", clusters[1])
        self.assertEqual(clusters[0]["summary"], "people describe the problem")

    def test_coverage_names_every_source_asked_for(self):
        # A source that failed or never ran must not read as "nobody talks about it".
        self._mock_success()
        result = fileops.research_signal("demo topic")
        self.assertEqual(result["coverage"]["reddit"], "ok")
        self.assertEqual(result["coverage"]["hackernews"], "rate-limited")
        self.assertEqual(result["coverage"]["github"], "not run")
        self.assertIn("hackernews", result["coverage_note"])
        self.assertIn("github", result["coverage_note"])
        self.assertNotIn("reddit", result["coverage_note"])

    def test_no_coverage_note_when_every_source_ran(self):
        engine = json.loads(MOCK_ENGINE_JSON)
        engine["source_status"] = {s: "ok" for s in fileops.LAST30DAYS_ZERO_CONFIG_SOURCES.split(",")}
        self._mock_success(stdout=json.dumps(engine))
        self.assertNotIn("coverage_note", fileops.research_signal("demo topic"))

    def test_query_can_never_become_an_engine_flag(self):
        # The query is bot-written: "--output=<path>" would write a file anywhere,
        # "--publish" would put the result online.
        seen = {}
        self._mock_success()
        run = subprocess.run
        subprocess.run = lambda cmd, **kw: (seen.setdefault("cmd", cmd), run(cmd, **kw))[1]
        fileops.research_signal("--output=/tmp/x --publish")
        self.assertEqual(seen["cmd"][-2:], ["--", "--output=/tmp/x --publish"])

    def test_respects_max_clusters(self):
        self._mock_success()
        result = fileops.research_signal("demo topic", max_clusters=2)
        self.assertEqual(len(result["clusters"]), 2)

    def test_raises_on_nonzero_exit(self):
        self._mock_success(returncode=1, stdout="", stderr="boom")
        with self.assertRaises(fileops.ActionError) as ctx:
            fileops.research_signal("demo topic")
        self.assertIn("boom", str(ctx.exception))

    def test_raises_on_invalid_json(self):
        self._mock_success(stdout="not json")
        with self.assertRaises(fileops.ActionError):
            fileops.research_signal("demo topic")

    def test_raises_on_timeout(self):
        def mock_run(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=90)
        subprocess.run = mock_run
        with self.assertRaises(fileops.ActionError) as ctx:
            fileops.research_signal("demo topic")
        self.assertIn("timed out", str(ctx.exception))

    def test_raises_when_script_missing(self):
        with mock.patch.dict(os.environ, {"LEOBOT_LAST30DAYS": ""}), \
                mock.patch.object(Path, "home", lambda: Path(self.tmp.name)), self.assertRaises(fileops.ActionError) as ctx:
            fileops.research_signal("demo topic")
        self.assertIn("not installed", str(ctx.exception))

    def test_requires_query(self):
        with self.assertRaises(fileops.ActionError):
            fileops.research_signal("   ")

    def test_osctl_research_signal_command(self):
        self._mock_success()
        code, out = run_cli(["research-signal", "--query", "demo topic"])
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["clusters"][0]["title"], "Best match")


if __name__ == "__main__":
    unittest.main()
