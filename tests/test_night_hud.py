"""Actual night HUD hierarchy, responsive geometry and contextual information."""
import unittest
from unittest.mock import patch

from PyQt5.QtCore import QEvent, QPoint
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel

import test_tactical_weapon_contracts as fixtures
from tests.night_wait_helpers import set_wait_until


class NightHUDTests(unittest.TestCase):
    setUpClass = fixtures.TacticalWeaponContracts.__dict__['setUpClass']
    setUp = fixtures.TacticalWeaponContracts.setUp
    tearDown = fixtures.TacticalWeaponContracts.tearDown
    weapon = fixtures.TacticalWeaponContracts.weapon
    open_night = fixtures.TacticalWeaponContracts.open_night
    enter = fixtures.TacticalWeaponContracts.enter

    def open_room(self, weapon='bare'):
        self.open_night(weapon)
        self.enter('Kitchen')
        self.window.showNormal()
        self.window.resize(1280, 720)
        self.app.processEvents()
        QTest.qWait(20)
        return self.window

    def assert_controls_fit(self, width, height):
        window = self.window
        window.resize(width, height)
        self.app.processEvents()
        QTest.qWait(20)
        self.assertEqual((window.width(), window.height()), (width, height))
        controls = [button for button in window.night_action_buttons.values() if not button.isHidden()]
        controls.extend((window.night_inventory_button, window.night_wait_picker.cap_button, window.loiter_button))
        picker = window.night_wait_picker
        if picker.stage is not None:
            controls.extend(button for bank in (picker.hour_buttons, picker.tens_buttons, picker.minute_buttons)
                            for button in bank.values() if button.isVisible())
        for control in controls:
            with self.subTest(control=control.objectName() or control.accessibleName()):
                if window.night_decision_scroll.isAncestorOf(control):
                    window.night_decision_scroll.ensureWidgetVisible(control)
                    viewport = window.night_decision_scroll.viewport()
                else:
                    self.assertTrue(window.night_time_group.isAncestorOf(control))
                    viewport = window.night_time_group
                self.app.processEvents()
                self.assertTrue(viewport.isAncestorOf(control))
                rectangle = control.rect().translated(control.mapTo(viewport, QPoint()))
                self.assertTrue(viewport.rect().contains(rectangle), (rectangle, viewport.rect()))
                if hasattr(control, 'text'):
                    self.assertLessEqual(control.fontMetrics().horizontalAdvance(control.text()), control.width() - 16)
        if height >= 600:
            self.assertEqual(window.night_decision_scroll.verticalScrollBar().maximum(), 0)

    def test_grouped_dock_is_on_the_right_and_log_uses_the_left(self):
        window = self.open_room('knife')
        self.assertTrue(window.house_hud.isAncestorOf(window.night_decision_scroll))
        self.assertFalse(window.house_timeline.isAncestorOf(window.night_decision_scroll))
        self.assertTrue(window.house_timeline.isAncestorOf(window.message_log))
        self.assertTrue(window.night_speech_group.isAncestorOf(window.night_action_buttons['room_speech']))
        self.assertTrue(window.night_actions_group.isAncestorOf(window.night_action_buttons['attack']))
        self.assertTrue(window.night_speech_group.isAncestorOf(window.night_inventory_button))
        self.assertTrue(window.night_time_group.isAncestorOf(window.loiter_button))
        self.assertTrue(window.night_time_group.isAncestorOf(window.night_action_buttons['end']))
        left = window.message_log.mapTo(window, QPoint()).x() + window.message_log.width()
        right = window.house_hud.mapTo(window, QPoint()).x()
        self.assertLess(left, right)
        before = window.night_decision_scroll.mapTo(window, QPoint())
        for index in range(20):
            window.record_history('Visible observation ' + str(index), display=True)
        self.app.processEvents()
        self.assertEqual(window.night_decision_scroll.mapTo(window, QPoint()), before)

    def test_all_weapon_controls_fit_large_to_small_resizes(self):
        for weapon in ('bare', 'knife', 'c4', 'blackmagic'):
            with self.subTest(weapon=weapon):
                window = self.open_room(weapon)
                for width, height in ((2560, 1440), (1920, 1080), (1280, 720), (800, 600)):
                    with self.subTest(size=(width, height)):
                        self.assert_controls_fit(width, height)
                window.restart_game()
                window.start_game()

    def test_custom_clock_is_inline_and_current_location_survives_inspection(self):
        window = self.open_room()
        target = window.tactical_night.minute + 15
        set_wait_until(window, target)
        window.night_wait_picker.cap_button.click()
        self.app.processEvents()
        self.assertTrue(window.night_wait_picker.editor.isVisible())
        self.assertEqual(window.night_wait_picker.stage, 'hour')
        self.assertEqual(window.selected_wait_minute(), target)
        self.assert_controls_fit(1280, 720)
        QApplication.sendEvent(window.house_view.buttons['cellar'], QEvent(QEvent.Enter))
        self.app.processEvents()
        self.assertEqual(window.house_view.info_title.text(), 'CELLAR')
        self.assertEqual(window.arrival_status.text(), 'In the Kitchen.')
        QApplication.sendEvent(window.house_view.buttons['cellar'], QEvent(QEvent.Leave))
        QApplication.sendEvent(window.house_view.buttons['kitchen'], QEvent(QEvent.Enter))
        self.assertIn('You are here.', window.house_view.info_body.text())
        self.assertNotIn('Unavailable.', window.house_view.info_body.text())
        self.assertIn('You are here.', window.house_view.buttons['kitchen'].accessibleDescription())
        self.assertFalse(window.house_view.buttons['kitchen'].isEnabled())

    def test_addressed_notice_uses_speak_without_a_separate_reply_fork(self):
        window = self.open_room()
        body = window.body_id('Hank')
        window.commit_room_speech(body, 'Alex, what did you hear?', 'hud-question',
                                 window._night_world_minute, addressee_body=window.body_id(window.player_name))
        self.assertTrue(window.pause_for_night_reply(active_settled=True))
        self.assertTrue(window.night_reply_panel.isVisible())
        self.assertEqual(window.night_reply_label.text(), 'Hank addressed you.')
        self.assertTrue(window.night_speech_group.isAncestorOf(window.night_reply_label))
        self.assertFalse(hasattr(window, 'night_reply_button'))
        self.assertFalse(hasattr(window, 'night_reply_pass_button'))
        for size in ((1280, 720), (800, 600)):
            self.assert_controls_fit(*size)
            window.night_decision_scroll.ensureWidgetVisible(window.night_reply_label)
            self.app.processEvents()
            viewport = window.night_decision_scroll.viewport()
            rectangle = window.night_reply_label.rect().translated(window.night_reply_label.mapTo(viewport, QPoint()))
            self.assertTrue(viewport.rect().contains(rectangle))

    def test_addressed_notice_does_not_move_speak_or_other_controls(self):
        window = self.open_room()
        speaker = window.body_id('Hank')
        for width, height in ((1280, 720), (2560, 1440), (800, 600)):
            self.assert_controls_fit(width, height)
            controls = (window.night_action_buttons['room_speech'],
                        window.night_action_buttons['attack'], window.loiter_button,
                        window.night_inventory_button)
            before = [control.mapTo(window, QPoint()) for control in controls]
            window.commit_room_speech(speaker, 'Alex, what did you hear?',
                                     'stationary-' + str(width), window._night_world_minute,
                                     addressee_body=window.body_id(window.player_name))
            self.assertTrue(window.pause_for_night_reply(active_settled=True))
            self.app.processEvents()
            QTest.qWait(20)
            self.assertEqual([control.mapTo(window, QPoint()) for control in controls], before)
            self.assert_controls_fit(width, height)
            window.dismiss_night_reply()
            window.refresh_night_actions()
            self.app.processEvents()
            QTest.qWait(20)
            self.assertEqual([control.mapTo(window, QPoint()) for control in controls], before)

    def test_spent_attack_keeps_people_visible_without_an_attack_choice(self):
        window = self.open_room()
        with patch.object(window, 'enqueue_unlock_celebrations'):
            window.night_action_buttons['attack'].click()
        self.assertTrue(window.night_inventory_button.isVisible())
        window.tactical_move('Library')
        self.app.processEvents()
        self.assertTrue(window.night_action_buttons['attack'].isHidden())
        self.assertFalse(window.night_target.isHidden())
        self.assertEqual(window.night_target.currentData(), window.body_id('Debra'))
        self.assertTrue(all(not button.isEnabled() for button in window.night_target.buttons))
        self.assertTrue(window.night_inventory_button.isVisible())
        self.assertTrue(window.night_action_buttons['end'].isVisible())
        self.assert_controls_fit(1280, 720)

    def test_unboxed_controls_and_compact_weapon_keep_their_full_text(self):
        window = self.open_room('knife')
        self.assertFalse(any(label.text() in {'Speech', 'Actions', 'Time'}
                             for label in window.house_hud.findChildren(QLabel)))
        target = window.night_target
        attack = window.night_action_buttons['attack']
        self.assertLessEqual(target.mapTo(window, QPoint()).y() + target.height(),
                             attack.mapTo(window, QPoint()).y())
        speech = window.night_action_buttons['room_speech']
        self.assertEqual(speech.mapTo(window, QPoint()).y(), window.night_inventory_button.mapTo(window, QPoint()).y())
        self.assertLessEqual(speech.mapTo(window, QPoint()).x() + speech.width(),
                             window.night_inventory_button.mapTo(window, QPoint()).x())
        description = window.weapon_action_panel.findChild(QLabel, 'actionWeaponDescription')
        self.assertGreaterEqual(description.height(), description.heightForWidth(description.width()))
        if window.house_sidebar.height() > 0:
            self.assertEqual(window.house_sidebar.verticalScrollBar().maximum(), 0)
        self.assert_controls_fit(800, 600)
        description = window.weapon_action_panel.findChild(QLabel, 'actionWeaponDescription')
        self.assertFalse(description.isHidden())
        self.assertEqual(description.text(), 'Loud. Leaves blood.')
        card = window.night_weapon_disclosure
        self.assertTrue(card.details.isHidden())
        self.assertEqual(card.accessibleDescription(), window.NIGHT_WEAPON_DESCRIPTIONS['knife'])
        card.toggle.click()
        self.app.processEvents()
        self.assertFalse(card.details.isHidden())
        self.assertEqual(card.rules.text(), window.NIGHT_WEAPON_DESCRIPTIONS['knife'])
        self.assertIsNone(window.overlay_host.current_page)
        card.toggle.click()
        self.app.processEvents()
        self.assertEqual(window.house_sidebar.height(), 0)
        for button in window.house_view.buttons.values():
            self.assertTrue(button.accessibleDescription())
            self.assertEqual(button.toolTip(), button.accessibleDescription())


if __name__ == '__main__':
    unittest.main()
