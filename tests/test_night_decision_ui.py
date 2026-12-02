"""Night choices reflect current legal actions and visible arrival opportunities."""
import unittest

from PyQt5.QtCore import QPoint

import test_item_integration as fixtures
import test_night_arrivals_integration as arrivals
from test_outdoor_night_world import OutdoorNightWorldTests
from test_night_reply_gameplay import NightReplyGameplayTests


class NightDecisionUITests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    opening = OutdoorNightWorldTests.opening
    open_night = arrivals.NightArrivalIntegrationTests.open_night
    fleeing_question = NightReplyGameplayTests.fleeing_question

    def test_initial_wait_prefers_next_arrival_and_inside_removes_it_with_a_valid_fallback(self):
        w = self.opening()
        self.assertEqual(w.night_wait_choice.currentData(), 'next')
        w.tactical_move('Kitchen')
        self.assertEqual(w.night_wait_choice.findData('next'), -1)
        self.assertEqual(w.night_wait_choice.currentData(), '5')
        self.assertTrue(w.loiter_button.isEnabled())
        w.night_wait_choice.setCurrentIndex(w.night_wait_choice.findData('15'))
        w.tactical_move('Outside')
        self.assertGreaterEqual(w.night_wait_choice.findData('next'), 0)
        self.assertEqual(w.night_wait_choice.currentData(), '15')

    def test_last_pending_departure_removes_next_and_keeps_timed_wait_available(self):
        w = self.opening()
        for _ in range(10):
            if w.night_wait_choice.currentData() != 'next':
                break
            self.assertTrue(w.loiter_button.isEnabled())
            w.loiter_button.click()
        self.assertEqual(w.night_wait_choice.findData('next'), -1)
        self.assertEqual(w.night_wait_choice.currentData(), '5')
        self.assertTrue(w.loiter_button.isEnabled())
        w.loiter_button.click()
        self.assertTrue(w.night_arrivals.complete)
        self.assertEqual(w.night_wait_choice.findData('next'), -1)
        self.assertTrue(w.loiter_button.isEnabled())

    def test_spent_stopwatch_attack_hides_unused_target_selector(self):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        w.selected_weapon = self.weapon('stopwatch')
        w.tactical_move('Kitchen')
        self.assertFalse(w.night_target.isHidden())
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id('Hank')))
        w.night_action_buttons['attack'].click()
        self.assertFalse(w.characters['Hank']['alive'])
        self.assertTrue(w.night_action_buttons['attack'].isHidden())
        self.assertTrue(w.night_target.isHidden())
        self.assertTrue(w.night_controlled.isHidden())
        self.assertTrue(w.night_target_label.isHidden())

    def use_targeted_inventory_item_during_question(self, item_id):
        w, minute = self.fleeing_question()
        w.night_reply_button.click()
        stale_reply = w.overlay_host.current_page
        stale_reply.cancelled.emit()
        entry = w.inventory.grant(item_id)
        w.night_inventory_button.click()
        inventory = w.overlay_host.current_page
        target = inventory.target_boxes[entry.instance_id]
        target.setCurrentIndex(target.findData(w.body_id('Hank')))
        self.assertTrue(inventory.use_buttons[entry.instance_id].isEnabled())
        inventory.use_buttons[entry.instance_id].click()
        self.assertNotIn(entry.instance_id, {held.instance_id for held in w.inventory.entries})
        self.assertEqual((w.tactical_night.remaining, w._night_world_minute), (4, minute + 1))
        before = len(w.history_records), w.tactical_night.minute, w.tactical_night.remaining
        stale_reply.submitted.emit('This belonged to the previous scene.')
        self.assertEqual((len(w.history_records), w.tactical_night.minute, w.tactical_night.remaining), before)
        self.assertFalse(w._night_reply_paused)
        self.assertIsNone(w.night_reply_budget.pending)
        self.assertTrue(w.tactical_available())
        return w

    def test_conversation_only_soul_remains_unconsumed_at_a_night_question(self):
        w, _ = self.fleeing_question()
        entry = w.inventory.grant('soul')
        before = (w.identity_state, w.tactical_night.minute, w.tactical_night.remaining)
        w.night_inventory_button.click()
        page = w.overlay_host.current_page
        self.assertFalse(page.use_buttons[entry.instance_id].isEnabled())
        self.assertFalse(w.use_inventory_item(entry.instance_id, w.body_id('Hank')))
        self.assertEqual((w.identity_state, w.tactical_night.minute, w.tactical_night.remaining), before)
        self.assertIn(entry.instance_id, {held.instance_id for held in w.inventory.entries})
        w.overlay_host.close_page()
        self.assertTrue(w._night_reply_paused)
        self.assertTrue(w.tactical_available())

    def test_muffle_can_replace_reply_without_leaving_the_night_locked(self):
        target_body = self.window.body_id('Hank')
        w = self.use_targeted_inventory_item_during_question('muffle')
        self.assertTrue(w.item_rules.is_muffled(target_body))
        self.assertTrue(w.player_alive)

    def test_question_and_immediate_attack_are_in_the_same_visible_decision_area(self):
        w, _ = self.fleeing_question()
        for width, height in ((800, 600), (1280, 720), (2560, 1440)):
            with self.subTest(size=(width, height)):
                w.resize(width, height)
                self.app.processEvents()
                viewport = w.night_decision_scroll.viewport()
                for widget in (w.night_reply_label, w.night_reply_button,
                               w.night_target, w.night_action_buttons['attack']):
                    point = widget.mapTo(viewport, QPoint())
                    self.assertTrue(viewport.rect().contains(widget.rect().translated(point)),
                                    (widget.objectName(), point, widget.size(), viewport.size()))
                self.assertTrue(w.can_use_items())
                self.assertTrue(w.tactical_available())


del OutdoorNightWorldTests, NightReplyGameplayTests

if __name__ == '__main__':
    unittest.main()
