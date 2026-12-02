"""Observable protection with actual discussion and local night audiences."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ai_context import render_character_messages
from game_rules import DeathCause, GUARDIAN_PUBLIC, SURVIVAL_PUBLIC
import test_love_potion_integration as love
import test_night_behavior as night


class GuardianConversationTests(unittest.TestCase):
    setUpClass = love.LovePotionIntegrationTests.__dict__['setUpClass']
    setUp = love.LovePotionIntegrationTests.setUp
    tearDown = love.LovePotionIntegrationTests.tearDown

    def test_dagger_flash_and_missing_wound_are_once_only_events_not_spoken_examples(self):
        window = self.window
        target = next(body for body in window.body_states() if body.label == 'Dave')
        window.item_rules._body_protections.add(target.body_id)
        dagger = window.inventory.grant('spin_the_dagger')
        with patch.object(window.item_rules._rng, 'choice', return_value=target) as choose:
            self.assertTrue(window.use_inventory_item(dagger.instance_id, activation_id='visible-spin'))
            before = tuple(window.public_events)
            self.assertTrue(window.use_inventory_item(dagger.instance_id, activation_id='visible-spin'))
            self.assertEqual(choose.call_count, 1)
        self.assertEqual(tuple(window.public_events), before)
        texts = [record.text for record in window.public_events]
        action = next(index for index, text in enumerate(texts) if 'lays it flat on the ground' in text)
        flash = texts.index(GUARDIAN_PUBLIC.format(target='Dave'))
        gone = texts.index('The dagger is gone. There is no stab wound.')
        self.assertLess(action, flash)
        self.assertLess(flash, gone)
        self.assertTrue(window.characters['Dave']['alive'])
        self.assertFalse(window.public_dialogue)
        window.append_speech('Dave', 'What just happened?')
        window.round_number = 2
        context = window.build_character_context('Dave')
        self.assertIn(GUARDIAN_PUBLIC.format(target='Dave'), [record.text for record in context.public_events])
        messages = render_character_messages(context)
        own = [message['content'] for message in messages if message['role'] == 'assistant']
        self.assertEqual(len(own), 1)
        self.assertIn('What just happened?', own[0])
        self.assertNotIn('lays it flat', own[0])
        self.assertNotIn('blinding light', own[0])

    def test_stay_of_execution_does_not_borrow_the_guardian_flash(self):
        window = self.window
        entry = window.inventory.grant('stay_of_execution')
        player = window.body_id(window.player_name)
        self.assertTrue(window.use_inventory_item(entry.instance_id, player))
        bodies = window.body_states()
        window.item_rules.open_vote('stayed', bodies, player, day=1)
        window.item_rules.resolve_vote('stayed', {body.body_id: 'NONE' if body.body_id == player else player
                                                 for body in bodies})
        owner = next(body for body in bodies if body.body_id == player)
        decision = window.item_rules.attempt_death('stayed-execution', owner, 1, window.player_owner_id,
                                                  cause=DeathCause.EXECUTION, source_id='stayed')
        window.apply_resolved_death(decision)
        self.assertTrue(window.player_alive)
        texts = [record.text for record in window.public_events]
        self.assertIn(SURVIVAL_PUBLIC.format(target='Alex'), texts)
        self.assertFalse(any('blinding light' in text for text in texts))

    def test_night_boundary_without_locations_keeps_only_the_participant_experience(self):
        window = self.window
        window.phase = 'action'
        window.room_assignments = {room: [] for room in window.rooms}
        window.item_rules._body_protections.add(window.body_id('Dave'))
        before = tuple(window.public_events)
        decision = window.resolve_death('Dave', 'before-night-locations', caused_by_player=True)
        self.assertTrue(decision.prevented)
        self.assertEqual(tuple(window.public_events), before)
        for name, data in window.characters.items():
            flashes = [record for record in data['experiences'] if 'blinding light' in record.text]
            self.assertEqual(len(flashes), int(name == 'Dave'))

    def test_known_event_room_does_not_make_stale_roommates_current_witnesses(self):
        window = self.window
        window.phase = 'action'
        window.round_number = 2
        window.night_activity = SimpleNamespace(night=1)
        window.room_assignments = {room: [] for room in window.rooms}
        window.room_assignments['Kitchen'] = ['Dave', 'Hank']
        target = next(body for body in window.body_states() if body.label == 'Dave')
        window.item_rules._body_protections.add(target.body_id)
        decision = window.item_rules.attempt_death('known-room-new-night', target, 2,
            caused_by_owner_id=window.player_owner_id, phase='action', room_id='Kitchen')
        window.apply_resolved_death(decision)
        self.assertTrue(any('In the Kitchen, A blinding light' in record.text
                            for record in window.characters['Dave']['experiences']))
        self.assertFalse(any('blinding light' in record.text
                             for record in window.characters['Hank']['experiences']))
        self.assertFalse(window.public_events)


class GuardianNightTests(unittest.TestCase):
    setUpClass = night.NightBehaviorTests.__dict__['setUpClass']
    setUp = night.NightBehaviorTests.setUp
    tearDown = night.NightBehaviorTests.tearDown
    weapon = night.NightBehaviorTests.weapon
    action = night.NightBehaviorTests.action
    open_night = night.NightBehaviorTests.open_night
    enter = night.NightBehaviorTests.enter
    wait_minutes = night.NightBehaviorTests.wait_minutes
    memories = night.NightBehaviorTests.memories

    def assert_local_flash(self, target, witnesses):
        window = self.window
        body = window.body_id(target)
        window.item_rules._body_protections.add(body)
        before = tuple(window.public_events)
        decision = window.resolve_death(target, 'local-guardian', caused_by_player=True)
        self.assertTrue(decision.prevented)
        self.assertEqual(decision.events[0].room_id, window.night_location(body))
        self.assertEqual(decision.events[0].phase, 'action')
        window.apply_item_events(decision.events)
        self.assertEqual(tuple(window.public_events), before)
        for name in window.characters:
            flashes = [record for record in self.memories(name) if 'blinding light' in record.text]
            self.assertEqual(len(flashes), int(name in witnesses), name)

    def test_room_intervention_is_remembered_only_by_actual_room_witnesses(self):
        self.open_night()
        night.NightBehaviorTests.enter_settled(self, 'Kitchen')
        names = tuple(self.window.room_assignments['Kitchen'])
        self.assertTrue(names)
        self.assert_local_flash(names[0], names)

    def test_outdoor_intervention_is_shared_with_actual_outdoor_witnesses(self):
        self.open_night()
        window = self.window
        # Unarrived guests are not witnesses. Place two guests in known outdoor state.
        outdoors = ('Dave', 'Hank')
        for name in outdoors:
            for occupants in window.room_assignments.values():
                if name in occupants:
                    occupants.remove(name)
            window._night_outside.add(window.body_id(name))
        witnesses = [window.label_for_body(body) for body, _, _ in window.night_people(None)
                     if body != window.body_id(window.player_name)]
        self.assertGreaterEqual(len(witnesses), 2)
        self.assert_local_flash(witnesses[0], witnesses)

    def test_next_night_curse_does_not_reuse_previous_room_witnesses(self):
        window = self.window
        self.open_night()
        self.action('end')
        curse = window.inventory.grant('occult_ritual')
        self.assertTrue(window.use_inventory_item(curse.instance_id, window.body_id('Dave')))
        window.item_rules._body_protections.add(window.body_id('Dave'))
        self.open_night()
        self.action('end')
        self.assertEqual(window.round_number, 2)
        self.assertIn('Dave', window.room_assignments['Kitchen'])
        self.assertIn('Hank', window.room_assignments['Kitchen'])
        with patch.object(window, 'prepare_night_choices') as prepare:
            window.run_action_phase()
        prepare.assert_called_once()
        self.assertEqual(window.round_number, 3)
        self.assertEqual(window.night_activity.night, 2)
        self.assertTrue(window.characters['Dave']['alive'])
        flashes = [record for record in self.memories('Dave') if 'blinding light' in record.text]
        self.assertEqual(len(flashes), 1)
        self.assertEqual(flashes[0].round_number, 3)
        self.assertEqual(flashes[0].text, GUARDIAN_PUBLIC.format(target='Dave'))
        for name in ('Hank', 'Jerry', 'Owen', 'Debra'):
            self.assertFalse(any('blinding light' in record.text for record in self.memories(name)))
        self.assertFalse(any('blinding light' in record.text for record in window.public_events))

    def test_trap_survivor_remembers_flash_before_becoming_a_room_occupant(self):
        window = self.window
        self.open_night()
        self.action('end')
        trap = window.inventory.grant('booby_trap')
        self.assertTrue(window.use_inventory_item(trap.instance_id, room_id='Library'))
        window.item_rules._body_protections.add(window.body_id('Dave'))
        self.open_night({'Dave': 'Library', 'Jerry': 'Cellar', 'Hank': 'Kitchen',
                         'Debra': 'Kitchen', 'Owen': 'Attic'})
        self.action('end')
        self.assertTrue(window.characters['Dave']['alive'])
        flashes = [record for record in self.memories('Dave') if 'blinding light' in record.text]
        self.assertEqual(len(flashes), 1)
        self.assertIn('in the Library', flashes[0].text)


if __name__ == '__main__':
    unittest.main()
