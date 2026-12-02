"""Offline checks of real night adapters, private evidence and worker lifecycles."""

from threading import Event, Lock
from time import monotonic
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
from PyQt5.QtTest import QTest

import main as game
from ai_runtime import AIRequestError
from ai_context import MemoryRecord
from items import DraftState
from night_arrivals import assign_guest_rooms
from night_behavior import NightBehavior
from night_decisions import NightPlan, NightReaction
from night_perceptions import SoundKind
from npc_items import NPCItemState


PLACEMENTS = {'Jerry': 'Attic', 'Hank': 'Kitchen', 'Dave': 'Kitchen',
              'Debra': 'Library', 'Owen': 'Cellar'}


class NightBehaviorTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    conversation = fixtures.ItemIntegrationTests.conversation
    action = fixtures.ItemIntegrationTests.action
    arm_optional = fixtures.ItemIntegrationTests.arm_optional

    def open_night(self, placements=None):
        placements = placements or PLACEMENTS
        if self.window.item_drafts is None:
            self.window.item_drafts = DraftState(self.window.player_owner_id, ("banana", "muffle", "spare_paper"))
        assignments = {self.window.body_id(name): room for name, room in placements.items()}
        self.window.show_room_allocations = False
        with patch.object(self.window, 'resolve_night_placements', return_value=assignments):
            if self.window.phase == 'weapon_select':
                self.window.select_weapon_and_start(self.weapon())
            else:
                self.window.selected_weapon = self.weapon()
                self.window.run_action_phase()
        if self.window.item_drafts is not None and self.window.item_drafts.pending_offer is not None:
            self.window.skip_item_offer(self.window.item_drafts.pending_offer.offer_id)
        # These scenarios exercise fixed-duration waits independently of the UI default.
        self.window.night_wait_choice.setCurrentIndex(self.window.night_wait_choice.findData('5'))
        return self.window.night_arrivals

    def enter(self, room):
        self.window.choose_room(room)
        offer = self.window.item_drafts.pending_offer
        if offer is not None:
            self.window.skip_item_offer(offer.offer_id)
    def enter_settled(self, room):
        NightBehaviorTests.enter(self, room)
        due = max((event.minute for event in self.window.night_arrivals.events if event.room == room),
                  default=self.window.tactical_night.minute)
        if due > self.window.tactical_night.minute:
            self.wait_minutes(due - self.window.tactical_night.minute)

    def memories(self, name, *, source=None):
        records = self.window.mind_data[self.window.mind_id(name)]['experiences']
        return [record for record in records if source is None or record.source == source]

    def wait_minutes(self, minutes):
        self.window.night_wait_choice.addItem(f'{minutes} minutes for fixture', str(minutes))
        self.window.night_wait_choice.setCurrentIndex(self.window.night_wait_choice.count() - 1)
        self.action('wait')

    def wait_until(self, condition, *, seconds=4):
        deadline = monotonic() + seconds
        while not condition() and monotonic() < deadline:
            QTest.qWait(5)
        self.assertTrue(condition(), 'The expected worker or game transition did not complete')

    def restore_worker_submission(self):
        self.stack.enter_context(patch.object(game.GameWindow, 'submit_night_decision',
                                             NightBehavior.submit_night_decision))

    def test_private_rankings_allocate_real_rooms_and_hard_booking_wins(self):
        self.conversation()
        target = self.window.body_id('Dave')
        booking = self.window.inventory.grant('room_reservation')
        self.assertTrue(self.window.use_inventory_item(booking.instance_id, target, room_id='Cellar'))
        for name in PLACEMENTS:
            self.window.characters[name]['experiences'].append(
                MemoryRecord(1, 'experience', f'Only {name} remembers this private marker.', 'self'))
        requests = []
        lock = Lock()

        def plan(context, available_rooms, reserved_room=None, *, trace_scope=None):
            with lock:
                requests.append((context, available_rooms, reserved_room))
            return NightPlan((reserved_room,) if reserved_room else ('Library', 'Attic', 'Kitchen'))

        with patch.object(self.window.ai_runtime, 'plan_night', side_effect=plan), patch.object(
                game, 'assign_guest_rooms', assign_guest_rooms):
            self.window.run_action_phase()
        self.assertEqual(len(requests), 5)
        assignments = self.window.night_arrivals.destinations
        self.assertEqual(assignments[target], 'Cellar')
        self.assertEqual(sum(room == 'Library' for room in assignments.values()), 2)
        self.assertEqual(sum(room == 'Attic' for room in assignments.values()), 2)
        for context, available, reserved in requests:
            self.assertEqual(tuple(available), self.window.night_rooms)
            self.assertEqual(reserved, 'Cellar' if context.character == 'Dave' else None)
            if context.character != 'Dave':
                self.assertFalse(any('reserved in the Cellar' in record.text for record in context.experiences))
            for name in PLACEMENTS:
                self.assertEqual(any(f'Only {name} remembers' in record.text for record in context.experiences),
                                 name == context.character)
            self.assertFalse(any('Library' in record.text and 'will' in record.text for record in context.experiences))
        dave = next(context for context, _, _ in requests if context.character == 'Dave')
        self.assertTrue(any('reserved in the Cellar' in record.text for record in dave.experiences))

    def test_initial_guest_memory_uses_actual_arrival_time_and_retry_does_not_duplicate(self):
        state = self.open_night()
        event = state.events[0]
        self.assertEqual(event.time, '19:30')
        self.assertEqual(state.clock, '19:45')
        name = self.window.label_for_body(event.body_id)
        expected = f'At {event.time}, you entered the {event.room}.'
        self.assertEqual([record.text for record in self.memories(name)].count(expected), 1)
        self.window.resolve_guest_entry(event, observed=False)
        self.assertEqual([record.text for record in self.memories(name)].count(expected), 1)
        self.assertFalse(any('you entered' in record.text and '19:45' in record.text for record in self.memories(name)))

    def test_witness_flees_physically_reports_to_people_met_and_moves_camera_schedule(self):
        self.window.npc_items = NPCItemState({'Dave': 'camera'})
        self.open_night()

        def react(context, situation, *, trace_scope=None):
            if context.character == 'Dave' and situation.must_leave:
                return NightReaction('leave', ('Library',), None)
            if context.character == 'Dave' and situation.room == 'Library':
                return NightReaction('stay', (), 'Hank is probably sleeping; I heard nothing.')
            return NightReaction('stay', (), None)

        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.enter_settled('Kitchen')
            self.assertEqual(self.window.tactical_night.time, '19:49')
            self.action('attack', 'Hank')
            self.wait_minutes(6)
        self.assertFalse(self.window.characters['Hank']['alive'])
        self.assertNotIn('Dave', self.window.room_assignments['Kitchen'])
        self.assertIn('Dave', self.window.room_assignments['Library'])
        attack, = self.window.night_attacks
        self.assertEqual(attack['time'], '19:50')
        dave = self.memories('Dave')
        self.assertTrue(any('At 19:50' in record.text and 'saw Alex kill Hank' in record.text for record in dave))
        self.assertTrue(any('At 19:51' in record.text and 'headed towards Library' in record.text for record in dave))
        self.assertTrue(any('At 19:52, you entered the Library.' == record.text for record in dave))
        heard = self.memories('Debra', source='room_speech')
        self.assertEqual([record.text for record in heard],
                         ['At 19:52, Dave said in the Library: "Hank is probably sleeping; I heard nothing."'])
        for remote in ('Jerry', 'Owen'):
            self.assertEqual(self.memories(remote, source='room_speech'), [])
        self.assertFalse(any('saw Alex kill Hank' in record.text for record in self.memories('Debra')))
        photo, = self.window.npc_items._photos_by_night[self.window.round_number]
        self.assertEqual(photo.room, 'Library')
        self.assertEqual(photo.captured_at, '19:57')
        self.assertEqual(set(photo.occupants), {'Dave', 'Debra'})
        self.assertNotIn('Hank', photo.occupants)
        self.assertEqual(self.window.night_activity.moves_used(self.window.mind_id('Dave')), 1)
        spoken = self.memories('Dave', source='room_speech')
        self.assertEqual([record.text for record in spoken],
                         ['At 19:52, you said in the Library: "Hank is probably sleeping; I heard nothing."'])
        before = tuple(self.memories('Debra'))
        self.window.advance_reactive_world(20 * 60)
        self.assertEqual(tuple(self.memories('Debra')), before)

    def test_reaction_options_offer_free_destinations_without_other_guests_private_names(self):
        self.open_night()
        body = self.window.body_id('Jerry')
        requests = []

        def react(context, situation, *, trace_scope=None):
            if context.character == 'Jerry':
                requests.append(situation)
                if situation.trigger == 'You heard a sound.':
                    return NightReaction('leave', situation.destinations, None)
            return NightReaction('stay', (), None)

        self.window.notice_night_event(body, 'private-capacity-check', 19 * 60 + 45,
                                       'You heard a sound.', persist=False)
        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            self.window.advance_reactive_world(19 * 60 + 49)
        self.assertNotIn('Kitchen', requests[0].destinations)
        self.assertEqual(requests[0].people_here, ())
        self.assertNotIn('Hank', str(requests[0]))
        self.assertNotIn('Dave', str(requests[0]))
        self.assertEqual(self.window.night_location(body), 'Library')
        self.assertEqual(self.window.room_assignments['Kitchen'], ['Hank', 'Dave'])

    def test_actual_trap_explosion_reaches_attic_before_later_discoverer_arrives(self):
        self.conversation()
        self.arm_optional('booby_trap', room='Kitchen')
        self.open_night()
        self.action('wait')
        self.assertFalse(self.window.characters['Hank']['alive'])
        sound, = [record for record in self.memories('Jerry', source='hearing') if 'explosion' in record.text]
        self.assertIn('At 19:47', sound.text)
        self.assertIn('below you', sound.text)
        self.assertNotIn('Kitchen', sound.text)
        self.assertNotIn('Hank', sound.text)
        heard, = self.memories('Dave', source='hearing')
        self.assertEqual(heard.text, 'At 19:47, you heard an explosion from inside the house.')
        self.assertNotIn('Hank', heard.text)
        self.assertNotIn('Kitchen', heard.text)
        self.assertTrue(any('recognised Hank; their body had been torn apart' in record.text
                            for record in self.memories('Dave', source='eyewitness')))

    def test_sound_reaches_actual_occupants_without_remote_cause_or_room_precision(self):
        self.open_night()
        self.action('wait')
        self.action('wait')
        self.window.emit_night_sound('remote-blast', 'Basement', 19 * 60 + 55, SoundKind.EXPLOSION)
        attic, = [record for record in self.memories('Jerry', source='hearing') if 'explosion' in record.text]
        self.assertIn('At 19:55', attic.text)
        self.assertIn('below you', attic.text)
        for private in ('Basement', 'Alex', 'Hank', 'C4', 'killed'):
            self.assertNotIn(private, attic.text)
        cellar, = [record for record in self.memories('Owen', source='hearing') if 'explosion' in record.text]
        self.assertIn('same floor', cellar.text)
        self.assertNotIn('Basement', cellar.text)
        history = [record.text for record in self.window.history_records]
        self.assertTrue(any('explosion from inside the house' in text for text in history))

    def test_waiting_guest_hears_house_explosion_without_hidden_death_roster(self):
        self.open_night()
        self.window.emit_night_sound('early-blast', 'Basement', 19 * 60 + 44, SoundKind.EXPLOSION)
        heard, = self.memories('Owen', source='hearing')
        self.assertEqual(heard.text, 'At 19:44, you heard an explosion from inside the house.')
        self.assertNotIn('Basement', heard.text)
        self.window.characters['Owen']['alive'] = False
        context = self.window.build_night_context('Jerry')
        self.assertIn('Owen', context.state.alive)
        self.assertNotIn('Owen', context.state.dead)
        self.assertFalse(any('Owen died' in record.text for record in context.public_events))

    def test_camera_due_is_cancelled_during_travel_and_rescheduled_after_arrival(self):
        self.window.npc_items = NPCItemState({'Hank': 'camera'})
        self.open_night()
        self.action('wait')
        body, mind = self.window.body_id('Hank'), self.window.mind_id('Hank')
        self.assertEqual(self.window._camera_due[body], 19 * 60 + 52)
        self.window.notice_night_event(body, 'move-test', 19 * 60 + 50, 'You decide to leave.', persist=False)
        ticket = next(ticket for ticket in self.window.night_activity.pending_tickets() if ticket.mind_id == mind)
        transit = self.window.night_activity.queue_move(ticket, 'Kitchen', 'Library', 19 * 60 + 50)
        self.window.depart_night_guest(transit)
        self.window.night_activity.acknowledge(ticket)
        self.assertNotIn(body, self.window._camera_due)
        self.window.advance_reactive_world(19 * 60 + 52)
        self.assertEqual(self.window._camera_due[body], 19 * 60 + 57)
        self.assertFalse(self.window.npc_items._photos_by_night.get(self.window.round_number))
        self.window.advance_reactive_world(19 * 60 + 57)
        photo, = self.window.npc_items._photos_by_night[self.window.round_number]
        self.assertEqual((photo.room, photo.captured_at), ('Library', '19:57'))

    def test_repeated_meaningful_events_stop_normal_movement_at_cap(self):
        self.open_night()
        body, mind = self.window.body_id('Jerry'), self.window.mind_id('Jerry')

        def move(context, situation, *, trace_scope=None):
            if context.character == 'Jerry' and situation.destinations:
                return NightReaction('leave', situation.destinations, None)
            return NightReaction('stay', (), None)

        with patch.object(self.window.ai_runtime, 'react_night', side_effect=move):
            for index in range(3):
                minute = 19 * 60 + 45 + index * 5
                self.window.advance_reactive_world(minute)
                self.window.notice_night_event(body, f'new-event:{index}', minute, 'You hear a new sound.', persist=False)
                self.window.advance_reactive_world(minute + 4)
        self.assertEqual(self.window.night_activity.moves_used(mind), 2)
        self.assertFalse(self.window.night_activity.can_depart(mind))
        self.assertEqual(self.window.night_activity.transits, ())

    def test_finishing_processes_remaining_arrivals_and_records_actual_final_location(self):
        state = self.open_night()
        self.assertTrue(self.window.conversation_buttons_widget.isHidden())
        self.assertTrue(self.window.interject_input.isHidden())
        self.assertTrue(self.window.say_button.isHidden())
        self.action('end')
        self.assertTrue(state.complete)
        self.assertEqual(self.window._night_world_minute, 20 * 60 + 30)
        self.assertEqual(self.window.phase, 'conversation')
        for control in (self.window.room_buttons_widget, self.window.arrival_clock,
                        self.window.loiter_button, self.window.arrival_status, self.window.night_actions_panel):
            self.assertTrue(control.isHidden())
        self.assertFalse(self.window.message_log.isHidden())
        for name, room in PLACEMENTS.items():
            memories = self.memories(name)
            self.assertTrue(any(record.text == f'At 20:30, you were in the {room}.' for record in memories))
            event = next(event for event in state.events if event.body_id == self.window.body_id(name))
            self.assertEqual(sum(record.text == f'At {event.time}, you entered the {room}.' for record in memories), 1)
        self.assertEqual(len(self.window.night_memory_views), 5)

    def test_real_planning_worker_blocks_controls_then_commits_once_after_retry(self):
        self.conversation()
        self.restore_worker_submission()
        started, release = Event(), Event()
        attempts, lock = {}, Lock()

        def choose(context, rooms, reserved_room=None, *, trace_scope=None):
            with lock:
                attempts[context.character] = attempts.get(context.character, 0) + 1
                attempt = attempts[context.character]
            started.set()
            if not release.wait(3):
                raise AIRequestError('Test gate timed out')
            if context.character == 'Jerry' and attempt == 1:
                raise AIRequestError('Temporary offline failure')
            return NightPlan(tuple(rooms))

        with patch.object(self.window.ai_runtime, 'plan_night', side_effect=choose):
            try:
                self.window.run_action_phase()
                self.wait_until(started.is_set)
                self.assertTrue(self.window.ai_busy)
                self.assertEqual(self.window.phase, 'night_planning')
                self.assertTrue(all(not button.isEnabled() for button in self.window.room_buttons.values()))
                self.assertFalse(any(self.window.room_assignments.values()))
            finally:
                release.set()
            self.wait_until(lambda: not self.window.active_workers)
            self.assertIsNotNone(self.window.retry_action)
            self.assertFalse(self.window.ai_busy)
            self.assertFalse(any(self.window.room_assignments.values()))
            self.window.retry_ai_request()
            self.wait_until(lambda: not self.window.active_workers and self.window.phase == 'action')
        self.assertIsNone(self.window.retry_action)
        self.assertFalse(self.window.ai_busy)
        self.assertEqual(attempts['Jerry'], 2)
        self.assertEqual(len(self.window.night_arrivals.events), 5)
        first = self.window.night_arrivals.events[0]
        memories = self.memories(self.window.label_for_body(first.body_id))
        self.assertEqual(sum(record.text == f'At {first.time}, you entered the {first.room}.' for record in memories), 1)

    def test_final_settling_drains_a_valid_late_transit_before_publishing_morning(self):
        self.open_night()
        self.window.advance_reactive_world(20 * 60 + 29, self.window.finish_tactical_action)
        body, mind = self.window.body_id('Jerry'), self.window.mind_id('Jerry')
        self.window.notice_night_event(body, 'late-departure', 20 * 60 + 29,
                                       'You decide to settle outside.', persist=False)
        ticket = next(ticket for ticket in self.window.night_activity.pending_tickets() if ticket.mind_id == mind)
        transit = self.window.night_activity.queue_move(ticket, 'Attic', 'Outside', 20 * 60 + 29)
        self.window.depart_night_guest(transit)
        self.window.night_activity.acknowledge(ticket)
        self.assertEqual(transit.arrival_minute, 20 * 60 + 31)
        self.action('end')
        self.assertEqual(self.window.phase, 'conversation')
        self.assertEqual(self.window.night_activity.transits, ())
        self.assertIn(body, self.window._night_outside)
        self.assertEqual(self.window._night_world_minute, 20 * 60 + 31)
        view = next(view for view in self.window.night_memory_views if view.body_id == body)
        self.assertTrue(any(record.text == 'At 20:31, you were outside the house.' for record in view.experiences))

    def test_real_planning_worker_discards_identity_stale_result(self):
        self.conversation()
        self.restore_worker_submission()
        started, release = Event(), Event()

        def choose(context, rooms, reserved_room=None, *, trace_scope=None):
            started.set()
            if not release.wait(3):
                raise AIRequestError('Test gate timed out')
            return NightPlan(tuple(rooms))

        with patch.object(self.window.ai_runtime, 'plan_night', side_effect=choose):
            try:
                self.window.run_action_phase()
                self.wait_until(started.is_set)
                self.window.identity_state = self.window.identity_state.clone_appearance(
                    self.window.body_id('Dave'), self.window.body_id('Debra'))
            finally:
                release.set()
            self.wait_until(lambda: not self.window.active_workers)
        self.assertFalse(any(self.window.room_assignments.values()))
        self.assertFalse(self.window.ai_busy)
        self.assertIsNone(self.window.retry_action)
        self.assertEqual(self.window.phase, 'night_planning')

    def test_real_reaction_worker_rejects_stale_clock_result_without_moving_guest(self):
        self.open_night()
        self.restore_worker_submission()
        started, release = Event(), Event()
        body = self.window.body_id('Jerry')

        def react(context, situation, *, trace_scope=None):
            started.set()
            if not release.wait(3):
                raise AIRequestError('Test gate timed out')
            return NightReaction('leave', ('Library',), None)

        with patch.object(self.window.ai_runtime, 'react_night', side_effect=react):
            try:
                self.window.notice_night_event(body, 'worker-observation', 19 * 60 + 45,
                                               'You heard something.', persist=False)
                self.window.advance_reactive_world(19 * 60 + 50)
                self.wait_until(started.is_set)
                self.assertTrue(self.window.ai_busy)
                beats = self.window.tactical_night.remaining
                self.window.tactical_action('wait', (self.window.run_id, self.window.round_number, beats, None))
                self.assertEqual(self.window.tactical_night.remaining, beats)
                self.window._night_world_minute += 1
            finally:
                release.set()
            self.wait_until(lambda: not self.window.active_workers)
        self.assertEqual(self.window.night_location(body), 'Attic')
        self.assertEqual(self.window.night_activity.transits, ())
        self.assertEqual(self.window.night_activity.moves_used(self.window.mind_id('Jerry')), 0)
        self.assertFalse(self.window.ai_busy)


if __name__ == '__main__':
    unittest.main()
