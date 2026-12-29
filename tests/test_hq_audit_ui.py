"""Exercise dashboard event handlers with controlled asynchronous responses."""
import re
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from dashboard import server


APP = (Path(__file__).resolve().parents[1] / "dashboard" / "app.js").read_text()


def section(start, end):
    start = APP.index(start)
    return APP[start:APP.index(end, start)]


def js(source):
    result = subprocess.run(['node', '-e', 'const assert = require("node:assert/strict");\n' + source],
                            capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr)


class WorkspaceRail(unittest.TestCase):
    def test_late_hq_response_does_not_replace_project_sidebar(self):
        js(r'''
let _WS = 'hq', _TREE, _POSTS, _SKILLS = [], _WORKSPACES, _BOTS, _ROOMS, _APPROVALS, _RECEIPTS, _SENT, _APPROVED;
let workspaceEpoch = 0;
const IdReg = {load() {}}, ensureSchemas = async () => {}, isPerson = () => false, wsById = () => true;
const slow = [];
const api = async url => {
  if (url === '/api/workspaces') return {workspaces: [{id: 'hq'}, {id: 'acme'}]};
  if (!url.includes('?ws=')) return [];
  const ws = url.endsWith('=hq') ? 'hq' : 'acme';
  if (ws === 'hq') await new Promise(resolve => slow.push(resolve));
  return Object.fromEntries(['bots', 'rooms', 'approvals', 'receipts', 'sent', 'approved'].map(k => [k, [ws]]));
};
''' + section('async function renderRail(', '  renderWsBar();') + '\n}\n' + r'''
(async () => {
  const old = renderRail();
  while (slow.length < 3) await Promise.resolve();
  _WS = 'acme'; workspaceEpoch++;
  await renderRail();
  slow.forEach(resolve => resolve());
  await old;
  for (const rows of [_ROOMS, _BOTS, _APPROVALS, _RECEIPTS, _SENT, _APPROVED]) assert.deepEqual(rows, ['acme']);
})();
''')


