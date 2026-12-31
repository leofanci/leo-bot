"""Same-name bots stay distinguishable without changing their routing tokens."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from core import bot_store, bots, rooms

APP_JS = (Path(__file__).resolve().parents[1] / "dashboard" / "app.js").read_text()
ROSTER = """
const _BOTS = [
  {id: 'demo', handle: 'demo', name: 'Assistant', active: true},
  {id: 'acme', handle: 'acme', name: 'Assistant', active: true},
];
const _WS = 'hq', activeRoomId = 'hq/general';
const wsById = () => ({name: 'HQ'});
"""


def app_code(start, end):
    return APP_JS[APP_JS.index(start):APP_JS.index(end, APP_JS.index(start))]


def run_js(script):
    helpers = app_code("const botById", "// Identity hues")
    return json.loads(subprocess.check_output(["node", "-e", ROSTER + helpers + script], text=True))


class BotHandles(unittest.TestCase):
    def test_same_name_bots_have_separate_mention_and_dm_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bot_id in ("demo", "acme"):
                bot_store.create(bot_id, {"name": "Assistant"}, root)
                bots.set_active(bot_id, True, root=root, ws="hq")
            team = bots.team(root, "hq")
            roster = {b["id"]: b for b in team.to_api()}
            for bot_id in ("demo", "acme"):
                self.assertEqual(roster[bot_id]["name"], "Assistant")
                self.assertEqual(roster[bot_id]["handle"], bot_id)
                self.assertEqual(team.mentioned(f"@{bot_id} hello"), bot_id)
                self.assertEqual(rooms.get_room(f"hq/dm-{bot_id}", team, root)["lead"], bot_id)

    def test_welcome_buttons_show_and_insert_distinct_handles(self):
        welcome = app_code("  function showWelcome(){", "})();")
        sender = app_code("  function botLabel(", "  // Under a bot reply")
        rendered = run_js('''
const roomById = () => ({kind: 'general', lead: 'demo', members: ['demo', 'acme']});
const addMsg = () => {};
const input = {focus() {}, dispatchEvent() {}};
const document = {createElement: () => ({children: [], appendChild(el) { this.children.push(el); }})};
const stream = document.createElement('div');
function show() {
''' + sender + welcome + '''
showWelcome();
}
show();
console.log(JSON.stringify(stream.children[0].children.map(button => {
  button.onclick();
  return [button.textContent, input.value];
})));
''')
        self.assertEqual(rendered, [["Assistant (@demo)", "@demo "], ["Assistant (@acme)", "@acme "]])

    def test_chat_sender_shows_its_own_handle_not_the_handoff_handle(self):
        sender = app_code("  function botLabel(", "  // Under a bot reply")
        rendered = run_js('''
const botAvatar = () => '', div = {classList: {toggle() {}, remove() {}}}, senders = [];
const paintSender = (_, {name, note}) => senders.push([name, note]);
function show() {
''' + sender + '''
  botLabel(div, 'demo');
  botLabel(div, 'acme', 'demo');
}
show();
console.log(JSON.stringify(senders));
''')
        self.assertEqual(rendered, [["Assistant (@demo)", ""], ["Assistant (@acme)", "from @demo"]])

    def test_dm_rail_rows_show_the_handle_for_each_destination(self):
        row = app_code("  const roomRow = r =>", "  const section = ")
        rendered = run_js("const esc = String, botAvatar = () => '';\n" + row + '''
console.log(JSON.stringify(_BOTS.map(b => roomRow({id: `hq/dm-${b.id}`, name: b.name, kind: 'dm', lead: b.id}))));
''')
        for markup, bot_id in zip(rendered, ("demo", "acme"), strict=True):
            self.assertIn(f'data-room="hq/dm-{bot_id}"', markup)
            self.assertIn(f'@{bot_id}', markup)

    def test_dm_header_confirms_selected_bot_handle(self):
        header = app_code("  function paintRoomHeader(){", "  // A bot's chat opens that bot's page")
        rendered = run_js('''
let lead;
const roomById = () => ({kind: 'dm', name: 'Assistant', lead});
const roomTitleEl = {}, roomEditBtn = {setAttribute() {}}, roomBotBtn = {setAttribute() {}}, input = {};
const isPerson = () => false;
''' + header + '''
console.log(JSON.stringify(_BOTS.map(b => {
  lead = b.id;
  paintRoomHeader();
  return roomTitleEl.textContent;
})));
''')
        self.assertEqual(rendered, ["Assistant (@demo)", "Assistant (@acme)"])

    def test_channel_member_and_lead_choices_show_handles_but_keep_ids(self):
        form = app_code("async function renderRoomForm(", "\n}\n") + "\n}"
        controls = app_code("const fsel =", "\n")
        rendered, lead, after, none = run_js('''
const esc = String, botAvatar = () => '', routeGuard = () => () => true, myRole = () => 'owner';
const CSS = {escape: String};
const roomById = () => ({name: 'demo', members: ['acme'], lead: 'acme'});
const ticks = {demo: {checked: false}, acme: {checked: true}};
const leadSel = {value: 'acme', innerHTML: ''}, submit = {};
const nodes = {'#main': {}, '#room-form': {}, '#room-form [name=lead]': leadSel, '#room-form [type=submit]': submit};
const $ = selector => nodes[selector];
const document = {
  querySelector: sel => ticks[(sel.match(/value="([^"]+)"/) || [])[1]],
  querySelectorAll: sel => sel === '.room-member' ? Object.values(ticks) : [],
};
const pageHeader = () => '', flabel = () => '', finput = () => '';
''' + controls + "\n" + form + '''
renderRoomForm('demo').then(() => {
  const first = leadSel.innerHTML;
  ticks.demo.checked = true; ticks.demo.onchange();
  const both = leadSel.innerHTML;
  ticks.demo.checked = ticks.acme.checked = false; ticks.acme.onchange();
  console.log(JSON.stringify([nodes['#main'].innerHTML, first, both, [leadSel.innerHTML, leadSel.disabled, submit.disabled]]));
});
''')
        self.assertRegex(rendered, r'value="demo">\s+Assistant \(@demo\)</label>')
        self.assertRegex(rendered, r'value="acme" checked>\s+Assistant \(@acme\)</label>')
        # Only ticked members can lead, shown by handle and kept by id; the list follows the ticks.
        self.assertEqual(lead, '<option value="acme" selected>Assistant (@acme)</option>')
        self.assertIn('<option value="demo">Assistant (@demo)</option>', after)
        self.assertIn('<option value="acme" selected>Assistant (@acme)</option>', after)
        self.assertEqual(none, ['<option value="">Tick members first</option>', True, True])

    def test_project_lead_and_switch_on_choices_show_handles(self):
        assignments = app_code("    const coverOf = b =>", "    if (person) list.innerHTML")
        lead, inactive = run_js('''
const ws = 'demo', esc = String, botAvatar = () => '', onRow = () => '', person = false, projectName = 'Demo';
const projectSettings = () => '', newBotHtml = () => '', botHeader = () => '', botInstrHtml = () => '', eng = null;
const costs = {total: {}}, roster = _BOTS.map((b, i) => ({...b, lead: i === 1, about: 'Helper'}));
function render() {
''' + assignments + '''
  return bots() + addPage();
}
const lead = render();
roster.forEach(b => b.active = false);
console.log(JSON.stringify([lead, render()]));
''')
        self.assertIn('<option value="demo">Assistant (@demo)</option>', lead)
        self.assertIn('<option value="acme" selected>Assistant (@acme)</option>', lead)
        for bot_id in ("demo", "acme"):
            self.assertIn(f'@{bot_id}', inactive)
            self.assertIn(f'data-bot-toggle="{bot_id}"', inactive)
