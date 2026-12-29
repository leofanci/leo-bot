import dataclasses
import os
import subprocess
import sys
from unittest import mock

from core import bot_store, bots, memory
from dashboard.engines.api_tools import ToolBox, run_command
from dashboard.engines.base import MEMORY_ACTOR_ENV
from tests import test_team_change_turns as fixture

server = fixture.server


class TurnMemoryLifetime(fixture._TurnBase):
    def setUp(self):
        super().setUp()
        home = self.root
        self.root = home / ".leobot" / "data"
        (self.root / "projects" / "acme").mkdir(parents=True)
        self.sess = server.chat_session.ChatSession(self.root, "", session_id=fixture.CHAT)
        self.sess._started = True
        self.start_patch(mock.patch.dict(os.environ, {"HOME": str(home), "LEOBOT_HOME": str(self.root.parent)}))
        self.start_patch(mock.patch.object(server.chat_store, "CHATS_DIR", self.root / "chats"))
        self.start_patch(mock.patch.object(server.memory_consolidate, "maybe_start"))
        import index
        index.build(self.root)

    def start_patch(self, patch):
        patch.start()
        self.addCleanup(patch.stop)

    def write_in_turn(self, before_write, *, speaker="demo", bot="demo", transport="api"):
        writes = []

        def turn(engine, session, text, policy, model, tokens):
            before_write()
            tools = ToolBox(policy, self.root, tokens, engine.id, {
                "osctl": server.os_relay.run_osctl, "osctl_clean": server.os_relay.clean_args,
            })
            argv = ["remember", "--bot", bot, "--text", "One fact"]
            if transport == "claude":
                proc = subprocess.run([sys.executable, "-m", "dashboard.osctl", *argv],
                                      env=engine.turn_env(policy, tokens), text=True, capture_output=True)
                writes.append((proc.stdout or proc.stderr, bool(proc.returncode)))
            elif transport == "relay":
                ctx = server.os_relay.TOKENS.lookup(tokens.os_token)
                self.assertIsNotNone(ctx)
                writes.append(server.os_relay.run_osctl(argv, "", ctx))
            elif transport == "api-shell":
                shell_policy = dataclasses.replace(policy, edit_dirs=(str(self.root / "projects" / "acme"),))
                command = f"python3 -m dashboard.osctl remember --bot {bot} --text 'One fact'"
                writes.append(run_command(command, None, shell_policy, tools.turn, box=tools))
            else:
                writes.append(tools.run("osctl", {"args": argv, "memory_actor": "demo:forged"}))
            yield ("done", {"result": "ok"})

        with (mock.patch.object(fixture.ClaudeCodeEngine, "turn", turn),
              mock.patch.object(fixture.ClaudeCodeEngine, "full_disk", transport == "relay")):
            self.ask(f"@{speaker} save one fact")
        self.assertEqual(len(writes), 1)
        return writes[0]

    def check_reuse(self, transport):
        definition = {"name": "Demo", "body": "Writes one fact"}
        bot_store.create("demo", definition, self.root)
        bots.set_active("demo", True, self.root, "acme")

        def replace_bot():
            bot_store.delete("demo", self.root)
            bot_store.create("demo", definition, self.root)
            bots.set_active("demo", True, self.root, "acme")

        result, failed = self.write_in_turn(replace_bot, transport=transport)
        self.assertTrue(failed, result)
        self.assertIn("bot changed before memory write: demo", result)
        self.assertEqual(memory.entries("demo", "acme", self.root), [])

        result, failed = self.write_in_turn(lambda: bot_store.update("demo", {"name": "Demo edited"}, self.root),
                                            transport=transport)
        self.assertFalse(failed, result)
        self.assertEqual([entry.text for entry in memory.entries("demo", "acme", self.root)], ["One fact"])

    def test_old_turn_cannot_start_a_write_after_slug_reuse(self):
        self.check_reuse("api")

    def test_claude_shell_keeps_original_identity(self):
        self.check_reuse("claude")

    def test_relay_keeps_original_identity(self):
        self.check_reuse("relay")

    def test_api_shell_keeps_original_identity(self):
        self.check_reuse("api-shell")

    def test_turn_cannot_select_another_bot(self):
        result, failed = self.write_in_turn(lambda: None, speaker="cos", bot="cmo")
        self.assertTrue(failed, result)
        self.assertIn("only write its own memory", result)

    def test_legacy_turn_and_unbound_manual_cli_can_remember(self):
        profile = self.root / "team" / "bots" / "demo.md"
        profile.parent.mkdir(parents=True)
        profile.write_text("---\nname: Demo\ncustom: yes\n---\nWrites one fact\n", encoding="utf-8")
        bots.set_active("demo", True, self.root, "acme")
        result, failed = self.write_in_turn(lambda: None)
        self.assertFalse(failed, result)
        with mock.patch.dict(os.environ, {MEMORY_ACTOR_ENV: "demo:wrong"}):
            result, failed = server.os_relay.run_osctl(
                ["remember", "--bot", "demo", "--text", "Manual fact"], "", {"ws": "acme", "shared": False})
        self.assertFalse(failed, result)
        self.assertEqual([e.text for e in memory.entries("demo", "acme", self.root)], ["One fact", "Manual fact"])
