"""Settings separates machine, project and bot controls without changing the chat."""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dashboard import server

APP_JS = (Path(server.HERE) / "app.js").read_text()
APP_CSS = (Path(server.HERE) / "app.css").read_text()


class BotPickerRoster(unittest.TestCase):
    def view(self):
        spaces = [{"id": "hq", "name": "HQ", "kind": "hq"}, {"id": "acme", "name": "Acme", "kind": "venture"}]
        tree = [{"slug": "acme", "kind": "venture", "profiles": []}]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "projects" / "acme").mkdir(parents=True)
            with mock.patch.object(server, "ROOT", Path(tmp)), mock.patch.object(server.db, "tree", return_value=tree), \
                    mock.patch.object(server, "_workspaces", return_value=spaces), \
                    mock.patch.object(server.engine_registry, "statuses", return_value=[]):
                return {g["ws"]: [b["id"] for b in g["bots"]] for g in server._engines_view()["bot_list"]}

    def test_hq_lists_only_chief_of_staff(self):
        self.assertEqual(self.view()["hq"], ["cos"])

    def test_workspace_lists_only_bots_switched_on(self):
        listed = self.view()["acme"]
        self.assertIn("cmo", listed)
        self.assertNotIn("cto", listed)  # off until a folder is linked
        self.assertNotIn("social", listed)  # off until the workspace has profiles


