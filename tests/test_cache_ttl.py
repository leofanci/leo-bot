"""Turns no person waits on keep their prompt cache 5 minutes, not an hour."""
import os
import unittest
from unittest import mock

import dashboard.chat_session as cs
from dashboard import runner as runner_client
from dashboard.engines.base import CACHE_5M_ENV, TurnPolicy, TurnTokens
from dashboard.engines.claude_code import ClaudeCodeEngine


def _env(policy, inherited=None):
    with mock.patch.dict(os.environ, inherited or {}):
        return ClaudeCodeEngine().turn_env(policy, TurnTokens())


class CacheTtl(unittest.TestCase):
    def test_a_turn_someone_waits_on_keeps_the_hour(self):
        self.assertNotIn(CACHE_5M_ENV, _env(TurnPolicy()))

    def test_the_servers_own_setting_never_reaches_a_chat_turn(self):
        self.assertNotIn(CACHE_5M_ENV, _env(TurnPolicy(), {CACHE_5M_ENV: "1"}))

    def test_an_unattended_turn_asks_for_five_minutes(self):
        self.assertEqual(_env(TurnPolicy(unattended=True))[CACHE_5M_ENV], "1")

    def test_session_marks_jobs_steps_and_consults_unattended(self):
        sess = cs.ChatSession(repo_dir="/tmp", rail="R")
        self.assertFalse(sess._policy().unattended)
        sess.job_id = "jb1"
        self.assertTrue(sess._policy().unattended)
        sess.job_id = None
        sess.ephemeral = True
        self.assertTrue(sess._policy().unattended)
        sess.ephemeral = False
        sess.unattended = True
        self.assertTrue(sess._policy().unattended)

    def test_a_runner_job_is_unattended(self):
        self.assertTrue(runner_client.job_policy({"policy": {"workspace": "acme"}}).unattended)

    def test_a_one_shot_call_asks_for_five_minutes(self):
        done = mock.Mock(returncode=0, stdout="{}")
        with mock.patch("dashboard.engines.claude_code.subprocess.run", return_value=done) as run:
            ClaudeCodeEngine().complete("p", "in", "haiku")
        self.assertEqual(run.call_args.kwargs["env"][CACHE_5M_ENV], "1")


if __name__ == "__main__":
    unittest.main()
