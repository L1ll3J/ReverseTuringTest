"""Night choices reflect current legal actions and visible arrival opportunities."""
import unittest

from PyQt5.QtCore import QPoint
from PyQt5.QtTest import QTest
from tests.night_wait_helpers import wait_until, set_wait_until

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

    def test_activity_is_default_inside_and_outside_and_custom_time_remains_explicit(self):
        w = self.opening()
        self.assertEqual(w.selected_wait_minute(), w.night_arrivals.deadline_minute)
        self.assertFalse(hasattr(w, 'night_wait_choice'))
        w.tactical_move('Kitchen')
        self.assertEqual(w.selected_wait_minute(), w.night_arrivals.deadline_minute)
        self.assertTrue(w.loiter_button.isEnabled())
        target = w.tactical_night.minute + 15
        set_wait_until(w, target)
        w.tactical_move('Outside')
        self.assertIsNone(w.night_wait_picker.stage)
        self.assertEqual(w.selected_wait_minute(), target)

    def test_partial_clock_is_immediately_usable_without_advancing_the_world(self):
        w = self.opening()
        before = (w.tactical_night.minute, w.tactical_night.remaining)
        picker = w.night_wait_picker
        picker.cap_button.click()
        self.assertEqual(w.selected_wait_minute(), w.night_arrivals.deadline_minute)
        picker.hour_buttons[21].click()
        self.assertEqual(picker.stage, 'tens')
        self.assertEqual(w.selected_wait_minute(), 1260)
        picker.tens_buttons[30].click()
        self.assertEqual(picker.stage, 'minute')
        self.assertEqual(w.selected_wait_minute(), 1290)
        self.assertTrue(w.loiter_button.isEnabled())
        picker.cancel_editing()
        self.assertEqual(w.selected_wait_minute(), w.night_arrivals.deadline_minute)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)

    def test_wait_modes_remain_available_after_all_guests_have_entered(self):
        w = self.opening()
        wait_until(w, max(event.minute for event in w.night_arrivals.events) + 1)
        self.assertTrue(w.night_arrivals.complete)
        set_wait_until(w, w.night_arrivals.deadline_minute)
        self.assertTrue(w.loiter_button.isEnabled())
        set_wait_until(w, w.tactical_night.minute + 5)
        self.assertTrue(w.loiter_button.isEnabled())

    def test_spent_stopwatch_attack_keeps_visible_people_without_target_selection(self):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        w.selected_weapon = self.weapon('stopwatch')
        w.tactical_move('Kitchen')
        self.assertFalse(w.night_target.isHidden())
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id('Hank')))
        w.night_action_buttons['attack'].click()
        self.assertFalse(w.characters['Hank']['alive'])
        arrivals.dismiss_unlocks(self)
        w.tactical_move('Library')
        self.assertTrue(w.characters['Debra']['alive'])
        self.assertGreater(w.night_target.count(), 0)
        self.assertTrue(w.night_action_buttons['attack'].isHidden())
        self.assertFalse(w.night_target.isHidden())
        self.assertTrue(all(not button.isEnabled() for button in w.night_target.buttons))
        self.assertTrue(w.night_controlled.isHidden())
        self.assertTrue(w.night_target_label.isHidden())

    def test_love_group_action_keeps_visible_people_without_target_selection(self):
        self.open_night(initial_count=3, settled=True)
        w = self.window
        w.selected_weapon = self.weapon('love')
        w.tactical_move('Kitchen')
        self.assertFalse(w.night_action_buttons['socialize'].isHidden())
        self.assertFalse(w.night_target.isHidden())
        self.assertTrue(all(not button.isEnabled() for button in w.night_target.buttons))
        w.night_action_buttons['socialize'].click()
        for name in ('Hank', 'Dave'):
            self.assertTrue(any('feel warmly' in record.text for record in w.characters[name]['dispositions']))
        self.assertFalse(w.night_target.isHidden())
        self.assertTrue(all(not button.isEnabled() for button in w.night_target.buttons))

    def test_earned_basic_bonus_keeps_a_real_target_selector_after_weapon_is_spent(self):
        self.test_spent_stopwatch_attack_keeps_visible_people_without_target_selection()
        w = self.window
        w.item_rules._bonus_actions = 1
        w.item_rules._bonus_action_day = w.round_number
        w.refresh_night_actions()
        self.assertFalse(w.night_action_buttons['bonus_attack'].isHidden())
        self.assertFalse(w.night_target.isHidden())
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id('Debra')))
        before = w.tactical_night.remaining
        w.night_action_buttons['bonus_attack'].click()
        self.assertFalse(w.characters['Debra']['alive'])
        self.assertEqual(w.tactical_night.remaining, before)

    def use_targeted_inventory_item_during_question(self, item_id):
        w, minute = self.fleeing_question()
        w.night_action_buttons['room_speech'].click()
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
        self.assertIsNone(w.night_reply_opportunity)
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

    def test_full_height_log_is_separate_from_right_choices_and_keeps_reading_position(self):
        w, _ = self.fleeing_question()
        w.resize(2560, 1440)
        self.app.processEvents()
        self.assertIs(w.message_log.parentWidget(), w.house_timeline)
        self.assertFalse(w.house_timeline.isAncestorOf(w.night_decision_scroll))
        self.assertTrue(w.house_hud.isAncestorOf(w.night_decision_scroll))
        self.assertGreater(w.message_log.height(), w.night_decision_scroll.height())
        w.resize(1280, 720)
        self.app.processEvents()
        self.assertEqual(w.night_decision_scroll.verticalScrollBar().maximum(), 0)
        for index in range(25):
            w.record_history(f'Visible observation {index}: a person crossed the hall.', display=True)
        self.app.processEvents()
        bar = w.message_log.editor.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(0)
        w.record_history('A later observation while reading earlier entries.', display=True)
        self.app.processEvents()
        self.assertEqual(bar.value(), 0)
        w.message_log.jump_to_latest()
        self.assertEqual(bar.value(), bar.maximum())
        record = w.record_history('I have one more question.', kind='speech', speaker='Hank', display=True)
        self.assertEqual(w.message_log.revealing_record_id, record.record_id)
        self.app.processEvents()
        self.assertIn(record.text, w.message_log.editor.toPlainText())

    def test_question_and_immediate_attack_are_in_the_same_visible_decision_area(self):
        w, _ = self.fleeing_question()
        for width, height in ((800, 600), (1280, 720), (2560, 1440)):
            with self.subTest(size=(width, height)):
                w.resize(width, height)
                self.app.processEvents()
                QTest.qWait(20)
                self.assertEqual((w.width(), w.height()), (width, height))
                viewport = w.night_decision_scroll.viewport()
                for widget in (w.night_reply_label, w.night_action_buttons['room_speech'],
                               w.night_target, w.night_action_buttons['attack']):
                    point = widget.mapTo(viewport, QPoint())
                    self.assertTrue(viewport.rect().contains(widget.rect().translated(point)),
                                    (widget.objectName(), point, widget.size(), viewport.size()))
                self.assertGreaterEqual(w.night_action_buttons['attack'].height(), w.night_action_buttons['attack'].fontMetrics().height() + 10)
                self.assertTrue(w.can_use_items())
                self.assertTrue(w.tactical_available())


del OutdoorNightWorldTests, NightReplyGameplayTests

if __name__ == '__main__':
    unittest.main()
