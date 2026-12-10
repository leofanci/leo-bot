"""Every Claude Code turn keeps its prompt cache 5 minutes, not an hour."""
import os
import unittest
from unittest import mock

from dashboard.engines.base import CACHE_5M_ENV, TurnPolicy, TurnTokens
from dashboard.engines.claude_code import ClaudeCodeEngine


def _env(policy, inherited=None):
    with mock.patch.dict(os.environ, inherited or {}):
        return ClaudeCodeEngine().turn_env(policy, TurnTokens())


class CacheTtl(unittest.TestCase):
    def test_a_chat_turn_asks_for_five_minutes(self):
        self.assertEqual(_env(TurnPolicy())[CACHE_5M_ENV], "1")

    def test_a_shared_or_job_turn_asks_for_five_minutes(self):
        self.assertEqual(_env(TurnPolicy(shared=True, job="jb1"))[CACHE_5M_ENV], "1")

    def test_a_one_shot_call_asks_for_five_minutes(self):
        done = mock.Mock(returncode=0, stdout="{}")
        with mock.patch("dashboard.engines.claude_code.subprocess.run", return_value=done) as run:
            ClaudeCodeEngine().complete("p", "in", "haiku")
        self.assertEqual(run.call_args.kwargs["env"][CACHE_5M_ENV], "1")


if __name__ == "__main__":
    unittest.main()