class RejectionFeedback(unittest.TestCase):
    def test_feedback_does_not_send_or_clear_composer_attachments(self):
        js(r'''
let activeChatId = 'demo', activeRoomId = 'hq/general', busy = false;
let attachedFiles = [{name: 'demo.txt', content: 'Draft attachment'}], mentions = [];
const _APPROVALS = [], input = {value: 'Draft message', style: {}}, stream = {querySelectorAll: () => []};
const statusEl = {}, sendBtn = {}, history = [];
let chatAbort, payload;
const roomById = () => null, projectForTurn = () => null;
const document = {documentElement: {classList: {toggle() {}}}};
const stopDictation = () => { throw new Error('stopped the message being dictated'); };
const buildContext = async () => attachedFiles.map(f => f.content).join(', ');
const renderAttachments = () => {}, startTurnSteps = () => {};
const addMsg = () => ({closest: () => ({classList: {add() {}}})});
const fetch = async (url, opts) => { payload = JSON.parse(opts.body); };
''' + section('  async function send(override, extra, sameThread)', '      if (!resp.ok) {\n        const j = await resp.json()') + r'''
    } finally {}
  }
(async () => {
  await send('Feedback', {reply_in_thread: true}, () => true);
  assert.equal(input.value, 'Draft message');
  assert.equal(payload.context, '');
  assert.equal(attachedFiles.length, 1);
})();
''')

    def test_server_refuses_feedback_for_a_different_or_gone_room(self):
        h = server.Handler.__new__(server.Handler)
        h._send = lambda code, body, ctype="application/json": (code, body)
        body = {"messages": [{"role": "user", "content": "Demo feedback"}],
                "chat_id": "demo", "room_id": "hq/general", "reply_in_thread": True}
        with mock.patch.object(server.db, "tree", return_value=[]), \
                mock.patch.object(server.folders, "all_paths", return_value=[]), \
                mock.patch.object(server.bots, "team"), \
                mock.patch.object(server.rooms, "get_room", return_value={"id": "hq/general"}), \
                mock.patch.object(server.halt, "halted", return_value=True) as halted, \
                mock.patch.object(h, "_sse_message", return_value="validated"), \
                mock.patch.object(server, "get_chat_session", return_value=SimpleNamespace(session_id="other")), \
                mock.patch.object(server.approvals, "resolve_chat", side_effect=AssertionError("started a turn")), \
                mock.patch.object(server.chat_store, "load") as load:
            for prior in ({"room": "hq/dm-cos"}, None):
                with self.subTest(prior=prior):
                    load.return_value = prior
                    self.assertEqual(h._ask_turn(body, server.OWNER)[0], 409)
            load.return_value = {"room": "hq/general"}
            self.assertEqual(h._ask_turn(body, server.OWNER), "validated")
            halted.return_value = False
            self.assertEqual(h._ask_turn(body, server.OWNER)[0], 409)

    def test_delayed_rejection_only_sends_in_original_thread(self):
        js(r'''
let activeChatId, activeRoomId, chatSeq, finish, chatLoading = false;
let _WS = "hq", busy = false;
const sent = [], refs = [];
const esc = String, isPerson = () => false;
const botById = () => ({handle: "demo"});
const send = text => sent.push(text);
const decorateReply = () => { note.value = ""; };
const jpost = (url, ref) => { refs.push(ref); return new Promise(r => { finish = r; }); };
let note, control;
const document = {createElement: () => ({
  querySelector: () => note,
  querySelectorAll: () => [control],
})};
''' + section('  async function rejectWithFeedback(', '  // A bot\'s proposed team change')
           + section('  function teamOpHtml(', '  // After a team change:') + r'''
(async () => {
  for (const [kind, card] of [["plan", planCard], ["team", teamCard]]) {
    for (const move of ["other-chat", "other-workspace", "away-and-back", "stay", "loading-before-click"]) {
      activeChatId = "original"; activeRoomId = "hq/general"; _WS = "hq"; chatSeq = 1;
      control = {dataset: {[kind]: "send-reject"}};
      note = {value: "Keep this feedback private"};
      const model = {title: "Demo", status: "offered", steps: []};
      card({dataset: {i: "3"}, isConnected: true}, {[kind]: model});
      sent.length = 0;
      if (move === "loading-before-click") {
        const count = refs.length;
        activeRoomId = "hq/demo"; chatSeq++; chatLoading = true;
        const answer = control.onclick();
        assert.equal(refs.length, count, `${kind}: stale card posted a rejection`);
        await answer;
        chatLoading = false;
        continue;
      }
      const pending = control.onclick();
      assert.deepEqual(refs.at(-1), {chat: "original", msg: 3});
      if (move === "other-chat") activeChatId = "other";
      if (move === "other-workspace") { _WS = "acme"; activeRoomId = "acme/general"; }
      if (move === "away-and-back") chatSeq += 2;
      finish({bot: "demo"});
      await pending;
      assert.deepEqual(sent, move === "stay" ? ["@demo Keep this feedback private"] : [], `${kind}: ${move}`);
      assert.equal(model.status, "rejected");
    }
  }
})();
''')


class BriefingRefresh(unittest.TestCase):
    def test_cross_project_navigation_preserves_newer_route(self):
        js(r'''
let _WS = "hq", seq = 0, finish, workspaceEpoch = 0;
const STATE = {view: "briefing"};
const actions = [];
const window = {ChatRooms: {busy: () => false, enterWorkspace: async () => {}, hideCanvas: () => actions.push("hide")}};
const localStorage = {setItem() {}};
const renderRail = () => new Promise(resolve => { finish = resolve; });
const routeGuard = () => { const before = seq; return () => seq === before; };
const defaultRoute = () => "#/content", navigate = path => actions.push(path);
''' + section('async function switchWorkspace(', '\nwindow.Workspaces =') + r'''
(async () => {
  let pending = switchWorkspace("acme");
  seq++;
  finish();
  await pending;
  assert.deepEqual(actions, []);
  _WS = "hq";
  pending = switchWorkspace("acme");
  finish();
  await pending;
  assert.deepEqual(actions, ["hide", "#/content"]);
})();
''')

    def test_refresh_preserves_keyboard_focus_on_success_and_failure(self):
        js(r'''
let resolve, mounted = false, refresh, list;
const _ME = {kind: "owner"}, _WS = "hq", esc = String;
const document = {activeElement: null};
const main = {set innerHTML(html) {
  if (list) list.isConnected = false;
  mounted = true;
  document.activeElement = null;
  refresh = {focus() { document.activeElement = this; }};
  list = {isConnected: true, innerHTML: html, querySelectorAll: () => [], contains: () => false};
}};
const $ = s => s === "#main" ? main : !mounted ? null : s === "#brief-list" ? list : refresh;
const routeGuard = () => () => true;
const api = () => new Promise(r => { resolve = r; });
const data = {today: "2026-01-01", approvals: [], failed: [], deadlines: []};
''' + section('async function renderBriefing(', 'async function renderNeeds(') + r'''
(async () => {
  let pending = renderBriefing();
  resolve(data);
  await pending;
  const button = refresh;
  button.focus();
  for (const result of [data, null]) {
    pending = button.onclick();
    assert.equal(document.activeElement, button);
    resolve(result);
    await pending;
    assert.equal(document.activeElement, button);
    assert.match(list.innerHTML, result ? /No pending approvals/ : /Could not load/);
  }
})();
''')


