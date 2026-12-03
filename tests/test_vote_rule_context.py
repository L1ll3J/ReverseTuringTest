"""Speech and ballots share current rules without losing the remembered Crown use."""
import unittest
from xml.etree import ElementTree as ET

from ai_context import render_character_messages
import test_love_potion_integration as fixtures


class VoteRuleContextTests(unittest.TestCase):
    setUpClass = fixtures.LovePotionIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.LovePotionIntegrationTests.setUp
    tearDown = fixtures.LovePotionIntegrationTests.tearDown

    def rules(self, context):
        return ET.fromstring(render_character_messages(context)[0]['content']).find('vote_rules').attrib

    def test_crown_activation_consumption_and_next_discussion_keep_rule_state_consistent(self):
        w = self.window
        before = w.build_character_context('Dave')
        self.assertEqual(self.rules(before)['fewest_votes_execute'], 'false')
        entry = w.inventory.grant('backwards_crown')
        self.assertTrue(w.use_inventory_item(entry.instance_id))
        w.append_speech('Dave', 'We can discuss how to vote.')
        discussion = w.build_character_context('Dave')
        self.assertEqual(self.rules(discussion)['fewest_votes_execute'], 'true')
        w.vote_snapshot = w.item_rules.open_vote('actual-first-vote', w.body_states(),
                                               w.body_id(w.player_name), day=1)
        w.phase = 'voting'
        ballot = w.build_character_context('Dave')
        self.assertEqual(self.rules(ballot), self.rules(discussion))
        self.assertEqual(ballot.dialogue, discussion.dialogue)
        self.assertEqual(ballot.public_events, discussion.public_events)
        self.assertEqual(ballot.experiences, discussion.experiences)
        self.assertEqual(ballot.dispositions, discussion.dispositions)
        self.assertEqual(ballot.persona, discussion.persona)
        self.assertEqual(ballot.current_feelings, discussion.current_feelings)
        w.item_rules.resolve_vote('actual-first-vote', {body.body_id: 'NONE' for body in w.body_states()})
        w.voting_resolved = True
        self.assertEqual(self.rules(w.build_character_context('Dave'))['fewest_votes_execute'], 'false')
        w.phase = 'conversation'
        w.voting_resolved = False
        w.round_number = 2
        later = w.build_character_context('Dave')
        self.assertEqual(self.rules(later)['fewest_votes_execute'], 'false')
        self.assertEqual(later.public_events, discussion.public_events)
        self.assertEqual(later.dialogue, discussion.dialogue)
        self.assertTrue(any('fewest' in event.text for event in later.public_events))
        w.vote_snapshot = w.item_rules.open_vote('actual-second-vote', w.body_states(),
                                               w.body_id(w.player_name), day=2)
        w.phase = 'voting'
        self.assertEqual(self.rules(w.build_character_context('Dave')), self.rules(later))

    def test_compulsory_participation_is_also_current_during_discussion(self):
        w = self.window
        entry = w.inventory.grant('compulsory_attendance')
        self.assertTrue(w.use_inventory_item(entry.instance_id))
        discussion = w.build_character_context('Dave')
        self.assertEqual(self.rules(discussion)['abstention_allowed'], 'false')
        w.vote_snapshot = w.item_rules.open_vote('compulsory-vote', w.body_states(),
                                               w.body_id(w.player_name), day=1)
        w.phase = 'voting'
        self.assertEqual(self.rules(w.build_character_context('Dave')), self.rules(discussion))


if __name__ == '__main__':
    unittest.main()
