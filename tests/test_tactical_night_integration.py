"""Offline checks of actual clock actions, observations and item continuations."""
from unittest.mock import patch
import unittest
from test_night_arrivals_integration import NightArrivalIntegrationTests
from test_item_integration import ItemIntegrationTests
from npc_items import NPCItemState


class TacticalIntegrationTests(unittest.TestCase):
    setUpClass = ItemIntegrationTests.__dict__['setUpClass']
    setUp = ItemIntegrationTests.setUp
    tearDown = ItemIntegrationTests.tearDown
    weapon = ItemIntegrationTests.weapon
    open_night = NightArrivalIntegrationTests.open_night

    def enter(self, room):
        self.window.choose_room(room)
        if self.window.item_drafts.pending_offer:
            self.window.skip_item_offer(self.window.item_drafts.pending_offer.offer_id)

    def press(self, kind):
        w = self.window
        w.tactical_action(kind, (w.run_id, w.round_number, w.tactical_night.remaining, w.tactical_night.location))

    def test_enter_does_not_attack_and_moving_has_actual_departure(self):
        self.open_night(initial_count=2)
        self.enter('Kitchen')
        self.assertTrue(self.window.characters['Hank']['alive'])
        self.assertEqual(self.window.tactical_night.remaining, 5)
        self.enter('Library')
        texts = [record.text for record in self.window.characters['Hank']['experiences']]
        self.assertTrue(any('Alex leave the Kitchen' in text for text in texts))
        self.assertEqual(self.window.night_arrivals.committed_room, 'Library')

    def test_attack_memory_is_immediate_and_late_arrival_is_not_witness(self):
        self.open_night(initial_count=1)
        self.enter('Kitchen')
        self.press('attack')
        attacks = self.window.night_attacks
        self.assertEqual(len(attacks), 1)
        actual = {observer[2] for observer in attacks[0]['observers']}
        self.assertNotIn('Jerry', actual)
        for name in actual - {'Alex', attacks[0]['target_name']}:
            self.assertTrue(any(' kill ' in record.text for record in self.window.characters[name]['experiences']))

    def test_camera_owner_remembers_capture_and_copresent_player_is_told(self):
        self.window.npc_items = NPCItemState({'Jerry':'camera'})
        self.open_night(initial_count=2)
        self.enter('Attic')
        self.press('wait')
        self.press('wait')
        photos = self.window.npc_items.present_morning(self.window.round_number, lambda text: None)
        self.assertEqual(len(photos), 1)
        self.assertIsNotNone(photos[0].captured_at)
        self.assertTrue(any('you took a photograph' in record.text for record in self.window.characters['Jerry']['experiences']))
        self.assertTrue(any('take a photograph' in record.text for record in self.window.history_records))

    def test_stale_button_cannot_spend_a_second_step(self):
        self.open_night()
        w = self.window
        stamp = (w.run_id, w.round_number, w.tactical_night.remaining, w.tactical_night.location)
        w.tactical_action('wait', stamp)
        after = w.tactical_night.remaining
        w.tactical_action('wait', stamp)
        self.assertEqual(w.tactical_night.remaining, after)

    def test_end_night_uses_same_window_and_publishes_current_records(self):
        self.open_night(initial_count=2)
        self.enter('Kitchen')
        self.press('attack')
        self.press('end')
        self.assertEqual(self.window.phase, 'conversation')
        self.assertTrue(self.window.tactical_night.closed)
        self.assertTrue(self.window.public_events)