class BotCreation(unittest.TestCase):
    def test_id_cap_matches_backend_and_error_stays_in_form(self):
        store = (Path(__file__).resolve().parents[1] / 'core' / 'bot_store.py').read_text()
        match = re.search(r'\[a-z0-9-\]\{0,(\d+)\}', store)
        assert match is not None
        cap = int(match[1]) + 1
        markup = section('  const newBotHtml', '  const globalPage')
        self.assertRegex(markup, rf'id="bot-new-id"[^>]*maxlength="{cap}"')
        self.assertRegex(markup, r'id="bot-new-id"[^>]*aria-describedby="[^"]*bot-new-error')
        self.assertRegex(markup, r'id="bot-new-error"[^>]*role="alert"')

    def test_unsaved_values_and_delayed_create_errors_survive_remount(self):
        wiring = section('function wireBotCreation(', 'async function renderTeam(')
        js(r'''
let nodes, box, fail;
const findBot = () => undefined;
const $ = key => key === "#team-list" ? box : nodes[key];
const slugify = s => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
const make = (v = "") => ({value: v, dataset: {}, setAttribute() {}, focus() {}});
const details = {open: false};
let botCreationDraft = {};
const jpost = () => new Promise((resolve, reject) => { fail = reject; });
const remount = ws => {
  if (nodes) nodes["#bot-create"].isConnected = false;
  nodes = {"#bot-template": make(), "#bot-new-id": make(), "#bot-new-name": make(),
    "#bot-new-role": make(), "#bot-new-ws": make(ws), "#bot-template-skills": {},
    "#bot-new-go": make(), "#bot-new-error": make(), fieldset: {}};
  const form = {querySelector: $, closest: () => details, isConnected: true};
  nodes["#bot-create"] = form;
  box = {querySelector: $, querySelectorAll: () => []};
  details.open = false;
  wireBotCreation(box, findBot, () => {});
  return form;
};
''' + wiring + r'''
(async () => {
  const form = remount("hq");
  details.open = true;
  nodes["#bot-new-id"].value = "demo";
  nodes["#bot-new-name"].value = "Demo";
  nodes["#bot-new-role"].value = "Draft instructions";
  form.oninput();
  const next = remount("acme");
  assert.equal(nodes["#bot-new-id"].value, "demo");
  assert.equal(nodes["#bot-new-name"].value, "Demo");
  assert.equal(nodes["#bot-new-role"].value, "Draft instructions");
  assert.equal(nodes["#bot-new-ws"].value, "hq");
  assert.equal(details.open, true);
  nodes["#bot-new-ws"].value = "";
  const invalid = next.onsubmit({preventDefault() {}});
  assert.equal(fail, undefined);
  await invalid;
  assert.match(nodes["#bot-new-error"].textContent, /project/i);
  nodes["#bot-new-ws"].value = "hq";
  const pending = next.onsubmit({preventDefault() {}});
  remount("acme");
  assert.ok(nodes.fieldset.disabled);
  fail(new Error("@demo already exists"));
  await pending;
  assert.equal(nodes["#bot-new-error"].textContent, "@demo already exists");
  assert.equal(nodes["#bot-new-role"].value, "Draft instructions");
  assert.equal(nodes.fieldset.disabled, false);
})();
''')
