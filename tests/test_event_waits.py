"""Real passive waits stop at player perceptions, preserving causal receipts."""

from fractions import Fraction
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_outdoor_night_world as outdoors
from night_activity import NightTrigger
from dev_trace import TraceRun
from night_behavior import NightBehavior
from ai_runtime import AIRequestError
from night_decisions import NightReaction
from night_perceptions import SoundKind
from tests.night_wait_helpers import set_wait_until, wait_until, end_night


class EventWaitTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    wait_for_workers = fixtures.ItemIntegrationTests.wait_for_workers
    opening = outdoors.OutdoorNightWorldTests.opening

    def wait_once(self, until=None):
        window = self.window
        if until is None:
            set_wait_until(window, window.night_arrivals.deadline_minute)
        else:
            set_wait_until(window, until)
        self.assertTrue(window.loiter_button.isEnabled())
        window.loiter_button.click()
        self.assertFalse(window._tactical_busy)
        self.assertFalse(window._night_work_busy)
        return window.tactical_night.actions[-1]

    def history(self):
        return [record.text for record in self.window.history_records]

    def queue_move(self, person, destination):
        window = self.window
        body, mind = window.body_id(person), window.mind_id(person)
        minute = window._night_world_minute
        window.night_activity.observe(body, mind, NightTrigger('test-choice', minute, 'A real change.'))
        ticket = next(ticket for ticket in window.night_activity.pending_tickets() if ticket.mind_id == mind)
        transit = window.night_activity.queue_move(ticket, window.night_location(body), destination, minute)
        window.night_activity.acknowledge(ticket)
        return transit

    def test_outside_wait_summary_precedes_the_actual_arrival_observation(self):
        window = self.opening()
        first = window.night_arrivals.events[0]
        action = self.wait_once()
        self.assertEqual(window.tactical_night.minute, first.minute - 1)
        self.assertEqual(action.ended_minute, 1500)
        self.assertEqual(action.cost, 0)
        self.assertEqual(window.tactical_night.remaining, 6)
        self.assertEqual(window._night_world_minute, window.tactical_night.minute)
        history = self.history()
        summary = next(index for index, text in enumerate(history) if text.startswith('You waited from'))
        sight = next(index for index, text in enumerate(history) if 'enter the house through the front door' in text)
        self.assertLess(summary, sight)
        self.assertEqual(sum(text.startswith('You waited from') for text in history), 1)
        self.assertFalse(window.settle_observed_night_wait())

    def test_room_arrival_interrupts_custom_wait_and_preserves_its_target(self):
        window = self.opening()
        window.tactical_move('Kitchen')
        first = window.night_arrivals.events[0]
        action = self.wait_once(1440)
        self.assertEqual(window.tactical_night.minute, first.minute)
        self.assertEqual(action.ended_minute, 1440)
        self.assertIn('Hank', window.room_assignments['Kitchen'])
        self.assertNotIn('Dave', window.room_assignments['Kitchen'])
        self.assertEqual(window.night_wait_picker.cap_button.text(), 'No later than 00:00')
        self.assertIsNone(window.night_wait_picker.stage)
        self.assertEqual(window.selected_wait_minute(), 1440)

    def test_hidden_arrivals_do_not_interrupt(self):
        window = self.opening()
        window.tactical_move('Basement')
        before = len(window.history_records)
        target = window.night_arrivals.events[0].minute + 1
        self.wait_once(target)
        self.assertEqual(window.tactical_night.minute, target)
        visible = [record.text for record in window.history_records[before:]]
        self.assertFalse(any('Hank' in text or 'Dave' in text for text in visible))
        self.assertTrue(window.room_assignments['Kitchen'])

    def test_actual_hidden_route_contacts_do_not_interrupt_or_leak(self):
        window = self.opening()
        wait_until(window, 1200)
        self.queue_move('Dave', 'Library')
        self.queue_move('Hank', 'Attic')
        before = len(window.history_records)
        self.wait_once(1210)
        self.assertEqual(window.tactical_night.minute, 1210)
        visible = [record.text for record in window.history_records[before:]]
        self.assertFalse(any('Dave' in text or 'Hank' in text or 'moving from' in text for text in visible))
        private = window.mind_data[window.mind_id('Hank')]['experiences']
        self.assertTrue(any('moving from' in record.text for record in private))

    def test_heard_sound_interrupts_before_any_reaction_request(self):
        window = self.opening()
        wait_until(window, 1200)
        window.tactical_move('Basement')
        minute = window.tactical_night.minute + 2
        window._night_impacts['actual-sound'] = (minute, 0,
            lambda: window.emit_night_sound('actual-sound', 'Kitchen', minute, SoundKind.STRUGGLE))
        reaction_times = []
        def postpone():
            reaction_times.append(window._night_world_minute)
            return False
        with patch.object(window, 'process_night_reactions', side_effect=postpone):
            self.wait_once(1300)
            self.assertTrue(window.night_activity.pending_tickets())
            self.assertEqual(window._night_world_minute, minute)
            self.assertEqual(window.tactical_night.minute, minute)
            self.assertTrue(all(observed < minute for observed in reaction_times))
        history = self.history()
        waited = max(index for index, text in enumerate(history) if text.startswith('You waited from'))
        sound = next(index for index, text in enumerate(history) if 'sounds of a physical struggle' in text)
        self.assertLess(waited, sound)
        self.wait_once(minute + 1)
        self.assertFalse(window.night_activity.pending_tickets())

    def test_untargeted_room_speech_interrupts_and_leaves_speak_available(self):
        window = self.opening()
        wait_until(window, 1200)
        window.tactical_move('Kitchen')
        minute = window.tactical_night.minute + 1
        window._night_impacts['local-line'] = (minute, 2,
            lambda: window.commit_room_speech(window.body_id('Hank'), 'Something has happened.',
                                              'local-line', minute))
        self.wait_once(1300)
        self.assertEqual(window.tactical_night.minute, minute)
        self.assertTrue(window.night_action_buttons['room_speech'].isEnabled())
        self.assertIsNone(window.night_reply_opportunity)
        self.assertFalse(hasattr(window, 'night_reply_pass_button'))

    def test_no_activity_wait_reaches_deadline_without_ending_the_night(self):
        window = self.opening()
        window.tactical_move('Basement')
        self.wait_once()
        self.assertEqual(window.tactical_night.minute, 1500)
        self.assertFalse(window.tactical_night.closed)
        self.assertEqual(window.phase, 'action')
        self.assertFalse(window.loiter_button.isEnabled())
        self.assertTrue(window.night_action_buttons['end'].isEnabled())

    def test_end_night_still_advances_past_unaddressed_perceptions(self):
        window = self.opening()
        end_night(window)
        self.assertEqual(window.phase, 'conversation')
        self.assertEqual(window.tactical_night.minute, 1500)
        self.assertFalse(any(text.startswith('You waited from') for text in self.history()))

    def test_partial_clock_clamps_to_next_minute_and_disables_out_of_range_digits(self):
        window = self.opening()
        picker = window.night_wait_picker
        before = (window.tactical_night.minute, window.tactical_night.remaining,
                  tuple(window.tactical_night.actions))
        picker.cap_button.click()
        picker.hour_buttons[19].click()
        self.assertEqual(window.selected_wait_minute(), 1141)
        self.assertTrue(window.loiter_button.isEnabled())
        picker.tens_buttons[0].click()
        self.assertFalse(picker.minute_buttons[0].isEnabled())
        picker.minute_buttons[0].click()
        self.assertEqual(window.selected_wait_minute(), 1141)
        self.assertEqual((window.tactical_night.minute, window.tactical_night.remaining,
                          tuple(window.tactical_night.actions)), before)
        picker.cancel_editing()
        picker.cap_button.click()
        picker.hour_buttons[1].click()
        self.assertTrue(picker.tens_buttons[0].isEnabled())
        self.assertTrue(all(not button.isEnabled() for digit, button in picker.tens_buttons.items() if digit))
        picker.cancel_editing()
        set_wait_until(window, 1441)
        self.assertEqual(window.selected_wait_minute(), 1441)
        self.assertTrue(window.loiter_button.isEnabled())

    def test_fractional_outside_crossing_has_coherent_history_and_integer_handback(self):
        window = self.opening()
        wait_until(window, 1200)
        window.trace = TraceRun(enabled=True, root=Path(self.temp.name) / 'trace')
        window.trace.start({})
        transit = self.queue_move('Dave', 'Cellar')
        before = len(window.history_records)
        self.wait_once(1400)
        trip = window.night_journeys.get(transit.event_id)
        outside_index = trip.route.index('outside')
        exact = trip.depart_minute + (trip.arrival_minute-trip.depart_minute) * Fraction(outside_index, len(trip.route)-1)
        self.assertNotEqual(exact.denominator, 1)
        self.assertGreaterEqual(window._night_world_minute, exact)
        self.assertIs(type(window._night_world_minute), int)
        texts = [record.text for record in window.history_records[before:]]
        summary = next(index for index, text in enumerate(texts) if text.startswith('You waited from'))
        observation = next(index for index, text in enumerate(texts) if 'go down the outside steps into the Cellar' in text)
        self.assertLess(summary, observation)
        label = window.format_night_time(int(exact))
        self.assertTrue(texts[summary].endswith(f'to {label}.'))
        self.assertTrue(texts[observation].startswith(f'At {label},'))
        self.assertEqual(len([text for text in texts if 'go down the outside steps into the Cellar' in text]), 1)
        self.assertTrue(window.trace.enabled)
        events = [json.loads(line) for line in window.trace.run_dir.joinpath('events.jsonl')
                  .read_text(encoding='utf-8').splitlines()]
        noticed = next(event['payload'] for event in events if event['kind'] == 'action_applied'
                       and event['payload']['action'] == 'night_wait_activity_noticed')
        self.assertEqual(noticed['perceived_time'],
                         {'numerator': exact.numerator, 'denominator': exact.denominator})

    def test_a_same_minute_observation_still_has_a_truthful_wait_entry(self):
        window = self.opening()
        minute = window.tactical_night.minute
        window._night_impacts['immediate-sound'] = (minute, 0,
            lambda: window.emit_night_sound('immediate-sound', 'Kitchen', minute, SoundKind.EXPLOSION))
        before = len(window.history_records)
        self.wait_once(1200)
        texts = [record.text for record in window.history_records[before:]]
        self.assertEqual(texts[0], 'You waited.')
        self.assertIn('explosion', texts[1])
        self.assertEqual(window.tactical_night.minute, minute)

    def test_late_stop_cannot_interrupt_a_new_action_or_a_new_run(self):
        window = self.opening()
        clock = window.tactical_night
        wait = clock.perform('reserved-wait', 'wait', until=1150)
        window.begin_night_wait(wait)
        window._night_until = 1150
        window.notice_wait_activity(1141)
        clock.perform('later-move', 'move', room='Kitchen')
        before = clock.minute
        self.assertFalse(window.settle_observed_night_wait())
        self.assertEqual(clock.minute, before)
        window._night_wait_stop = ((window.run_id, window.round_number, clock,
                                    window.body_id(window.player_name)), wait.receipt_id, 1141)
        old_stop = window._night_wait_stop
        window.run_id = 'another-run'
        self.assertFalse(window.settle_observed_night_wait())
        self.assertEqual(clock.minute, before)
        window.tactical_night = None
        window._night_wait_stop = old_stop
        self.assertFalse(window.settle_observed_night_wait())

    def test_a_dead_player_cannot_receive_a_new_wait_observation(self):
        window = self.opening()
        action = window.tactical_night.perform('pending-wait', 'wait', until=1200)
        window.begin_night_wait(action)
        window._night_until = 1200
        before = tuple(window.history_records)
        window.player_alive = False
        window.notice_wait_activity(1141)
        self.assertIsNone(window._night_wait_stop)
        self.assertEqual(tuple(window.history_records), before)

    def test_reaction_retry_resumes_the_same_wait_and_records_the_actual_endpoint_once(self):
        window = self.opening()
        body, mind = window.body_id('Hank'), window.mind_id('Hank')
        window.night_activity.observe(body, mind, NightTrigger('pending-change', 1140, 'A fictional test event.'))
        self.stack.enter_context(patch.object(window, 'submit_night_decision',
            NightBehavior.submit_night_decision.__get__(window, type(window))))
        with patch.object(window.ai_runtime, 'react_night',
                          side_effect=[AIRequestError('Please retry.'), NightReaction('stay', (), None)]):
            set_wait_until(window, 1300)
            window.loiter_button.click()
            self.wait_for_workers()
            self.assertIsNotNone(window.retry_action)
            original = window.tactical_night.actions[-1]
            self.assertEqual(window._night_world_minute, 1140)
            self.assertEqual(original.ended_minute, 1300)
            window.retry_ai_request()
            self.wait_for_workers()
        self.assertIs(window.tactical_night.actions[-1], original)
        self.assertEqual(window.tactical_night.minute, window.night_arrivals.events[0].minute - 1)
        self.assertEqual(sum(text.startswith('You waited from') for text in self.history()), 1)


if __name__ == '__main__':
    unittest.main()
