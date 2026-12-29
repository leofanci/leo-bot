"""Owner endpoints to create, edit, reset, duplicate and delete bots, and the change history."""
import io
import json
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import dashboard.server as server

PORT = 8765
LOCAL = f"127.0.0.1:{PORT}"
ORIGIN = f"http://{LOCAL}"
PROJECTS = [{"slug": "acme", "name": "Acme", "kind": "venture"},
            {"slug": "demo", "name": "Demo", "kind": "venture"}]


def request(method, path, body=None, *, owner=True, member=None):
    h = server.Handler.__new__(server.Handler)
    out = {}
    h.wfile = io.BytesIO()
    h.send_response = lambda code, *a: out.setdefault("code", code)
    h.send_header = lambda *a: None
    h.end_headers = lambda: None
    h.log_message = lambda *a: None
    raw = b"" if body is None else json.dumps(body).encode()
    msg = Message()
    msg["Host"] = LOCAL
    if raw:
        msg["Content-Type"] = "application/json"
    msg["Content-Length"] = str(len(raw))
    if owner:
        msg["Cookie"] = f"{server.AUTH_COOKIE}={server.AUTH_TOKEN}"
    if member:
        msg["Cookie"] = f"{server.MEMBER_COOKIE}={member}"
    msg["Origin"] = ORIGIN
    h.headers, h.rfile, h.path = msg, io.BytesIO(raw), path
    h.client_address = ("127.0.0.1", 50000)
    h.server = SimpleNamespace(server_address=("127.0.0.1", PORT))
    getattr(h, "do_" + method)()
    payload = h.wfile.getvalue()
    return out.get("code"), (json.loads(payload) if payload else None)


