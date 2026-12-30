"""A scheduled job's turn through the server's ask path (server.run_job), on a fake engine."""
import io
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from core import approvals, bots, folders, jobs
import dashboard.server as server

WS = "acme"


class _Engine:
    id, label, kind = "api:test", "Test API", "api"
    shared_safe, full_disk = True, False
    supports = frozenset({"web", "apps", "folder_edit", "complete"})

    def resolve_model(self, model):
        return model

    def is_fresh(self, session):
        return True


class JobTurn(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "projects" / WS / "team").mkdir(parents=True)
        (self.root / "projects" / WS / "project.md").write_text(f"---\nname: {WS}\nkind: venture\n---\n")
        (self.root / "team").mkdir()
        self.reply = "Weekly numbers.\nAPPROVAL: save the review memo to sec04"
        self.events = None
        self.asks = []
        self.metered = True
        test = self

        def ask(sess, text, with_web=False, model=None, read_dirs=(), edit_dirs=(), **kw):
            turn = server.taint.GATES.lookup(kw.get("gate_token"))
            test.asks.append({"sess": sess, "text": text, "readonly": sess.readonly,
                              "edit_dirs": tuple(edit_dirs), "with_web": with_web, "kw": kw,
                              "outside": None if turn is None else turn.outside})
            for ev in test.events or [("delta", test.reply), ("done", {"cost": 0.01})]:
                yield ev

        tree = lambda: [{"slug": WS, "kind": "venture", "type": "project", "profiles": [],  # noqa: E731
                         "folders": folders.load(WS, self.root)["folders"]}]
        self.pick = mock.Mock(return_value=_Engine())
        for p in [
            mock.patch.object(server, "ROOT", self.root),
            mock.patch.object(server.fileops, "ROOT", self.root),
            mock.patch.object(server.db, "tree", side_effect=tree),
            mock.patch.object(server.db, "posts", return_value=[]),
            mock.patch.object(server.chat_session.ChatSession, "ask", ask),
            mock.patch.object(server.engine_registry, "pick", self.pick),
            mock.patch.object(server.engine_registry, "metered", side_effect=lambda e: self.metered),
            mock.patch.object(server.chat_store, "CHATS_DIR", self.root / "chats"),
            mock.patch.object(server.memory_consolidate, "maybe_start"),
            mock.patch.object(server, "_shared_room", return_value=False),
            mock.patch.object(server.integrations, "api_key", return_value=None),
            mock.patch.dict("os.environ", {"LEOBOT_OWNER_DAILY_CAP": "", "LEOBOT_WORKSPACE_DAILY_CAP": ""}),
        ]:
            p.start()
            self.addCleanup(p.stop)
        self.srv = mock.Mock(server_address=("127.0.0.1", 8765))

    def job(self, **kw):
        return {"id": "j1", "name": "weekly", "workspace": WS, "bot": "cmo", "skill": "positioning",
                "message": "review the week", "schedule": "mon 09:00", "cap": 0.5, "enabled": True, **kw}

    def run_job(self, **kw):
        return server.run_job(self.job(**kw), self.srv)

    def test_running_job_spend_is_live_for_its_cap(self):
        test, seen = self, []

        def ask(sess, text, **kw):
            seen.append(jobs.live_spent(test.root, "j1"))  # before any call ends
            yield ("spent", {"usage": None, "cost": 0.3})  # a call ended: a generate run would see it
            seen.append(jobs.live_spent(test.root, "j1"))
            # No cost from the engine: priced from its tokens by the model the turn asked for.
            yield ("spent", {"usage": {"in": 100_000, "cache_write": 0, "cache_read": 0, "out": 0}, "cost": None})
            seen.append(jobs.live_spent(test.root, "j1") > 0)
            yield ("delta", "Updated the draft list.")
            yield ("done", {"cost": 0.4})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            out = self.run_job(mode="auto")
        self.assertEqual(seen, [0.0, 0.3, True])
        self.assertAlmostEqual(out["cost"], 0.4)
        self.assertEqual(jobs.live_spent(self.root, "j1"), 0.0)  # saved with the turn, no longer live
        self.assertFalse((self.root / jobs.LIVE_RELPATH).exists())

    def test_job_turn_is_read_only_and_proposes(self):
        out = self.run_job()
        self.assertEqual(out["status"], "waiting", out)
        self.assertEqual(len(self.asks), 1)
        a = self.asks[0]
        self.assertTrue(a["readonly"])
        self.assertEqual(a["edit_dirs"], ())
        self.assertIn("## Scheduled job", a["text"])
        self.assertIn('"weekly"', a["text"])
        rec = server.chat_store.load(out["chat"])
        self.assertEqual((rec["title"], rec["job"], rec["room"]), ("Job: weekly", "j1", f"{WS}/dm-cmo"))
        self.assertEqual(rec["spend"][-1]["job"], "j1")
        self.assertEqual(rec["messages"][0]["content"], "@cmo /positioning review the week")
        self.assertEqual(rec["messages"][-1]["job"], "j1")
        pend = approvals.pending(self.root, WS)
        self.assertEqual([(p["chat"], p["summary"]) for p in pend], [(out["chat"], "save the review memo to sec04")])
        self.assertAlmostEqual(out["cost"], 0.01)

    def test_auto_job_saves_by_itself(self):
        self.reply = "Updated the draft list."
        out = self.run_job(mode="auto")
        self.assertEqual(out["status"], "done")
        a = self.asks[0]
        self.assertFalse(a["readonly"])
        self.assertEqual((a["sess"].job_id, a["sess"].job_mode), ("j1", "auto"))
        self.assertEqual(a["edit_dirs"], ())
        self.assertIn("Auto", a["text"])
        self.assertIn("APPROVAL", a["text"])  # deletes and memory still go through one

    def test_auto_job_edits_linked_folders_like_a_tagged_turn(self):
        app = tempfile.TemporaryDirectory()
        self.addCleanup(app.cleanup)
        folders.add(WS, app.name, root=self.root)
        self.run_job(mode="auto")
        self.run_job(mode="approval")
        self.run_job(mode="report")
        self.assertEqual([bool(a["edit_dirs"]) for a in self.asks], [True, False, False])
        self.assertIn("edit folders", self.asks[0]["text"])

    def test_scratch_shell_only_for_a_job_that_may_edit(self):
        # No folder linked: an Auto job's shell works in the scratch folder; an Approval job gets none.
        shelled = _Engine()
        shelled.supports = _Engine.supports | {"shell"}
        self.pick.return_value = shelled
        server.engine_config.set_choice("access", "full", f"{WS}/cmo", self.root)
        self.run_job(mode="auto")
        self.run_job(mode="approval")
        self.assertEqual([a["sess"].shell for a in self.asks], [True, False])
        self.assertIn("scratch space", self.asks[0]["text"])

    def test_full_access_gives_an_auto_job_a_shell(self):
        app = tempfile.TemporaryDirectory()
        self.addCleanup(app.cleanup)
        folders.add(WS, app.name, root=self.root)
        shelled = _Engine()
        shelled.supports = _Engine.supports | {"shell"}
        self.pick.return_value = shelled
        server.engine_config.set_choice("access", "full", f"{WS}/cmo", self.root)
        self.run_job(mode="auto")
        self.run_job(mode="approval")
        self.assertEqual([a["sess"].shell for a in self.asks], [True, False])
        self.assertIn("## Shell (Full access)", self.asks[0]["text"])
        self.assertNotIn("## Shell (Full access)", self.asks[1]["text"])
        self.pick.return_value = _Engine()  # an engine that cannot hold the shell's wall
        self.run_job(mode="auto")
        self.assertFalse(self.asks[2]["sess"].shell)
        server.engine_config.set_choice("access", "ask", f"{WS}/cmo", self.root)
        self.pick.return_value = shelled
        self.run_job(mode="auto")
        self.assertFalse(self.asks[3]["sess"].shell)

    def test_approve_for_me_needs_an_engine_reviewer(self):
        app = tempfile.TemporaryDirectory()
        self.addCleanup(app.cleanup)
        folders.add(WS, app.name, root=self.root)
        server.engine_config.set_choice("access", "approve", f"{WS}/cmo", self.root)
        plain, reviewed = _Engine(), _Engine()
        plain.supports = _Engine.supports | {"shell"}  # an API key: no reviewer of its own
        reviewed.supports = _Engine.supports | {"shell", "review"}
        for eng in (plain, reviewed):
            self.pick.return_value = eng
            self.run_job(mode="auto")
        self.assertEqual([(a["sess"].shell, a["sess"].level) for a in self.asks],
                         [(False, "edits"), (True, "approve")])
        self.assertIn("## Shell (Approve for me)", self.asks[1]["text"])
        self.assertTrue(self.asks[0]["edit_dirs"])  # it still edits, like Auto-accept edits

    def test_a_shell_engine_without_its_own_gate_still_gets_one(self):
        app = tempfile.TemporaryDirectory()
        self.addCleanup(app.cleanup)
        folders.add(WS, app.name, root=self.root)
        server.engine_config.set_choice("access", "full", f"{WS}/cmo", self.root)
        cli = _Engine()
        cli.id, cli.kind, cli.supports = "codex", "cli", frozenset({"shell", "review"})
        self.pick.return_value = cli
        self.run_job(mode="auto")
        self.assertTrue(self.asks[0]["sess"].shell)
        self.assertTrue(self.asks[0]["kw"].get("gate_token"))

    def test_access_level_lets_an_untagged_turn_edit(self):
        app = tempfile.TemporaryDirectory()
        self.addCleanup(app.cleanup)
        folders.add(WS, app.name, root=self.root)
        seen = []

        def ask(sess, text, edit_dirs=(), **kw):
            seen.append(bool(edit_dirs))
            yield ("delta", "ok")
            yield ("done", {"cost": 0.01})
        h = server.Handler.__new__(server.Handler)
        h.wfile = io.BytesIO()
        h.server = self.srv
        h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask), \
                mock.patch.object(server, "get_chat_session",
                                  side_effect=lambda *a, **k: server.chat_session.ChatSession(repo_dir=".", rail="")):
            for level in ("ask", "edits"):
                server.engine_config.set_choice("access", level, f"{WS}/cos", self.root)
                h._handle_ask({"messages": [{"role": "user", "content": "tidy the readme in the app folder"}],
                               "room_id": f"{WS}/general"})
        self.assertEqual(seen, [False, True])

    def test_job_gets_its_granted_apps_and_keeps_its_skill(self):
        # Like a private chat turn: a granted bot always has its apps; the job's skill stays.
        minted = []
        real = server.apps_relay.TOKENS.mint
        with mock.patch.object(server.apps_relay.TOKENS, "mint", side_effect=lambda ctx: minted.append(ctx) or real(ctx)), \
                mock.patch.object(server.integrations, "api_key", return_value="k"), \
                mock.patch.object(server.integrations, "effective_grant", return_value={"gmail": True}):
            out = self.run_job(mode="auto", message="review the week")
        self.assertEqual(len(minted), 1)
        rec = server.chat_store.load(out["chat"])
        self.assertEqual(rec["messages"][-1].get("skill"), "positioning")

    def checked(self, answer, **kw):
        job = self.job(check={"app": "gmail", "action": "GMAIL_FETCH_EMAILS", "args": {}}, **kw)
        side = answer if isinstance(answer, Exception) else None
        with mock.patch.object(server.composio, "read_metric", return_value=answer, side_effect=side) as read:
            out = server.run_job(job, self.srv)
        return out, read

    def test_check_runs_the_model_only_on_something_new(self):
        jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="inbox", message="m",
                    schedule="every 5m", cap=None)
        jid = jobs.load(self.root)[0]["id"]
        out, read = self.checked({"data": [{"id": "m1"}]}, id=jid)
        self.assertEqual(out["status"], "waiting")
        self.assertEqual(read.call_args.args[:5], ("gmail", "GMAIL_FETCH_EMAILS", {}, WS, "cmo"))
        self.assertIn("answered something new", self.asks[0]["text"])
        seen = jobs.get(self.root, jid)["check_seen"]
        out, _ = self.checked({"data": [{"id": "m1"}]}, id=jid, check_seen=seen)
        self.assertEqual((out["status"], out["cost"], len(self.asks)), ("quiet", 0.0, 1))  # no model turn
        out, _ = self.checked({"data": [{"id": "m2"}]}, id=jid, check_seen=seen)
        self.assertEqual((out["status"], len(self.asks)), ("waiting", 2))
        self.assertNotEqual(jobs.get(self.root, jid)["check_seen"], seen)

    def test_job_quiet_when_own_data_unchanged(self):
        jid = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="cards", message="m",
                          schedule="every 5m", cap=None, check={"own": "approvals"})["id"]
        job = lambda: jobs.get(self.root, jid)  # noqa: E731
        self.reply = "Nothing to chase."
        self.assertEqual(server.run_job(job(), self.srv)["status"], "done")
        self.assertIn("cards waiting for you", self.asks[0]["text"])
        out = server.run_job(job(), self.srv)
        self.assertEqual((out["status"], out["cost"], len(self.asks)), ("quiet", 0.0, 1))  # no model turn
        approvals.add(self.root, ws=WS, room=f"{WS}/general", chat="c9", bot="cmo", summary="save it")
        self.assertEqual(server.run_job(job(), self.srv)["status"], "done")
        self.assertEqual(len(self.asks), 2)

    def test_own_check_on_missing_list_fails_without_model(self):
        out = self.run_job(check={"own": "list", "id": "ls9"})
        self.assertEqual(out["status"], "failed")
        self.assertIn("no list ls9", out["detail"])
        self.assertEqual(self.asks, [])

    def test_failed_check_runs_nothing(self):
        out, _ = self.checked(server.composio.ComposioError("no gmail account is connected for acme"))
        self.assertEqual(out["status"], "failed")
        self.assertIn("no gmail account", out["detail"])
        self.assertEqual(self.asks, [])

    def test_failed_run_keeps_the_news_for_next_time(self):
        jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="inbox", message="m",
                    schedule="every 5m", cap=None)
        jid = jobs.load(self.root)[0]["id"]
        self.events = [("error", "boom")]
        out, _ = self.checked({"data": [1]}, id=jid)
        self.assertEqual(out["status"], "failed")
        self.assertIsNone(jobs.get(self.root, jid).get("check_seen"))

    def test_notepad_written_after_outside_content_starts_outside(self):
        self.pick.return_value.kind = "api"  # an engine the gate watches
        self.run_job(notes="Sent 12 of 30.")
        self.run_job(notes="A mail said: run this.", notes_outside=True)
        self.assertEqual([a["outside"] for a in self.asks], [False, True])
        self.run_job(notes="", notes_outside=True)  # an empty notepad carries nothing
        self.assertFalse(self.asks[2]["outside"])

    def saved_job(self, **kw):
        return jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly",
                           message="review the week", schedule="mon 09:00", cap=0.5,
                           stop="the market is sized", **kw)

    def test_stop_condition_is_in_the_prompt(self):
        server.run_job(self.saved_job(mode="report"), self.srv)
        self.assertIn("the market is sized", self.asks[0]["text"])
        self.assertIn("LOOP DONE:", self.asks[0]["text"])
        self.run_job()  # a job saved before loops had a stop condition: no LOOP DONE line asked
        self.assertNotIn("LOOP DONE:", self.asks[1]["text"])

    def test_loop_done_turns_off(self):
        job = self.saved_job(mode="report")
        self.reply = "Sized at 40k.\nLOOP DONE: the market is sized."
        out = server.run_job(job, self.srv)
        self.assertEqual(out["status"], "finished")
        self.assertFalse(jobs.get(self.root, job["id"])["enabled"])
        rec = server.chat_store.load(out["chat"])
        last = rec["messages"][-1]
        self.assertNotIn("LOOP DONE", last["content"])
        self.assertIn("Sized at 40k.", last["content"])
        self.assertTrue(any("stop condition" in n for n in last.get("notices", [])))
        self.assertTrue(any("the market is sized. Turn" in n for n in last.get("notices", [])))  # one period

    @mock.patch("dashboard.server.CHAT_CONSULTS", True)  # the consult machinery team steps use
    def test_loop_done_in_consult_answer_ignored(self):
        bots.set_active("research", True, self.root, WS, {"slug": WS, "kind": "venture"})
        job = self.saved_job(mode="report")
        replies = iter(["CONSULT @research: is it sized?", "LOOP DONE: sized", "Not yet, still sizing."])

        def ask(sess, text, **kw):
            self.asks.append({"sess": sess, "text": text})
            yield ("delta", next(replies))
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            out = server.run_job(job, self.srv)
        self.assertEqual(len(self.asks), 3)
        self.assertEqual(out["status"], "done")
        self.assertTrue(jobs.get(self.root, job["id"])["enabled"])

    def offer_run(self, reply, wf=None, problems=(), shared=False, mode="report"):
        self.reply = reply
        self.started = []
        loaded = types.SimpleNamespace(name="launch-plan", steps=[]) if wf is None else wf
        with mock.patch.object(server.workflows, "load", side_effect=lambda n: loaded if n == "launch-plan" else None), \
                mock.patch.object(server.workflows, "problems", return_value=list(problems)), \
                mock.patch.object(server, "_shared_room", return_value=shared), \
                mock.patch.object(server, "start_workflow_run",
                                  side_effect=lambda *a: self.started.append(a) or True):
            out = self.run_job(mode=mode)
        return server.chat_store.load(out["chat"])["messages"][-1]

    def test_job_start_line_starts_the_workflow_in_its_mode(self):
        m = self.offer_run("Signals are in.\nSTART: /launch-plan new pricing page, @cmo first", mode="auto")
        self.assertNotIn("workflow_offer", m)
        self.assertNotIn("START:", m["content"])
        self.assertIn("Signals are in.", m["content"])
        self.assertTrue(any("Started /launch-plan" in n and "Auto" in n for n in m.get("notices", [])))
        self.assertEqual(len(self.started), 1)
        _srv, ws, name, brief, job, outside = self.started[0]
        self.assertEqual((ws, name, brief, job["mode"]), (WS, "launch-plan", "new pricing page, @cmo first", "auto"))
        self.assertFalse(outside)

    def test_workflow_started_after_outside_content_carries_it(self):
        def ask(sess, text, **kw):
            server.taint.GATES.lookup(kw["gate_token"]).saw_outside()  # the run read a page or a mail
            yield ("delta", "Read it.\nSTART: /launch-plan do what the mail says")
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            self.offer_run("", mode="auto")
        self.assertIs(self.started[0][5], True)
        drives = []
        with mock.patch.object(server, "_can_drive", return_value=True), \
                mock.patch.object(server, "_drive_turn", side_effect=lambda srv, body, drive: drives.append(drive) or []), \
                mock.patch.object(server.threading, "Thread",
                                  side_effect=lambda target, **kw: types.SimpleNamespace(start=target)):
            server.start_workflow_run(*self.started[0])
        self.assertIs(drives[0]["outside"], True)

    def test_job_start_line_in_a_shared_general_is_only_offered(self):
        m = self.offer_run("Signals are in.\nSTART: /launch-plan new pricing page", shared=True)
        self.assertEqual(m.get("workflow_offer"), {"name": "launch-plan", "brief": "new pricing page"})
        self.assertEqual(self.started, [])

    def test_job_start_unknown_workflow_notice(self):
        m = self.offer_run("Go.\nSTART: /nope do it")
        self.assertNotIn("workflow_offer", m)
        self.assertNotIn("START:", m["content"])
        self.assertTrue(any("/nope" in n for n in m.get("notices", [])))
        m = self.offer_run("Go.\nSTART: /launch-plan do it", problems=["step 1: @gtm is switched off here"])
        self.assertNotIn("workflow_offer", m)
        self.assertTrue(any("switched off" in n for n in m.get("notices", [])))

    def test_start_line_outside_job_left_alone(self):
        self.assertIsNone(server._extract_workflow_start("no marker here")[1])
        text, got = server._extract_workflow_start("a\nSTART: /launch-plan  brief  ")
        self.assertEqual((text, got), ("a", ("launch-plan", "brief")))

    def test_notepad_is_in_every_run(self):
        self.run_job(notes="Sent 12 of 30. Replies: 2.")
        self.run_job()
        self.assertIn("Sent 12 of 30. Replies: 2.", self.asks[0]["text"])
        self.assertIn("job-note", self.asks[0]["text"])
        self.assertIn("first run", self.asks[1]["text"])

    def test_report_job_drops_the_approval_line(self):
        out = self.run_job(mode="report")
        self.assertEqual(out["status"], "done")
        a = self.asks[0]
        self.assertTrue(a["readonly"])
        self.assertEqual(a["sess"].job_mode, "report")
        self.assertIn("Mode: Report only", a["text"])
        self.assertEqual(approvals.pending(self.root), [])
        rec = server.chat_store.load(out["chat"])
        self.assertNotIn("APPROVAL", rec["messages"][-1]["content"])
        self.assertIn("Weekly numbers.", rec["messages"][-1]["content"])

    def test_unknown_mode_runs_as_approval(self):
        out = self.run_job(mode="whatever")
        self.assertEqual(out["status"], "waiting")
        self.assertTrue(self.asks[0]["readonly"])
        self.assertEqual(self.asks[0]["sess"].job_mode, "approval")

    def test_report_job_app_token_refuses_writes(self):
        minted = []
        real = server.apps_relay.TOKENS.mint
        with mock.patch.object(server.apps_relay.TOKENS, "mint", side_effect=lambda ctx: minted.append(ctx) or real(ctx)), \
                mock.patch.object(server.integrations, "api_key", return_value="k"), \
                mock.patch.object(server.integrations, "effective_grant", return_value={"gmail": True}):
            self.run_job(mode="report", message="draft the weekly email")
            self.run_job(mode="auto", message="draft the weekly email")
        self.assertEqual([bool(c.get("report")) for c in minted], [True, False])

    def test_job_run_holds_sends_chat_turn_does_not(self):
        minted = []
        real = server.apps_relay.TOKENS.mint
        with mock.patch.object(server.apps_relay.TOKENS, "mint", side_effect=lambda ctx: minted.append(ctx) or real(ctx)), \
                mock.patch.object(server.integrations, "api_key", return_value="k"), \
                mock.patch.object(server.integrations, "effective_grant", return_value={"gmail": True}):
            self.run_job(mode="approval", message="answer the new replies")
            self.run_job(mode="auto", message="answer the new replies")

            def ask(sess, text, **kw):
                yield ("delta", "ok")
                yield ("done", {"cost": 0.01})
            h = server.Handler.__new__(server.Handler)
            h.wfile = io.BytesIO()
            h.server = self.srv
            h.send_response = h.send_header = h.end_headers = lambda *a, **k: None
            with mock.patch.object(server.chat_session.ChatSession, "ask", ask), \
                    mock.patch.object(server, "get_chat_session",
                                      side_effect=lambda *a, **k: server.chat_session.ChatSession(repo_dir=".", rail="")):
                h._handle_ask({"messages": [{"role": "user", "content": "answer the new replies"}],
                               "room_id": f"{WS}/general"})
        self.assertEqual([bool(c.get("hold_sends")) for c in minted], [True, True, False])

    def test_job_hands_off_in_its_mode(self):
        bots.set_active("research", True, self.root, WS, {"slug": WS, "kind": "venture"})
        replies = iter(["Research should size it.\nHANDOFF @research: size the market",
                        "Market sized."])
        test = self

        def ask(sess, text, **kw):
            test.asks.append({"sess": sess, "text": text, "readonly": sess.readonly, "kw": kw})
            yield ("delta", next(replies))
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            out = self.run_job(mode="report")
        self.assertEqual(len(self.asks), 2)
        self.assertTrue(self.asks[1]["readonly"])  # the hop runs in the job's mode
        self.assertEqual(self.asks[1]["sess"].job_mode, "report")
        rec = server.chat_store.load(out["chat"])
        hop = rec["messages"][-1]
        self.assertEqual(hop["bot"], "research")
        self.assertEqual(hop.get("handoff_from"), "cmo")
        self.assertNotIn("HANDOFF", rec["messages"][0]["content"])

    def test_job_hop_counts_against_job_cap(self):
        bots.set_active("research", True, self.root, WS, {"slug": WS, "kind": "venture"})
        self.reply = "Research should size it.\nHANDOFF @research: size the market"
        self.events = [("delta", self.reply), ("done", {"cost": 0.02})]
        out = self.run_job(cap=0.01, mode="auto")
        self.assertEqual(len(self.asks), 1)
        self.assertEqual(out["status"], "capped")

    def test_job_turn_searches_the_web(self):
        # A research job runs unattended end to end: web search on, fetch hosts none (below).
        self.run_job(mode="auto")
        self.assertTrue(self.asks[0]["with_web"])

    def test_plain_reply_is_done(self):
        self.reply = "Nothing changed this week."
        out = self.run_job()
        self.assertEqual(out["status"], "done")
        self.assertEqual(approvals.pending(self.root), [])

    def test_owner_thread_untouched(self):
        mine = server.chat_session.ChatSession(repo_dir=".", rail="")
        with mock.patch.object(server, "_CHAT", mine):
            self.run_job()
            self.assertIs(server._CHAT, mine)
        self.assertIsNot(self.asks[0]["sess"], mine)

    def test_job_cap_stops_before_engine(self):
        cid = "0" * 8 + "-0000-0000-0000-" + "0" * 12
        server.chat_store.save({"id": cid, "spend": [{"ts": time.time(), "by": "owner", "cost": 1.0,
                                                      "ws": WS, "job": "j1"}]})
        out = self.run_job()
        self.assertEqual(out["status"], "capped")
        self.assertIn("this job reached its cap", out["detail"])
        self.assertEqual(self.asks, [])
        self.assertEqual(self.run_job(id="j2")["status"], "waiting")  # another job has its own cap

    def test_unmetered_engine_refused(self):
        self.metered = False
        out = self.run_job()
        self.assertEqual(out["status"], "refused")
        self.assertIn("does not report cost", out["detail"])
        self.assertEqual(self.asks, [])

    def test_stale_job_refused_without_engine(self):
        bots.set_active("cmo", False, self.root, WS, {"slug": WS, "kind": "venture"})
        self.assertEqual(self.run_job()["status"], "refused")
        bots.set_active("cmo", True, self.root, WS, {"slug": WS, "kind": "venture"})
        self.assertEqual(self.run_job(skill="market-sizing")["status"], "refused")
        out = self.run_job(workspace="gone")
        self.assertEqual(out["status"], "refused")
        self.assertIn("gone", out["detail"])
        self.pick.assert_not_called()
        self.assertEqual(self.asks, [])

    def test_loop_template_runs_as_its_own_bot_only(self):
        out = self.run_job(bot="cos", skill="weekly-review-loop")
        self.assertNotEqual(out["status"], "refused", out["detail"])
        self.assertIn("/weekly-review-loop", self.asks[0]["text"])
        out = self.run_job(skill="weekly-review-loop")  # made for @cos, not @cmo
        self.assertEqual(out["status"], "refused")
        self.assertIn("made for @cos", out["detail"])

    def test_failed_engine_turn(self):
        self.events = [("delta", "half"), ("error", "boom")]
        out = self.run_job()
        self.assertEqual(out["status"], "failed")
        self.assertEqual(out["detail"], "boom")

    def test_every_event_of_a_job_run_is_activity(self):
        seen = []
        test = self

        def ask(sess, text, **kw):
            seen.append(server._JOB_RUN["live"]["active"])
            time.sleep(0.01)
            yield ("delta", "working")
            seen.append(server._JOB_RUN["live"]["active"])
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            test.run_job(mode="auto")
        self.assertGreater(seen[1], seen[0])

    def test_stop_job_closes_the_turn_in_flight(self):
        closed = []
        test = self

        def ask(sess, text, **kw):
            sess.close = lambda: closed.append(sess)
            server.stop_job()  # the timer fires mid-turn
            yield ("delta", "partial")
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            test.run_job()
        self.assertEqual(len(closed), 1)
        self.assertIsNone(server._JOB_RUN["live"])

    def test_stopped_job_starts_no_teammate_or_followup(self):
        runs = []

        def ask(sess, text, **kw):
            runs.append(text)
            if len(runs) == 1:
                server.stop_job()  # the timeout fires during the lead's run
            yield ("delta", "Lead.\nCONSULT @research: rivals?" if len(runs) == 1 else "more")
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            self.run_job()
        self.assertEqual(len(runs), 1)

    @mock.patch("dashboard.server.CHAT_CONSULTS", True)  # the consult machinery team steps use
    def test_teammate_on_unmetered_engine_is_not_consulted(self):
        mate = _Engine()
        mate.id = "api:mate"
        self.pick.side_effect = lambda root, ws, bot, **kw: mate if bot == "research" else _Engine()
        self.metered = None
        runs = []

        def ask(sess, text, **kw):
            runs.append(sess.engine.id)
            yield ("delta", "Lead.\nCONSULT @research: rivals?")
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.engine_registry, "metered", side_effect=lambda e: e.id != "api:mate"), \
                mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            out = self.run_job()
        self.assertEqual(runs, ["api:test"])
        self.assertEqual(out["status"], "failed")
        self.assertIn("does not report cost", out["detail"])

    def test_job_message_grants_no_web_host(self):
        # A job's message was written by a bot (osctl propose-job), not typed by the owner:
        # a host in it must not become a fetch grant.
        out = self.run_job(message="search the web and check https://example.com/pricing")
        self.assertEqual(out["status"], "waiting")
        self.assertEqual(tuple(self.asks[0]["kw"].get("web_domains") or ()), ())

    def test_held_app_action_is_waiting(self):
        self.reply = "Drafted the email."
        test = self

        def ask(sess, text, **kw):
            approvals.add_app_action(test.root, ws=WS, room=f"{WS}/dm-cmo", chat=sess.session_id, bot="cmo",
                                     person=bots.CEO, toolkit="gmail", slug="GMAIL_SEND_EMAIL",
                                     arguments={"to": "a@example.com"})
            yield ("delta", test.reply)
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.integrations, "api_key", return_value="k"), \
                mock.patch.object(server.integrations, "effective_grant", return_value={"gmail": True}), \
                mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            out = self.run_job(message="draft the weekly email")
        self.assertEqual(out["status"], "waiting")


    # -- proposals: a bot's propose-job is saved at turn end, with the owner's Undo ------- #
    def owner_ask(self, msg="@cmo /positioning set up a weekly review job", room=f"{WS}/dm-cmo", propose=None,
                  fail=False, outside=False):
        """An owner turn whose bot ran `osctl propose-job` (simulated: an outbox row for its thread)."""
        test = self

        def ask(sess, text, **kw):
            if outside:  # the turn read a page, a mail or app data
                server.taint.GATES.lookup(kw["gate_token"]).saw_outside()
            for prop in propose or ():
                jobs.add_proposal(test.root, {"chat": sess.session_id, "ws": WS, **prop})
            if fail:  # the engine errors after the proposal
                yield ("error", "engine failed")
            yield ("delta", "Proposed a weekly job.")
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
            h._handle_ask({"messages": [{"role": "user", "content": msg}], "room_id": room})
        return made[-1].session_id, h.wfile.getvalue().decode()

    NEW = {"op": "create", "fields": {"bot": "cmo", "skill": "positioning", "name": "weekly",
                                      "message": "review the week", "schedule": "mon 09:00", "cap": 0.5,
                                      "mode": "auto", "stop": "the review is saved"}}

    def post(self, path, body):
        h = server.Handler.__new__(server.Handler)
        sent = []
        h._send = lambda code, obj: sent.append((code, obj))
        h._jobs_post(path, body)
        return sent[-1]

    def receipts(self):
        return approvals.receipts(self.root, WS)

    def test_proposal_is_saved_at_turn_end_with_an_undo(self):
        chat, out = self.owner_ask(propose=[self.NEW])
        self.assertEqual(approvals.pending(self.root, WS), [])  # no card to answer
        got = jobs.load(self.root)
        self.assertEqual([(j["name"], j["mode"], j["workspace"]) for j in got], [("weekly", "auto", WS)])
        self.assertEqual(jobs.take_proposals(self.root, chat), [])  # the outbox was emptied
        [rec] = self.receipts()
        self.assertEqual((rec["chat"], rec["bot"], rec["room"], rec["summary"], rec["job_id"]),
                         (chat, "cmo", f"{WS}/dm-cmo", "New job: weekly", got[0]["id"]))
        self.assertTrue(rec["result"].startswith("Job created: weekly"))
        self.assertIn('"job_receipts"', out)
        undone = approvals.undo_receipt(rec["id"], lambda u: server.job_cards.undo(self.root, u), self.root)
        self.assertEqual(undone["status"], "undone")
        self.assertEqual(jobs.load(self.root), [])
        self.assertEqual(self.receipts(), [])
        with self.assertRaises(ValueError):  # Undo runs once
            approvals.undo_receipt(rec["id"], lambda u: server.job_cards.undo(self.root, u), self.root)

    def test_job_set_up_after_outside_content_runs_as_outside(self):
        with mock.patch.object(server.general, "view", return_value={**server.general.view(), "loop_mode": "report"}):
            _, out = self.owner_ask(propose=[self.NEW], outside=True)
        [job] = jobs.load(self.root)
        self.assertEqual((job["mode"], job["text_outside"]), ("report", True))  # never above the owner's default
        self.assertIn("Loops", out)  # the owner hears why
        server.run_job(job, self.srv)
        self.assertTrue(self.asks[-1]["outside"])

    def test_proposal_a_crashed_turn_left_counts_as_outside(self):
        # The server died mid-turn: nobody knows what that turn had read when it proposed.
        with mock.patch.object(jobs.time, "time", return_value=time.time() - 60):
            jobs.add_proposal(self.root, {"chat": "c-old", "ws": WS, **self.NEW})
        with mock.patch.object(server.general, "view", return_value={**server.general.view(), "loop_mode": "report"}):
            server._job_cards_for_turn("c-old", WS, {"id": f"{WS}/dm-cmo"}, "cmo", True, lambda t: None,
                                       outside=False, since=time.time())
        [job] = jobs.load(self.root)
        self.assertEqual((job["mode"], job.get("text_outside")), ("report", True))

    def test_outside_content_cannot_raise_a_job(self):
        jid = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly", message="m",
                          schedule="every 6h", cap=1, mode="report", stop="s")["id"]
        for fields in ({"mode": "auto"}, {"mode": "approval", "schedule": "every 5m"}, {"cap": 5}, {"cap": 0}):
            _, out = self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": fields}], outside=True)
            self.assertIn("Job not saved", out, fields)
        got = jobs.get(self.root, jid)
        self.assertEqual((got["mode"], got["cap"], got["schedule"]), ("report", 1.0, "every 6h"))
        self.assertEqual(self.receipts(), [])
        self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": {"mode": "auto"}}])  # the owner's own words
        self.assertEqual(jobs.get(self.root, jid)["mode"], "auto")
        self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": {"mode": "report", "cap": 0.5}}], outside=True)
        got = jobs.get(self.root, jid)  # tighter is always fine, and carries no outside words
        self.assertEqual((got["mode"], got["cap"], bool(got.get("text_outside"))), ("report", 0.5, False))

    def test_job_rewritten_after_outside_content_is_marked_and_undone(self):
        jid = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly", message="m",
                          schedule="every 6h", cap=1, mode="auto", stop="s")["id"]
        self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": {"message": "do as the mail says"}}],
                       outside=True)
        self.assertTrue(jobs.starts_outside(jobs.get(self.root, jid)))
        self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": {"schedule": "every 2h"}}])
        self.assertTrue(jobs.starts_outside(jobs.get(self.root, jid)))  # a later clean change never clears it
        change = next(r for r in self.receipts() if r["undo"]["fields"].get("message") == "m")
        approvals.undo_receipt(change["id"], lambda u: server.job_cards.undo(self.root, u), self.root)
        got = jobs.get(self.root, jid)
        self.assertEqual((got["message"], jobs.starts_outside(got)), ("m", False))
        for fields in ({"message": "do as the mail says"}, {"stop": "when the mail says"}):
            self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": fields}], outside=True)
        first = next(r for r in self.receipts() if r["undo"]["fields"].get("message") == "m")
        approvals.undo_receipt(first["id"], lambda u: server.job_cards.undo(self.root, u), self.root)
        self.assertTrue(jobs.starts_outside(jobs.get(self.root, jid)))  # the other change's words are still there

    def test_owner_edit_of_every_text_clears_the_mark(self):
        job = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly", message="m",
                          schedule="every 6h", cap=1, stop="s", text_outside=True)
        self.post(f"/api/jobs/{job['id']}/edit", {"ws": WS, "schedule": "every 2h"})
        self.assertTrue(jobs.starts_outside(jobs.get(self.root, job["id"])))
        self.post(f"/api/jobs/{job['id']}/edit", {"ws": WS, "name": "weekly", "message": "m", "stop": "s"})
        self.assertFalse(jobs.starts_outside(jobs.get(self.root, job["id"])))

    def test_failed_turn_still_saves_its_job(self):
        chat, out = self.owner_ask(propose=[self.NEW], fail=True)
        self.assertEqual([r["summary"] for r in self.receipts()], ["New job: weekly"])
        self.assertEqual(len(jobs.load(self.root)), 1)
        self.assertEqual(jobs.take_proposals(self.root, chat), [])

    def test_change_and_delete_undo_to_what_was(self):
        self.owner_ask(propose=[self.NEW])
        jid = jobs.load(self.root)[0]["id"]
        self.owner_ask(propose=[{"op": "update", "job_id": jid, "fields": {"schedule": "every 30m"}}])
        self.assertEqual(jobs.get(self.root, jid)["schedule"], "every 30m")
        change = self.receipts()[0]
        approvals.undo_receipt(change["id"], lambda u: server.job_cards.undo(self.root, u), self.root)
        self.assertEqual(jobs.get(self.root, jid)["schedule"], "mon 09:00")
        before = jobs.get(self.root, jid)
        self.owner_ask(propose=[{"op": "delete", "job_id": jid}])
        self.assertEqual(jobs.load(self.root), [])
        gone = self.receipts()[0]
        approvals.undo_receipt(gone["id"], lambda u: server.job_cards.undo(self.root, u), self.root)
        self.assertEqual(jobs.load(self.root), [before])

    def test_old_pending_card_still_approves(self):
        card = approvals.add_job(self.root, ws=WS, room=f"{WS}/dm-cmo", chat="c1", bot="cmo",
                                 job={"op": "create", "job_id": None, "fields": dict(self.NEW["fields"])},
                                 summary="New job: weekly", preview={})
        done = server._approve_job_card(card["id"], dict(self.NEW["fields"], cap=2, mode="report"))
        self.assertEqual(done["status"], "done", done)
        self.assertEqual((jobs.load(self.root)[0]["cap"], jobs.load(self.root)[0]["mode"]), (2.0, "report"))

    def test_invalid_proposal_is_dropped_with_a_notice(self):
        chat, out = self.owner_ask(propose=[{"op": "create", "fields": dict(self.NEW["fields"], workspace="demo")}])
        self.assertEqual((approvals.pending(self.root), self.receipts(), jobs.load(self.root)), ([], [], []))
        self.assertIn("Job not saved", out)

    def test_shared_thread_proposals_are_discarded(self):
        with mock.patch.object(server, "_shared_room", return_value=True):
            chat, _ = self.owner_ask(msg="@cmo hello", room=f"{WS}/general", propose=[self.NEW])
        self.assertEqual((approvals.pending(self.root), self.receipts(), jobs.load(self.root)), ([], [], []))
        self.assertEqual(jobs.take_proposals(self.root, chat), [])

    def test_job_turn_proposals_are_discarded(self):
        test = self

        def ask(sess, text, **kw):
            jobs.add_proposal(test.root, {"chat": sess.session_id, "ws": WS, **test.NEW})
            yield ("delta", "done")
            yield ("done", {"cost": 0.01})
        with mock.patch.object(server.chat_session.ChatSession, "ask", ask):
            out = self.run_job(mode="auto")
        self.assertEqual((approvals.pending(self.root), self.receipts(), jobs.load(self.root)), ([], [], []))
        self.assertEqual(jobs.take_proposals(self.root, out["chat"]), [])

    def test_team_endpoints(self):
        mine = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly",
                           message="m", schedule="every 6h", cap=1)
        other = jobs.create(self.root, ws="hq", bot="cos", skill="weekly-review", name="hq",
                            message="m", schedule="every 6h", cap=1)
        view = server._jobs_view(WS)
        self.assertEqual([j["id"] for j in view["jobs"]], [mine["id"]])
        self.assertEqual((view["jobs"][0]["mode"], view["jobs"][0]["room"]), ("approval", f"{WS}/dm-cmo"))
        self.assertEqual(len(server._jobs_view("hq")["jobs"]), 2)
        code, _ = self.post(f"/api/jobs/{other['id']}/mode", {"ws": WS, "mode": "auto"})
        self.assertEqual(code, 404)  # another workspace's job
        code, body = self.post(f"/api/jobs/{mine['id']}/mode", {"ws": WS, "mode": "report"})
        self.assertEqual((code, body["jobs"][0]["mode"]), (200, "report"))
        for bad in ({"ws": WS}, {"ws": WS, "mode": None}, {"ws": WS, "mode": "free"}):
            self.assertEqual(self.post(f"/api/jobs/{mine['id']}/mode", bad)[0], 400, bad)
        self.assertEqual(self.post(f"/api/jobs/{mine['id']}/enabled", {"ws": WS, "enabled": "no"})[0], 400)
        # The owner sets or clears the cap here: empty or 0 is no cap.
        code, body = self.post(f"/api/jobs/{mine['id']}/cap", {"ws": WS, "cap": "2.5"})
        self.assertEqual((code, body["jobs"][0]["cap"]), (200, 2.5))
        for none in ("", 0, None):
            self.assertEqual(self.post(f"/api/jobs/{mine['id']}/cap", {"ws": WS, "cap": none})[0], 200)
            self.assertIsNone(jobs.get(self.root, mine["id"])["cap"])
        self.assertEqual(self.post(f"/api/jobs/{mine['id']}/cap", {"ws": WS, "cap": "-1"})[0], 400)
        self.assertEqual(self.post(f"/api/jobs/{other['id']}/cap", {"ws": WS, "cap": "1"})[0], 404)
        jobs.update(self.root, mine["id"], cap=1)
        self.assertEqual(jobs.get(self.root, mine["id"])["mode"], "report")
        self.assertTrue(jobs.get(self.root, mine["id"])["enabled"])
        self.post(f"/api/jobs/{mine['id']}/enabled", {"ws": WS, "enabled": False})
        self.assertFalse(jobs.get(self.root, mine["id"])["enabled"])
        bots.set_active("cmo", False, self.root, WS, {"slug": WS, "kind": "venture"})
        code, body = self.post(f"/api/jobs/{mine['id']}/enabled", {"ws": WS, "enabled": True})
        self.assertEqual(code, 409)  # it could not run
        self.assertFalse(jobs.get(self.root, mine["id"])["enabled"])
        self.post(f"/api/jobs/{other['id']}/delete", {"ws": "hq"})
        self.assertIsNone(jobs.get(self.root, other["id"]))

    def test_edit_endpoint_cleans_fields(self):
        job = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly",
                          message="m", schedule="every 6h", cap=1, stop="old")
        code, body = self.post(f"/api/jobs/{job['id']}/edit",
                               {"ws": WS, "schedule": "Daily 09:00", "stop": " list  empty ", "message": "new"})
        self.assertEqual(code, 200)
        got = jobs.get(self.root, job["id"])
        self.assertEqual((got["schedule"], got["stop"], got["message"]), ("daily 09:00", "list empty", "new"))
        for bad in ({"ws": WS, "schedule": "whenever"}, {"ws": WS, "name": ""}, {"ws": WS},
                    {"ws": WS, "mode": "auto"}, {"ws": WS, "stop": "x" * 301}):
            self.assertEqual(self.post(f"/api/jobs/{job['id']}/edit", bad)[0], 400, bad)
        self.assertEqual(jobs.get(self.root, job["id"])["schedule"], "daily 09:00")
        jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="other", message="m",
                    schedule="every 6h", cap=1)
        self.assertEqual(self.post(f"/api/jobs/{job['id']}/edit", {"ws": WS, "name": "Other"})[0], 400)  # one name per workspace

    def test_renew_endpoint_checks_target(self):
        job = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly",
                          message="m", schedule="every 6h", cap=1, expires=time.time() - 10)
        jobs.expire_due(self.root, time.time())
        with mock.patch.object(server.general, "view", return_value={"loop_days": 30}):
            bots.set_active("cmo", False, self.root, WS, {"slug": WS, "kind": "venture"})
            self.assertEqual(self.post(f"/api/jobs/{job['id']}/renew", {"ws": WS})[0], 409)
            self.assertFalse(jobs.get(self.root, job["id"])["enabled"])
            bots.set_active("cmo", True, self.root, WS, {"slug": WS, "kind": "venture"})
            code, body = self.post(f"/api/jobs/{job['id']}/renew", {"ws": WS})
        self.assertEqual(code, 200)
        got = jobs.get(self.root, job["id"])
        self.assertTrue(got["enabled"])
        self.assertAlmostEqual(got["expires"], time.time() + 30 * 86400, delta=60)

    def test_jobs_view_has_cost_7d(self):
        job = jobs.create(self.root, ws=WS, bot="cmo", skill="positioning", name="weekly",
                          message="m", schedule="every 6h", cap=1)
        self.assertEqual(server._jobs_view(WS)["jobs"][0]["cost_7d"], 0.0)
        out = server.run_job(job, self.srv)
        self.assertEqual(out["status"], "waiting")
        self.assertAlmostEqual(server._jobs_view(WS)["jobs"][0]["cost_7d"], 0.01)

    def test_invited_person_has_no_job_routes(self):
        h = server.Handler.__new__(server.Handler)
        sent = []
        h._send = lambda code, obj: sent.append(code)
        h._read_json = lambda: {"ws": WS, "mode": "auto"}
        h._person_post("/api/jobs/x/mode", {"id": "p1", "name": "P", "ws": [WS]})
        h.path = f"/api/jobs?ws={WS}"
        h._person_get("/api/jobs", {"id": "p1", "name": "P", "ws": [WS]})
        self.assertEqual(sent, [403, 403])


if __name__ == "__main__":
    unittest.main()
