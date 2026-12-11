"""Behavior evals run in the suite: the offline turn cases, the recall set, and the live
runner's grading and bookkeeping (never a real engine)."""
import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import leobot
from core import memory
from evals import compare, live, recall, turns


FLOW, BASE = "demo-flow", "demo-base"  # one-step workflows the compare tests run (none ships)
LAUNCH = ("acme-soft-launch", "acme-feature-launch", "acme-local-launch", "acme-price-launch",
          "acme-b2b-launch", "acme-app-launch")


def _demo_load(real):
    def load(name):
        if name in (FLOW, BASE):
            from core import workflows as w
            extra = " | consult: research, cmo" if name == FLOW else ""
            steps = w.parse_lines([f"bot: gtm | output: the launch plan | gate: no | checker: product{extra}"],
                                  need_skill=False)
            return w.Workflow(name, "", steps, "")
        return real(name)
    return load


def setUpModule():
    from core import workflows
    patcher = mock.patch.object(workflows, "load", _demo_load(workflows.load))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def wf_cases():
    """The shipped launch cases as workflow cases, for the compare tests of the workflow arm."""
    return [{"id": c["id"], "workflow": FLOW, "baseline": BASE, "brief": c["brief"], "intake": c["intake"]}
            for c in compare.load() if c["id"] in LAUNCH]


class OfflineTurns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = turns.run_all()

    def test_every_case_passes(self):
        bad = [f"{c['id']}: {'; '.join(f)}" for c, f in self.results if f and not c.get("gap")]
        self.assertEqual(bad, [], "\n" + turns.scorecard(self.results))

    def test_known_gaps_still_open(self):
        closed = [c["id"] for c, f in self.results if c.get("gap") and not f]
        self.assertEqual(closed, [], "a gap now passes: drop `gap` from these cases")

    def test_every_category_has_cases(self):
        cats = {c.get("category") for c, _ in self.results}
        self.assertTrue({"routing", "model", "gate", "apps", "shape", "memory"} <= cats)

    def test_team_cases_pass(self):
        team = [c for c in turns.load() if c.get("category") == "team"]
        self.assertGreaterEqual(len(team), 7)
        bad = [f"{c['id']}: {'; '.join(f)}" for c, f in turns.run_all(team) if f]
        self.assertEqual(bad, [])
        self.assertTrue(any(c["expect"].get("team_card") for c in team))
        self.assertTrue(any(c["expect"].get("team_card") is False for c in team))

    def test_a_wrong_expectation_fails(self):
        case = {"id": "x", "msg": "what should I look at today?", "expect": {"bot": "cmo", "prompt_has": "zzz"}}
        fails = turns.check(case, turns.run(case))
        self.assertEqual(len(fails), 2, fails)

    def test_typos_in_cases_are_refused(self):
        with self.assertRaises(ValueError):
            turns.load_check({"id": "x", "msg": "hi", "expect": {"bots": "cos"}})
        with self.assertRaises(ValueError):
            turns.load_check({"id": "x", "msg": "hi", "memroy": {}})



class Recall(unittest.TestCase):
    def setUp(self):
        self.data = recall.load()

    def test_fts_recall_under_the_vector_gate(self):
        found = recall.run(self.data)
        self.assertLessEqual(found["miss"], self.data["max_miss"], recall.scorecard(found, self.data["max_miss"]))
        hits, total = found["by_kind"]["keyword"]
        if memory.HAS_FTS5:
            self.assertEqual(hits, total, "every keyword query should find its entry")
        hits, total = found["by_kind"]["paraphrase"]
        self.assertGreaterEqual(hits, total - 1, "a question in other words should find its entry")

    def test_scan_fallback_under_the_vector_gate(self):
        found = recall.run(self.data, fts=False)
        self.assertLessEqual(found["miss"], self.data["max_miss"], recall.scorecard(found, self.data["max_miss"]))


class RecallWords(unittest.TestCase):
    def test_stopwords_drop_unless_nothing_else(self):
        self.assertEqual(memory._words("what did the webinar teach us?"), ["webinar", "teach"])
        self.assertEqual(memory._words("what is it"), ["what", "is", "it"])

    def test_scan_stems(self):
        self.assertEqual(memory._stem("hiring"), "hir")
        self.assertEqual(memory._stem("deals"), "deal")
        self.assertEqual(memory._stem("news"), "new")
        self.assertEqual(memory._stem("uses"), "use")
        self.assertEqual(memory._stem("bus"), "bus")

    @unittest.skipUnless(memory.HAS_FTS5, "needs FTS5")
    def test_old_tokenizer_index_is_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "projects" / "acme" / "team" / "cmo.md"
            path.parent.mkdir(parents=True)
            path.write_text("- 2026-06-11 [fact] Average deal size is 1200 per year\n")
            db = root / memory.INDEX_RELPATH
            db.parent.mkdir(parents=True)
            conn = sqlite3.connect(db)
            conn.execute("CREATE VIRTUAL TABLE entries USING fts5(path UNINDEXED, workspace UNINDEXED,"
                         " scope UNINDEXED, bot UNINDEXED, date UNINDEXED, type UNINDEXED, line UNINDEXED,"
                         " text, tokenize='unicode61 remove_diacritics 2')")
            conn.execute("CREATE TABLE files(path TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER)")
            conn.commit()
            conn.close()
            self.assertEqual(len(memory.recall("cmo", "how big are our deals?", "acme", root)), 1)
            sql = sqlite3.connect(db).execute("SELECT sql FROM sqlite_master WHERE name='entries'").fetchone()[0]
            self.assertIn("porter", sql)