class Api(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "chats").mkdir()
        for slug in ("acme", "demo"):
            (self.root / "projects" / slug).mkdir(parents=True)
        for p in (mock.patch.object(server, "ROOT", self.root),
                  mock.patch.object(server.chat_store, "CHATS_DIR", self.root / "chats"),
                  mock.patch.object(server.db, "db_exists", return_value=True),
                  mock.patch.object(server.db, "tree", return_value=PROJECTS)):
            p.start()
            self.addCleanup(p.stop)

    def bots(self, ws):
        code, body = request("GET", f"/api/bots?ws={ws}")
        self.assertEqual(code, 200)
        return {b["id"]: b for b in body["bots"]}

    def new(self, bot_id="data-analyst", **kw):
        body = {"ws": "acme", "id": bot_id, "name": "Data Analyst", "body": "Runs the numbers."}
        body.update(kw)
        return request("POST", "/api/bots/new", body)

    def test_new_bot_switched_on_only_here(self):
        code, body = self.new()
        self.assertEqual(code, 200, body)
        self.assertTrue(self.bots("acme")["data-analyst"]["active"])
        self.assertFalse(self.bots("demo")["data-analyst"]["active"])
        self.assertTrue(self.bots("acme")["data-analyst"]["custom"])

    def test_new_bot_refusal_is_400_with_the_problem(self):
        code, body = self.new("cos")
        self.assertEqual(code, 400)
        self.assertTrue(body["error"])

    def test_edit_skill_preserves_existing_workflows(self):
        wf = self.root / "team" / "workflows"
        wf.mkdir(parents=True)
        (wf / "launch-x.md").write_text(
            "---\nname: launch-x\nkind: workflow\n---\n\n## Steps\n"
            "1. skill: market-sizing | bot: research | output: size | gate: no\n")
        self.new()
        code, body = request("POST", "/api/bots/data-analyst/edit",
                             {"ws": "acme", "fields": {"skills": ["market-sizing"]}})
        self.assertEqual(code, 200, body)
        self.assertIn("market-sizing", self.bots("acme")["research"]["effective_skills"])
        self.assertIn("market-sizing", self.bots("acme")["data-analyst"]["skills"])

    def test_project_lead_is_local_and_owner_only(self):
        self.new()
        path = "/api/bots/data-analyst/lead"
        self.assertNotEqual(request("POST", path, {"ws": "acme"}, owner=False)[0], 200)
        for ws in ("hq", "demo", "missing"):
            self.assertEqual(request("POST", path, {"ws": ws})[0], 400)
        self.assertEqual(request("POST", path, {"ws": "acme"})[0], 200)
        self.assertTrue(self.bots("acme")["data-analyst"]["lead"])
        self.assertTrue(self.bots("demo")["cos"]["lead"])
        self.assertEqual(self.bots("hq")["cos"]["name"], "Leo")
        self.assertEqual(request("POST", "/api/bots/cos/active", {"ws": "acme", "active": False})[0], 200)
        self.assertFalse(self.bots("acme")["cos"]["active"])
        self.assertEqual(request("GET", "/api/rooms?ws=acme")[1]["rooms"][0]["lead"], "data-analyst")
        self.assertEqual(request("POST", "/api/bots/data-analyst/active", {"ws": "acme", "active": False})[0], 400)
        self.assertEqual(request("POST", "/api/bots/data-analyst/delete", {"ws": "acme"})[0], 200)
        self.assertTrue(self.bots("acme")["cos"]["active"])
        self.assertTrue(self.bots("acme")["cos"]["lead"])

    def test_invited_person_refused(self):
        for method, path in (("POST", "/api/bots/new"), ("POST", "/api/bots/cmo/edit"),
                             ("POST", "/api/bots/cmo/reset"), ("POST", "/api/bots/cmo/delete"),
                             ("POST", "/api/bots/cmo/duplicate"), ("GET", "/api/bots/history")):
            code, _ = request(method, path, {"ws": "acme"} if method == "POST" else None, owner=False)
            self.assertEqual(code, 403, path)

    def test_reset_and_delete_rules(self):
        self.assertEqual(request("POST", "/api/bots/cmo/edit", {"ws": "acme", "fields": {"title": "Boss"}})[0], 200)
        self.assertTrue(self.bots("acme")["cmo"]["edited"])
        self.assertEqual(request("POST", "/api/bots/cmo/reset", {"ws": "acme"})[0], 200)
        self.assertFalse(self.bots("acme")["cmo"]["edited"])
        code, body = request("POST", "/api/bots/cmo/delete", {"ws": "acme"})  # shipped: refused
        self.assertEqual(code, 400, body)
        code, body = request("POST", "/api/bots/data-analyst/reset", {"ws": "acme"})  # custom: refused
        self.assertEqual(code, 400, body)
        self.new()
        self.assertEqual(request("POST", "/api/bots/data-analyst/delete", {"ws": "acme"})[0], 200)
        self.assertNotIn("data-analyst", self.bots("acme"))

    def test_duplicate_and_warnings_rows(self):
        code, body = request("POST", "/api/bots/cmo/duplicate", {"ws": "acme", "new_id": "cmo-two"})
        self.assertEqual(code, 200, body)
        rows = self.bots("acme")
        self.assertTrue(rows["cmo-two"]["custom"])
        self.assertTrue(rows["cmo-two"]["active"])
        code, body = request("GET", "/api/bots?ws=acme")
        self.assertEqual(body["warnings"], [])
        self.assertIn("body", body["bots"][0])

    def test_history_endpoint(self):
        self.new()
        request("POST", "/api/bots/data-analyst/edit", {"ws": "acme", "fields": {"title": "Numbers"}})
        request("POST", "/api/bots/cmo/edit", {"ws": "acme", "fields": {"title": "Boss"}})
        code, body = request("GET", "/api/bots/history?bot=data-analyst")
        self.assertEqual(code, 200)
        self.assertEqual(len(body["history"]), 2)
        self.assertTrue(all(r["card"] == "owner" for r in body["history"]))
        code, body = request("GET", "/api/bots/history")
        self.assertEqual(len(body["history"]), 3)

    def test_edit_with_shipped_values_leaves_no_overlay(self):
        row = self.bots("acme")["cmo"]
        fields = {k: row[k] for k in ("name", "icon", "title", "body", "reports_to", "skills", "default_skill")}
        fields["skills"] = list(reversed(fields["skills"]))
        code, body = request("POST", "/api/bots/cmo/edit", {"ws": "acme", "fields": fields})
        self.assertEqual(code, 200, body)
        self.assertFalse((self.root / "team" / "bots" / "cmo.md").exists())
        self.assertFalse(self.bots("acme")["cmo"]["edited"])

    def test_edit_mixed_keeps_only_real_difference(self):
        row = self.bots("acme")["cmo"]
        request("POST", "/api/bots/cmo/edit", {"ws": "acme", "fields": {"name": row["name"], "title": "Boss"}})
        text = (self.root / "team" / "bots" / "cmo.md").read_text()
        self.assertIn("title: Boss", text)
        self.assertNotIn("name:", text)

    def test_custom_bot_full_form_save_keeps_all_fields(self):
        self.new(title="Numbers", icon="X")
        row = self.bots("acme")["data-analyst"]
        fields = {k: row[k] for k in ("name", "icon", "title", "body", "reports_to", "skills")}
        self.assertEqual(request("POST", "/api/bots/data-analyst/edit", {"ws": "acme", "fields": fields})[0], 200)
        text = (self.root / "team" / "bots" / "data-analyst.md").read_text()
        for want in ("name: Data Analyst", "title: Numbers", "icon: X", "reports_to:", "Runs the numbers."):
            self.assertIn(want, text)

    def test_edited_shipped_bot_resending_overlay_name_keeps_it(self):
        request("POST", "/api/bots/cmo/edit", {"ws": "acme", "fields": {"name": "Brand Lead"}})
        request("POST", "/api/bots/cmo/edit", {"ws": "acme", "fields": {"name": "Brand Lead", "title": "Boss"}})
        self.assertIn("name: Brand Lead", (self.root / "team" / "bots" / "cmo.md").read_text())
        self.assertEqual(self.bots("acme")["cmo"]["name"], "Brand Lead")

    def test_unknown_workspace_is_400(self):
        self.assertEqual(self.new(ws="nope")[0], 400)
        self.assertEqual(request("POST", "/api/bots/cmo/edit", {"ws": "nope", "fields": {"title": "x"}})[0], 400)

    def test_invited_person_rows_omit_body(self):
        from core import people
        self.new(body="Private demo instructions")
        self.new("other-bot", ws="demo", name="Off-project bot")
        people.set_public_url(self.root, "https://mac.tail1.example")
        _, code = people.create_invite(self.root, ws="acme", role="member", by="ceo")
        _, tok = people.join(self.root, code, "Pat")
        code, body = request("GET", "/api/bots?ws=acme", owner=False, member=tok)
        self.assertEqual(code, 200)
        self.assertTrue(body["bots"])
        self.assertTrue(all("body" not in b for b in body["bots"]))
        self.assertNotIn("Private demo instructions", json.dumps(body))
        self.assertNotIn("Off-project bot", json.dumps(body))
        self.assertNotIn("private_skills", json.dumps(body))
        self.assertEqual(request("POST", "/api/bots/data-analyst/lead", {"ws": "acme"},
                                 owner=False, member=tok)[0], 403)
        self.assertNotIn("warnings", body)


if __name__ == "__main__":
    unittest.main()
