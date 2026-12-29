"""Owner-only HQ briefing, using isolated approval and job stores."""
import json
import subprocess
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from core import approvals, jobs
from tests.test_server_people import Base, PUBLIC, request

URL = "/api/hq/briefing"


class Briefing(Base):
    def test_briefing_ui_scope_and_actions(self):
        js = (Path(__file__).resolve().parents[1] / "dashboard/app.js").read_text()
        self.assertTrue('data-view="briefing"' in js)
        body = js[js.index("async function renderBriefing("):js.index("async function renderNeeds(")]
        day = js[js.index("function dayItemGo("):js.index("\n}", js.index("function dayItemGo(")) + 2]
        script = """
const assert = require('node:assert/strict');
let _WS = 'demo', _ME = {kind:'owner'}, calls = [], buttons = Array.from({length:7}, () => ({}));
const document = {activeElement:null};
const main = {}, box = {isConnected:true, contains:()=>false, querySelectorAll:()=>buttons}, refresh = {};
const $ = s => s === '#main' ? main : s === '#brief-refresh' ? refresh : box;
const routeGuard = () => () => true, wsById = () => null, _TREE = [{slug:'demo',products:[{slug:'acme'}]}];
const window = {ChatRooms:{openThread:r=>calls.push(r.chat)}};
const navigate = path => calls.push(path), KIND_NAME = {milestone:'Milestone'};
let api = async path => {calls.push(path); throw Error('offline')};
""" + next(line for line in js.splitlines() if line.startswith('const esc =')) + day + body + """
(async () => {
  await renderBriefing(); _WS = 'hq'; _ME.kind = 'person'; await renderBriefing();
  assert(!calls.includes('/api/hq/briefing'));
  _ME.kind = 'owner'; await renderBriefing();
  assert.match(box.innerHTML, /Try again|try again/);
  const data = {today:'2026-01-01', approvals:[], failed:[], deadlines:[]};
  api = async () => data;
  await refresh.onclick(); assert.match(box.innerHTML, /No pending approvals/);
  data.approvals.push({ws:'acme',room:'acme/general',chat:'demo',title:'<demo>'});
  data.failed.push({ws:'demo',chat:'acme',room:'demo/dm-cos'}, {ws:'demo'});
  data.deadlines.push({kind:'milestone',ref_id:'m1',due:data.today,date:data.today},
    {kind:'feature',entity_slug:'acme'}, {kind:'activity'}, {kind:'post',ref_id:'po1'});
  await renderBriefing(); assert.match(box.innerHTML, /&lt;demo&gt;/);
  buttons.forEach(b=>b.onclick());
  assert.deepEqual(calls.slice(-7), ['demo','acme','#/loops','#/milestone/m1/edit',
    '#/project/demo/product','#/operations','#/post/po1']);
  box.innerHTML = '';
  const pending = renderBriefing(); _WS = 'demo'; await pending;
  assert.equal(box.innerHTML, '');
})();
"""
        subprocess.run(["node", "-e", script], check=True, timeout=10)

    def test_only_owner_can_read(self):
        _, member = self.join(role="admin")
        for cookie in (None, member):
            self.assertEqual(request("GET", URL, member=cookie, host=PUBLIC)[0], 403)
        with mock.patch("dashboard.server.db.timeline", return_value=[]):
            code, data, headers = request("GET", URL, owner=True)
        self.assertEqual(code, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertEqual(data, {"today": date.today().isoformat(), "approvals": [],
                                "failed": [], "deadlines": []})

    def test_across_projects_only_pending_and_last_run_failures(self):
        for ws in ("demo", "acme"):
            approvals.add(self.root, ws=ws, room=f"{ws}/general", chat=ws, bot="cos", summary="Review")
            job = jobs.create(self.root, ws=ws, bot="cos", skill="demo", name=ws, message="Job body",
                              schedule="daily 09:00", cap=0)
            jobs.mark_start(self.root, job["id"], 100)
            jobs.mark_end(self.root, job["id"], "failed", chat=ws)
        approvals.resolve_chat("demo", "answered", self.root)
        jobs.mark_end(self.root, job["id"], "done")
        with mock.patch("dashboard.server.db.timeline", return_value=[]):
            code, data, _ = request("GET", URL, owner=True)
        self.assertEqual(code, 200)
        self.assertEqual([a["ws"] for a in data["approvals"]], ["acme"])
        self.assertEqual([(j["ws"], j["room"], j["chat"]) for j in data["failed"]],
                         [("demo", "demo/dm-cos", "demo")])
        self.assertNotIn("Job body", json.dumps(data))

    def test_due_dates_across_projects_in_calendar_order(self):
        def day(n):
            return (date.today() + timedelta(days=n)).isoformat()

        rows = [{"kind": "milestone", "date": day(-2), "date_end": day(6), "entity_slug": "acme"},
                {"kind": "activity", "date": day(0), "entity_slug": "demo"},
                {"kind": "post", "date": day(1), "status": "published"},
                {"kind": "feature", "date": day(1), "status": "shipped"},
                {"kind": "activity", "date": day(0), "status": "done"},
                {"kind": "experiment", "date": day(0)},  # start, not a deadline
                {"kind": "activity", "date": None}, {"kind": "milestone", "date": day(-1)},
                {"kind": "post", "date": day(7)}]
        with mock.patch("dashboard.server.db.timeline", return_value=rows):
            code, data, _ = request("GET", URL, owner=True)
        self.assertEqual(code, 200)
        self.assertEqual([(d["entity_slug"], d["due"]) for d in data["deadlines"]],
                         [("demo", day(0)), ("acme", day(6))])