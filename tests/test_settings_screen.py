"""Settings separates machine, project and bot controls without changing the chat."""
import json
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
    def test_gear_lives_at_the_bottom_of_the_workspace_bar(self):
        bar = APP_JS.split("function renderWsBar(){", 1)[1].split("async function switchWorkspace", 1)[0]
        self.assertIn('id="ws-settings"', bar)
        self.assertNotIn('data-view="settings"', APP_JS)
        self.assertIn(".ws-settings{margin-top:auto", APP_CSS)

    def test_settings_routes_separate_chat_and_project(self):
        self.assertIn('function settingsPage(', APP_JS)
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('function settingsTop(')]
        script = '''const _WS = 'hq', wsById = id => ['hq','demo'].includes(id);
        ''' + helpers + '''
        console.log(JSON.stringify(['general','engines','bots','bots/cmo','projects',
          'projects/demo/team/cmo','projects/demo/folders','automation','spending','projects/acme/team',
          'projects/hq/people','projects/demo/usage/cmo','projects/%xx/team'].map(t=>settingsPage(t))));'''
        pages = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        self.assertEqual([p['group'] for p in pages[:5]], ['general','general','bots','bots','projects'])
        self.assertEqual(pages[3]['bot'], 'cmo')
        self.assertEqual(pages[4]['ws'], 'hq')
        self.assertEqual((pages[5]['ws'], pages[5]['bot']), ('demo','cmo'))
        self.assertEqual(pages[6]['section'], 'folders')
        self.assertEqual([p['group'] for p in pages[7:9]], ['general', 'general'])
        self.assertEqual(pages[9:], [None] * 4)

    def test_shared_profile_keeps_the_selected_project_separate_from_chat(self):
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('function settingsTop(')]
        script = '''const _WS = 'hq', wsById = id => ['hq', 'demo'].includes(id);
        ''' + helpers + '''
        rememberSettingsProject(settingsPage('projects/demo/team/cos'));
        rememberSettingsProject(settingsPage('bots/cos'));
        console.log(JSON.stringify([settingsWorkspace(), settingsPage('projects').ws, _WS]));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)),
                         ['demo', 'demo', 'hq'])

    def test_project_switch_keeps_bot_but_does_not_activate_it(self):
        helpers = APP_JS[APP_JS.index('const GENERAL_TABS ='):APP_JS.index('function settingsTop(')]
        script = '''const _WS = 'hq', wsById = id => ['hq','demo','acme'].includes(id);
        ''' + helpers + '''
        console.log(JSON.stringify(['projects/demo/team/cos','bots/cos','projects/demo/people',
          'projects/demo/folders'].map(t => settingsProjectLink(settingsPage(t), t.endsWith('people') ? 'hq' : 'acme'))));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', script], text=True)), [
            '#/settings/projects/acme/team/cos', '#/settings/projects/acme/team/cos',
            '#/settings/projects/hq/overview', '#/settings/projects/acme/folders'])

    def test_choices_inherit_by_scope_and_do_not_share_text(self):
        setup = APP_JS[APP_JS.index('const ACCESS_LEVELS ='):APP_JS.index('function wireBotSetup(')]
        script = 'const esc = String;\n' + setup + '''
        const d = {workspaces:{demo:'project'}, bots:{'*/cmo':'shared'},
          models:{'*/cmo':'fast','demo/cmo':'strong'},
          instructions:{'*/cmo':'shared text','demo/cmo':'private text'}};
        console.log(JSON.stringify(['*','demo','acme'].map(ws=>botSetupHtml(d,ws,'cmo'))));'''
        shared, project, other = json.loads(subprocess.check_output(['node', '-e', script], text=True))
        self.assertIn('data-instr="*/cmo"', shared)
        self.assertIn('Shared instructions', shared)
        self.assertLess(project.index('data-instr="demo/cmo"'), project.index('data-choice="models"'))
        self.assertIn('Save assignment', project)
        self.assertNotIn('Save assignment', shared)
        self.assertNotIn('private text', shared)
        self.assertIn('data-scope="demo/cmo"', project)
        self.assertIn('shared text', project)
        self.assertIn('private text', project)
        self.assertIn('value="strong" selected', project)
        self.assertIn('Bot default: Always fast', project)
        self.assertIn('Bot default: shared', other)
        self.assertIn('Project default: project', project)
        self.assertNotIn('Project default:', other)
        self.assertNotIn('private text', other)

    def test_old_links_still_land(self):
        self.assertIn("/^\\/(engines|integrations)$/", APP_JS)
        self.assertIn("/^\\/settings\\/folders$/", APP_JS)

    def test_settings_is_not_inside_a_workspace(self):
        crumbs = APP_JS.split("function canvasCrumbs(){", 1)[1].split("\n}", 1)[0]
        self.assertIn('if (/^\\/settings\\b/.test(path)) return [];', crumbs)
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
        self.assertIn("Settings, Access", APP_JS)

    def test_invited_people_stay_out(self):
        self.assertNotIn("settings", APP_JS.split("const PERSON_ROUTE =", 1)[1].split("\n", 1)[0])
        self.assertIn('isPerson() ? "" : `<button class="ws-btn ws-settings"', APP_JS)

    def test_no_message_points_at_a_screen_that_is_gone(self):
        # Engines, Integrations and sharing left HQ for Settings: errors must say where they are now.
        import re
        gone = re.compile(r"HQ, (?:Engines|Integrations|Team|Folders)|HQ · settings")
        base = Path(server.HERE).parent
        files = [*base.joinpath("dashboard").rglob("*.py"), *base.joinpath("dashboard").glob("*.js"),
                 *base.joinpath("dashboard").glob("*.html"), *base.joinpath("dashboard").glob("*.css"),
                 *base.joinpath("core").rglob("*.py"), *base.joinpath("docs").glob("*.md"), base / "README.md"]
        stale = [str(f.relative_to(base)) for f in files if gone.search(f.read_text(errors="replace"))]
        self.assertEqual(stale, [])

    def test_hq_total_says_it_covers_every_workspace(self):
        # HQ's spend adds up all workspaces, so it can exceed what HQ's own bots show.
        self.assertIn('ws === "hq" ? "All workspaces, last" : "Last"', APP_JS)

    def test_hq_bots_do_not_promise_a_workspace_engine(self):
        # HQ has no workspace-level pick: its bots fall back to their every-workspace pick, then
        # your messages. "Same as its workspace" shows only when the workspace has its own pick.
        setup = APP_JS.split("function botSetupHtml(", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('d.workspaces?.[ws] ? `Project default:', setup)
        self.assertIn('if (ws === "hq") return "";', APP_JS.split('function workspaceEngine(', 1)[1].split("\n}", 1)[0])

    def test_global_and_local_settings_have_distinct_targets(self):
        team = APP_JS.split('async function renderTeam(){', 1)[1].split('\n}\n', 1)[0]
        self.assertIn('botSetupHtml(eng, "*", b.id)', team)
        self.assertIn('botSetupHtml(eng, ws, b.id)', team)
        self.assertNotIn('ws: _WS', team)
        self.assertNotIn('_BOTS =', team)
        self.assertIn('toggleMemory(row, row.dataset.bot, ws)', team)
        self.assertIn('projectSettings(g.ws, "team", b.id)', team)
        self.assertNotIn('botSetupHtml(', APP_JS.split('async function renderEngines(', 1)[1].split('\n}\n', 1)[0])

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

    def test_account_assignment_has_one_editor(self):
        screen = APP_JS.split('async function renderIntegrations(', 1)[1].split('\n}\n', 1)[0]
        self.assertEqual(screen.count('data-pick="'), 1)
        self.assertIn('projectSettings(w.id, "integrations")', screen)


class UpdateCard(unittest.TestCase):
    def test_legacy_tabs_still_mount_the_notice(self):
        render = APP_JS.split('function renderSettings(tab){', 1)[1].split('\n}\n', 1)[0]
        script = '''let count = 0;
        const settingsPage = tab => ({section:tab, group:tab==='bots'?'bots':'general'});
        const renderTeam = () => {}, renderIntegrations = () => {}, mountUpdateCard = () => count++;
        function renderSettings(tab){''' + render + '''}
        renderSettings('integrations'); renderSettings('bots'); console.log(count);'''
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