class SettingsScreen(unittest.TestCase):
    def test_memory_box_shows_the_list_every_bot_reads(self):
        box = APP_JS.split("async function toggleMemory(", 1)[1].split("\nfunction latestMemo(", 1)[0]
        self.assertIn('["all", "Every bot here reads these: your own rules and lessons bots noted from your words.", '
                      '"Add a rule for every bot here…"]', box)
        self.assertLess(box.index('["all"'), box.index('["team"'))
        self.assertIn("mem-replaced", box)
        self.assertIn(".mem-replaced", APP_CSS)

    def test_gear_lives_at_the_bottom_of_the_workspace_bar(self):
        bar = APP_JS.split("function renderWsBar(){", 1)[1].split("async function switchWorkspace", 1)[0]
        self.assertIn('id="ws-settings"', bar)
        self.assertNotIn('data-view="settings"', APP_JS)
        self.assertIn(".ws-settings{margin-top:auto", APP_CSS)

    def test_settings_pages(self):
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('function settingsTop(')]
        script = '''const _WS = 'hq', wsById = id => ['hq','demo'].includes(id);
        ''' + helpers + '''
        console.log(JSON.stringify(['general','engines','bots','bots/cmo','apps','projects',
          'projects/demo/team/cmo','projects/demo/folders','automation','spending','projects/acme/team',
          'projects/hq/people','projects/demo/usage/cmo','projects/%xx/team','projects/demo/integrations',
          'integrations','defaults','apps/x'].map(t=>settingsPage(t))));'''
        pages = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        self.assertEqual([p['group'] for p in pages[:6]], ['general', 'general', 'bots', 'bots', 'apps', 'projects'])
        self.assertEqual(pages[3]['bot'], 'cmo')
        self.assertEqual(pages[5]['ws'], 'hq')
        self.assertEqual((pages[6]['ws'], pages[6]['bot']), ('demo', 'cmo'))
        self.assertEqual(pages[7]['section'], 'folders')
        self.assertEqual([p['group'] for p in pages[8:10]], ['general', 'general'])
        self.assertEqual(pages[10:], [None] * 8)  # accounts and permissions live on Apps alone

    def tree(self, hash_, here="demo"):
        """The menu as [(address, current, text)], with demo's bots known."""
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('const loadSettingsTeams =')]
        html = APP_JS[APP_JS.index('function settingsTreeHtml('):APP_JS.index('function paintSettingsNav(')]
        script = f'''let _WS = {json.dumps(here)}; const esc = String, icon = () => '', botAvatar = () => '', botById = () => null;
        const _WORKSPACES = [{{id:'hq',name:'HQ'}},{{id:'demo',name:'Demo'}}], wsById = id => _WORKSPACES.find(w => w.id === id);
        ''' + helpers + html + f'''
        _TEAMS = [{{ws:'hq',bots:[{{id:'cos',name:'Chief of Staff'}}]}},{{ws:'demo',bots:[{{id:'cmo',name:'CMO'}}]}}];
        const page = settingsPage({json.dumps(hash_)});
        console.log(JSON.stringify([settingsTreeHtml(page), settingsCrumbs(page)]));'''
        html, crumbs = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        links = re.findall(r'<a href="([^"]+)"[^>]*?( aria-current="page")?>.*?<span class="rail-name">([^<]*)</span>', html)
        self.crumb_links = crumbs
        return [(h, bool(c), t) for h, c, t in links], [c[0] for c in crumbs]

    def test_one_menu_holds_every_page_and_marks_the_open_one(self):
        links, crumbs = self.tree("projects/demo/team/cmo")
        self.assertEqual([t for _, _, t in links], ["Preferences", "Engines", "Browser", "Automation", "Spending", "Sharing",
                                                    "Apps", "All bots", "HQ", "Demo", "CMO", "Add a bot", "New project"])
        self.assertEqual([t for _, on, t in links if on], ["CMO"])
        self.assertEqual(crumbs, ["Settings", "Demo", "CMO"])
        for page, current in (("engines", "Engines"), ("apps", "Apps"), ("bots/cmo", "All bots"), ("projects/demo/people", "Demo"),
                              ("projects/demo/add", "Add a bot"), ("new-project", "New project")):
            self.assertEqual([t for _, on, t in self.tree(page)[0] if on], [current], page)

    def test_every_link_in_the_path_opens_a_page_of_its_own(self):
        # "General" has no page of its own: a link there would only reopen Preferences.
        self.tree("engines")
        self.assertEqual(self.crumb_links, [["Settings", "#/settings"], ["General", None], ["Engines", None]])

    def test_an_account_given_a_level_on_a_bot_page_stops_looking_off(self):
        body = APP_JS[APP_JS.index('function wireUses('):APP_JS.index('function wireUses(') + 900]
        self.assertIn('sel.closest(".use-row")?.classList.toggle("off", !sel.value)', body)

    def test_back_goes_through_the_pages_opened_then_to_the_chat(self):
        back = APP_JS[APP_JS.index('const SETTINGS_TRAIL ='):APP_JS.index('let _TEAMS =')]
        script = back + '''
        const went = []; const navigate = h => { went.push(h); trackSettings(h); }, closeSettings = () => went.push('chat');
        ['a', 'b', 'b', 'c'].forEach(trackSettings);
        settingsBack(); settingsBack(); settingsBack();
        console.log(JSON.stringify(went));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)), ['b', 'a', 'chat'])
        nav = APP_JS.split('function renderCanvasNav(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('data-cn-back title="Back" aria-label="Back"', nav)
        self.assertIn('addEventListener("click", settingsBack)', nav)

    def test_what_a_bot_can_do_is_said_in_words(self):
        fns = APP_JS[APP_JS.index('const APP_LEVELS ='):APP_JS.index('const APP_LEVEL_HELP =')] \
            + APP_JS[APP_JS.index('const listWords ='):APP_JS.index('function levelOptions(')]
        script = fns + '''
        const u = (scope, n) => ({scope, n}), name = x => x.n;
        console.log(JSON.stringify([
          botCan([u('write','Gmail'), u('write','Slack'), u('read','Drive')], {level:'off'}, name),
          botCan([u('act','Gmail')], {level:'write'}, name), botCan([], null, name), botCan(null, null, name)]));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)), [
            ["Reads Drive", "Uses Gmail and Slack, asks before sending", "Cannot open web pages"],
            ["Uses Gmail, sends on its own", "Works on websites, asks before sending"],
            ["Cannot use any account"], []])   # not known is never said to be "cannot"

    def test_instructions_save_themselves(self):
        wire = APP_JS.split('box.querySelectorAll("[data-instr-auto]").forEach(', 1)[1].split('\n  });\n}', 1)[0]
        script = '''const instructionDrafts = new Map(), sent = []; let fail = true, pending;
        const setTimeout = f => { pending = f; return 1; }, clearTimeout = () => { pending = null; }, saved = () => {};
        const note = {textContent:''}, area = {dataset:{instr:'demo/cmo'}, isConnected:true, value:'', parentElement:{querySelector:()=>note}};
        const draftInstr = (a, typed) => { if (typed) instructionDrafts.set('demo/cmo', a.value); };
        const saveInstr = async a => { if (fail) throw Error('offline.'); sent.push(a.value); instructionDrafts.delete('demo/cmo'); };
        (''' + wire + '''
        })(area);
        (async () => {
          area.value = 'one'; area.oninput(); await pending(); const first = note.textContent, kept = instructionDrafts.get('demo/cmo');
          fail = false; area.value = 'two'; area.oninput(); await pending();
          await area.onchange();
          console.log(JSON.stringify([first, kept, sent, note.textContent]));
        })();'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         ['Not saved: offline. Type again to retry.', 'one', ['two'], 'Saved ✓'])

    def test_shared_profile_keeps_the_selected_project_separate_from_chat(self):
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('function settingsTop(')]
        script = '''const _WS = 'hq', wsById = id => ['hq', 'demo'].includes(id);
        ''' + helpers + '''
        rememberSettingsProject(settingsPage('projects/demo/team/cos'));
        rememberSettingsProject(settingsPage('bots/cos'));
        console.log(JSON.stringify([settingsWorkspace(), settingsPage('projects').ws, _WS]));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         ['demo', 'demo', 'hq'])

    def test_choices_inherit_by_scope_and_do_not_share_text(self):
        setup = APP_JS[APP_JS.index('const ACCESS_LEVELS ='):APP_JS.index('function wireBotSetup(')]
        script = 'const esc = String;\n' + setup + '''
        const d = {workspaces:{demo:'project'}, bots:{'*/cmo':'shared'}, access:{'*/cmo':'full'},
          models:{'*/cmo':'fast','demo/cmo':'strong'},
          instructions:{'*/cmo':'shared text','demo/cmo':'private text'}};
        console.log(JSON.stringify([...['*','demo','acme'].map(ws=>botSetupHtml(d,ws,'cmo')),
          ...['demo','acme'].map(ws=>botInstrHtml(d,ws,'cmo'))]));'''
        every, project, other, text, none = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        self.assertNotIn('Every project:', every)
        self.assertIn('data-scope="demo/cmo"', project)
        self.assertIn('value="strong" selected', project)
        self.assertIn('Same as everywhere: Always fast', project)
        self.assertIn('Same as everywhere: shared', other)
        self.assertIn('Same as this project: project', project)
        self.assertNotIn('Same as this project:', other)
        # The level in force is explained next to it, inherited or not.
        self.assertIn('Runs any shell command', every)
        self.assertIn('Runs any shell command', other)
        self.assertIn('data-instr="demo/cmo"', text)
        self.assertIn('private text', text)
        self.assertIn('shared text', text)  # what it adds to
        self.assertNotIn('private text', none)

    def test_old_links_still_land(self):
        routes = APP_JS[APP_JS.index('const ROUTES = ['):APP_JS.index('// What an invited person may open')]
        script = '''const isPerson = () => false, _WS = 'demo', STATE = {}, projectSettings = (w,s) => `#/settings/projects/${w}/${s}`;
        const setState = () => {}, renderSettings = () => {}, trackSettings = () => {}; let gone; const location = {replace: h => { gone = h; }};
        ''' + routes + '''
        const land = path => { gone = null; for (const [re, fn] of ROUTES) { const m = path.match(re); if (m) { fn(m.slice(1)); break; } } return gone; };
        console.log(JSON.stringify(['/engines','/integrations','/settings/integrations','/settings/defaults',
          '/settings/projects/acme/integrations','/settings/folders','/folders','/settings/apps'].map(land)));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)), [
            '#/settings/engines', '#/settings/apps', '#/settings/apps', '#/settings/engines', '#/settings/apps',
            '#/folders', '#/settings/projects/demo/folders', None])

    def test_settings_is_not_inside_a_workspace(self):
        crumbs = APP_JS.split("function canvasCrumbs(){", 1)[1].split("\n}", 1)[0]
        self.assertIn('return settingsCrumbs(', crumbs)
        self.assertIn('classList.toggle("settings-open"', APP_JS.split("function parseRoute(hash){", 1)[1].split("\n}", 1)[0])
        self.assertIn(".app.settings-open #rail", APP_CSS)

    def test_linked_folders_are_per_project(self):
        self.assertIn('data-view="folders"', APP_JS)
        self.assertIn("/^\\/folders$/", APP_JS)
        self.assertIn('renderFolders(page.ws)', APP_JS)

    def test_sharing_address_moved_out_of_team(self):
        team = APP_JS.split("async function renderTeam(){", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn("sharingSection", team)
        self.assertIn("sharingSection", APP_JS.split("async function renderAccess(){", 1)[1].split("\n}\n", 1)[0])
        self.assertIn("Settings, General, Sharing", APP_JS)

    def test_invited_people_stay_out(self):
        self.assertNotIn("settings", APP_JS.split("const PERSON_ROUTE =", 1)[1].split("\n", 1)[0])
        self.assertIn('isPerson() ? "" : `<button class="ws-btn ws-settings"', APP_JS)

    def test_no_message_points_at_a_screen_that_is_gone(self):
        # Engines, Integrations and sharing left HQ for Settings: errors must say where they are now.
        gone = re.compile(r"HQ, (?:Engines|Integrations|Team|Folders)|HQ · settings")
        base = Path(server.HERE).parent
        files = [*base.joinpath("dashboard").rglob("*.py"), *base.joinpath("dashboard").glob("*.js"),
                 *base.joinpath("dashboard").glob("*.html"), *base.joinpath("dashboard").glob("*.css"),
                 *base.joinpath("core").rglob("*.py"), *base.joinpath("docs").glob("*.md"), base / "README.md"]
        stale = [str(f.relative_to(base)) for f in files if gone.search(f.read_text(errors="replace"))]
        self.assertEqual(stale, [])

    def test_hq_total_says_it_covers_every_workspace(self):
        # HQ's spend adds up all workspaces, so it can exceed what HQ's own bots show.
        self.assertIn('ws === "hq" ? "All projects, last" : "Last"', APP_JS)

    def test_hq_bots_do_not_promise_a_workspace_engine(self):
        # HQ has no workspace-level pick: its bots fall back to their every-workspace pick, then
        # your messages. "Same as its workspace" shows only when the workspace has its own pick.
        setup = APP_JS.split("function botSetupHtml(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('d.workspaces?.[ws] ? `Same as this project:', setup)
        self.assertIn('if (ws === "hq") return "";', APP_JS.split('function workspaceEngine(', 1)[1].split("\n}", 1)[0])

    def test_global_and_local_settings_have_distinct_targets(self):
        team = APP_JS.split('async function renderTeam(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('botSetupHtml(eng, "*", b.id)', team)
        self.assertIn('botSetupHtml(eng, ws, b.id)', team)
        self.assertNotIn('ws: _WS', team)
        self.assertNotIn('_BOTS =', team)
        self.assertIn('toggleMemory(row, row.dataset.bot, ws)', team)
        self.assertIn('projectSettings(w.id, "team", b.id)', team)
        self.assertNotIn('botSetupHtml(', APP_JS.split('async function renderEngines(', 1)[1].split('\n}\n', 1)[0])

    def test_create_blank_or_from_template_and_pick_project_lead(self):
        team = APP_JS.split('async function renderTeam(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('Start from scratch', team)
        self.assertIn('My bots', team)
        self.assertIn('id="bot-template"', team)
        self.assertIn('id="project-lead"', team)
        self.assertIn('Private skills', team)
        # A project's own page and the one for every project offer the same form.
        self.assertEqual(team.count('${newBotHtml()}'), 2)
        self.assertNotIn('Each skill has one owner', team)

    def test_picture_picker_saves_only_the_picture_and_marks_the_selection(self):
        self.assertIn('function botPicturePicker(', APP_JS)
        picker = APP_JS.split('function botPicturePicker(', 1)[1].split('\n}\n', 1)[0]
        script = '''const esc=String, botAvatar=()=>"", botPicUrl=String;
        function botPicturePicker(''' + picker + '''}
        console.log(JSON.stringify(['','amber'].map(avatar=>botPicturePicker({avatar},['amber','jade']))));'''
        original, selected = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        for html, value in ((original, ''), (selected, 'amber')):
            self.assertEqual(html.count('aria-pressed="true"'), 1)
            self.assertIn(f'data-pic="{value}" aria-pressed="true"', html)
            self.assertNotIn('data-f="avatar"', html)
        self.assertIn('fields: { avatar: btn.dataset.pic }', APP_JS)

    def test_chain_save_keeps_the_engine_select_mounted(self):
        chain = APP_JS.split('const wireChain =', 1)[1].split('const wirePeople =', 1)[0]
        script = '''
        const hops = {value:'3'}, cost = {value:''}, ws = 'demo', toast = () => {};
        const $ = id => id.endsWith('hops') ? hops : cost;
        let chainLim = {}, engine = 'old', finish;
        const draw = () => { engine = 'old'; };
        const jpost = () => new Promise(resolve => { finish = resolve; });
        const wireChain = ''' + chain + '''
        wireChain(); const saved = hops.onchange(); engine = 'new';
        finish({hops:3}); saved.then(() => console.log(engine));'''
        self.assertEqual(subprocess.check_output(['node', '-e', script], text=True).strip(), 'new')

    def test_profile_refresh_keeps_only_unsaved_fields(self):
        team = APP_JS.split('async function renderTeam(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('reloadProfile(true)', team)
        helpers = team[team.index('const profileChanges ='):team.index('const wireBotEdit =')]
        script = '''
        const ws = 'demo', stillOn = () => true, toast = message => { throw Error(message); };
        let eng, roster, warnings;
        const api = async url => url === '/api/engines' ? {fresh:true} : {bots:[]};
        const field = (f,value) => ({dataset:{f,init:JSON.stringify(value)},value});
        let fields = [field('title','old'),field('body','unchanged')];
        fields[0].value = 'draft';
        const list = {isConnected:true,querySelectorAll:()=>fields};
        const draw = () => { fields = [field('title','new'),field('body','updated')]; };
        ''' + helpers + '''
        reloadProfile(true).then(()=>console.log(JSON.stringify([eng.fresh,...fields.map(f=>f.value)])));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         [True, 'draft', 'updated'])

    def test_profile_refresh_preserves_instructions_saved_while_loading(self):
        team = APP_JS.split('async function renderTeam(){', 1)[1].split('\n}\n', 1)[0]
        helpers = team[team.index('const profileChanges ='):team.index('const wireBotEdit =')]
        script = '''
        async function refresh(keepDrafts) {
          const ws = 'demo', stillOn = () => true, toast = message => { throw Error(message); };
          const list = {isConnected:true, querySelectorAll:()=>[]};
          const setup = text => ({instructions:{'demo/cmo':text}});
          let eng = setup('old'), roster, warnings, finish, shown;
          const api = url => url === '/api/engines' ? setup('stale') : new Promise(resolve => { finish = resolve; });
          const draw = () => { shown = eng.instructions['demo/cmo']; };
          ''' + helpers + '''
          const pending = reloadProfile(keepDrafts);
          eng = setup('saved');
          finish({bots:[]});
          await pending;
          return shown;
        }
        Promise.all([refresh(true), refresh(false)]).then(values => console.log(JSON.stringify(values)));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         ['saved', 'saved'])

    def test_leaving_settings_keeps_unsaved_text(self):
        route = APP_JS.split('function parseRoute(', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('selectedSettingsProject = null', route)
        self.assertNotIn('Drafts.clear()', route)

    def test_switched_off_bots_open_their_page(self):
        row = APP_JS.split('const offRow = b =>', 1)[1].split('</div>`;', 1)[0]
        self.assertIn('projectSettings(ws, "team", b.id)', row)

    def test_memory_inputs_have_names(self):
        form = APP_JS.split('<form class="mem-add">', 1)[1].split('</form>', 1)[0]
        self.assertIn('<input name="text" aria-label=', form)

    def test_account_assignment_has_one_home(self):
        # Permissions are written in one place; the Apps page and a bot's page share it.
        self.assertEqual(APP_JS.count('"/api/integrations/access"'), 1)
        self.assertNotIn('/api/integrations/grants', APP_JS)
        self.assertNotIn('/api/integrations/accounts"', APP_JS)
        for screen in ('async function renderApps(', 'async function renderTeam('):
            self.assertIn('useRowHtml(', APP_JS.split(screen, 1)[1].split('\n}\n', 1)[0])

    def test_every_page_is_found_by_the_words_people_use(self):
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('function settingsTop(')]
        find = APP_JS[APP_JS.index('function settingsFind('):APP_JS.index('document.addEventListener("input", e => {\n  if (e.target.id !== "settings-find")')]
        want = {"timezone": "general", "dark": "general", "theme": "general", "about me": "general", "claude": "engines",
                "api key": "engines", "openai": "engines", "budget": "spending", "limit": "spending", "cap": "spending",
                "password": "browser", "proxy": "browser", "gmail": "apps", "composio": "apps", "permission": "apps",
                "email": "apps", "delete project": "projects/hq/overview", "duplicate": "bots", "server": "access",
                "data folder": "access", "update": "access", "turn off bot": "bots", "switch off bot": "bots",
                "loops expire": "automation", "new bot": "projects/hq/add", "create project": "new-project", "integrations": "apps", "terminal": "engines"}
        script = '''const _WS = 'hq', _WORKSPACES = [{id:'hq',name:'HQ'}], wsById = id => _WORKSPACES.find(w => w.id === id);
        const _BOTS = [{id:'cmo', name:'Head of Marketing', handle:'cmo'}];
        ''' + helpers + find + '''
        console.log(JSON.stringify(''' + json.dumps(list(want)) + '''.map(q => settingsFind(q).map(r => r[1].replace('#/settings/','')))));'''
        got = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        for (words, page), found in zip(want.items(), got):
            self.assertIn(page, found, words)

    def test_enter_opens_the_first_result(self):
        self.assertIn('if (e.key === "Enter" && e.target.id === "settings-find")', APP_JS)

    def test_destructive_buttons_ask_twice(self):
        fn = APP_JS.split('function twoClicks(', 1)[1].split('\n}\n', 1)[0]
        script = '''let ran = 0, later; const setTimeout = f => { later = f; return 1; }, clearTimeout = () => {};
        const classes = new Set(), b = {textContent:'Remove', dataset:{}, isConnected:true,
          classList:{add:c=>classes.add(c), remove:c=>classes.delete(c)}};
        function twoClicks(''' + fn + '''}
        twoClicks(b, 'Click again to remove', () => ran++);
        const seen = [];
        b.onclick(); seen.push([ran, b.textContent]); later(); seen.push([ran, b.textContent]);
        b.onclick(); b.onclick(); seen.push([ran, b.textContent]);
        console.log(JSON.stringify(seen));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         [[0, 'Click again to remove'], [0, 'Remove'], [1, 'Remove']])
        for what in ('data-mem-del', 'data-key="remove"', 'data-unlink', 'data-remove', 'data-remove-acp', 'data-site-rm',
                     'data-job-rm', 'data-disconnect', 'data-person-rm'):
            attr = what.split('=')[0]
            wired = [l for l in APP_JS.splitlines() if attr in l and 'twoClicks(' in l]
            self.assertTrue(wired, what)

    def test_unsaved_text_survives_leaving_a_page(self):
        fn = APP_JS.split('function keepDraft(', 1)[1].split('\n}\n', 1)[0]
        script = '''const formDrafts = new Map();
        function keepDraft(''' + fn + '''}
        const form = () => { const f = {name:'about', value:'old'}; let on;
          return {f, type: v => { f.value = v; on(); }, querySelectorAll: () => [f], addEventListener: (_, h) => { on = h; }}; };
        const a = form(), note = {textContent:''}; keepDraft('k', a, note); a.type('new');
        const b = form(), note2 = {textContent:''}; const saved = keepDraft('k', b, note2);
        const seen = [note.textContent, b.f.value, note2.textContent]; saved();
        const c = form(); keepDraft('k', c, note2);
        console.log(JSON.stringify([...seen, c.f.value, note2.textContent]));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         ['Unsaved changes', 'new', 'Unsaved changes', 'old', ''])
        for key in ('keepDraft("about"', 'keepDraft(`project:${slug}`'):   # a new bot's draft: test_hq_audit_ui
            self.assertIn(key, APP_JS)

    def test_loops_page_names_the_mode_new_loops_start_in(self):
        loops = APP_JS.split('async function renderLoops(', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('/api/settings/general', loops)
        self.assertNotIn('starts in ${esc(JOB_MODES.report)}', loops)

    def test_settings_speaks_of_projects(self):
        # One word for one thing: the screens said project and workspace for the same choice.
        for name in ('renderTeam', 'renderApps', 'renderGeneral', 'renderEngines', 'renderBrowserSettings'):
            body = APP_JS.split(f'async function {name}(', 1)[1].split('\n}\n', 1)[0]
            body = re.sub(r'//.*', '', body)
            self.assertEqual(re.findall(r'>[^<>{}`]*\b[Ww]orkspaces?\b[^<>{}`]*<', body), [], name)


class UpdateCard(unittest.TestCase):
    def test_bots_and_apps_mount_the_notice(self):
        render = APP_JS.split('function renderSettings(tab){', 1)[1].split('\n}\n', 1)[0]
        script = '''let count = 0;
        const settingsPage = tab => ({section:tab, group:tab});
        const renderTeam = () => {}, renderApps = () => {}, mountUpdateCard = () => count++;
        function renderSettings(tab){''' + render + '''}
        renderSettings('apps'); renderSettings('bots'); console.log(count);'''
        self.assertEqual(subprocess.check_output(['node', '-e', script], text=True).strip(), '2')

    def test_settings_has_the_update_card_hook(self):
        self.assertIn("/api/update", APP_JS)
        for text in ("is available (you have", "What's new", "Updating. Leo Bot restarts in a moment.", "Data folder: "):
            self.assertIn(text, APP_JS)
        self.assertIn("/healthz", APP_JS)
        self.assertIn("ws-update-dot", APP_JS)
        self.assertIn(".ws-update-dot", APP_CSS)

    def test_card_is_owner_only_and_has_no_em_dash(self):
        block = APP_JS.split("// ── Update notice", 1)[1].split("// ── end update notice", 1)[0]
        self.assertNotIn("—", block)
        self.assertIn("isPerson()", block)
        self.assertNotIn("—", APP_CSS.split("/* update notice */", 1)[1].split("/* end update notice */", 1)[0])

    def test_card_slot_is_not_inside_a_re_rendered_container(self):
        self.assertIn('<div class="scroll eng-page"><div id="access"></div></div>', APP_JS)
        self.assertNotIn('class="scroll eng-page" id="access"', APP_JS)

    def test_watch_uses_boot_id_one_timer_and_installed_flag(self):
        block = APP_JS.split("// ── Update notice", 1)[1].split("// ── end update notice", 1)[0]
        self.assertIn("h.boot", block)
        self.assertIn("clearInterval(_UPD_TIMER)", block)
        self.assertIn("d.installed", block)


if __name__ == "__main__":
    unittest.main()
