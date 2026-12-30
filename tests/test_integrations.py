"""Connected apps store: write-only Composio key, per-person sessions, per-bot grants."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import integrations


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_key_write_only(self):
        integrations.set_key("ak_testkey", self.root)
        pub = integrations.public(self.root)
        self.assertTrue(pub["configured"])
        self.assertIsInstance(pub["saved"], float)
        self.assertNotIn("ak_testkey", json.dumps(pub))
        self.assertEqual(integrations.api_key(self.root), "ak_testkey")

    def test_unconfigured(self):
        self.assertEqual(integrations.public(self.root), {"configured": False, "saved": None})
        self.assertIsNone(integrations.api_key(self.root))

    def test_empty_key_rejected(self):
        for bad in ("", "   ", None):
            with self.assertRaises(ValueError):
                integrations.set_key(bad, self.root)

    def test_file_mode_0600(self):
        integrations.set_key("ak_testkey", self.root)
        path = self.root / "team" / "integrations.json"
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")

    def test_person_id_random_and_stable(self):
        a = integrations.person("ceo", self.root)["composio_user_id"]
        self.assertTrue(a.startswith("leobot-"))
        self.assertNotIn("ceo", a)
        self.assertEqual(integrations.person("ceo", self.root)["composio_user_id"], a)

    def test_sessions_are_per_workspace(self):
        integrations.save_session("ceo", "hq", "sess1", "https://mcp.acme.example/x", "{}", self.root)
        integrations.save_session("ceo", "acme", "sess2", "https://mcp.acme.example/y", "{}", self.root)
        self.assertEqual(integrations.session("ceo", "hq", self.root)["session_id"], "sess1")
        self.assertEqual(integrations.session("ceo", "acme", self.root)["session_id"], "sess2")
        integrations.forget_session("ceo", "hq", self.root)
        self.assertEqual(integrations.session("ceo", "hq", self.root), {})
        self.assertEqual(integrations.session("ceo", "acme", self.root)["session_id"], "sess2")

    def know(self, *rows):
        integrations.note_known([{"id": i, "toolkit": tk, "label": i} for i, tk in rows], self.root)

    def let(self, ws, bot, account, scope="write"):
        return integrations.set_access(ws, bot, account, scope, self.root)

    def test_a_new_account_is_open_to_nobody(self):
        self.know(("ca_1", "gmail"))
        self.assertEqual(integrations.accounts_for("hq", self.root), {})
        self.assertEqual(integrations.effective_grant("hq", "cos", self.root), {})

    def test_access_is_per_project_bot_and_account(self):
        self.know(("ca_1", "gmail"), ("ca_2", "gmail"))
        self.let("acme", "cos", "ca_1", "read")
        self.let("acme", "social", "ca_2", "act")
        self.assertEqual(integrations.access("acme", "cos", self.root), {"ca_1": "read"})
        self.assertEqual(integrations.accounts_of("acme", "social", self.root), {"gmail": ["ca_2"]})
        self.assertEqual(integrations.access("hq", "cos", self.root), {})
        self.assertEqual(integrations.access("demo", "cos", self.root), {})
        # The project's session is pinned to what its bots may use, together.
        self.assertEqual(integrations.accounts_for("acme", self.root), {"gmail": ["ca_1", "ca_2"]})

    def test_two_levels_on_two_accounts_of_one_app(self):
        self.know(("ca_1", "gmail"), ("ca_2", "gmail"))
        self.let("acme", "cos", "ca_1", "act")
        self.let("acme", "cos", "ca_2", "read")
        self.assertEqual(integrations.access("acme", "cos", self.root), {"ca_1": "act", "ca_2": "read"})
        self.assertEqual(integrations.effective_grant("acme", "cos", self.root), {"gmail": "act"})  # the widest

    def test_access_is_changed_and_removed(self):
        self.know(("ca_1", "gmail"))
        self.let("acme", "cos", "ca_1", "read")
        self.assertEqual(self.let("acme", "cos", "ca_1", "write"), {"ca_1": "write"})
        self.assertEqual(self.let("acme", "cos", "ca_1", None), {})
        self.assertEqual(integrations.all_access(self.root), {})
        self.assertEqual(self.let("acme", "cos", "ca_1", None), {})  # twice is fine

    def test_set_access_validates(self):
        self.know(("ca_1", "gmail"))
        for account, scope in (("ca_9", "read"), ("../x", "read"), (None, "read"), ("ca_1", "all"), ("ca_1", "")):
            with self.assertRaises(ValueError):
                self.let("acme", "cos", account, scope)
        self.assertEqual(integrations.all_access(self.root), {})

    def test_gone_account_is_not_used(self):
        self.know(("ca_1", "gmail"))
        self.let("acme", "cos", "ca_1")
        self.know()  # revoked in Composio
        self.assertEqual(integrations.accounts_for("acme", self.root), {})
        self.assertEqual(integrations.access("acme", "cos", self.root), {})
        self.know(("ca_1", "gmail"))  # back again: the owner's choice stands
        self.assertEqual(integrations.access("acme", "cos", self.root), {"ca_1": "write"})

    def test_forget_account_everywhere(self):
        self.know(("ca_1", "gmail"), ("ca_2", "gmail"))
        self.let("acme", "cos", "ca_1")
        self.let("hq", "cos", "ca_2")
        integrations.forget_account("ca_1", self.root)
        self.assertNotIn("ca_1", integrations.known(self.root))
        self.assertEqual(integrations.all_access(self.root), {"hq": {"cos": {"ca_2": "write"}}})

    def test_forget_workspace(self):
        self.know(("ca_1", "gmail"))
        self.let("acme", "cos", "ca_1")
        self.let("hq", "cos", "ca_1")
        integrations.save_session("ceo", "acme", "s1", "https://mcp.acme.example/x", "{}", self.root)
        integrations.forget_workspace("acme", self.root)
        self.assertEqual(integrations.access("acme", "cos", self.root), {})
        self.assertEqual(integrations.session("ceo", "acme", self.root), {})
        integrations.forget_workspace("hq", self.root)  # HQ is never forgotten
        self.assertEqual(integrations.accounts_for("hq", self.root), {"gmail": ["ca_1"]})

    def test_account_cap_counts_the_whole_project(self):
        ids = [f"ca_{i}" for i in range(integrations.MAX_ACCOUNTS + 1)]
        self.know(*((i, "gmail") for i in ids))
        for n, i in enumerate(ids[:-1]):
            self.let("acme", ("cos", "social")[n % 2], i)
        with self.assertRaises(ValueError):
            self.let("acme", "cos", ids[-1])
        self.let("acme", "social", ids[0])  # already used in this project: not one more

    # -- files written before access was per account ------------------------------------------ #

    def old(self, **data):
        (self.root / "team").mkdir(parents=True, exist_ok=True)
        (self.root / "team" / "integrations.json").write_text(json.dumps(data))

    KNOWN = {"ca_1": {"toolkit": "gmail", "label": "a"}, "ca_2": {"toolkit": "gmail", "label": "b"},
             "ca_i": {"toolkit": "instagram", "label": "c"}}

    def test_old_picks_and_grants_keep_the_same_access(self):
        self.old(known=self.KNOWN, seen=["ca_1"],
                 accounts={"hq": {"gmail": ["ca_1", "ca_2"]}, "acme": {"instagram": ["ca_i"]}},
                 grants={"acme": {"social": {"instagram": "write", "gmail": "read"}}})
        # HQ's Chief of Staff had Gmail without a stored grant.
        self.assertEqual(integrations.access("hq", "cos", self.root), {"ca_1": "write", "ca_2": "write"})
        self.assertEqual(integrations.access("acme", "social", self.root), {"ca_i": "write"})
        self.assertEqual(integrations.access("acme", "cos", self.root), {})
        self.know(("ca_1", "gmail"), ("ca_2", "gmail"), ("ca_i", "instagram"))  # the first write keeps it
        data = integrations.load(self.root)
        self.assertEqual(data["access"], {"hq": {"cos": {"ca_1": "write", "ca_2": "write"}},
                                          "acme": {"social": {"ca_i": "write"}}})
        self.assertFalse({"accounts", "grants", "seen"} & set(data))

    def test_old_switched_off_apps_stay_off(self):
        self.old(known=self.KNOWN, accounts={"hq": {"gmail": ["ca_1"]}}, grants={"hq": {"cos": {}}})
        self.assertEqual(integrations.access("hq", "cos", self.root), {})

    def test_removed_access_never_comes_back(self):
        self.old(known=self.KNOWN, accounts={"hq": {"gmail": ["ca_1"]}}, grants={})
        self.let("hq", "cos", "ca_1", None)
        self.assertEqual(integrations.access("hq", "cos", self.root), {})

    def test_a_broken_file_gives_nobody_access(self):
        for access in ("x", {"acme": "x"}, {"acme": {"cos": "x"}}, {"acme": {"cos": {"ca_1": "all"}}}):
            self.old(known=self.KNOWN, access=access)
            self.assertEqual(integrations.access("acme", "cos", self.root), {})
            self.assertEqual(integrations.accounts_for("acme", self.root), {})

    def test_remove_key_drops_sessions_keeps_access(self):
        integrations.set_key("ak_testkey", self.root)
        integrations.save_session("ceo", "hq", "sess1", "https://mcp.acme.example/x", "{}", self.root)
        self.know(("ca_i", "instagram"))
        self.let("acme", "social", "ca_i", "read")
        integrations.remove_key(self.root)
        self.assertIsNone(integrations.api_key(self.root))
        self.assertNotIn("sessions", integrations.person("ceo", self.root))
        self.assertEqual(integrations.access("acme", "social", self.root), {"ca_i": "read"})


if __name__ == "__main__":
    unittest.main()


class LostAccounts(unittest.TestCase):
    """A lost login keeps its access rows until the owner reconnects it, then they move."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        integrations.note_known([{"id": "ca_old", "toolkit": "instagram", "label": "acme"},
                                 {"id": "ca_g1", "toolkit": "gmail", "label": "work"}], self.root)
        integrations.set_access("acme", "social", "ca_old", "act", self.root)
        integrations.set_access("acme", "research", "ca_old", "read", self.root)
        integrations.set_send_cap("ca_old", 7, self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lost_is_never_usable(self):
        self.assertTrue(integrations.mark_lost("ca_old", "status 401", self.root))
        self.assertFalse(integrations.mark_lost("ca_old", "status 401", self.root))
        self.assertEqual(integrations.access("acme", "social", self.root), {})
        self.assertEqual(integrations.accounts_for("acme", self.root), {})
        self.assertIn("ca_old", integrations.lost_of("acme", "social", self.root))

    def test_dropped_by_composio_while_held_is_lost(self):
        integrations.note_known([{"id": "ca_g1", "toolkit": "gmail", "label": "work"}], self.root)
        self.assertEqual(integrations.lost(self.root)["ca_old"]["why"], integrations.GONE)

    def test_dropped_while_nobody_held_it_is_forgotten(self):
        integrations.note_known([{"id": "ca_old", "toolkit": "instagram", "label": "acme"}], self.root)
        self.assertEqual(integrations.lost(self.root), {})

    def test_reconnect_moves_access_and_cap(self):
        integrations.mark_lost("ca_old", "status 401", self.root)
        integrations.replace_lost("ca_old", self.root)
        moved = integrations.note_known([{"id": "ca_old", "toolkit": "instagram", "label": "acme"},
                                         {"id": "ca_g1", "toolkit": "gmail", "label": "work"},
                                         {"id": "ca_new", "toolkit": "instagram", "label": "instagram_x"}], self.root)
        self.assertEqual(moved, [("ca_old", "ca_new", "acme")])
        self.assertEqual(integrations.access("acme", "social", self.root), {"ca_new": "act"})
        self.assertEqual(integrations.access("acme", "research", self.root), {"ca_new": "read"})
        self.assertEqual(integrations.send_cap("ca_new", self.root), 7)
        self.assertEqual(integrations.lost(self.root), {})
        self.assertNotIn("ca_old", integrations.known(self.root))

    def test_a_new_account_without_a_reconnect_stays_closed(self):
        integrations.mark_lost("ca_old", "status 401", self.root)
        integrations.note_known([{"id": "ca_old", "toolkit": "instagram", "label": "acme"},
                                 {"id": "ca_new", "toolkit": "instagram", "label": "other"}], self.root)
        self.assertEqual(integrations.access("acme", "social", self.root), {})
        self.assertIn("ca_old", integrations.lost(self.root))

    def test_a_reconnect_expires(self):
        integrations.mark_lost("ca_old", "status 401", self.root)
        integrations.replace_lost("ca_old", self.root)
        later = integrations.time.time() + integrations.REPLACE_SECONDS + 1
        with mock.patch("core.integrations.time.time", return_value=later):
            integrations.note_known([{"id": "ca_old", "toolkit": "instagram", "label": "acme"},
                                     {"id": "ca_new", "toolkit": "instagram", "label": "x"}], self.root)
        self.assertEqual(integrations.access("acme", "social", self.root), {})

    def test_disconnect_forgets_it(self):
        integrations.mark_lost("ca_old", "status 401", self.root)
        integrations.forget_account("ca_old", self.root)
        self.assertEqual(integrations.lost(self.root), {})
        self.assertEqual(integrations.all_access(self.root), {})
