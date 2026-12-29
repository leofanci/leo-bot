"""Reporting lines through owner writes and owner/guest team views."""
import json
import re
import subprocess
from pathlib import Path

from tests.test_server_people import Base, PUBLIC, request


APP = (Path(__file__).resolve().parents[1] / "dashboard" / "app.js").read_text()


class Reporting(Base):
    def new(self, bot_id, name, **fields):
        code, out, _ = request("POST", "/api/bots/new", {
            "ws": "acme", "id": bot_id, "name": name, **fields,
        }, owner=True)
        self.assertEqual(code, 200, out)

    def roster(self, ws="acme", **viewer):
        code, out, _ = request("GET", f"/api/bots?ws={ws}", **(viewer or {"owner": True}))
        self.assertEqual(code, 200, out)
        return out["bots"]

    def render(self, roster, bot_id=None, *, person=False, profile=False, focus=False):
        team = APP.split("async function renderTeam(){", 1)[1]
        script = """
const esc = x => String(x ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const findBot = id => roster.find(b => b.id === id);
const opened = new Set(), costs = {bots:{}, days:30}, _SKILLS = [], pictures = [];
const ws = 'acme', projectName = 'Acme', page = focus ? {bot: botId} : {};
const eng = null, integ = {}, brw = null, appsLoading = false, appsFailed = false, restOpen = false;
const appUses = () => [], botCan = () => [], botInstrHtml = () => '', botSetupHtml = () => '';
const botAvatar = () => '', botPicturePicker = () => '', projectSettings = () => '', botSettings = () => '';
const globalBots = false, scopeWs = () => ws, wsById = () => null;
const workspaceOptions = () => '<option value="acme">Acme</option>';
"""
        args = json.dumps([roster, bot_id, person, focus])
        script = f"const [roster, botId, person, focus] = {args};\n" + script
        script += next(line for line in APP.splitlines() if line.startswith("const botDisplayLabel =")) + "\n"
        if bot_id is None:
            script += "  const newBotHtml =" + team.split("  const newBotHtml =", 1)[1].split("  const globalPage =", 1)[0]
            script += "console.log(newBotHtml());"
        elif profile:
            script += "  const botEditHtml =" + team.split("  const botEditHtml =", 1)[1].split("  const botActions =", 1)[0]
            script += "console.log(botEditHtml(findBot(botId)));"
        else:
            draw = team.split("  const draw =", 1)[1]
            script += "  const bossOf =" + team.split("  const bossOf =", 1)[1].split("  // What the bot can do here", 1)[0]
            script += "  const metaOf =" + draw.split("  const metaOf =", 1)[1].split("  const offRow =", 1)[0]
            script += "console.log((focus ? onPage : onRow)(findBot(botId)));"
        return subprocess.check_output(["node", "-e", script], text=True)

    def test_create_form_announces_default_reporting_line(self):
        self.new("demo", "Demo")
        roster = self.roster("hq")
        row = next(row for row in roster if row["id"] == "demo")
        boss = next(b["name"] for b in roster if b["id"] == row["reports_to"])
        form = self.render(roster)
        self.assertRegex(form, rf"(?i)report(?:s|ing) to {re.escape(boss)}\b")

    def test_default_reporting_line_is_selected_in_shared_profile(self):
        self.new("demo", "Demo")
        roster = self.roster("hq")
        boss = next(row for row in roster if row["id"] == "cos")
        row = next(row for row in roster if row["id"] == "demo")
        self.assertEqual(row["reports_to"], boss["id"])
        profile = self.render(roster, "demo", profile=True)
        self.assertIn(f'<option value="cos" selected>{boss["name"]} (@{boss["handle"]})</option>', profile)
        self.assertNotIn('<option value="demo"', profile)

    def test_explicit_owner_reporting_line_is_not_replaced_with_routing_fallback(self):
        self.new("demo", "Demo", reports_to="ceo")
        row = next(row for row in self.roster() if row["id"] == "demo")
        self.assertEqual((row["reports_to"], row["manager"]), ("ceo", "ceo"))

    def test_active_write_does_not_fall_back_to_hq_for_missing_workspace(self):
        self.new("demo", "Demo")
        for fields in ({}, {"ws": "missing"}):
            with self.subTest(fields=fields):
                code, _, _ = request("POST", "/api/bots/demo/active", {"active": True, **fields}, owner=True)
                self.assertEqual(code, 400)
        self.assertFalse(next(b["active"] for b in self.roster("hq") if b["id"] == "demo"))

    def test_project_page_and_a_guests_list_show_the_edited_reporting_line(self):
        self.new("demo", "Demo", reports_to="ceo")
        self.new("profile-a", "Profile A")
        code, out, _ = request("POST", "/api/bots/demo/edit", {
            "ws": "acme", "fields": {"reports_to": "profile-a"},
        }, owner=True)
        self.assertEqual(code, 200, out)
        self.assertIn("Reports to Profile A", self.render(self.roster(), "demo", focus=True))
        _, token = self.join()
        guest = self.roster(member=token, host=PUBLIC)
        self.assertIn("Reports to Profile A", self.render(guest, "demo", person=True))

    def test_guest_labels_owner_without_exposing_hidden_manager(self):
        self.new("profile-a", "Profile A", reports_to="ceo")
        self.new("profile-b", "Profile B", reports_to="profile-a")
        self.new("demo", "Demo", reports_to="profile-b")
        code, out, _ = request("POST", "/api/bots/profile-b/active", {
            "ws": "acme", "active": False,
        }, owner=True)
        self.assertEqual(code, 200, out)
        _, token = self.join()
        roster = self.roster(member=token, host=PUBLIC)
        self.assertNotIn("profile-b", json.dumps(roster))
        self.assertNotIn("Profile B", json.dumps(roster))
        owner_line = self.render(roster, "profile-a", person=True)
        self.assertIn("Reports to Project owner", owner_line)
        self.assertNotIn("Reports to You", owner_line)
        hidden_line = self.render(roster, "demo", person=True)
        self.assertNotIn("Reports to", hidden_line)
        self.assertNotIn("Profile B", hidden_line)

        code, out, _ = request("POST", "/api/bots/profile-b/active", {
            "ws": "acme", "active": True,
        }, owner=True)
        self.assertEqual(code, 200, out)
        roster = self.roster(member=token, host=PUBLIC)
        self.assertIn("Reports to Profile B", self.render(roster, "demo", person=True))
