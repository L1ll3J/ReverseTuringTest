"""Offline Qt checks for deferred movement and inspection during settlement."""
import unittest
from contextlib import nullcontext
from time import monotonic

from ai_runtime import AIRequestError
from unittest.mock import patch

from PyQt5 import sip
from PyQt5.QtTest import QTest
import main as game

import test_item_integration as fixtures
import test_night_arrivals_integration as arrivals
from night_intents import MovementIntentSlot


class MovementIntentSlotTests(unittest.TestCase):
    def test_one_slot_and_stale_take(self):
        slot = MovementIntentSlot()
        self.assertTrue(slot.offer('Kitchen', ('run', 1)))
        self.assertFalse(slot.offer('Library', ('run', 1)))
        self.assertEqual(slot.pending.destination, 'Kitchen')
        self.assertIsNone(slot.take(('other', 1)))
        self.assertIsNone(slot.pending)
        slot.offer('Outside', ('run', 1))
        slot.cancel()
        self.assertIsNone(slot.pending)


class NightMovementIntentTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    open_night = arrivals.NightArrivalIntegrationTests.open_night

    def hold_move(self):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        original = w.advance_reactive_world
        pending = []
        def hold(until, continuation=None):
            w._night_work_busy = True
            pending.append((until, continuation))
            w.refresh_night_actions()
        self.stack.enter_context(patch.object(w, 'advance_reactive_world', side_effect=hold))
        w.tactical_move('Kitchen')
        self.assertTrue(w._tactical_busy)
        self.assertEqual(w.tactical_night.remaining, 5)
        def settle():
            until, continuation = pending.pop(0)
            original(until, continuation)
            w.drain_night_movement_intent()
        return w, pending, settle

    def test_second_movement_waits_and_spends_only_at_start(self):
        w, pending, settle = self.hold_move()
        before = (w.tactical_night.minute, w.tactical_night.remaining)
        w.room_buttons['Library'].click()
        self.assertEqual(w.night_movement_intents.pending.destination, 'Library')
        w.tactical_move('Cellar')
        self.assertEqual(w.night_movement_intents.pending.destination, 'Library')
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.assertEqual(len(pending), 1)
        self.assertFalse(w.night_action_buttons['attack'].isEnabled())
        self.assertFalse(w.can_use_items())
        stamp = (w.run_id, w.round_number, w.tactical_night.remaining, w.tactical_night.location)
        w.tactical_action('attack', stamp)
        self.assertEqual(len(w.night_attacks), 0)
        settle()
        self.assertIsNone(w.night_movement_intents.pending)
        self.assertEqual(w.tactical_night.location, 'Library')
        self.assertEqual(w.tactical_night.remaining, before[1] - 1)
        self.assertEqual(len(pending), 1)
        settle()
        self.assertEqual(w.night_arrivals.committed_room, 'Library')

    def test_cancel_queued_movement_never_spends(self):
        w, pending, settle = self.hold_move()
        w.tactical_move('Library')
        w.night_movement_cancel.click()
        self.assertIsNone(w.night_movement_intents.pending)
        settle()
        self.assertEqual(w.tactical_night.location, 'Kitchen')
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertEqual(pending, [])

    def test_invalidated_intent_is_discarded(self):
        for invalidation in ('run', 'day', 'clock', 'closed', 'destination', 'location', 'body'):
            with self.subTest(invalidation=invalidation):
                w = self.window
                w._tactical_busy = False
                w._night_work_busy = False
                w.night_movement_intents.cancel()
                self.open_night(initial_count=3, settled=True)
                w._tactical_busy = w._night_work_busy = True
                w.tactical_move('Library')
                self.assertIsNotNone(w.night_movement_intents.pending)
                before = w.tactical_night.remaining
                if invalidation == 'run':
                    w.run_id += '-other'
                elif invalidation == 'day':
                    w.round_number += 1
                elif invalidation == 'clock':
                    w.tactical_night._minute += 1
                elif invalidation == 'closed':
                    w.tactical_night._closed = True
                elif invalidation == 'destination':
                    w.old_crime_scenes.append('Library')
                elif invalidation == 'location':
                    w.tactical_night._location = 'Cellar'
                w._tactical_busy = w._night_work_busy = False
                with (patch.object(w, 'body_id', return_value='other-body')
                      if invalidation == 'body' else nullcontext()):
                    w.drain_night_movement_intent()
                self.assertIsNone(w.night_movement_intents.pending)
                self.assertEqual(w.tactical_night.remaining, before)
                # Restore control state before creating the next fixture night.
                w.old_crime_scenes = []

    def test_inventory_inspection_and_transcript_do_not_start_queued_move(self):
        w, pending, settle = self.hold_move()
        w.inventory.grant('banana')
        w.tactical_move('Library')
        before = (w.tactical_night.remaining, w.tactical_night.minute, len(w.history_records))
        w.open_inventory()
        page = w.inventory_page
        self.assertIs(w.overlay_host.current_page, page)
        self.assertTrue(w.inventory_button.isEnabled())
        self.assertTrue(all(not button.isEnabled() for button in page.use_buttons.values()))
        self.assertTrue(all(box.count() == 0 for box in page.target_boxes.values()))
        w.show_transcript()
        self.assertIs(w.overlay_host.current_page, page)
        self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute, len(w.history_records)), before)
        settle()
        self.assertIs(w.overlay_host.current_page, page)
        self.assertEqual(w.tactical_night.remaining, before[0])
        self.assertEqual(pending, [])
        w.overlay_host.close_page()
        QTest.qWait(5)
        self.assertEqual(w.tactical_night.location, 'Library')
        self.assertEqual(len(pending), 1)
        w.show_transcript()
        self.assertIs(w.overlay_host.current_page, w.transcript_page)
        self.assertEqual(w.transcript_page.records, tuple(w.history_records))

    def test_actual_failed_worker_keeps_queue_until_explicit_retry(self):
        w, pending, settle = self.hold_move()
        calls = []
        def operation(scope=None):
            calls.append('attempt')
            if len(calls) == 1:
                raise AIRequestError('Offline failure')
            return 'ready'
        w.start_ai_request(operation, lambda result: settle(), 'Movement in the house.',
                           trace_task='night_reaction')
        w.tactical_move('Library')
        def wait_idle():
            deadline = monotonic() + 4
            while w.ai_busy and monotonic() < deadline:
                QTest.qWait(5)
            self.assertFalse(w.ai_busy)
        wait_idle()
        self.assertIsNotNone(w.retry_action)
        self.assertEqual(calls, ['attempt'])
        w.drain_night_movement_intent()
        QTest.qWait(10)
        self.assertEqual(calls, ['attempt'])
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertEqual(w.night_movement_intents.pending.destination, 'Library')
        w.retry_ai_request()
        wait_idle()
        self.assertEqual(calls, ['attempt', 'attempt'])
        self.assertEqual(w.tactical_night.location, 'Library')
        self.assertEqual(w.tactical_night.remaining, 4)
        self.assertEqual(len(pending), 1)

    def test_open_inventory_survives_busy_transition_with_use_disabled(self):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        entry = w.inventory.grant('banana')
        w.tactical_move('Kitchen')
        w.open_inventory()
        page = w.inventory_page
        self.assertTrue(page.use_buttons[entry.instance_id].isEnabled())
        w.ai_busy = True
        w.update_inventory_button()
        self.assertIs(w.overlay_host.current_page, page)
        self.assertFalse(page.use_buttons[entry.instance_id].isEnabled())
        w.ai_busy = False
        w.update_inventory_button()
        self.assertFalse(page.use_buttons[entry.instance_id].isEnabled())

    def test_deferred_drain_cannot_run_after_native_window_destruction(self):
        # A Python closure can outlive its wrapped QWidget. Deferred movement
        # must instead share the native owner's lifetime.
        other = game.GameWindow()
        other.phase = 'action'
        other.night_movement_intents.offer('Library', ())
        calls = []
        with patch.object(other, 'drain_night_movement_intent', side_effect=lambda: calls.append('drain')):
            other.overlay_page_closed('Transcript')
            sip.delete(other)
            QTest.qWait(5)
        self.assertEqual(calls, [])

    def test_reset_invalidates_deferred_drain_before_next_run(self):
        w, pending, settle = self.hold_move()
        w.tactical_move('Library')
        with patch.object(w, 'drain_night_movement_intent') as drain:
            w.overlay_page_closed('Transcript')
            w.reset_run_state()
            QTest.qWait(5)
        drain.assert_not_called()

    def test_retry_blocks_dispatch_and_reset_clears_slot(self):
        w, pending, settle = self.hold_move()
        w.tactical_move('Library')
        w.retry_action = lambda: None
        settle()
        self.assertIsNotNone(w.night_movement_intents.pending)
        self.assertEqual(w.tactical_night.remaining, 5)
        self.assertEqual(pending, [])
        w.retry_action = None
        w.drain_night_movement_intent()
        self.assertEqual(w.tactical_night.remaining, 4)
        self.assertEqual(len(pending), 1)
        w.tactical_move('Cellar')
        self.assertIsNotNone(w.night_movement_intents.pending)
        w.reset_run_state()
        self.assertIsNone(w.night_movement_intents.pending)
        w.drain_night_movement_intent()


if __name__ == '__main__':
    unittest.main()
