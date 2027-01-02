"""Connected apps UI: pure helpers (run in node) and the guards around app action cards."""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_JS = (ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")


def _fn(name):
    m = re.search(rf"^(?:async )?function {name}\(.*?\n}}\n", APP_JS, re.S | re.M)
    assert m, f"{name} missing from app.js"
    return m.group(0)


def _run(names, expr, prelude=""):
    script = prelude + "\n".join(_fn(n) for n in names) + f"\nprocess.stdout.write(JSON.stringify({expr}));"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


class Helpers(unittest.TestCase):
    def test_held_rows_and_what_edit_changes(self):
        self.assertEqual(_run(["isHeld"], '[isHeld({kind:"app_action"}), isHeld({kind:"job"}), isHeld({summary:"x"}), isHeld(null)]'),
                         [True, True, False, False])
        self.assertEqual(_run(["heldEditable"],
                              '[heldEditable({kind:"job", job:{fields:{cap:1}}}), heldEditable({kind:"app_action", action:{arguments:{to:"a"}}}), heldEditable({kind:"job"})]'),
                         [{"key": "fields", "values": {"cap": 1}}, {"key": "arguments", "values": {"to": "a"}},
                          {"key": "fields", "values": {}}])

    def test_lesson_card_is_held_and_has_no_edit(self):
        self.assertTrue(_run(["isHeld"], 'isHeld({kind:"lesson"})'))
        html = _run(["appCardHtml"], 'appCardHtml({kind:"lesson", preview:{title:"Note for @cmo?", fields:[]}}, 1)',
                    prelude=APP_JS.splitlines()[2] + "\n")
        self.assertIn("Nothing changes until you approve.", html)
        self.assertNotIn('data-app="edit"', html)

    def test_job_meta_line(self):
        out = _run(["jobMetaText"],
                   '[jobMetaText({bot:"cmo", skill:"positioning", schedule:"daily 09:00", enabled:false}, "Acme", 100),'
                   ' jobMetaText({bot:"cmo", skill:"positioning", schedule:"every 6h", enabled:true, next_due:50,'
                   ' last_run:40, last_status:"waiting", cap:1.5}, "Acme", 100)]')
        self.assertEqual(out[0], "Acme · @cmo /positioning · daily 09:00 · no cap · off · not run yet")
        self.assertTrue(out[1].startswith("Acme · @cmo /positioning · every 6h · $1.5 per 24h · runs at the next check · last "), out[1])
        self.assertTrue(out[1].endswith(": waiting"), out[1])

    def test_update_waits_for_the_new_login_before_reloading(self):
        # After an update the old login is dead: no reload while the server refuses this page.
        prelude = """
            let _UPD_TIMER = 1, _BOOT0 = "old", tick, now = 1000, ok = false, reloads = 0;
            const title = { textContent: "" };
            const card = { querySelector: () => title };
            const document = { querySelector: () => card }, location = { reload: () => reloads++ };
            const setInterval = fn => { tick = fn; return 1; }, clearInterval = () => {};
            Date.now = () => now;
            const fetch = async u => u === "/healthz" ? { json: async () => ({ version: "1", boot: "new" }) } : { ok };
        """
        run = """await (async () => {
            watchUpdate({ current: "1" }); await tick(); const refused = reloads;
            ok = true; await tick(); const inside = reloads;
            ok = false; watchUpdate({ current: "1" }); await tick(); now += 16000; await tick();
            return [refused, title.textContent, inside, reloads]; })()"""
        script = prelude + _fn("watchUpdate") + f"(async () => process.stdout.write(JSON.stringify({run})))();"
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), [0, "Updated. Signing you back in.", 1, 2])

    def test_level_label(self):
        self.assertEqual(_run(["levelLabel"], '[levelLabel("off"), levelLabel("read"), levelLabel("write"), levelLabel("act")]'),
                         ["Off", "Only reads", "Asks before sending", "Sends on its own"])

    def test_batch_card_offers_approve_all(self):
        self.assertEqual(_run(["batchSize", "appCardHtml"],
                              '[batchSize({batch:"b1"}, [{batch:"b1",status:"pending"},{batch:"b1",status:"pending"},{batch:"b2"}]),'
                              ' batchSize({}, [{}]), /Approve all 2/.test(appCardHtml({batch:"b1", preview:{title:"Send", fields:[]}}, 2)),'
                              ' /Approve all/.test(appCardHtml({preview:{title:"Send", fields:[]}}, 1))]',
                              prelude=APP_JS.splitlines()[2] + "\n"),  # const esc
                         [2, 1, True, False])

    def test_app_status_label(self):
        self.assertEqual(_run(["appStatusLabel"],
                              '[appStatusLabel({auth:"managed"}, true), appStatusLabel({auth:"managed"}, false),'
                              ' appStatusLabel({auth:"own_app"}, false), appStatusLabel({auth:"api_key"}, false)]'),
                         ["Connected", "Connect", "Needs setup", "Connect"])
        self.assertEqual(_run(["appStatusLabel"], '[appStatusLabel({}, 1), appStatusLabel({}, 3), appStatusLabel({}, 0)]'),
                         ["Connected", "3 accounts", "Connect"])

    def test_app_logo_is_local_with_letter_fallback(self):
        esc = "function esc(s){return String(s).replace(/[&<>\"']/g, c => '&#' + c.charCodeAt(0) + ';')}\n"
        script = esc + _fn("appLogoHtml") + (
            '\nprocess.stdout.write(JSON.stringify([appLogoHtml("gmail", {name:"Gmail", logo:"https://x.example/g.png"}),'
            ' appLogoHtml("slack", {name:"Slack"}), appLogoHtml("a b", {name:"<i>", logo:"y"})]));')
        with_logo, letter_only, odd = json.loads(subprocess.run(["node", "-e", script], capture_output=True,
                                                                text=True, check=True).stdout)
        self.assertIn('src="/api/integrations/logo/gmail"', with_logo)
        self.assertNotIn("x.example", with_logo)  # never the outside URL
        self.assertIn(">G<img", with_logo)
        self.assertNotIn("<img", letter_only)
        self.assertIn("/api/integrations/logo/a%20b", odd)
        self.assertNotIn("<i>", odd)

    VIEW = """const esc = String, icon = () => "", wsById = id => ({acme:{name:"Acme"}})[id], botById = () => null;
        const projectSettings = (w, s, b) => `#/${w}/${s}/${b}`, appLogoHtml = () => "";
        const d = {accounts:[{id:"ca_1", toolkit:"gmail", label:"work"}, {id:"ca_2", toolkit:"gmail", label:"home"}],
          apps_meta:{gmail:{name:"Gmail"}}, access:{acme:{cos:{ca_1:"write", gone:"act"}, cmo:{ca_2:"read"}}},
          workspaces:[{id:"acme", name:"Acme", bots:[{id:"cos", name:"Chief"}, {id:"social", name:"Social"}]},
                      {id:"demo", name:"Demo", bots:[]}]};
        const APP_LEVELS = ["read", "write", "act"];
"""
    FNS = ["levelLabel", "appUses", "appBotName", "levelOptions", "useRowHtml", "useAddHtml"]

    def test_an_account_says_who_may_use_it(self):
        out = _run(self.FNS, '[appUses(d, {account:"ca_1"}).map(u => [u.ws, u.bot, u.scope]), appUses(d, {ws:"acme", bot:"cmo"}).length,'
                             ' appUses(d).length, useRowHtml(d, appUses(d, {account:"ca_1"})[0], "account"),'
                             ' useRowHtml(d, appUses(d, {bot:"cmo"})[0], "account"), useRowHtml(d, appUses(d, {bot:"cmo"})[0], "bot")]',
                   prelude=self.VIEW)
        self.assertEqual(out[:3], [[["acme", "cos", "write"]], 1, 2])  # an account that is gone is not shown
        self.assertIn("Acme · Chief", out[3])
        self.assertIn('value="write" selected>Asks before sending', out[3])
        self.assertNotIn("off there", out[3])
        self.assertIn("off there", out[4])  # its bot is switched off in that project
        self.assertIn("Gmail · home", out[5])

    def test_let_a_bot_use_an_account_offers_only_what_is_new(self):
        acct, full, off = _run(self.FNS, '[useAddHtml(d, {account:"ca_1"}), useAddHtml({...d, workspaces:[]}, {account:"ca_1"}),'
                                         ' useRowHtml(d, {ws:"acme", bot:"cos", account:"ca_2", scope:"", a:{id:"ca_2", toolkit:"gmail"}}, "bot")]',
                               prelude=self.VIEW + 'const settingsWorkspace = () => "acme";')
        self.assertIn('<option value="social"', acct)
        self.assertNotIn('<option value="cos"', acct)  # already uses it
        self.assertNotIn('value="demo"', acct)  # no bot to pick there
        self.assertIn('value="write" selected', acct)  # the safe level comes first
        self.assertEqual(full, "")
        # On a bot's page an account it may not use is a line too, at Off: no level is picked.
        self.assertIn('<option value="">Off</option>', off)
        self.assertNotIn("selected", off)


class Guards(unittest.TestCase):
    def test_send_cleanup_skips_app_actions(self):
        # Any reply answers a chat approval bar; an app action card stays until clicked.
        self.assertIn('stream.querySelectorAll(".approval-bar:not(.app-card)").forEach(el => el.remove());', APP_JS)
        self.assertNotIn('stream.querySelectorAll(".approval-bar").forEach(el => el.remove());', APP_JS)

    def test_dismiss_skips_app_actions(self):
        body = _fn("renderApprovals")
        self.assertIn("isHeld", body)
        self.assertIn("/api/approvals/dismiss", body)
        card = _fn("wireAppCard")
        self.assertIn('answer("reject")', card)
        self.assertIn("/api/approvals/${encodeURIComponent(a.id)}/${verb}", card)

    def test_settings_gear(self):
        self.assertIn('id="ws-settings"', APP_JS)


if __name__ == "__main__":
    unittest.main()
