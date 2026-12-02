"""Offline checks of actual clock actions, observations and item continuations."""
from unittest.mock import patch
import unittest
import test_night_arrivals_integration as arrivals
import test_item_integration as items
from npc_items import NPCItemState


class TacticalIntegrationTests(unittest.TestCase):
    setUpClass = items.ItemIntegrationTests.__dict__['setUpClass']
    setUp = items.ItemIntegrationTests.setUp
    tearDown = items.ItemIntegrationTests.tearDown
    weapon = items.ItemIntegrationTests.weapon
    open_night = arrivals.NightArrivalIntegrationTests.open_night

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

    def test_pen_note_is_frozen_at_the_attack_not_changed_during_aftermath(self):
        self.open_night(initial_count=2)
        self.window.selected_weapon = self.weapon('pen')
        self.window.pending_pen_note_text = 'The earlier note.'
        self.enter('Kitchen')
        self.press('attack')
        self.window.pending_pen_note_text = 'A later edit.'
        with patch('main.random.random', return_value=0.99):
            self.press('end')
        self.window.keep_weapon_button.click()
        notes = [event.text for event in self.window.public_events if 'note was found' in event.text]
        self.assertEqual(len(notes), 1)
        self.assertIn('The earlier note.', notes[0])
        self.assertNotIn('A later edit.', notes[0])

    def test_note_written_after_attack_does_not_retroactively_reach_the_body(self):
        self.open_night(initial_count=2)
        self.window.selected_weapon = self.weapon('pen')
        self.enter('Kitchen')
        self.press('attack')
        self.window.pending_pen_note_text = 'Too late.'
        self.press('end')
        self.window.keep_weapon_button.click()
        self.assertFalse(any('note was found' in event.text for event in self.window.public_events))

    def test_witness_flees_before_rescheduled_photo_in_actual_destination(self):
        self.window.npc_items = NPCItemState({'Jerry':'camera'})
        self.open_night(initial_count=2, plan={'Hank':'Attic','Dave':'Kitchen','Jerry':'Attic',
                                              'Debra':'Library','Owen':'Cellar'})
        self.enter('Attic')
        self.window.night_wait_choice.addItem('Wait for the actual arriving witness', '1')
        self.window.night_wait_choice.setCurrentIndex(self.window.night_wait_choice.count() - 1)
        self.press('wait')
        self.window.night_wait_choice.setCurrentIndex(self.window.night_wait_choice.findData('5'))
        self.window.night_target.setCurrentIndex(self.window.night_target.findData(self.window.body_id('Hank')))
        self.press('attack')
        self.press('wait')
        self.press('wait')
        photo, = self.window.npc_items._photos_by_night[self.window.round_number]
        self.assertEqual(photo.room, 'Kitchen')
        self.assertEqual(photo.captured_at, '19:55')
        self.assertEqual(photo.corpses, ())
        self.assertEqual(set(photo.occupants), {'Jerry', 'Dave'})
        self.assertNotIn('Jerry', self.window.room_assignments['Attic'])
        texts = [record.text for record in self.window.characters['Jerry']['experiences']]
        witness = 'At 19:48, you saw Alex kill Hank in the Attic.'
        departure = 'At 19:49, you left the Attic and headed towards Kitchen.'
        arrival = 'At 19:50, you entered the Kitchen.'
        capture = ('At 19:55, you took a photograph in the Kitchen. '
                   'The photograph shows Dave, Jerry there at that moment.')
        for text in (witness, departure, arrival, capture):
            self.assertEqual(texts.count(text), 1)
        self.assertLess(texts.index(witness), texts.index(departure))
        self.assertLess(texts.index(departure), texts.index(arrival))
        self.assertLess(texts.index(arrival), texts.index(capture))
        self.assertFalse(any('Visible dead bodies: Hank' in text for text in texts))
        self.assertFalse(any('take a photograph' in record.text for record in self.window.history_records))
        self.press('end')
        self.assertEqual(self.window._night_world_minute, 20 * 60 + 30)
        self.assertEqual(self.window.characters['Jerry']['experiences'][-1].text,
                         'At 20:30, you were in the Kitchen.')
