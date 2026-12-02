"""Physical outdoor opening and real Qt actions share one authoritative world."""
from unittest.mock import patch
import unittest

import test_item_integration as fixtures
import main as game
from items import DraftState
from night_arrivals import NightArrivals
from night_decisions import NightReaction
from npc_items import NPCItemState
from room_speech_ui import RoomSpeechPage


PLAN = {'Hank': 'Kitchen', 'Dave': 'Kitchen', 'Jerry': 'Attic',
        'Debra': 'Library', 'Owen': 'Cellar'}


class OutdoorNightWorldTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    arm_optional = fixtures.ItemIntegrationTests.arm_optional
    conversation = fixtures.ItemIntegrationTests.conversation

    def opening(self, *, normal=True, plan=None):
        w = self.window
        w.show_room_allocations = normal
        w.item_drafts = DraftState(w.player_owner_id, ('banana', 'muffle', 'spare_paper'))
        placements = {w.body_id(name): room for name, room in (plan or PLAN).items()}
        with patch.object(w, 'resolve_night_placements', return_value=placements), patch.object(
                game, 'NightArrivals', side_effect=lambda night, assigned: NightArrivals(
                    night, assigned, rng=fixtures.ArrivalFixtureRng(), initial_count=0,
                    start_minute=1140, player_start_minute=1140, gap_minutes=(2, 7), deadline_minute=1500)):
            if w.phase == "weapon_select":
                w.select_weapon_and_start(self.weapon())
            else:
                w.selected_weapon = self.weapon()
                w.run_action_phase()
        if w.item_drafts.pending_offer is not None:
            w.skip_item_offer(w.item_drafts.pending_offer.offer_id)
        w.show()
        self.app.processEvents()
        return w

    def wait_to(self, minute):
        w = self.window
        w.night_wait_choice.addItem('Fixture time', str(minute - w.tactical_night.minute))
        w.night_wait_choice.setCurrentIndex(w.night_wait_choice.count() - 1)
        self.assertTrue(w.loiter_button.isEnabled())
        w.loiter_button.click()

    def say(self, text):
        w = self.window
        w.night_action_buttons['room_speech'].click()
        page = w.overlay_host.current_page
        self.assertIsInstance(page, RoomSpeechPage)
        page.editor.setPlainText(text)
        page.send_button.click()

    def texts(self, name):
        return [record.text for record in self.window.mind_data[self.window.mind_id(name)]['experiences']]

    def assert_outdoor_opening(self, normal):
        w = self.opening(normal=normal)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (1140, 6))
        self.assertFalse(any(w.room_assignments.values()))
        self.assertEqual({body for body, _, _ in w.night_people(None)},
                         {w.body_id(name) for name in (*PLAN, 'Alex')})
        self.assertTrue(all(record.unknown_remainder and not record.known_names
                            for record in w.house_view.observations.values()))
        for name in PLAN:
            starts = [text for text in self.texts(name) if 'you were outside the house with' in text]
            self.assertEqual(len(starts), 1)
            self.assertIn('Alex', starts[0])
            self.assertNotIn('Kitchen', starts[0])
            self.assertNotIn(name, starts[0])
        self.assertFalse(any('Initial room arrivals' in record.text for record in w.history_records))

    def test_normal_mode_starts_outside_without_room_knowledge(self):
        self.assert_outdoor_opening(True)

    def test_hard_mode_has_the_same_physical_opening(self):
        self.assert_outdoor_opening(False)

    def test_free_wait_next_entry_stops_at_departure_and_following_is_a_real_trip(self):
        w = self.opening()
        first = w.night_arrivals.events[0]
        self.wait_to(1145)
        self.assertEqual(w.tactical_night.remaining, 6)
        w.night_wait_choice.setCurrentIndex(w.night_wait_choice.findData('next'))
        self.assertEqual(w.selected_wait_minute(), first.minute - 1)
        w.loiter_button.click()
        self.assertEqual(w.tactical_night.minute, first.minute - 1)
        self.assertNotIn(first.body_id, {body for body, _, _ in w.night_people(None)})
        self.assertNotIn(first.body_id, w.room_speech_audience())
        self.assertFalse(any(w.room_assignments.values()))
        self.assertEqual(w._night_planned_status[first.event_id], 'departed')
        w.choose_room(first.room)
        self.assertEqual(w.tactical_night.location, first.room)
        self.assertIn('Hank', w.room_assignments[first.room])
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertTrue(w.house_view.observations['kitchen'].known_names)

    def test_outside_return_and_actual_outdoor_speech_use_one_step_one_minute(self):
        w = self.opening()
        w.choose_room('Kitchen')
        w.tactical_move('Outside')
        self.assertIsNone(w.tactical_night.location)
        self.assertIsNone(w.night_arrivals.committed_room)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (1142, 4))
        self.assertEqual(len(w.room_speech_audience()), 5)
        self.say('Come and look at this.')
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (1143, 3))
        self.assertTrue(all('At 19:02, Alex said outside the house: "Come and look at this."' in self.texts(name)
                            for name in PLAN))
        self.assertFalse(any('in the outside' in text for name in PLAN for text in self.texts(name)))

    def test_early_reactive_leave_cancels_only_its_original_slot(self):
        w = self.opening()
        first = w.night_arrivals.events[0]
        def investigate(context, situation, **kwargs):
            if context.character == 'Hank' and situation.room is None:
                return NightReaction('leave', ('Library',), None)
            return NightReaction('stay', (), None)
        with patch.object(w.ai_runtime, 'react_night', side_effect=investigate):
            self.say('Please investigate the Library.')
            self.assertEqual(w._night_planned_status[first.event_id], 'cancelled')
            self.assertEqual(w.night_arrivals.cursor, 1)
            self.assertNotIn(first.body_id, w._night_outside)
            self.wait_to(first.minute + 10)
        self.assertIn('Hank', w.room_assignments['Library'])
        self.assertNotIn('Hank', w.room_assignments['Kitchen'])
        self.assertEqual(self.texts('Hank').count('At 19:02, you entered the Library.'), 1)
        self.assertFalse(any('you entered the Kitchen' in text for text in self.texts('Hank')))
        self.assertTrue(w.night_arrivals.complete)
        self.assertEqual(sum(map(len, w.room_assignments.values())), 5)
        self.assertEqual(len(set(name for names in w.room_assignments.values() for name in names)), 5)
        self.assertTrue(all(record.unknown_remainder and not record.known_names
                            for record in w.house_view.observations.values()))

    def test_trap_entry_uses_actual_arrival_phase(self):
        self.conversation()
        self.arm_optional('booby_trap', room='Kitchen')
        w = self.opening()
        first = w.night_arrivals.events[0]
        self.wait_to(first.minute - 1)
        self.assertTrue(w.characters['Hank']['alive'])
        self.wait_to(first.minute)
        self.assertFalse(w.characters['Hank']['alive'])
        self.assertEqual(w._night_planned_status[first.event_id], 'completed')
        self.assertFalse(w.house_view.observations['kitchen'].known_names)
        self.assertTrue(w.house_view.observations['kitchen'].unknown_remainder)
        self.assertFalse(any('Hank died' in record.text for record in w.history_records))

    def test_same_minute_camera_sees_player_after_actual_room_entry(self):
        w = self.opening()
        w.npc_items = NPCItemState({'Hank': 'camera'})
        first = w.night_arrivals.events[0]
        self.assertNotIn(first.body_id, w._camera_due)
        self.wait_to(first.minute + 4)
        self.assertEqual(w._camera_due[first.body_id], first.minute + 5)
        w.choose_room('Kitchen')
        photo, = w.npc_items._photos_by_night[w.round_number]
        self.assertIn(w.body_id('Alex'), photo.occupant_body_ids)
        self.assertEqual(photo.room, 'Kitchen')
        self.assertEqual(photo.captured_at, w.tactical_night.time)

    def test_final_world_continuation_dispatches_one_queued_move_without_manual_drain(self):
        w = self.opening()
        original = w.advance_reactive_world
        pending = []
        def hold(until, continuation=None):
            w._night_work_busy = True
            pending.append((until, continuation))
            w.refresh_night_actions()
        with patch.object(w, 'advance_reactive_world', side_effect=hold):
            w.tactical_move('Kitchen')
            w.tactical_move('Library')
            self.assertEqual(w.night_movement_intents.pending.destination, 'Library')
            self.assertEqual(w.tactical_night.remaining, 5)
            until, continuation = pending.pop(0)
            original(until, continuation)
            self.assertIsNone(w.night_movement_intents.pending)
            self.assertEqual(w.tactical_night.remaining, 4)
            self.assertEqual(len(pending), 1)
            self.assertEqual(w.night_arrivals.committed_room, None)
            until, continuation = pending.pop(0)
            original(until, continuation)
        self.assertEqual(w.night_arrivals.committed_room, 'Library')
        self.assertFalse(w._night_player_in_transit)
        self.assertEqual(len(w.night_journeys.journeys), 2)

    def test_planned_traveller_hears_global_sounds_before_same_minute_room_entry(self):
        from night_perceptions import SoundKind
        w = self.opening()
        first = w.night_arrivals.events[0]
        self.wait_to(first.minute - 1)
        self.assertEqual(w._night_planned_status[first.event_id], 'departed')
        w.emit_night_sound('global-blast', 'Library', first.minute, SoundKind.EXPLOSION)
        name = w.label_for_body(first.body_id)
        self.assertIn(f'At {w.format_night_time(first.minute)}, you heard an explosion while moving through the house.',
                      self.texts(name))

    def test_actual_departure_registers_once_and_publication_precedes_entry(self):
        w = self.opening()
        first = w.night_arrivals.events[0]
        order = []
        original_register, original_publish, original_entry = (
            w.register_route_journey, w.publish_route_observations, w.resolve_guest_entry)
        def register(*args, **kwargs):
            order.append(('depart', args[0]))
            return original_register(*args, **kwargs)
        def publish(minute, *, inclusive=True):
            order.append(('publish', minute, inclusive))
            return original_publish(minute, inclusive=inclusive)
        def entry(event, **kwargs):
            order.append(('entry', event.event_id))
            return original_entry(event, **kwargs)
        with patch.object(w, 'register_route_journey', side_effect=register), patch.object(
                w, 'publish_route_observations', side_effect=publish), patch.object(
                w, 'resolve_guest_entry', side_effect=entry):
            self.wait_to(first.minute)
            w.advance_night_world(first.minute)
        self.assertEqual(order.count(('depart', first.event_id)), 1)
        self.assertLess(order.index(('publish', first.minute, True)), order.index(('entry', first.event_id)))


if __name__ == '__main__':
    unittest.main()
