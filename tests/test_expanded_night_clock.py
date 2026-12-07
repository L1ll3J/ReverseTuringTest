"""Expanded production evenings, causal midnight history and bounded waiting."""
import random
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import main as game
import test_item_integration as fixtures
from night_activity import NightActivity, NightFact, NightTrigger
from night_arrivals import NightArrivals
from night_decisions import NightSituation, render_night_situation
from night_perceptions import SoundEvent, SoundKind
from night_time import clock_time_in_night, format_night_time
from tactical_night import TacticalNight
from tests.night_wait_helpers import wait_until, wait_for_activity, set_wait_until, end_night


class EveningClockTests(unittest.TestCase):
    def test_schedule_is_spread_and_sampled_once_then_replayed(self):
        rooms = dict(zip(('one', 'two', 'three', 'four', 'five'),
                         ('Attic', 'Kitchen', 'Library', 'Basement', 'Cellar')))
        a = NightArrivals(1, rooms, rng=random.Random(7), initial_count=1)
        b = NightArrivals(1, rooms, rng=random.Random(7), initial_count=1)
        self.assertEqual(a.events, b.events)
        self.assertEqual(a.events[0].minute, 19 * 60)
        self.assertGreaterEqual(a.events[-1].minute - a.events[0].minute, 120)
        self.assertLess(a.events[-1].minute, a.deadline_minute)
        event = a.advance('wait')
        self.assertIs(a.advance('wait'), event)
        self.assertEqual(a.cursor, 2)
        self.assertEqual(a.events, b.events)

    def test_wait_elapsed_time_is_independent_from_action_allowance_and_retries(self):
        night = TacticalNight(1, start_minute=19 * 60, deadline_minute=25 * 60)
        move = night.perform('enter', 'move', room='Kitchen')
        self.assertEqual(move.ended_minute - move.started_minute, 1)
        wait = night.perform('midnight', 'wait', until=24 * 60)
        self.assertEqual((wait.cost, night.remaining, night.time), (0, 5, '00:00'))
        self.assertIs(night.perform('midnight', 'wait', until=24 * 60), wait)
        self.assertEqual(night.remaining, 5)
        attack = night.perform('attack', 'attack')
        self.assertEqual(attack.started_minute, 24 * 60)
        self.assertEqual(night.time, '00:02')
        end = night.finish('end')
        self.assertEqual((end.ended_minute, night.time), (25 * 60, '01:00'))
        self.assertIs(night.finish('end'), end)
        self.assertFalse(night.can_perform('wait'))

    def test_invalid_wait_is_atomic_and_cannot_extend_deadline_or_teleport(self):
        night = TacticalNight(1, deadline_minute=1500)
        for action, until in [('move', 1300), ('wait', 1140), ('wait', 1501), ('wait', True)]:
            before = dict(night.__dict__)
            self.assertFalse(night.can_perform(action, room='Kitchen' if action == 'move' else None, until=until))
            with self.assertRaises(ValueError):
                night.perform('bad', action, room='Kitchen' if action == 'move' else None, until=until)
            self.assertEqual(night.__dict__, before)

    def test_actual_midnight_observations_transits_and_reports_keep_causal_minutes(self):
        state = NightActivity(1)
        trigger = NightTrigger('attack', 1439, 'You heard a struggle.')
        fact = NightFact('attack', 1439, 'At 23:59, I heard a struggle.')
        state.observe('body', 'mind', trigger, fact=fact)
        ticket, = state.pending_tickets()
        transit = state.queue_move(ticket, 'Attic', 'Kitchen', 1439, share=True)
        self.assertEqual(transit.arrival_minute, 1441)
        state.acknowledge(ticket)
        state.arrive(transit.event_id)
        report, = state.deliver('mind', 'Dave', (('listener', 'listener-mind'),), 1441)
        self.assertIn('At 00:01, Dave told you:', report.memory.text)
        situation = NightSituation(1441, 'Kitchen', ('Attic',), (), 'You heard a struggle.')
        tree = ET.fromstring(render_night_situation(situation))
        self.assertEqual(tree.findtext('night_hours/current_time'), '00:01')
        self.assertEqual(tree.findtext('night_hours/usual_bedtime'), '01:00')
        self.assertEqual(SoundEvent('sound', 1, 'Kitchen', 1441, SoundKind.STRUGGLE).time, '00:01')
        self.assertEqual(clock_time_in_night('00:01'), 1441)
        self.assertEqual(format_night_time(1500), '01:00')


class EveningGameplayTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon

    def evening(self):
        w = self.window
        placements = {w.body_id(name): room for name, room in (
            ('Hank', 'Kitchen'), ('Dave', 'Kitchen'), ('Jerry', 'Attic'),
            ('Debra', 'Library'), ('Owen', 'Cellar'))}
        with patch.object(w, 'resolve_night_placements', return_value=placements), patch.object(
            game, 'NightArrivals', side_effect=lambda night, assigned: NightArrivals(
                night, assigned, rng=random.Random(3), initial_count=0)):
            w.select_weapon_and_start(self.weapon())
        if w.item_drafts.pending_offer is not None:
            w.skip_item_offer(w.item_drafts.pending_offer.offer_id)
        return w

    def wait(self, choice):
        w = self.window
        if choice == 'activity':
            wait_for_activity(w)
        else:
            wait_until(w, choice)

    def test_next_arrival_and_midnight_waits_advance_actual_world_without_routine_ai_churn(self):
        with patch.object(game.AIRuntime, 'react_night') as reactions:
            w = self.evening()
            self.assertEqual(w.tactical_night.remaining, 6)
            first = w.night_arrivals.events[w.night_arrivals.cursor].minute
            self.wait('activity')
            self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), (first - 1, 6))
            self.wait(24 * 60)
            self.assertEqual(w.night_arrivals.clock, '00:00')
            self.assertTrue(w.night_arrivals.complete)
            self.assertEqual(w.tactical_night.remaining, 6)
            reactions.assert_not_called()
            self.assertTrue(all(w.characters[name]['experiences'] for name in w.characters))

    def test_expired_cap_advances_to_next_minute_and_deadline_remains_selectable(self):
        w = self.evening()
        self.wait(24 * 60)
        self.assertTrue(w.loiter_button.isEnabled())
        self.assertEqual(w.selected_wait_minute(), 1441)
        self.assertEqual(w.night_wait_picker.cap_button.text(), 'No later than 00:01')
        self.assertTrue(w.night_wait_picker.cap_button.isEnabled())
        set_wait_until(w, w.night_arrivals.deadline_minute)
        self.assertTrue(w.loiter_button.isEnabled())
        wait_until(w, w.night_arrivals.deadline_minute)
        self.assertEqual(w.night_arrivals.clock, '01:00')
        self.assertEqual(w.tactical_night.remaining, 6)
        self.assertFalse(w.loiter_button.isEnabled())
        self.assertTrue(w.night_action_buttons['end'].isEnabled())

    def test_activity_wait_inside_does_not_reveal_a_hidden_arrival_time(self):
        w = self.evening()
        w.choose_room('Kitchen')
        self.assertFalse(hasattr(w, 'night_wait_choice'))
        self.assertEqual(w.night_wait_picker.cap_button.text(), 'No later than 01:00')
        self.assertTrue(w.loiter_button.isEnabled())
        self.assertEqual(w.selected_wait_minute(), w.night_arrivals.deadline_minute)
        set_wait_until(w, w.tactical_night.minute + 5)
        self.assertEqual(w.selected_wait_minute(), w.tactical_night.minute + 5)

    def test_activity_wait_remains_available_after_the_last_guest_arrives(self):
        w = self.evening()
        self.wait(24 * 60)
        self.assertTrue(w.night_arrivals.complete)
        set_wait_until(w, w.night_arrivals.deadline_minute)
        self.assertTrue(w.loiter_button.isEnabled())
        self.assertEqual(w.selected_wait_minute(), w.night_arrivals.deadline_minute)

    def test_past_clock_buttons_are_disabled_without_advancing_the_world(self):
        w = self.evening()
        self.wait(24 * 60)
        before = (w.tactical_night.minute, w.tactical_night.remaining)
        picker = w.night_wait_picker
        picker.cap_button.click()
        for hour in (19, 20, 21, 22, 23):
            self.assertFalse(picker.hour_buttons[hour].isEnabled())
            picker.hour_buttons[hour].click()
        self.assertEqual(picker.stage, 'hour')
        self.assertEqual(w.selected_wait_minute(), 1441)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)

    def test_end_night_reaches_one_am_and_persists_real_final_locations(self):
        w = self.evening()
        end_night(w)
        self.assertEqual(w.phase, 'conversation')
        self.assertEqual(w.tactical_night.minute, 1500)
        self.assertEqual(w.night_arrivals.clock, '01:00')
        self.assertEqual(w._night_world_minute, 1500)
        for name, data in w.characters.items():
            self.assertTrue(any(record.text.startswith('At 01:00, you were ') for record in data['experiences']), name)

    def test_attack_after_midnight_has_real_minute_and_immediate_safe_departure(self):
        w = self.evening()
        self.wait(24 * 60)
        w.choose_room('Kitchen')
        if w.item_drafts.pending_offer is not None:
            w.skip_item_offer(w.item_drafts.pending_offer.offer_id)
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id('Hank')))
        w.night_action_buttons['attack'].click()
        attack, = w.night_attacks
        self.assertEqual(attack['minute'], 1442)
        self.assertEqual(attack['time'], '00:02')
        dave = w.characters['Dave']['experiences']
        self.assertTrue(any('At 00:02, you saw Alex kill Hank' in record.text for record in dave))
        self.assertTrue(any('At 00:03, you left the Kitchen' in record.text for record in dave))
        self.assertFalse(any('24:' in record.text or '25:' in record.text for record in dave))


if __name__ == '__main__':
    unittest.main()
