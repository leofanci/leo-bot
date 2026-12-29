import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote

from core import bots, people, rooms, team_changes, workflows
from dashboard import server
from tests.test_bots_api import PROJECTS, request


class SkillAudit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for project in PROJECTS:
            (self.root / 'projects' / project['slug']).mkdir(parents=True)
        for patch in (
            mock.patch.object(server, 'ROOT', self.root),
            mock.patch.object(server.db, 'db_exists', return_value=True),
            mock.patch.object(server.db, 'tree', return_value=PROJECTS),
            mock.patch.object(workflows, 'SAVED_DIR', self.root / 'team' / 'workflows'),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def apply(self, *lines, ws='acme', proposer='cos'):
        block = 'TEAM: Demo\n' + '\n'.join(f'{i}. {line}' for i, line in enumerate(lines, 1))
        return team_changes.apply(team_changes.parse(block), proposer, ws, self.root, False,
                                  lambda _bot: 'ask', card='demo', project=next((p for p in PROJECTS if p['slug'] == ws), None))

    def approve_skill(self, name='demo-check', members='research'):
        result = self.apply(f'skill: {name} | members: {members} | instructions: Check demo records.')
        self.assertIsInstance(result, list, result)

    def test_bot_create_and_duplicate_reserve_private_skill_from_another_workspace(self):
        self.approve_skill()
        for path, fields in [('/api/bots/new', {'id': 'demo-check', 'name': 'Demo'}),
                             ('/api/bots/cos/duplicate', {'new_id': 'demo-check'})]:
            with self.subTest(path=path):
                code, body = request('POST', path, {'ws': 'demo', **fields})
                self.assertEqual(code, 400, body)
                self.assertIn('reserved', body['error'])
        self.assertNotIn('demo-check', bots.load_defs(data=self.root))

    def test_proposal_rejects_same_bot_and_skill_name_in_either_order(self):
        lines = ('skill: demo-check | members: research | instructions: Check demo records.',
                 'create: demo-check | name: Demo | instructions: Check demo records.')
        for order in (lines, lines[::-1]):
            with self.subTest(order=order):
                result = self.apply(*order)
                self.assertIsInstance(result, str, result)
                self.assertIn('reserved', result)
                self.assertNotIn('demo-check', bots.load_defs(data=self.root))
                self.assertNotIn('demo-check', bots.private_skills('acme', self.root))

    def test_web_command_is_not_a_private_skill_or_bot_handle(self):
        result = self.apply('skill: web | members: research | instructions: Check demo records.')
        self.assertIsInstance(result, str, result)
        self.assertIn('reserved', result)
        self.assertEqual(request('POST', '/api/bots/new', {'ws': 'acme', 'id': 'web', 'name': 'Demo'})[0], 400)

    def test_self_room_is_not_a_private_skill_or_bot_handle(self):
        result = self.apply('skill: self | members: research | instructions: Check demo records.')
        self.assertIsInstance(result, str, result)
        self.assertIn('reserved', result)
        self.assertEqual(request('POST', '/api/bots/new', {'ws': 'acme', 'id': 'self', 'name': 'Demo'})[0], 400)

    def test_save_workflow_reserves_private_skill_name(self):
        self.approve_skill()
        plan = SimpleNamespace(name='demo-check', description='Demo', lines=('bot: research | output: demo',))
        self.assertIn('already exists', workflows.save_template(plan, 'demo-check', root=self.root) or '')
        self.assertFalse((workflows.SAVED_DIR / 'demo-check.md').exists())

    def test_private_skill_name_can_be_reused_in_another_workspace(self):
        self.approve_skill()
        result = self.apply('skill: demo-check | members: cos | instructions: Review demo records.', ws='hq')
        self.assertIsInstance(result, list, result)
        self.assertEqual(bots.private_skills('hq', self.root)['demo-check']['members'], ['cos'])
        self.assertEqual(bots.private_skills('acme', self.root)['demo-check']['members'], ['research'])

    def suggestions(self, room, tags=''):
        status, rows = request('GET', f'/api/private-skills?room={room}&tags={tags}')
        self.assertEqual(status, 200, rows)
        return rows

    def test_exact_bot_handle_selects_same_recipient_for_routing_and_suggestions(self):
        for bot_id in ('demo', 'demo-', '1demo'):
            code, body = request('POST', '/api/bots/new', {'ws': 'acme', 'id': bot_id, 'name': 'Demo'})
            self.assertEqual(code, 200, body)
        self.approve_skill('demo-check', members='demo')
        self.approve_skill('demo-review', members='demo-')
        self.approve_skill('demo-verify', members='1demo')
        team = bots.team(self.root, 'acme', PROJECTS[0])
        for msg, expected_bot, skill in (
            ('@demo hello', 'demo', 'demo-check'),
            ('(@DEMO-), hello', 'demo-', 'demo-review'),
            ('demoé@demo @1demo: hello', '1demo', 'demo-verify'),
        ):
            with self.subTest(msg=msg):
                self.assertEqual(team.mentioned_all(msg + ' @demo @demo'), list(dict.fromkeys([expected_bot, 'demo'])))
                self.assertEqual(server._route_bot(team, msg, SimpleNamespace())[0], expected_bot)
                self.assertEqual(self.suggestions('acme/general', quote(msg)), [skill])
        for msg in ('@demo-- hello', '@demo-_ hello', 'demo@demo hello', '/@demo hello'):
            with self.subTest(msg=msg):
                self.assertIsNone(team.mentioned(msg))

    @unittest.skipUnless(shutil.which('node'), 'node unavailable')
    def test_composer_forwards_exact_bot_handles_to_private_skill_lookup(self):
        app = (Path(__file__).resolve().parents[1] / 'dashboard' / 'app.js').read_text()
        source = app[app.index('  function mentionCandidates('):app.index('  // ── chat ──')]
        context = r'''
let activeRoomId = 'acme/general', menuItems = [], menuIdx = 0;
const _SKILLS = [];
const value = 'é@demo (@DEMO-), @1demo @demo-_ /demo';
const input = {value, selectionStart: value.length, addEventListener() {}};
const menu = {style: {display: 'none'}, querySelectorAll: () => []};
const roomById = () => ({kind: 'general'}), isPerson = () => false, esc = x => x, icon = x => x;
const api = async url => { console.log(new URL(url, 'https://demo.example').searchParams.get('tags')); return []; };
'''
        proc = subprocess.run(['node', '-e', context + source + '\nopenMenu();'],
                              text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), '@demo- @1demo')

    def test_private_slash_skills_use_exact_approved_names_without_prefix_fallback(self):
        self.approve_skill('demo-check', members='research')
        self.approve_skill('demo-check-', members='product')
        team = bots.team(self.root, 'acme', PROJECTS[0])
        for msg, target, skill in (
            ('/demo-check, hello', 'research', 'demo-check'),
            ('hello /DEMO-CHECK-!', 'product', 'demo-check-'),
            ('@product /demo-check-', 'product', 'demo-check-'),
        ):
            with self.subTest(msg=msg):
                self.assertEqual(server._route_bot(team, msg, SimpleNamespace()), (target, skill, True, None))
                self.assertIn(skill, self.suggestions('acme/general', quote(f'@{target}')))
        for msg, opts in (
            ('/demo-check-- hello', {}),
            ('/demo-check-_ hello', {}),
            ('@research /demo-check- hello', {}),
            ('/demo-check- hello', {'members': ['research']}),
            ('@demo-check- hello', {}),
            ('https://demo.example/demo-check- hello', {}),
        ):
            with self.subTest(msg=msg, opts=opts):
                bot, skill, *_ = server._route_bot(team, msg, SimpleNamespace(), **opts)
                self.assertNotIn(skill, team.private_skills, (bot, skill))
        self.assertEqual(server._route_skill('@positioning:'), 'positioning')

    def test_composer_only_gets_names_available_to_an_active_recipient_here(self):
        self.approve_skill(members='research, product')
        self.approve_skill('demo-review', members='product')
        self.assertIsInstance(self.apply('skill: positioning | members: research'), list)
        rooms.save_topic('acme', 'demo', ['research'], 'research', self.root, private=True)
        for room, tags, expected in (
            ('acme/general', '', ['demo-check', 'demo-review']),
            ('acme/general', '%40research', ['demo-check']),
            ('acme/t-demo', '', ['demo-check']),
            ('acme/t-demo', '%40product', []),
            ('acme/dm-research', '%40product', ['demo-check']),
            ('acme/dm-cos', '', []),
            ('acme/dm-self', '', []),
            ('acme/t-missing', '', []),
            ('demo/general', '', []),
            ('hq/general', '', []),
        ):
            with self.subTest(room=room, tags=tags):
                self.assertEqual(self.suggestions(room, tags), expected)
        bots.set_active('research', False, self.root, 'acme', PROJECTS[0])
        self.assertEqual(self.suggestions('acme/dm-research'), [])

    def test_invite_removes_private_suggestions_from_shared_rooms_but_not_owner_dm(self):
        self.approve_skill()
        rooms.save_topic('acme', 'demo', ['research'], 'research', self.root, private=True)
        self.assertEqual(self.suggestions('acme/general'), ['demo-check'])
        people.set_public_url(self.root, 'https://demo.example')
        _, code = people.create_invite(self.root, ws='acme', role='member', by='ceo')
        _, token = people.join(self.root, code, 'Demo')
        self.assertEqual(self.suggestions('acme/general'), [])
        self.assertEqual(self.suggestions('acme/t-demo'), ['demo-check'])
        self.assertEqual(self.suggestions('acme/dm-research'), ['demo-check'])
        for room in ('acme/general', 'acme/t-demo', 'acme/dm-research'):
            with self.subTest(room=room):
                status, body = request('GET', f'/api/private-skills?room={room}', owner=False, member=token)
                self.assertEqual(status, 403)
                self.assertNotIn('demo-check', json.dumps(body))
        status, public = request('GET', '/api/skills-index?room=acme/dm-research', owner=False, member=token)
        self.assertEqual(status, 200)
        self.assertNotIn('demo-check', json.dumps(public))

    @unittest.skipUnless(shutil.which('node'), 'node unavailable')
    def test_composer_ranks_exact_match_before_partial_matches_and_menu_limit(self):
        self.approve_skill()
        rows = self.suggestions('acme/dm-research')
        app = (Path(__file__).resolve().parents[1] / 'dashboard' / 'app.js').read_text()
        source = app[app.index('  function mentionCandidates('):app.index('  // ── chat ──')]
        context = r'''
const _WS = 'acme';
let activeRoomId = 'acme/dm-research', menuItems = [], menuIdx = 0;
const _SKILLS = Array.from({length: 9}, (_, i) => ({name: `demo-check-${i}`}));
const input = {value: '/demo-check', selectionStart: 11, addEventListener() {}};
const menu = {style: {display: 'none'}, querySelectorAll: () => []};
const roomById = () => ({kind: 'dm', members: ['research']});
const isPerson = () => false;
const esc = x => x, icon = x => x;
const api = async () => JSON.parse(process.argv[1]);
'''
        run = '''
(async () => {
  await openMenu();
  console.log(JSON.stringify(menuItems.map(c => c.slug)));
})();
'''
        proc = subprocess.run(['node', '-e', context + source + run, json.dumps(rows)],
                              text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), ['demo-check', *[f'demo-check-{i}' for i in range(7)]])

    @unittest.skipUnless(shutil.which('node'), 'node unavailable')
    def test_pending_private_lookup_does_not_send_on_enter(self):
        app = (Path(__file__).resolve().parents[1] / 'dashboard' / 'app.js').read_text()
        source = app[app.index('  function mentionCandidates('):app.index('  // ── chat ──')]
        context = r'''
let activeRoomId = 'acme/dm-research', menuItems = [], menuIdx = 0;
const _SKILLS = [], handlers = {};
const input = {
  value: '/demo-check', selectionStart: 11,
  addEventListener(name, handler) { handlers[name] = handler; },
  setSelectionRange(pos) { this.selectionStart = pos; }, focus() {}, dispatchEvent() {},
};
const menu = {style: {display: 'none'}, querySelectorAll: () => []};
const roomById = () => ({kind: 'dm'}), isPerson = () => false, esc = x => x, icon = x => x;
let respond;
const api = () => new Promise(resolve => { respond = resolve; });
'''
        run = '''
(async () => {
  const opened = openMenu();
  let stopped = false;
  handlers.keydown({key: 'Enter', preventDefault() {}, stopImmediatePropagation() { stopped = true; }});
  respond(['demo-check']);
  await opened;
  console.log(JSON.stringify([stopped, input.value]));
})();
'''
        proc = subprocess.run(['node', '-e', context + source + run], text=True, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), [True, '/demo-check '])