class LiveGrading(unittest.TestCase):
    def test_live_cases_load(self):
        cases = live.load()
        self.assertGreaterEqual(len(cases), 5)
        self.assertEqual(len({c["id"] for c in cases}), len(cases))

    def test_grade_reads_the_real_reply(self):
        case = {"expect": {"bot": "cmo", "mentions": ["29"], "max_chars": 20, "max_bullets": 1,
                           "teammates_include": ["research"]}}
        good = {"bot": "cmo", "reply": "It is 29 a month.", "teammates": ["research"]}
        self.assertEqual(live.grade(case, good), [])
        bad = {"bot": "cos", "reply": "- one\n- two\n- three, and a long tail", "teammates": []}
        self.assertEqual(len(live.grade(case, bad)), 5)

    def test_reaches_counts_a_consult_or_a_handoff(self):
        case = {"expect": {"reaches": "research"}}
        self.assertEqual(live.grade(case, {"teammates": ["research"]}), [])
        self.assertEqual(live.grade(case, {"teammates": [], "handoff": "research"}), [])
        self.assertEqual(len(live.grade(case, {"teammates": ["cmo"], "handoff": None})), 1)

    def test_loaded_is_a_turn_outcome(self):
        from evals import turns
        self.assertIn("loaded", turns._EQUAL)
        self.assertIsNone(turns.run({"id": "x", "msg": "what is on today?"})["loaded"])

    def test_live_relay_is_served_by_the_eval_itself(self):
        # Codex and ACP reach osctl through the relay at h.server's port: in a live eval that must
        # be a server inside the run (its tokens), never the owner's real one on 8765.
        import urllib.error
        import urllib.request
        from evals import turns
        import dashboard.server as server
        with turns._relay_server() as srv:
            port = srv.server_address[1]
            self.assertNotEqual(port, 8765)
            req = urllib.request.Request(f"http://127.0.0.1:{port}{server.OS_RELAY_PATH}", data=b"{}",
                                         headers={"Content-Type": "application/json"})
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(req, timeout=5)
            self.assertIn(e.exception.code, (401, 403))  # served here, refused without a token

    def test_runs_saved_compared_and_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIsNone(live.last_run(folder))
            first = {"when": "a", "engine": "e", "results": [
                {"id": "c1", "pass": True, "fails": [], "cost": 0.01, "seconds": 1}]}
            live.save_run(folder, first)
            last = live.last_run(folder)
            now = {"when": "b", "engine": "e", "results": [
                {"id": "c1", "pass": False, "fails": ["x"], "cost": 0.02, "seconds": 1}]}
            text = live.compare(now, last)
            self.assertIn("(was passing)", text)
            self.assertIn("0/1 passed", text)
            for i in range(live.KEEP_RUNS + 3):
                (folder / f"live-2000{i:04d}.json").write_text(json.dumps(first))
            live.save_run(folder, now)
            self.assertEqual(len(list(folder.glob("live-*.json"))), live.KEEP_RUNS)

    def test_last_run_is_the_same_engines(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "live-1.json").write_text(json.dumps({"when": "a", "engine": "codex", "results": []}))
            (folder / "live-2.json").write_text(json.dumps({"when": "b", "engine": "claude-code", "results": []}))
            self.assertEqual(live.last_run(folder, "codex")["when"], "a")
            self.assertEqual(live.last_run(folder)["when"], "b")
            self.assertIsNone(live.last_run(folder, "gemini"))

    def test_engine_all_runs_every_ready_engine(self):
        rows = [{"id": "claude-code", "ok": True}, {"id": "codex", "ok": True}, {"id": "gemini", "ok": False}]
        ran = []

        def fake_run(cmd, cwd, env):
            home = Path(env["LEOBOT_HOME"])
            ran.append(json.loads((home / "data" / "team" / "engines.json").read_text())["default"])
            out = Path(cmd[cmd.index("--out") + 1])
            out.write_text(json.dumps([{"id": "c1", "pass": ran[-1] == "claude-code", "fails": [],
                                        "cost": 0.0, "seconds": 1}]))
            return mock.Mock(returncode=0)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(live, "_runs_dir", return_value=Path(tmp)), \
                mock.patch("dashboard.engines.registry.statuses", return_value=rows), \
                mock.patch.object(live.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = live.main(["--engine", "all", "--yes"])
        self.assertEqual(ran, ["claude-code", "codex"])
        self.assertEqual(code, 1)  # codex failed a case
        self.assertIn("claude-code: 1/1", out.getvalue())
        self.assertIn("codex: 0/1", out.getvalue())

    def test_engine_all_with_none_ready_sends_nothing(self):
        with mock.patch("dashboard.engines.registry.statuses", return_value=[{"id": "codex", "ok": False}]), \
                mock.patch.object(live.subprocess, "run") as run, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(live.main(["--engine", "all", "--yes"]), 2)
        run.assert_not_called()

    def test_declined_live_run_sends_nothing(self):
        with mock.patch("builtins.input", return_value="n"), \
             mock.patch.object(live.subprocess, "run") as run:
            self.assertEqual(live.main([]), 1)
        run.assert_not_called()



SCORES = {"specific": 4, "grounded": 4, "risks": 3, "doable": 4, "consistent": 5}


class Compare(unittest.TestCase):
    def write(self, tmp, cases):
        path = Path(tmp) / "cases.json"
        path.write_text(json.dumps(cases))
        return path

    def test_load_checks_cases(self):
        cases = wf_cases()
        self.assertEqual(len(cases), 6)
        for c in cases:
            self.assertEqual(set(c), {"id", "workflow", "baseline", "brief", "intake"})
            self.assertEqual((c["workflow"], c["baseline"]), (FLOW, BASE))
            self.assertIn("acme", (c["brief"] + c["intake"]).lower())
        good = cases[0]
        bad = {"unknown key": [dict(good, extra=1)],
               "missing brief": [{k: v for k, v in good.items() if k != "brief"}],
               "empty brief": [dict(good, brief=" ")],
               "duplicate id": [good, dict(good)],
               "unknown workflow": [dict(good, workflow="no-such-flow")],
               "not one step": [dict(good, workflow="idea-to-experiment")],
               "baseline not one step": [dict(good, baseline="idea-to-experiment")],
               "baseline is the workflow": [dict(good, baseline=good["workflow"])],
               "not a list": {"id": "x"}}
        with tempfile.TemporaryDirectory() as tmp:
            for why, data in bad.items():
                with self.subTest(why), self.assertRaises(ValueError):
                    compare.load(self.write(tmp, data))

    def test_drive_ticks_until_the_run_stops(self):
        sent = []
        replies = [[{"chat_id": "c1"}, {"workflow": {"chat": "c1", "next": True, "status": "running",
                                                     "label": "@cmo Advise on step 1 of /x", "why": ""}}],
                   [{"workflow": {"chat": "c1", "next": True, "status": "running", "label": "@gtm Revise",
                                  "why": ""}}],
                   [{"workflow": {"chat": "c1", "next": False, "status": "paused",
                                  "label": "", "why": "Waiting for your approval."}}]]

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]
        got = compare.drive(post, {"messages": [{"role": "user", "content": "/x go"}], "room_id": "acme/general"})
        self.assertEqual(got, {"chat": "c1", "status": "paused", "why": "Waiting for your approval.", "ticks": 2})
        self.assertEqual(len(sent), 3)
        self.assertNotIn("workflow", sent[0])
        for p in sent[1:]:
            self.assertEqual((p["workflow"], p["chat_id"], p["room_id"]), ("next", "c1", "acme/general"))
        self.assertEqual(sent[1]["messages"][0]["content"], "@cmo Advise on step 1 of /x")

        sent.clear()
        forever = [{"workflow": {"chat": "c1", "next": True, "status": "running", "label": "x", "why": ""}}]
        got = compare.drive(lambda p: sent.append(p) or forever, {"messages": []}, limit=4)
        self.assertEqual((got["ticks"], got["status"], len(sent)), (4, "running", 5))
        got = compare.drive(lambda p: [{"error": "internal error"}], {"messages": []})
        self.assertEqual((got["status"], got["ticks"]), ("failed", 0))

    def test_drive_answers_an_open_question_then_continues(self):
        # A step paused on a clarifying question: no owner here, so it gets a generic go-ahead
        # instead of stopping the run with nothing to judge.
        sent = []
        replies = [[{"chat_id": "c1"}, {"workflow": {"chat": "c1", "next": False, "status": "paused",
                                                     "asked": "Which city?", "label": "",
                                                     "why": "Step 1 asks you: Which city?"}}],
                   [{"workflow": {"chat": "c1", "next": True, "status": "running", "label": "@gtm Step 1",
                                  "why": ""}}],
                   [{"workflow": {"chat": "c1", "next": False, "status": "paused", "label": "",
                                  "why": "Waiting for your approval."}}]]

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]
        got = compare.drive(post, {"messages": [{"role": "user", "content": "/x go"}], "room_id": "acme/general"})
        self.assertEqual(got, {"chat": "c1", "status": "paused", "why": "Waiting for your approval.", "ticks": 2})
        self.assertNotIn("workflow", sent[1])
        self.assertNotIn("approval", sent[1])
        self.assertEqual(sent[1]["messages"][0]["content"], compare.AUTO_ANSWER)
        self.assertEqual((sent[1]["chat_id"], sent[1]["room_id"]), ("c1", "acme/general"))

    def test_drive_approves_a_step_card_while_steps_remain(self):
        # The owner approves a middle step's save card and the run goes on; the last step's card ends it.
        sent = []
        wait = {"next": False, "status": "paused", "phase": "approve", "label": "", "why": "Waiting for your approval."}
        replies = [[{"chat_id": "c1"}, {"workflow": dict(wait, chat="c1", step=1, total=2)}],
                   [{"workflow": {"chat": "c1", "next": True, "status": "running", "phase": "stage",
                                  "step": 2, "total": 2, "label": "@gtm Step 2", "why": ""}}],
                   [{"workflow": dict(wait, chat="c1", step=2, total=2)}]]

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]
        got = compare.drive(post, {"messages": [{"role": "user", "content": "/x go"}], "room_id": "acme/general"})
        self.assertEqual(got, {"chat": "c1", "status": "paused", "why": "Waiting for your approval.", "ticks": 2,
                               "step": 2, "total": 2})
        self.assertEqual((sent[1]["approval"], sent[1]["chat_id"], sent[1]["room_id"]), ("approved", "c1", "acme/general"))
        self.assertNotIn("workflow", sent[1])
        self.assertEqual(sent[1]["messages"][0]["content"], compare.APPROVED)
        self.assertEqual(sent[2]["workflow"], "next")

    def test_drive_waits_for_the_server_driven_steps(self):
        # The server runs each next step: the eval polls the run instead of sending ticks, and still
        # approves a middle card and ends on the last one.
        sent, polled = [], []
        running = {"chat": "c1", "next": True, "status": "running", "phase": "stage", "label": "", "why": ""}
        card = {"chat": "c1", "next": False, "status": "paused", "phase": "approve", "label": "",
                "why": "Waiting for your approval.", "name": "x"}
        views = iter([dict(running, name="x", step=1, total=2), dict(card, step=1, total=2),
                      dict(running, name="x", step=2, total=2), dict(card, step=2, total=2)])
        replies = [[{"chat_id": "c1"}, {"workflow": dict(running, step=1, total=2)}],
                   [{"workflow": dict(running, step=2, total=2)}]]

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]

        def get(chat):
            polled.append(chat)
            return next(views)
        with mock.patch.object(compare.time, "sleep"):
            got = compare.drive(post, {"messages": [{"role": "user", "content": "/x go"}], "room_id": "acme/general"},
                                get=get)
        self.assertEqual((got["status"], got["step"], got["ticks"]), ("paused", 2, 1))
        self.assertEqual(len(sent), 2)  # the start and the middle card's approval: no tick
        self.assertNotIn("workflow", sent[1])
        self.assertEqual(polled, ["c1"] * 4)

    def test_settle_gives_up_after_its_limit(self):
        clock = iter([0, 10, 100])
        got = compare.settle(lambda c: {"name": "x", "status": "running"}, "c1", {"status": "running"},
                             limit=50, sleep=lambda s: None, now=lambda: next(clock))
        self.assertEqual(got["status"], "failed")

    def test_judge_prompt_is_blind_and_order_varies(self):
        case = compare.load()[0]
        plans = {"workflow": "Goal: 40 signups by 2027-01-15. @research said the segment is small.",
                 "single": "Goal: 30 signups. Ask @cmo for copy."}
        prompt = compare.judge_prompt(case, plans, ["single", "workflow"])
        for word in ("Plan A", "Plan B", case["brief"], case["intake"].strip()[:40], "40 signups"):
            self.assertIn(word, prompt)
        self.assertLess(prompt.index("30 signups"), prompt.index("40 signups"))
        self.assertIn("the research bot said", prompt)  # a task owner stays a bot, not a stranger
        for word in ("workflow", "single", "@research", "@cmo", "@gtm", "consult", "checker"):
            self.assertNotIn(word, prompt.lower() if word.islower() else prompt)
        orders = {tuple(compare.order_for(c["id"])) for c in compare.load()}
        self.assertEqual(len(orders), 2)
        self.assertEqual(compare.order_for("x"), compare.order_for("x"))

    def test_arms_run_in_the_case_order(self):
        # The first arm writes the shared prompt cache cold, the second reads it: alternate who pays.
        ran = []
        runs = {arm: (lambda a=arm: ran.append(a) or {"arm": a}) for arm in compare.ARMS}
        for order in (["single", "workflow"], ["workflow", "single"]):
            ran.clear()
            out = compare.run_arms(order, runs)
            self.assertEqual(ran, order)
            self.assertEqual(out, {a: {"arm": a} for a in compare.ARMS})

    def test_verdict_maps_back(self):
        order = ["single", "workflow"]
        text = "Here you go:\n" + json.dumps({"A": SCORES, "B": dict(SCORES, risks=5), "better": "B",
                                              "why": "B names its risks."}) + "\nthanks"
        got = compare.verdict(text, order)
        self.assertEqual(got["better"], "workflow")
        self.assertEqual(got["scores"], {"single": 20, "workflow": 22})
        self.assertEqual(got["why"], "B names its risks.")
        self.assertEqual(compare.verdict(json.dumps({"A": SCORES, "B": SCORES, "better": "tie", "why": ""}),
                                         order)["better"], "tie")
        for bad in ("no json", "{bad", json.dumps({"A": SCORES, "B": {"specific": 3}, "better": "A"}),
                    json.dumps({"A": SCORES, "B": dict(SCORES, risks=9), "better": "A"}),
                    json.dumps({"A": SCORES, "B": SCORES, "better": "C"}), None):
            with self.subTest(bad):
                self.assertEqual(compare.verdict(bad, order)["better"], "none")

    def test_paused_workflow_is_marked_not_judged(self):
        case = wf_cases()[0]
        arms = {"workflow": {"status": "paused", "why": "Step 1 is still weak: x", "plan": "", "cost": 0.2},
                "single": {"status": "done", "why": "", "plan": "A plan.", "cost": 0.1}}
        judge = mock.Mock()
        got = compare.judge_case(case, arms, judge)
        judge.assert_not_called()
        self.assertEqual(got["better"], "none")
        self.assertEqual(got["arms"]["workflow"]["status"], "paused")
        self.assertIn("still weak", got["arms"]["workflow"]["why"])
        self.assertIn("no plan", got["why"])

        arms["workflow"]["plan"] = "Another plan."
        arms["baseline"] = {"status": "done", "why": "", "plan": "", "cost": 0.3}
        judge = mock.Mock(return_value=(json.dumps({"A": SCORES, "B": SCORES, "better": "A", "why": "w"}), 0.05))
        got = compare.judge_case(case, arms, judge)
        self.assertEqual(judge.call_count, 2)  # the single pair, both orders; the baseline had no plan
        self.assertEqual(got["better"], "tie")  # "A" both times is a different arm each time
        self.assertEqual(got["judge_cost"], 0.1)
        self.assertEqual(got["pairs"]["baseline"]["better"], "none")
        self.assertIn("no plan from the baseline arm", got["pairs"]["baseline"]["why"])

    def test_pair_split_verdict_is_a_tie(self):
        a, b = ({"better": "workflow", "scores": {"workflow": 22, "single": 18}, "why": "x"},
                {"better": "single", "scores": {"workflow": 20, "single": 21}, "why": "y"})
        got = compare.combine(a, b)
        self.assertEqual((got["better"], got["scores"]), ("tie", {"workflow": 21.0, "single": 19.5}))
        none = {"better": "none", "scores": {}, "why": ""}
        self.assertEqual(compare.combine(a, none)["better"], "workflow")
        self.assertEqual(compare.combine(none, none)["better"], "none")

    def test_pair_agreed_verdict_wins_and_scores_average(self):
        case = wf_cases()[0]
        arms = {a: {"plan": f"{a} plan", "cost": 0.1} for a in ("workflow", "single", "baseline")}
        prompts = []

        def judge(prompt):
            prompts.append(prompt)
            first = prompt.index("Plan A:") < prompt.index("workflow plan") < prompt.index("Plan B:")
            return json.dumps({"A": dict(SCORES, risks=5) if first else SCORES,
                               "B": SCORES if first else dict(SCORES, risks=5),
                               "better": "A" if first else "B", "why": "w"}), 0.01
        got = compare.judge_case(case, arms, judge)
        self.assertEqual(len(prompts), 4)
        self.assertNotEqual(prompts[0].index("workflow plan") < prompts[0].index("Plan B:"),
                            prompts[1].index("workflow plan") < prompts[1].index("Plan B:"))
        for rival in ("single", "baseline"):
            self.assertEqual(got["pairs"][rival]["better"], "workflow")
            self.assertEqual(got["pairs"][rival]["scores"], {"workflow": 22.0, rival: 20.0})
        self.assertEqual(got["better"], "workflow")

    def test_baseline_arm_runs_in_a_rotating_order(self):
        cases = wf_cases()
        for c in cases:
            self.assertEqual(sorted(compare.arm_order(c)), ["baseline", "single", "workflow"])
        self.assertGreater(len({compare.arm_order(c)[0] for c in cases}), 1)
        plain = {k: v for k, v in cases[0].items() if k != "baseline"}
        self.assertEqual(sorted(compare.arm_order(plain)), ["single", "workflow"])
        self.assertEqual(compare.rivals(plain), ["single"])

    def test_summary_reports_gain_over_baseline(self):
        def res(better, scores, wc=0.5, bc=0.3):
            return {"id": "c", "better": "workflow", "scores": {}, "why": "",
                    "arms": {"workflow": {"cost": wc}, "single": {"cost": 0.1}, "baseline": {"cost": bc}},
                    "judge_cost": 0.02, "pairs": {"baseline": {"better": better, "scores": scores}}}
        text = compare.summary([res("workflow", {"workflow": 22, "baseline": 20}),
                                res("workflow", {"workflow": 21, "baseline": 21}),
                                res("tie", {"workflow": 20, "baseline": 20})])
        self.assertIn("Against baseline: workflow better in 2/3, baseline better in 0.", text)
        self.assertIn("Mean score 21.0 vs 20.3/25", text)
        self.assertIn("(1.7x)", text)
        self.assertIn("+3.3 points per extra dollar a case", text)
        self.assertIn("Gain over baseline: yes", text)
        self.assertIn("Gain over baseline: no", compare.summary([res("tie", {}), res("baseline", {})]))
        self.assertNotIn("baseline", compare.summary([{**res("tie", {}), "pairs": {}}]))

    def test_summary_gain_line(self):
        def res(better, wc=0.3, sc=0.1):
            return {"id": "c", "better": better, "scores": {}, "why": "",
                    "arms": {"workflow": {"cost": wc}, "single": {"cost": sc}}, "judge_cost": 0.01}
        text = compare.summary([res("workflow"), res("workflow"), res("single")])
        self.assertIn("Gain: yes", text)
        self.assertIn("$0.9000", text)  # the workflow arm over 3 cases
        self.assertIn("$0.3000", text)
        self.assertIn("3.0x", text)
        self.assertIn("Gain: no", compare.summary([res("workflow"), res("tie"), res("none")]))
        self.assertIn("Gain: no", compare.summary([]))

    def test_results_saved_private_and_trimmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "evals"
            for i in range(compare.KEEP_RUNS + 2):
                path = compare.save_run(folder, {"when": str(i), "results": []})
            self.assertEqual(len(list(folder.glob("compare-*.json"))), compare.KEEP_RUNS)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_declined_compare_sends_nothing(self):
        with mock.patch("builtins.input", return_value="n"), \
                mock.patch.object(compare.subprocess, "run") as run, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(compare.main([]), 1)
        run.assert_not_called()
        with mock.patch.object(compare.subprocess, "run") as run, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(compare.main(["--case", "nope", "--yes"]), 2)
        run.assert_not_called()

    def test_main_runs_child_in_throwaway_home(self):
        seen = {}

        def fake_run(cmd, cwd, env):
            home = Path(env["LEOBOT_HOME"])
            seen["engine"] = json.loads((home / "data" / "team" / "engines.json").read_text())["default"]
            seen["cmd"] = cmd
            Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps([
                {"id": "c1", "better": "workflow", "scores": {}, "why": "", "judge_cost": 0.0,
                 "arms": {"workflow": {"cost": 0.2}, "single": {"cost": 0.1}}}]))
            return mock.Mock(returncode=0)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(compare, "_runs_dir", return_value=Path(tmp)), \
                mock.patch.object(compare.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = compare.main(["--engine", "codex", "--yes"])
            self.assertEqual(len(list(Path(tmp).glob("compare-*.json"))), 1)
        self.assertEqual(code, 0)
        self.assertEqual(seen["engine"], "codex")
        self.assertIn("--cases-file", seen["cmd"])
        self.assertNotIn("--plan", seen["cmd"])
        self.assertIn("Gain: yes", out.getvalue())
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(compare, "_runs_dir", return_value=Path(tmp)), \
                mock.patch.object(compare.subprocess, "run", side_effect=fake_run), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(compare.main(["--plan", "--case", "acme-price-change", "--yes"]), 0)
        self.assertIn("--plan", seen["cmd"])
        self.assertEqual(seen["cmd"][seen["cmd"].index("--case") + 1], "acme-price-change")

    def test_evals_entry_routes_compare(self):
        import evals.__main__ as entry
        with mock.patch.object(compare, "main", return_value=0) as m:
            self.assertEqual(entry.main(["--compare", "--yes"]), 0)
        m.assert_called_once_with(["--yes"])


class ComparePlans(unittest.TestCase):
    """The drafted-plan arm: `/plan <brief>` to a lead bot, the plan approved, its run judged."""

    def write(self, tmp, cases):
        path = Path(tmp) / "cases.json"
        path.write_text(json.dumps(cases))
        return path

    def test_lead_cases_load(self):
        leads = [c for c in compare.load() if "lead" in c]
        self.assertEqual(sorted(c["id"] for c in leads),
                         sorted(["acme-channel-pick", "acme-first-hire", "acme-price-change",
                                 "acme-rival-price-check", "acme-stack-choice", "acme-vendor-pick", *LAUNCH]))
        for c in leads:
            self.assertEqual(set(c) - {"checker"}, {"id", "lead", "brief", "intake"})
            self.assertIn("acme", (c["brief"] + c["intake"]).lower())
        good = leads[0]
        wf = wf_cases()[0]
        bad = {"both": [dict(good, workflow=wf["workflow"])],
               "neither": [{k: v for k, v in good.items() if k != "lead"}],
               "baseline without workflow": [dict(good, baseline=wf["baseline"])],
               "unknown lead": [dict(good, lead="nobody")]}
        with tempfile.TemporaryDirectory() as tmp:
            for why, data in bad.items():
                with self.subTest(why), self.assertRaises(ValueError):
                    compare.load(self.write(tmp, data))

    def test_pairs_per_case_shape(self):
        wf = wf_cases()[0]
        lead = next(c for c in compare.load() if "lead" in c)
        plain = {k: v for k, v in wf.items() if k != "baseline"}
        self.assertEqual(compare.pairs(wf), [("workflow", "single"), ("workflow", "baseline")])
        self.assertEqual(compare.pairs(plain), [("workflow", "single")])
        self.assertEqual(compare.pairs(wf, ("plan",)), [("workflow", "single"), ("workflow", "baseline"),
                                                        ("plan", "single"), ("plan", "workflow")])
        self.assertEqual(compare.pairs(lead), [("plan", "single")])
        self.assertEqual(compare.pairs(lead, ("plan",)), [("plan", "single")])
        self.assertEqual(sorted(compare.arm_order(wf, ("plan",))), ["baseline", "plan", "single", "workflow"])
        self.assertEqual(sorted(compare.arm_order(lead)), ["plan", "single"])
        self.assertEqual(compare.arm_order(wf), compare.arm_order(wf, ()))  # unchanged without --plan

    def plan_events(self):
        return [{"chat_id": "c1"}, {"plan": {"title": "T", "lines": ["bot: research | output: x",
                                                                    "bot: gtm | output: the plan"]}, "msg": 0}]

    def test_plan_arm_approves_and_judges_last_step(self):
        sent = []
        threads = {"c1": [{"role": "user", "content": "@product /plan x"},
                          {"role": "assistant", "bot": "product", "content": "why", "cost": 0.02,
                           "plan": {"title": "T", "lines": ["bot: research | output: x", "bot: gtm | output: the plan"]}},
                          {"role": "user", "content": "@research Step 1 of 2 of T: x"},
                          {"role": "assistant", "bot": "research", "content": "prices", "cost": 0.05},
                          {"role": "user", "content": "@gtm Step 2 of 2 of T"},
                          {"role": "assistant", "bot": "gtm", "content": "The final plan.", "cost": 0.1}]}
        replies = [self.plan_events(),
                   [{"workflow": {"chat": "c1", "next": True, "status": "running", "label": "@gtm Step 2", "why": ""}}],
                   [{"workflow": {"chat": "c1", "next": False, "status": "done", "label": "", "why": ""}}]]

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]
        case = {"id": "c", "lead": "product", "brief": "Hire someone for acme.", "intake": "x"}
        got = compare.plan_arm(post, case, "product", thread=lambda chat: threads.get(chat, []))
        self.assertEqual(sent[0]["messages"][0]["content"], "@product /plan Hire someone for acme.")
        self.assertEqual((sent[1]["workflow"], sent[1]["plan_ref"]), ("plan", {"chat": "c1", "msg": 1}))
        self.assertEqual(sent[2]["workflow"], "next")
        self.assertEqual((got["status"], got["plan"], got["cost"], got["steps"]), ("done", "The final plan.", 0.17, 2))

    def test_plan_arm_judges_the_step_its_run_reached(self):
        # Stopped weak at step 1 of 2: the judge sees step 1's output, not an empty last step;
        # a reply to an approved card is never the output.
        threads = {"c1": [{"role": "user", "content": "@product /plan x"},
                          {"role": "assistant", "bot": "product", "content": "why", "cost": 0.02,
                           "plan": {"title": "T", "lines": ["bot: research | output: x", "bot: gtm | output: the plan"]}},
                          {"role": "user", "content": "@research Step 1 of 2 of T: x"},
                          {"role": "assistant", "bot": "research", "content": "prices", "cost": 0.05},
                          {"role": "user", "content": compare.APPROVED},
                          {"role": "assistant", "bot": "research", "content": "Saved.", "cost": 0.01}]}
        replies = [self.plan_events(),
                   [{"workflow": {"chat": "c1", "next": False, "status": "paused", "phase": "stage", "step": 1,
                                  "total": 2, "label": "", "why": "Step 1 is still weak: no data."}}]]
        sent = []

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]
        case = {"id": "c", "lead": "product", "brief": "b", "intake": "x"}
        got = compare.plan_arm(post, case, "product", thread=lambda chat: threads.get(chat, []))
        self.assertEqual((got["plan"], got["reached"]), ("prices", "1/2"))

    def test_plan_arm_tick_limit_scales_with_steps(self):
        seen = {}
        threads = {"c1": [{"role": "assistant", "bot": "product", "content": "why",
                           "plan": {"title": "T", "lines": ["bot: gtm | output: x"] * 6}}]}
        events = [{"chat_id": "c1"}, {"plan": {"title": "T"}, "msg": 0}]
        with mock.patch.object(compare, "drive", side_effect=lambda post, first, limit=12: seen.update(limit=limit)
                               or {"chat": "c1", "status": "done", "why": "", "ticks": 0}):
            compare.plan_arm(lambda p: events, {"id": "c", "lead": "product", "brief": "b", "intake": "x"}, "product",
                             thread=lambda chat: threads.get(chat, []))
        self.assertGreaterEqual(seen["limit"], 6 * compare.TICKS_PER_STEP)

    def test_auto_pairs_and_order(self):
        wf = wf_cases()[0]
        lead = next(c for c in compare.load() if "lead" in c)
        # A flag now runs what it names: --auto alone no longer also pays for the plan arm.
        self.assertEqual(compare.pairs(lead, ("auto",)), [("auto", "single")])
        self.assertEqual(compare.pairs(lead, ("auto", "plan")), [("plan", "single"), ("auto", "single")])
        self.assertEqual(compare.pairs(wf, ("auto",)), compare.pairs(wf))  # lead cases only
        self.assertEqual(sorted(compare.arm_order(lead, ("auto", "plan"))), ["auto", "plan", "single"])

    def test_check_cost_counts_check_replies_only(self):
        msgs = [{"role": "user", "content": "@gtm Step 1 of 1 of T"},
                {"role": "assistant", "bot": "gtm", "content": "plan", "cost": 0.05},
                {"role": "user", "content": "@product Check step 1 of T"},
                {"role": "assistant", "bot": "product", "content": "PASS", "cost": 0.002},
                {"role": "user", "content": "Check step 1 of T"},
                {"role": "assistant", "bot": "gtm", "content": "x", "cost": 0.5}]
        self.assertEqual(compare.check_cost(msgs), 0.002)

    def test_auto_arm_answer(self):
        sent = []
        got = compare.auto_arm(lambda p: sent.append(p) or [{"chat_id": "c1"}, {"delta": "mine"}],
                               {"id": "c", "lead": "cmo", "brief": "Do b.", "intake": "x"}, "cmo",
                               thread=lambda chat: [{"role": "user", "content": "@cmo Do b."},
                                                    {"role": "assistant", "bot": "cmo", "content": "mine", "cost": 0.03}])
        self.assertEqual(sent[0]["messages"][0]["content"], "@cmo Do b.")
        self.assertEqual((got["route"], got["status"], got["plan"], got["cost"], got["turns"]),
                         ("answer", "done", "mine", 0.03, 1))

    def test_auto_arm_plan_runs_as_the_plan_arm(self):
        threads = {"c1": [{"role": "assistant", "bot": "product", "content": "why", "cost": 0.02,
                           "plan": {"title": "T", "lines": ["bot: gtm | output: the plan"]}},
                          {"role": "user", "content": "@gtm Step 1 of 1 of T"},
                          {"role": "assistant", "bot": "gtm", "content": "Final.", "cost": 0.1}]}
        replies = [self.plan_events(), [{"workflow": {"chat": "c1", "next": False, "status": "done", "why": ""}}]]
        sent = []

        def post(payload):
            sent.append(payload)
            return replies[len(sent) - 1]
        got = compare.auto_arm(post, {"id": "c", "lead": "product", "brief": "b", "intake": "x"}, "product",
                               thread=lambda chat: threads.get(chat, []))
        self.assertEqual(sent[0]["messages"][0]["content"], "@product b")
        self.assertEqual(sent[1]["workflow"], "plan")
        self.assertEqual((got["route"], got["plan"], got["cost"]), ("plan", "Final.", 0.12))

    def test_auto_arm_offer_starts_the_workflow(self):
        threads = {"c1": [{"role": "user", "content": "@product b"},
                          {"role": "assistant", "bot": "product", "content": "It fits.", "cost": 0.01,
                           "workflow_offer": {"name": "hire-plan", "brief": "hire"}}],
                   "c2": [{"role": "user", "content": "/hire-plan hire"},
                          {"role": "assistant", "bot": "x", "content": "role", "cost": 0.04}]}
        seen = {}
        events = [{"chat_id": "c1"}, {"workflow_offer": {"name": "hire-plan", "brief": "hire"}, "msg": 1}]
        with mock.patch.object(compare, "drive", side_effect=lambda post, first, limit=12: seen.update(first=first)
                               or {"chat": "c2", "status": "done", "why": "", "ticks": 2, "step": 3, "total": 3}):
            got = compare.auto_arm(lambda p: events, {"id": "c", "lead": "product", "brief": "b", "intake": "x"},
                                   "product", thread=lambda chat: threads.get(chat, []))
        self.assertEqual(seen["first"]["messages"][0]["content"], "/hire-plan hire")
        self.assertEqual((got["route"], got["cost"], got["turns"]), ("workflow /hire-plan", 0.05, 2))

    def test_summary_lists_auto_routes_and_check_cost(self):
        rows = [{"id": "a", "lead": "cmo", "better": "auto", "pairs": {},
                 "arms": {"auto": {"route": "answer", "cost": 0.1}, "plan": {"cost": 0.3, "check_cost": 0.01}}},
                {"id": "b", "lead": "cmo", "better": "auto", "pairs": {},
                 "arms": {"auto": {"route": "plan", "cost": 0.2, "check_cost": 0.02}}}]
        text = compare.summary(rows)
        self.assertIn("Auto routes: answer 1, plan 1.", text)
        self.assertIn("Check turns in the plan arm: $0.0100 of $0.3000.", text)
        self.assertIn("Check turns in the auto arm: $0.0200 of $0.3000.", text)

    def test_plan_arm_with_no_plan(self):
        got = compare.plan_arm(lambda p: [{"chat_id": "c1"}, {"delta": "answer"}],
                               {"id": "c", "lead": "cmo", "brief": "b", "intake": "x"}, "cmo",
                               thread=lambda chat: [{"role": "assistant", "bot": "cmo", "content": "answer", "cost": 0.01,
                                                     "notices": ["The plan did not hold up: no brief"]}])
        self.assertEqual((got["status"], got["plan"]), ("failed", ""))
        self.assertEqual(got["why"], "No plan was drafted. The plan did not hold up: no brief. @cmo replied: answer")
        self.assertEqual(got["cost"], 0.01)

    def test_single_arm_asks_for_the_bots_own_answer(self):
        lead = next(c for c in compare.load() if "lead" in c)
        self.assertEqual(compare.alone(lead), f"@{lead['lead']} {lead['brief']}\n\n{compare.OWN_ANSWER}")
        wf = wf_cases()[0]
        step = compare._one_step(wf["workflow"]).steps[0]
        self.assertEqual(compare.alone(wf), f"@{step.bot} /{step.skill} {wf['brief']}")
        from dashboard import workflow_turns
        self.assertIn("asks for your own answer", workflow_turns.PLAN_RULE)
        self.assertIn("The last step hands back the whole result the owner asked for", workflow_turns.PLAN_RULE)
        self.assertIn("even when one bot could do the work", workflow_turns.PLAN_ASKED)
        self.assertIn("unless the owner asks for a plan", workflow_turns.PLAN_RULE)

    def test_single_arm_that_drafts_a_plan_fails(self):
        events = [{"chat_id": "c1"}, {"plan": {"title": "T"}, "msg": 1}]
        with mock.patch.object(compare, "_thread", return_value=[{"bot": "cmo", "content": "why", "cost": 0.01}]):
            got = compare._arm(lambda p: events, {"messages": []}, "cmo", False)
        self.assertEqual((got["status"], got["why"], got["plan"]), ("failed", compare.DRAFTED_INSTEAD, ""))

    def test_fixture_switches_the_lead_on(self):
        from core import bots
        case = {"id": "c", "lead": "cto", "brief": "b", "intake": "# Acme\n"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch("index.build"):
            compare._fixture(Path(tmp), case)
            self.assertTrue(bots.team(Path(tmp), compare.WS).bots["cto"].active)

    def test_judge_case_lead_and_plan_pairs(self):
        lead = next(c for c in compare.load() if "lead" in c)
        arms = {a: {"plan": f"{a} plan", "cost": 0.1} for a in ("plan", "single")}

        def judge(prompt):  # prefers the drafted plan, then the workflow
            best = next(t for t in ("plan plan", "workflow plan", "single plan") if t in prompt)
            first = prompt.index("Plan A:") < prompt.index(best) < prompt.index("Plan B:")
            return json.dumps({"A": dict(SCORES, risks=5) if first else SCORES,
                               "B": SCORES if first else dict(SCORES, risks=5),
                               "better": "A" if first else "B", "why": "w"}), 0.01
        got = compare.judge_case(lead, arms, judge)
        self.assertEqual((got["better"], got["lead"], got["workflow"]), ("plan", lead["lead"], None))
        self.assertEqual(got["pairs"]["plan:single"]["scores"], {"plan": 22.0, "single": 20.0})
        wf = wf_cases()[0]
        arms = {a: {"plan": f"{a} plan", "cost": 0.1} for a in ("workflow", "single", "baseline", "plan")}
        got = compare.judge_case(wf, arms, judge, ("plan",))
        self.assertEqual(sorted(got["pairs"]), ["baseline", "plan:single", "plan:workflow", "single"])
        self.assertEqual(got["pairs"]["plan:workflow"]["better"], "plan")

    def test_summary_lists_plan_pairs(self):
        def res(better, scores):
            return {"id": "c", "lead": "cmo", "workflow": None, "better": better, "scores": scores, "why": "",
                    "arms": {"plan": {"cost": 0.4}, "single": {"cost": 0.1}}, "judge_cost": 0.02,
                    "pairs": {"plan:single": {"better": better, "scores": scores}}}
        text = compare.summary([res("plan", {"plan": 22, "single": 20}), res("single", {"plan": 18, "single": 20})])
        self.assertIn("plan vs single: plan better in 1/2, single better in 1. Mean score 20.0 vs 20.0/25. "
                      "Cost: plan $0.8000, single $0.2000 (4.0x).", text)
        self.assertNotIn("Workflow better", text)

    def test_spend_prompt_names_the_plan_arm(self):
        asked = []
        with mock.patch("builtins.input", side_effect=lambda q: asked.append(q) or "n"), \
                mock.patch.object(compare.subprocess, "run") as run, contextlib.redirect_stdout(io.StringIO()):
            compare.main(["--plan", "--case", "acme-soft-launch"])
            compare.main(["--case", "acme-soft-launch"])
        run.assert_not_called()
        self.assertIn("drafted plan", asked[0])
        self.assertIn("drafted plan", asked[1])  # a lead case always runs the plan arm

    def test_turn_outcome_reports_a_plan(self):
        good = ("Needs two areas.\nPLAN: Pricing change\nbrief: New price for acme.\n"
                "1. bot: cmo | output: rival prices\n2. bot: cos | output: rollout")
        case = {"id": "x", "msg": "@cmo change our price", "reply": good, "expect": {"plan": True}}
        self.assertEqual(turns.check(case, turns.run(case)), [])
        case = {"id": "x", "msg": "@cmo a tagline", "reply": "Acme: get paid.", "expect": {"plan": False}}
        self.assertEqual(turns.check(case, turns.run(case)), [])

    def test_live_cases_expect_no_unprompted_plan(self):
        no_plan = [c for c in json.loads(live.CASES.read_text()) if (c.get("expect") or {}).get("plan") is False]
        self.assertEqual(len(no_plan), 4)  # the fourth is the one-line question the answer rail must not grow
        self.assertEqual(sorted(c["msg"].split()[0] for c in no_plan), ["@cmo", "@cmo", "@gtm", "@research"])
        self.assertEqual(min((c["expect"].get("max_chars") or 0) for c in no_plan), 300)


class AccuracyArms(unittest.TestCase):
    """The measurement arms: one extra-arm tuple per case, and repeated runs of the same case."""

    def lead(self):
        return next(c for c in compare.load() if "checker" in c)

    def test_extra_tuple_orders_the_pairs_and_the_head(self):
        lead, wf = self.lead(), wf_cases()[0]
        self.assertEqual(compare.pairs(lead), [("plan", "single")])
        self.assertEqual(compare.pairs(lead, ("auto",)), [("auto", "single")])
        self.assertEqual(compare.pairs(lead, ("plan", "best2", "xcheck")),
                         [("best2", "single"), ("xcheck", "single"), ("plan", "single")])
        self.assertEqual(compare.pairs(lead, ("find", "plan")), [("find", "single"), ("plan", "single")])
        self.assertEqual(compare.pairs(wf, ("best2",)), compare.pairs(wf))  # lead cases only
        self.assertEqual(compare.pairs(wf, ("plan",)),
                         [("workflow", "single"), ("workflow", "baseline"),
                          ("plan", "single"), ("plan", "workflow")])

    def test_a_dependent_arm_keeps_single_first(self):
        lead = self.lead()
        for extra in (("best2",), ("xcheck",), ("best2", "xcheck"), ("best2", "find")):
            with self.subTest(extra):
                order = compare.arm_order(lead, extra)
                self.assertEqual(order[:2], ["single", extra[0]])
                self.assertEqual(sorted(order),
                                 sorted({a for p in compare.pairs(lead, extra) for a in p}))

    def test_run_one_keeps_todays_seeds_and_later_runs_differ(self):
        lead = self.lead()
        self.assertEqual(compare.order_for(lead["id"], 1), compare.order_for(lead["id"]))
        self.assertEqual(compare.arm_order(lead, ("find",), 1), compare.arm_order(lead, ("find",)))
        self.assertTrue([c["id"] for c in compare.load()
                         if compare.order_for(c["id"], 2) != compare.order_for(c["id"], 1)])

    def test_run_arms_fills_the_callers_rows(self):
        rows, ran = {}, []
        runs = {"single": lambda: ran.append("single") or {"arm": "single"},
                "best2": lambda: ran.append(rows.get("single", {}).get("arm")) or {"arm": "best2"}}
        out = compare.run_arms(["single", "best2"], runs, rows)
        self.assertEqual(ran, ["single", "single"])  # the dependent arm saw the finished row
        self.assertEqual(out, rows)

    def test_every_case_in_a_run_reaches_the_dependent_arms(self):
        # One runner set per case, and the next case's set must still reach the arm helpers: the
        # runners live outside the case loop so no local of the loop can shadow them.
        from evals import arms
        seen = []
        with mock.patch.object(arms, "best2_arm", side_effect=lambda *a, **k: seen.append(a[3])), \
                mock.patch.object(arms, "xcheck_arm", side_effect=lambda *a, **k: seen.append(a[3])):
            for case in [c for c in compare.load() if "checker" in c][:2]:
                rows = {"single": {"plan": f"{case['id']} draft"}}
                runs = compare.case_runs(lambda p: None, case, case["lead"], rows)
                runs["best2"]()
                runs["xcheck"]()
        self.assertEqual(len(seen), 4)
        self.assertEqual(len({r["plan"] for r in seen}), 2)  # each case's own draft, not the first's

    def test_repeat_bounds(self):
        for bad in ("0", "4"):
            with self.subTest(bad), mock.patch("builtins.input", side_effect=AssertionError("asked")), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(compare.main(["--repeat", bad]), 2)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            compare.main(["--repeat", "x"])  # argparse refuses a non-integer itself

    def test_summary_lists_every_run_and_their_agreement(self):
        def row(run, better):
            return {"id": "acme-price-change", "lead": "cmo", "workflow": None, "run": run, "better": better,
                    "scores": {"best2": 21, "single": 20}, "why": "", "judge_cost": 0.02,
                    "arms": {"best2": {"cost": 0.2}, "single": {"cost": 0.1}},
                    "pairs": {"best2:single": {"better": better, "scores": {"best2": 21, "single": 20}}}}
        text = compare.summary([row(1, "best2"), row(2, "single")])
        self.assertIn("acme-price-change run 1: best2", text)
        self.assertIn("acme-price-change run 2: single", text)
        self.assertIn("Repeat agreement: 0 of 1 cases", text)
        self.assertIn("best2 vs single: best2 better in 1/2", text)
        agreed = compare.summary([row(1, "best2"), row(2, "best2")])
        self.assertIn("Repeat agreement: 1 of 1 cases", agreed)
        once = compare.summary([row(1, "best2")])  # one run each: no agreement line
        self.assertNotIn("Repeat agreement", once)

    def test_a_skipped_case_says_why_and_is_left_out_of_the_agreement(self):
        case = next(c for c in compare.load() if "lead" in c and "checker" not in c)
        rows = [compare.skipped(case, "best2", r) for r in (1, 2)]
        text = compare.summary(rows)
        self.assertIn(f"{case['id']} run 1: none  the best2 arm did not run", text)
        self.assertNotIn("Repeat agreement", text)  # two runs of nothing is not an agreement
        both = compare.summary(rows + [{"id": "acme-price-change", "lead": "cmo", "workflow": None, "run": r,
                                        "better": "best2", "scores": {}, "why": "", "judge_cost": 0.0,
                                        "arms": {"best2": {"cost": 0.2}}, "pairs": {}} for r in (1, 2)])
        self.assertIn("Repeat agreement: 1 of 1 cases", both)

    def test_lead_cases_name_a_checker_that_is_not_the_lead(self):
        from core import bots
        defs = bots.load_defs()
        leads = [c for c in compare.load() if "lead" in c]
        checked = [c for c in leads if "checker" in c]
        self.assertEqual((len(leads), len(checked)), (12, 6))  # the measured six carry a checker
        for c in checked:
            self.assertEqual(set(c), {"id", "lead", "checker", "brief", "intake"})
            self.assertIn(c["checker"], defs)
            self.assertNotEqual(c["checker"], c["lead"])

    def test_a_bad_checker_is_refused(self):
        good, wf = self.lead(), wf_cases()[0]
        bad = {"unknown checker": [dict(good, checker="nobody")],
               "checker is the lead": [dict(good, checker=good["lead"])],
               "checker without a lead": [dict(wf, checker="cos")]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            for why, data in bad.items():
                path.write_text(json.dumps(data))
                with self.subTest(why), self.assertRaises(ValueError):
                    compare.load(path)

    def test_fixture_switches_the_checker_on(self):
        from core import bots
        case = {"id": "c", "lead": "ops", "checker": "cto", "brief": "b", "intake": "# Acme\n"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch("index.build"):
            compare._fixture(Path(tmp), case)
            team = bots.team(Path(tmp), compare.WS)
        self.assertTrue(team.bots["cto"].active and team.bots["ops"].active)

    def test_a_case_without_a_checker_is_skipped_not_lost(self):
        row = compare.skipped({"id": "x", "lead": "cmo"}, "best2", 2)
        self.assertEqual((row["better"], row["scores"], row["arms"], row["run"]), ("none", {}, {}, 2))
        self.assertEqual((row["lead"], row["pairs"]), ("cmo", {}))
        self.assertIn(compare.NO_CHECKER, row["why"])
        self.assertIn("best2", row["why"])

    def test_read_pick(self):
        from evals import arms
        self.assertEqual(arms.read_pick("PICK: 2\nIt names the risk."), 2)
        self.assertEqual(arms.read_pick("**PICK: 1**"), 1)
        for bad in ("PICK: 3", "PICK: 1\nPICK: 2", "Draft 2 is better", "", None):
            with self.subTest(bad):
                self.assertIsNone(arms.read_pick(bad))

    def test_the_pick_label_order_is_seeded_per_case_and_run(self):
        from evals import arms
        self.assertEqual({arms.label_order(c["id"], 1) for c in compare.load()}, {(1, 2), (2, 1)})
        self.assertTrue([c["id"] for c in compare.load()
                         if arms.label_order(c["id"], 2) != arms.label_order(c["id"], 1)])

    def test_best2_runs_one_more_draft_then_picks(self):
        from evals import arms
        sent = []
        threads = {"c2": [{"role": "user", "content": "x"},
                          {"role": "assistant", "bot": "cmo", "content": "Draft two.", "cost": 0.04}],
                   "c3": [{"role": "user", "content": "x"},
                          {"role": "assistant", "bot": "gtm", "content": "PICK: 2\nmore specific",
                           "cost": 0.01}]}

        def post(payload):
            sent.append(payload)
            return [{"chat_id": "c2" if len(sent) == 1 else "c3"}]
        case = {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "Price it.", "intake": "x"}
        draft = {"plan": "Draft one, by @research.", "cost": 0.05, "status": "done", "chat": "c1", "turns": 1}
        with mock.patch.object(arms, "label_order", return_value=(1, 2)):
            got = arms.best2_arm(post, case, "cmo", draft, thread=lambda c: threads.get(c, []))
        self.assertEqual(sent[0]["messages"][0]["content"], compare.alone(case))
        pick = sent[1]["messages"][0]["content"]
        self.assertTrue(pick.startswith("@gtm "))
        self.assertIn("Draft 1:", pick)
        self.assertIn("the research bot", pick)  # blinded: the judge's own rule, no handles
        self.assertNotIn("@research", pick)
        self.assertEqual((got["plan"], got["picked"], got["same"]), ("Draft two.", 2, False))
        # the shared draft, the second draft and the pick: every turn the arm spent
        self.assertEqual((got["cost"], got["drafts"], got["turns"]), (0.1, 2, 3))

    def test_best2_maps_the_pick_back_through_a_swapped_label_order(self):
        from evals import arms
        threads = {"c2": [{"role": "assistant", "bot": "cmo", "content": "Draft two.", "cost": 0.04}],
                   "c3": [{"role": "assistant", "bot": "gtm", "content": "PICK: 1", "cost": 0.01}]}
        sent = []
        with mock.patch.object(arms, "label_order", return_value=(2, 1)):  # draft B sits in slot 1
            got = arms.best2_arm(lambda p: sent.append(p) or [{"chat_id": "c2" if len(sent) == 1 else "c3"}],
                                 {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "b", "intake": "x"},
                                 "cmo", {"plan": "Draft one.", "cost": 0.05, "status": "done", "chat": "c1"},
                                 thread=lambda c: threads.get(c, []))
        self.assertEqual((got["plan"], got["picked"]), ("Draft two.", 2))
        self.assertLess(sent[1]["messages"][0]["content"].index("Draft two."),
                        sent[1]["messages"][0]["content"].index("Draft one."))

    def test_best2_keeps_the_first_draft_when_the_pick_does_not_hold_up(self):
        from evals import arms
        threads = {"c2": [{"role": "assistant", "bot": "cmo", "content": "Draft two.", "cost": 0.04}],
                   "c3": [{"role": "assistant", "bot": "gtm", "content": "Both are fine.", "cost": 0.01}]}
        sent = []
        got = arms.best2_arm(lambda p: sent.append(p) or [{"chat_id": "c2" if len(sent) == 1 else "c3"}],
                             {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "b", "intake": "x"},
                             "cmo", {"plan": "Draft one.", "cost": 0.05, "status": "done", "chat": "c1"},
                             thread=lambda c: threads.get(c, []))
        self.assertEqual((got["plan"], got["picked"], got["same"]), ("Draft one.", "none", True))

    def test_best2_with_no_second_draft_keeps_the_first_and_says_why(self):
        from evals import arms
        got = arms.best2_arm(lambda p: [{"chat_id": "c2"}, {"error": "Daily cap reached."}],
                             {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "b", "intake": "x"},
                             "cmo", {"plan": "Draft one.", "cost": 0.05, "status": "done", "chat": "c1"},
                             thread=lambda c: [])
        self.assertEqual((got["plan"], got["picked"], got["same"], got["drafts"]), ("Draft one.", "none", True, 1))
        self.assertEqual(got["status"], "failed")
        self.assertIn("Daily cap reached.", got["why"])

    def test_an_identical_arm_is_a_tie_and_spends_no_judge_call(self):
        calls = []
        rows = {"best2": {"plan": "Same text.", "cost": 0.2, "same": True},
                "single": {"plan": "Same text.", "cost": 0.1}}
        got = compare.judge_pair(self.lead(), rows, "single",
                                 lambda p: calls.append(p) or ("{}", 0.06), "best2")
        self.assertEqual((got["better"], got["judge_cost"], got["same"]), ("tie", 0.0, True))
        self.assertEqual(calls, [])
        self.assertIn(compare.SAME_TIE, got["why"])
        empty = compare.judge_pair(self.lead(), {"best2": {"plan": ""}, "single": {"plan": ""}}, "single",
                                   lambda p: calls.append(p) or ("{}", 0.06), "best2")
        self.assertEqual((empty["better"], calls), ("none", []))  # no plan at all still reports that

    def test_read_check(self):
        from evals import arms
        self.assertEqual(arms.read_check("PASS"), ("pass", ""))
        self.assertEqual(arms.read_check("WEAK: no numbers for the second month."),
                         ("weak", "no numbers for the second month."))
        self.assertEqual(arms.read_check("**ASK: which city?**"), ("ask", "which city?"))
        for bad in ("Looks good to me.", "", None):
            with self.subTest(bad):
                self.assertEqual(arms.read_check(bad), ("none", ""))

    def test_xcheck_revises_only_on_weak(self):
        from evals import arms
        sent = []
        threads = {"c9": [{"role": "user", "content": "check"},
                          {"role": "assistant", "bot": "gtm", "content": "WEAK: no dates.", "cost": 0.02}],
                   "c1": [{"role": "user", "content": "@cmo b"},
                          {"role": "assistant", "bot": "cmo", "content": "Draft one.", "cost": 0.05},
                          {"role": "user", "content": "revise"},
                          {"role": "assistant", "bot": "cmo", "content": "Revised, with dates.", "cost": 0.04}]}

        def post(payload):
            sent.append(payload)
            return [{"chat_id": "c9" if len(sent) == 1 else "c1"}]
        case = {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "b", "intake": "x"}
        draft = {"plan": "Draft one.", "cost": 0.05, "chat": "c1", "status": "done"}
        with mock.patch.object(arms, "xcheck_engine"):
            got = arms.xcheck_arm(post, case, "cmo", draft, thread=lambda c: threads.get(c, []))
        self.assertTrue(sent[0]["messages"][0]["content"].startswith("@gtm "))
        self.assertIn("Draft one.", sent[0]["messages"][0]["content"])
        self.assertIn("PASS", sent[0]["messages"][0]["content"])
        self.assertEqual(sent[1]["chat_id"], "c1")  # the lead revises in its own thread
        self.assertIn("no dates.", sent[1]["messages"][0]["content"])
        self.assertEqual((got["plan"], got["weak"], got["same"], got["verdict"]),
                         ("Revised, with dates.", True, False, "weak"))
        # the draft and the revise out of the lead's own thread, plus the check turn
        self.assertEqual((got["cost"], got["cost_codex"], got["turns"]), (0.11, 0.02, 3))

    def test_xcheck_on_pass_keeps_the_draft_and_sends_nothing_more(self):
        from evals import arms
        sent = []
        with mock.patch.object(arms, "xcheck_engine"):
            got = arms.xcheck_arm(lambda p: sent.append(p) or [{"chat_id": "c9"}],
                                  {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "b", "intake": "x"},
                                  "cmo", {"plan": "Draft one.", "cost": 0.05, "chat": "c1", "status": "done",
                                          "turns": 1},
                                  thread=lambda c: [{"role": "assistant", "bot": "gtm", "content": "PASS",
                                                     "cost": 0.01}])
        self.assertEqual(len(sent), 1)
        self.assertEqual((got["plan"], got["weak"], got["verdict"], got["same"]),
                         ("Draft one.", False, "pass", True))
        self.assertEqual((got["cost"], got["cost_codex"], got["turns"]), (0.06, 0.01, 2))

    def test_the_codex_pin_is_cleared_even_when_the_turn_raises(self):
        from dashboard.engines import config
        from evals import arms
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "team").mkdir()
            with self.assertRaises(RuntimeError), arms.xcheck_engine("gtm", root=root):
                self.assertEqual(config.load(root)["bots"], {f"{compare.WS}/gtm": arms.CROSS_ENGINE})
                raise RuntimeError("boom")
            self.assertEqual(config.load(root)["bots"], {})

    def test_a_failed_check_leaves_the_draft_and_says_why(self):
        from evals import arms
        with mock.patch.object(arms, "xcheck_engine"):
            got = arms.xcheck_arm(lambda p: [{"chat_id": "c9"},
                                             {"error": "Codex is not installed on this machine."}],
                                  {"id": "c", "lead": "cmo", "checker": "gtm", "brief": "b", "intake": "x"},
                                  "cmo", {"plan": "Draft one.", "cost": 0.05, "chat": "c1", "status": "done"},
                                  thread=lambda c: [])
        self.assertEqual((got["plan"], got["weak"], got["status"]), ("Draft one.", False, "failed"))
        self.assertIn("Codex is not installed", got["why"])

    def test_revise_asks_the_lead_to_strengthen_its_own_draft(self):
        from evals import arms
        sent = []
        threads = {"c1": [{"role": "user", "content": "@cmo b"},
                          {"role": "assistant", "bot": "cmo", "content": "Draft one.", "cost": 0.05},
                          {"role": "user", "content": "revise"},
                          {"role": "assistant", "bot": "cmo", "content": "Stronger, with dates.", "cost": 0.04}]}
        got = arms.revise_arm(lambda p: sent.append(p) or [{"chat_id": "c1"}],
                              {"id": "c", "lead": "cmo", "brief": "b", "intake": "x"},
                              "cmo", {"plan": "Draft one.", "cost": 0.05, "chat": "c1", "status": "done",
                                      "turns": 1},
                              thread=lambda c: threads.get(c, []))
        self.assertEqual(len(sent), 1)  # one turn only: nobody checks
        self.assertEqual(sent[0]["chat_id"], "c1")  # the lead revises in its own thread
        ask = sent[0]["messages"][0]["content"]
        self.assertTrue(ask.startswith("@cmo "))
        self.assertNotIn("reviewer", ask)
        self.assertIn("specifics, numbers, dates and owners", ask)  # the check phase's own criteria
        self.assertEqual((got["plan"], got["same"], got["status"]), ("Stronger, with dates.", False, "done"))
        self.assertEqual((got["cost"], got["turns"]), (0.09, 2))  # the draft and the revise

    def test_revise_with_nothing_back_keeps_the_draft(self):
        from evals import arms
        got = arms.revise_arm(lambda p: [{"chat_id": "c1"}],
                              {"id": "c", "lead": "cmo", "brief": "b", "intake": "x"},
                              "cmo", {"plan": "Draft one.", "cost": 0.05, "chat": "c1", "status": "done"},
                              thread=lambda c: [])
        self.assertEqual((got["plan"], got["same"], got["status"]), ("Draft one.", True, "failed"))
        self.assertEqual(got["why"], arms.NO_REVISE)

    def test_the_revise_arm_needs_no_checker_and_runs_every_lead_case(self):
        case = next(c for c in compare.load() if "lead" in c and "checker" not in c)
        self.assertIn("revise", compare.DEPENDENT)  # still built on the single arm's draft
        self.assertNotIn("revise", compare.NEEDS_CHECKER)
        self.assertEqual(compare.arm_order(case, ("revise",))[:2], ["single", "revise"])
        asked = []
        with mock.patch("builtins.input", side_effect=lambda q: asked.append(q) or "n"), \
                mock.patch.object(compare.subprocess, "run") as run, \
                contextlib.redirect_stdout(io.StringIO()):
            compare.main(["--revise"])
        run.assert_not_called()
        self.assertIn(f"Compare runs {len(compare.load())} cases", asked[0])  # none skipped
        self.assertIn("revise turn", asked[0])

    def test_criteria_asks_once_with_the_judges_criteria_in_the_message(self):
        from evals import arms
        case = {"id": "c", "lead": "cmo", "brief": "Price it.", "intake": "x"}
        sent = []
        with mock.patch.object(compare, "_arm", side_effect=lambda post, first, maker, wf: sent.append(
                (first, maker, wf)) or {"plan": "An answer.", "cost": 0.06, "turns": 1}):
            got = arms.criteria_arm(lambda p: None, case, "cmo")
        first, maker, wf = sent[0]
        ask = first["messages"][0]["content"]
        self.assertEqual(len(first["messages"]), 1)  # one turn, nothing after it
        self.assertTrue(ask.startswith(compare.alone(case)))  # the baseline's own message, extended
        self.assertIn(arms.CRITERIA_RULE, ask)
        self.assertEqual((maker, wf, got["plan"]), ("cmo", False, "An answer."))

    def test_the_criteria_arm_stands_alone_and_needs_no_draft(self):
        case = next(c for c in compare.load() if "lead" in c and "checker" not in c)
        self.assertNotIn("criteria", compare.DEPENDENT)  # not built on the single arm's draft
        self.assertNotIn("criteria", compare.NEEDS_CHECKER)
        self.assertEqual(sorted(compare.arm_order(case, ("criteria",))), ["criteria", "single"])
        self.assertEqual(compare.pairs(case, ("criteria",)), [("criteria", "single")])
        asked = []
        with mock.patch("builtins.input", side_effect=lambda q: asked.append(q) or "n"), \
                mock.patch.object(compare.subprocess, "run") as run, \
                contextlib.redirect_stdout(io.StringIO()):
            compare.main(["--criteria"])
        run.assert_not_called()
        self.assertIn(f"Compare runs {len(compare.load())} cases", asked[0])  # none skipped
        self.assertIn("criteria in the message", asked[0])

    def test_the_rail_arm_sends_the_baselines_own_message(self):
        from evals import arms
        case = {"id": "c", "lead": "cmo", "brief": "Price it.", "intake": "x"}
        sent = []
        with mock.patch.object(compare, "_arm", side_effect=lambda post, first, maker, wf: sent.append(
                (first, maker, wf)) or {"plan": "An answer.", "cost": 0.06, "turns": 1}):
            got = arms.rail_arm(lambda p: None, case, "cmo")
        first, maker, wf = sent[0]
        ask = first["messages"][0]["content"]
        self.assertEqual(len(first["messages"]), 1)  # one turn, nothing after it
        self.assertEqual(ask, compare.alone(case))  # the lever is the rail, so the ask adds nothing
        self.assertNotIn(arms.CRITERIA_RULE, ask)
        self.assertEqual((maker, wf, got["plan"]), ("cmo", False, "An answer."))

    def test_the_rail_arm_alone_answers_with_the_section_on(self):
        from dashboard import ai_rules, server
        from evals import arms
        for base in ("off", "list"):
            os.environ[server.ANSWER_RAIL] = base  # as the child run pins it
            try:
                with self.subTest(base):
                    self.assertEqual("What an answer owes" in server.rail(), base == "list")
                    self.assertNotIn(ai_rules.ANSWER_CONSISTENT, server.rail())  # never the whole section
                    seen = []
                    with mock.patch.object(compare, "_arm", side_effect=lambda *a, **k: seen.append(
                            server.rail()) or {"plan": ""}):
                        arms.rail_arm(lambda p: None,
                                      {"id": "c", "lead": "cmo", "brief": "b", "intake": "x"}, "cmo")
                    self.assertIn(server.ANSWER, seen[0])  # the whole section, closing line and all
                    self.assertEqual(os.environ[server.ANSWER_RAIL], base)  # the run's variant again
            finally:
                os.environ.pop(server.ANSWER_RAIL, None)

    def test_the_child_run_pins_the_baselines_variant(self):
        from dashboard import server
        src = Path(compare.__file__).read_text(encoding="utf-8")
        self.assertIn('os.environ[server.ANSWER_RAIL] = args.rail_base or "off"', src)
        os.environ.pop(server.ANSWER_RAIL, None)
        self.assertIn(server.ANSWER, server.rail())  # the product carries the whole section by default

    def test_the_section_variants_are_the_product_the_criteria_and_nothing(self):
        from dashboard import ai_rules, server
        self.assertEqual(server.answer_section("full"), server.ANSWER)
        self.assertEqual(server.answer_section("list"), server.ANSWER_CRITERIA)
        self.assertEqual(server.answer_section("off"), "")
        self.assertEqual(server.answer_section("nonsense"), server.ANSWER)  # unknown reads as the product
        self.assertNotIn(ai_rules.ANSWER_CONSISTENT, server.answer_section("list"))
        self.assertTrue(server.ANSWER.endswith(ai_rules.ANSWER_CONSISTENT))

    def test_the_rail_base_reaches_the_child_and_the_saved_run(self):
        seen = {}

        def fake_run(cmd, cwd, env):
            seen["cmd"] = cmd
            Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps([]))
            return mock.Mock(returncode=0)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(compare, "_runs_dir", return_value=Path(tmp)), \
                mock.patch.object(compare.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(compare, "summary", return_value=""), \
                mock.patch("builtins.input", side_effect=AssertionError("asked")), \
                contextlib.redirect_stdout(io.StringIO()):
            compare.main(["--rail", "--rail-base", "list", "--case", "acme-price-change", "--yes"])
            saved = json.loads(next(Path(tmp).glob("compare-*.json")).read_text())
        self.assertEqual(seen["cmd"][seen["cmd"].index("--rail-base") + 1], "list")
        self.assertEqual(saved["rail_base"], "list")  # the run says what its baseline carried

    def test_the_rail_arm_stands_alone_and_needs_no_draft(self):
        case = next(c for c in compare.load() if "lead" in c and "checker" not in c)
        self.assertEqual(compare.LEAD_ARMS[0], "rail")  # asked for, it is the headline pair
        self.assertNotIn("rail", compare.DEPENDENT)
        self.assertNotIn("rail", compare.NEEDS_CHECKER)
        self.assertEqual(sorted(compare.arm_order(case, ("rail",))), ["rail", "single"])
        self.assertEqual(compare.pairs(case, ("rail",)), [("rail", "single")])
        asked = []
        with mock.patch("builtins.input", side_effect=lambda q: asked.append(q) or "n"), \
                mock.patch.object(compare.subprocess, "run") as run, \
                contextlib.redirect_stdout(io.StringIO()):
            compare.main(["--rail"])
        run.assert_not_called()
        self.assertIn(f"Compare runs {len(compare.load())} cases", asked[0])  # none skipped
        self.assertIn("answer rail on", asked[0])

    def test_the_rail_cases_are_fresh_lead_cases(self):
        fresh = compare.load(Path(compare.CASES).parent / "rail.json")
        self.assertEqual(len(fresh), 6)
        self.assertTrue(all("lead" in c and "checker" not in c for c in fresh))
        shipped = compare.load()
        self.assertFalse({c["id"] for c in fresh} & {c["id"] for c in shipped})
        self.assertFalse({c["brief"] for c in fresh} & {c["brief"] for c in shipped})
        self.assertFalse({c["intake"] for c in fresh} & {c["intake"] for c in shipped})

    def test_xcheck_needs_codex_ready(self):
        from dashboard.engines import registry
        with mock.patch.object(registry, "statuses", return_value=[{"id": "codex", "ok": False}]), \
                mock.patch("builtins.input", side_effect=AssertionError("asked")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(compare.main(["--xcheck", "--case", "acme-price-change"]), 2)
        self.assertIn("codex login", err.getvalue())

    def test_summary_reports_the_weak_rate_and_the_codex_share(self):
        def row(run, weak):
            return {"id": "acme-price-change", "lead": "cmo", "workflow": None, "run": run, "better": "tie",
                    "scores": {}, "why": "", "judge_cost": 0.0,
                    "arms": {"xcheck": {"cost": 0.11, "cost_codex": 0.02, "weak": weak},
                             "single": {"cost": 0.05}},
                    "pairs": {"xcheck:single": {"better": "tie", "scores": {}}}}
        text = compare.summary([row(1, True), row(2, False)])
        self.assertIn("xcheck found the draft weak in 1 of 2 runs.", text)
        self.assertIn("Codex check turns: $0.0400 of $0.2200, an upper-bound estimate", text)

    def test_summary_counts_how_often_best2_took_the_second_draft(self):
        def row(run, picked):
            return {"id": "acme-price-change", "lead": "cmo", "workflow": None, "run": run, "better": "tie",
                    "scores": {}, "why": "", "judge_cost": 0.0,
                    "arms": {"best2": {"cost": 0.2, "picked": picked}, "single": {"cost": 0.1}},
                    "pairs": {"best2:single": {"better": "tie", "scores": {}}}}
        text = compare.summary([row(1, 2), row(2, 1)])
        self.assertIn("best2 picked the second draft in 1 of 2 runs.", text)

    def test_the_repeat_count_reaches_the_child_and_the_spend_prompt(self):
        seen = {}

        def fake_run(cmd, cwd, env):
            seen["cmd"] = cmd
            Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps([
                {"id": "acme-price-change", "lead": "cmo", "run": r, "better": "tie", "scores": {}, "why": "",
                 "judge_cost": 0.0, "arms": {}, "pairs": {}} for r in (1, 2)]))
            return mock.Mock(returncode=0)
        asked = []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(compare, "_runs_dir", return_value=Path(tmp)), \
                mock.patch.object(compare.subprocess, "run", side_effect=fake_run), \
                mock.patch("builtins.input", side_effect=lambda q: asked.append(q) or "y"), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(compare.main(["--case", "acme-price-change", "--repeat", "2"]), 0)
        self.assertEqual(seen["cmd"][seen["cmd"].index("--repeat") + 1], "2")
        self.assertIn("2 times", asked[0])

    def test_every_arm_flag_reaches_the_child(self):
        # A flag the child never hears leaves it running the default plan arm: the run then spends on
        # an arm nobody asked for and the asked-for one never runs.
        seen = {}

        def fake_run(cmd, cwd, env):
            seen["cmd"] = cmd
            Path(cmd[cmd.index("--out") + 1]).write_text(json.dumps([]))
            return mock.Mock(returncode=0)
        # xcheck has its own test: that run refuses before the child when Codex is not logged in.
        for arm in (a for a in compare.LEAD_ARMS if a != "xcheck"):
            with self.subTest(arm), tempfile.TemporaryDirectory() as tmp, \
                    mock.patch.object(compare, "_runs_dir", return_value=Path(tmp)), \
                    mock.patch.object(compare.subprocess, "run", side_effect=fake_run), \
                    mock.patch.object(compare, "summary", return_value=""), \
                    mock.patch("builtins.input", side_effect=AssertionError("asked")), \
                    contextlib.redirect_stdout(io.StringIO()):
                compare.main([f"--{arm}", "--case", "acme-price-change", "--yes"])
            self.assertIn(f"--{arm}", seen["cmd"])
            self.assertEqual([a for a in compare.LEAD_ARMS if f"--{a}" in seen["cmd"]], [arm])

    def test_the_spend_prompt_counts_only_the_cases_an_arm_can_run(self):
        asked = []
        with mock.patch("builtins.input", side_effect=lambda q: asked.append(q) or "n"), \
                mock.patch.object(compare.subprocess, "run") as run, \
                contextlib.redirect_stdout(io.StringIO()):
            compare.main(["--best2"])
            compare.main([])
        run.assert_not_called()
        total = len(compare.load())
        checked = len([c for c in compare.load() if "checker" in c])
        self.assertIn(f"Compare runs {checked} cases", asked[0])
        self.assertIn(f"({total - checked} of {total} name no checker bot", asked[0])
        self.assertIn(f"Compare runs {total} cases", asked[1])  # no dependent arm: every case runs


class Cli(unittest.TestCase):
    def test_usage_names_plan_flag(self):
        from evals import __main__ as entry
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(entry.main(["--bogus"]), 2)
        self.assertIn("--compare [--plan]", err.getvalue())
        for flag in ("--best2", "--xcheck", "--revise", "--criteria", "--rail", "--repeat N"):
            self.assertIn(flag, err.getvalue())

    def test_the_measurement_flags_pass_through(self):
        args = leobot.build_parser().parse_args(["eval", "--compare", "--best2", "--xcheck", "--revise",
                                                 "--criteria", "--rail", "--repeat", "2", "--yes"])
        with mock.patch.object(leobot.subprocess, "call", return_value=0) as call:
            self.assertEqual(leobot.cmd_eval(args), 0)
        cmd = call.call_args[0][0]
        self.assertEqual(cmd[cmd.index("--repeat") + 1], "2")
        for flag in ("--best2", "--xcheck", "--revise", "--criteria", "--rail"):
            self.assertIn(flag, cmd)

    def test_the_measurement_flags_need_compare(self):
        for argv in (["eval", "--best2"], ["eval", "--repeat", "2"]):
            args = leobot.build_parser().parse_args(argv)
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(leobot.cmd_eval(args), 2)
            self.assertIn("--compare", err.getvalue())

    def test_live_flags_need_live(self):
        args = leobot.build_parser().parse_args(["eval", "--engine", "claude-code"])
        self.assertEqual(leobot.cmd_eval(args), 2)

    def test_live_flags_pass_through(self):
        args = leobot.build_parser().parse_args(["eval", "--live", "--case", "c1", "--yes"])
        with mock.patch.object(leobot.subprocess, "call", return_value=0) as call:
            self.assertEqual(leobot.cmd_eval(args), 0)
        self.assertEqual(call.call_args[0][0][-5:], ["evals", "--live", "--case", "c1", "--yes"])

    def test_compare_flags_pass_through(self):
        args = leobot.build_parser().parse_args(["eval", "--compare", "--cases-file", "x.json", "--yes"])
        with mock.patch.object(leobot.subprocess, "call", return_value=0) as call:
            self.assertEqual(leobot.cmd_eval(args), 0)
        cmd = call.call_args[0][0]
        self.assertEqual(cmd[1:4], ["-m", "evals", "--compare"])
        self.assertEqual(Path(cmd[cmd.index("--cases-file") + 1]), Path("x.json").resolve())
        self.assertEqual(cmd[-1], "--yes")
        args = leobot.build_parser().parse_args(["eval", "--compare", "--plan", "--yes"])
        with mock.patch.object(leobot.subprocess, "call", return_value=0) as call:
            self.assertEqual(leobot.cmd_eval(args), 0)
        self.assertEqual(call.call_args[0][0][3:5], ["--compare", "--plan"])
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in (["eval", "--live", "--compare"], ["eval", "--cases-file", "x.json"],
                         ["eval", "--plan"], ["eval", "--live", "--plan"],
                         ["eval", "--compare", "--engine", "all"]):
                self.assertEqual(leobot.cmd_eval(leobot.build_parser().parse_args(argv)), 2)

    def test_live_run_starts_outside_the_test_runner(self):
        # The live parent reads the real home's engine settings. Importing the turn harness
        # (which loads unittest.mock) before the paths module must not trip the test guard.
        import os
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if k != "LEOBOT_HOME"}
            env["HOME"] = home
            proc = subprocess.run([sys.executable, "-m", "evals", "--live", "--case", "no-such-case"],
                                  cwd=str(Path(__file__).resolve().parent.parent), env=env,
                                  capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2, proc.stderr[-500:])
        self.assertIn("Unknown case: no-such-case", proc.stderr)


if __name__ == "__main__":
    unittest.main()
