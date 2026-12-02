"""Participant-aware memories and actual encounter reports for compelled attacks."""
import unittest
from unittest.mock import patch

from ai_context import render_character_messages
from night_decisions import NightReaction
from night_perceptions import SoundKind
import test_night_behavior as fixtures


PLACEMENTS = {'Dave': 'Library', 'Owen': 'Library', 'Jerry': 'Attic',
              'Debra': 'Kitchen', 'Hank': 'Cellar'}


class NightAttackAccountsTests(unittest.TestCase):
    setUpClass = fixtures.NightBehaviorTests.__dict__['setUpClass']
    setUp = fixtures.NightBehaviorTests.setUp
    tearDown = fixtures.NightBehaviorTests.tearDown
    weapon = fixtures.NightBehaviorTests.weapon
    action = fixtures.NightBehaviorTests.action
    open_night = fixtures.NightBehaviorTests.open_night
    enter = fixtures.NightBehaviorTests.enter
    memories = fixtures.NightBehaviorTests.memories

    def begin_controlled_attack(self):
        self.open_night(PLACEMENTS)
        self.window.selected_weapon = self.weapon('blackmagic')
        self.enter('Library')
        self.window.night_controlled.setCurrentIndex(
            self.window.night_controlled.findData(self.window.body_id('Dave')))
        self.assertEqual(self.window.tactical_night.time, '19:50')
        self.assertEqual(set(self.window.room_assignments['Library']), {'Dave', 'Owen'})

    def test_compelled_attacker_reports_own_experience_and_remembers_actual_delivery(self):
        self.begin_controlled_attack()
        requests = []

        def react(context, situation, *, trace_scope=None):
            requests.append(context)
            if context.character == 'Dave' and situation.must_leave:
                return NightReaction('leave', 'Kitchen', True)
            return NightReaction('stay', None, False)

        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Owen')

        experience = ('At 19:50, you felt your body move against your will, compelled by Alex. '
                      'You attacked Owen in the Library. Owen died.')
        account = 'At 19:50, Alex compelled me to attack Owen in the Library. Owen died.'
        report = f'At 19:52, Dave told you: "{account}"'
        told = f'At 19:52, you told Debra your account: "{account}"'
        self.assertFalse(self.window.characters['Owen']['alive'])
        self.assertIn('Dave', self.window.room_assignments['Kitchen'])
        dave = [record.text for record in self.memories('Dave')]
        self.assertEqual(dave.count(experience), 1)
        self.assertEqual(dave.count(told), 1)
        self.assertNotIn('I saw Dave kill Owen', '\n'.join(dave))
        debra = [record.text for record in self.memories('Debra', source='hearsay')]
        self.assertEqual(debra.count(report), 1)
        self.assertFalse(any('compelled by Alex' in record.text for record in self.memories('Debra')
                             if record.source != 'hearsay'))
        # Ordinary encounters no longer cause another movement request. The next
        # real request still receives both the experience and the actual delivery.
        subsequent = self.window.build_night_context('Dave')
        self.assertIn(told, [record.text for record in subsequent.experiences])
        self.assertIn(experience, [record.text for record in subsequent.experiences])
        before = tuple(self.memories('Debra'))
        self.window.deliver_room_reports('Kitchen', 20 * 60)
        self.assertEqual(tuple(self.memories('Debra')), before)
        self.assertEqual([record.text for record in self.memories('Dave')].count(told), 1)

    def test_compelled_person_can_react_when_the_controller_follows_them(self):
        self.begin_controlled_attack()
        def leave_after_attack(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and situation.must_leave:
                return NightReaction('leave', 'Kitchen', True)
            return NightReaction('stay', None, False)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=leave_after_attack):
            self.action('attack', 'Owen')
        self.assertIn('Dave', self.window.room_assignments['Kitchen'])
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=leave_after_attack) as reaction:
            self.enter('Kitchen')
        dave_requests = [call.args for call in reaction.call_args_list if call.args[0].character == 'Dave']
        self.assertTrue(dave_requests)
        context, situation = dave_requests[-1]
        self.assertIn('Alex entered the Kitchen', situation.trigger)
        self.assertTrue(any('compelled by Alex' in record.text for record in context.experiences))

    def test_outdoor_meetings_reassess_retained_threats_for_both_people(self):
        self.begin_controlled_attack()
        def flee(context, situation, *, trace_scope=None):
            if context.character in ('Dave', 'Jerry') and situation.room is not None:
                return NightReaction('leave', 'Outside', False)
            return NightReaction('stay', None, False)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=flee) as reactions:
            self.action('attack', 'Owen')
            self.window.emit_night_sound('later-explosion', 'Kitchen', 1200, SoundKind.EXPLOSION)
            self.window.advance_reactive_world(1205)
        self.assertTrue(all(self.window.body_id(name) in self.window._night_outside for name in ('Dave', 'Jerry')))
        outdoor = [call.args for call in reactions.call_args_list if call.args[1].room is None]
        for name, other in (('Dave', 'Jerry'), ('Jerry', 'Dave')):
            relevant = [args for args in outdoor if args[0].character == name and f'you saw {other} outside' in args[1].trigger]
            self.assertTrue(relevant, name)
            context = relevant[-1][0]
            if name == 'Dave':
                self.assertTrue(any('compelled by Alex' in record.text for record in context.experiences))
            else:
                self.assertTrue(any(record.source == 'hearing' and 'explosion' in record.text
                                    for record in context.experiences))

    def test_guardian_prevention_does_not_claim_that_compelled_target_died(self):
        self.begin_controlled_attack()
        self.window.item_rules._body_protections.add(self.window.body_id('Owen'))

        def react(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and 'compelled by Alex' in situation.trigger:
                return NightReaction('leave', 'Kitchen', True)
            return NightReaction('stay', None, False)

        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Owen')
        self.assertTrue(self.window.characters['Owen']['alive'])
        expected = ('At 19:50, you felt your body move against your will, compelled by Alex. '
                    'You attacked Owen in the Library.')
        account = 'At 19:50, Alex compelled me to attack Owen in the Library.'
        self.assertIn(expected, [record.text for record in self.memories('Dave')])
        self.assertTrue(any(f'"{account}"' in record.text for record in self.memories('Debra', source='hearsay')))
        for name in ('Dave', 'Owen', 'Debra'):
            text = '\n'.join(record.text for record in self.memories(name))
            self.assertNotIn('Owen died.', text)
            self.assertNotIn('I saw Dave kill Owen', text)
        attack, = self.window.night_attacks
        self.assertFalse(attack['killed'])

    def test_report_and_sender_memory_follow_minds_without_renaming_the_past(self):
        self.begin_controlled_attack()

        def react(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and situation.must_leave:
                return NightReaction('leave', 'Kitchen', True)
            return NightReaction('stay', None, False)

        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.action('attack', 'Owen')
        sender_mind = self.window.mind_id('Dave')
        recipient_mind = self.window.mind_id('Debra')
        previous_sender = tuple(self.memories('Dave'))
        previous_recipient = tuple(self.memories('Debra'))
        self.window.exchange_player_mind(self.window.body_id('Dave'))
        self.assertEqual(self.window.label_for_mind(sender_mind), 'Alex')
        context = self.window.build_night_context('Alex')
        self.assertEqual(context.experiences, previous_sender)
        self.assertEqual(tuple(self.window.mind_data[recipient_mind]['experiences']), previous_recipient)
        rendered = '\n'.join(message['content'] for message in render_character_messages(context))
        self.assertIn('compelled by Alex', rendered)
        self.assertIn('you told Debra your account:', rendered)
        self.assertIn('Alex compelled me to attack Owen', rendered)
        self.assertNotIn('Dave compelled me', rendered)


if __name__ == '__main__':
    unittest.main()
