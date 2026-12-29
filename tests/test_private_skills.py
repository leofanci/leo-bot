"""Workspace skills are approved instructions, not edits to the shipped catalog."""
from unittest import mock

from core import bots, team_changes
from dashboard import server
from tests.test_team_change_turns import _TurnBase


class PrivateSkills(_TurnBase):
    proposal = ('TEAM: Review\n1. skill: demo-check | members: research, product '
                '| instructions: Verify the demo assumptions.')

    def test_proposal_approval_routing_and_undo(self):
        _, rec = self.ask('@research propose a new skill', [self.proposal])
        card = self.card_of(rec)
        self.assertIsNotNone(card)
        self.assertEqual(card['lines'][0]['full'], 'Verify the demo assumptions.')
        self.assertNotIn('demo-check', bots.team(self.root, 'acme', {}).private_skills)
        index = next(i for i, m in enumerate(rec['messages']) if m.get('team'))
        self.assertEqual(self.post('approve', msg=index)[0], 200)
        self.assertFalse(bots.team(self.root).private_skills)
        self.ask('/demo-check please', ['ok'])
        self.assertIn('Verify the demo assumptions.', self.runs[-1]['text'])
        self.assertEqual(self.sess._last_bot, 'research')
        self.ask('@product /demo-check please', ['ok'])
        self.assertIn('Verify the demo assumptions.', self.runs[-1]['text'])
        with mock.patch.object(server, '_shared_room', return_value=True):
            self.ask('@product /demo-check please', ['ok'])
        self.assertNotIn('Verify the demo assumptions.', self.runs[-1]['text'])
        self.assertEqual(self.post('undo', msg=index)[0], 200)
        self.assertFalse(bots.team(self.root, 'acme', {}).private_skills)

    def test_stale_approval_does_not_overwrite_new_instructions(self):
        index = self.offer(self.proposal)
        result = team_changes.apply(team_changes.parse(self.proposal.replace('Verify', 'List')),
                                    'research', 'acme', self.root, False, lambda b: 'ask', card='other')
        self.assertIsInstance(result, list)
        self.assertEqual(self.post('approve', msg=index)[0], 409)
        self.assertIn('List', bots.team(self.root, 'acme', {}).private_skills['demo-check']['body'])

    def test_no_approval_from_outside_content_or_unknown_recipients(self):
        for block, outside in [(self.proposal, True), (self.proposal.replace('product', 'missing'), False),
                               (self.proposal.replace('demo-check', '../demo'), False)]:
            result = team_changes.apply(team_changes.parse(block), 'research', 'acme', self.root,
                                        outside, lambda b: 'ask', card='test')
            self.assertIsInstance(result, str)
        self.assertFalse(bots.team(self.root, 'acme', {}).private_skills)

    def test_revise_and_assign_without_moving_builtin(self):
        def apply(block, card):
            result = team_changes.apply(team_changes.parse(block), 'research', 'acme', self.root,
                                        False, lambda b: 'ask', card=card)
            self.assertIsInstance(result, list, result)
        apply(self.proposal, 'new')
        apply(self.proposal.replace('Verify', 'List'), 'edit')
        self.assertIn('List', bots.team(self.root, 'acme', {}).private_skills['demo-check']['body'])
        self.assertIsNotNone(team_changes.undo('new', self.root))
        self.assertIsNone(team_changes.undo('edit', self.root))
        apply('TEAM: Share\n1. skill: positioning | members: research, product', 'assign')
        team = bots.team(self.root, 'acme', {})
        self.assertEqual(team.owner('positioning'), 'cmo')
        self.assertEqual(server._route_bot(team, '@research /positioning', self.sess)[0], 'research')
        self.assertEqual(server._route_bot(team, '/positioning', self.sess)[0], 'cmo')
        self.sess._last_bot = 'research'
        self.sess._last_skill = 'positioning'
        self.sess._skill_explicit = True
        self.assertEqual(server._route_bot(team, 'yes', self.sess)[0], 'research')

    def test_project_lead_does_not_inherit_leo_or_inactive_custom_profiles(self):
        from core import bot_store
        bot_store.create('demo', {'name': 'Demo', 'skills': ['loop-design']}, self.root)
        bots.set_lead('research', self.root, 'acme', self.tree[0])
        team = bots.set_active('cos', False, self.root, 'acme', self.tree[0])
        self.assertNotIn('demo', team.get('research').covering)
        self.assertNotIn('portfolio-map', team.skills_of('research'))
        self.assertEqual(server._route_bot(team, 'hello', self.sess)[0], 'research')

    def test_changing_lead_revokes_pending_team_proposal(self):
        bots.set_lead('research', self.root, 'acme', self.tree[0])
        idx = self.offer('TEAM: Helper\n1. create: demo | name: Demo | instructions: Check assumptions.')
        bots.set_lead('product', self.root, 'acme', self.tree[0])
        self.assertEqual(self.post('approve', msg=idx)[0], 409)
        self.assertNotIn('demo', bots.load_defs(data=self.root))
