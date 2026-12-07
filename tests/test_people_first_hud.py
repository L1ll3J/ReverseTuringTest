"""The people-first HUD selects actual bodies and keeps details deliberate."""
import unittest
from unittest.mock import patch

from PyQt5.QtCore import QEvent, QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QStyle, QStyleOptionButton

import test_night_hud as fixtures
import test_outdoor_night_world as outdoor
from night_hud_ui import NightPeoplePicker, WEAPON_WHISPERS


class PeopleFirstHUDTests(unittest.TestCase):
    setUpClass = fixtures.NightHUDTests.__dict__['setUpClass']
    setUp = fixtures.NightHUDTests.setUp
    tearDown = fixtures.NightHUDTests.tearDown
    weapon = fixtures.NightHUDTests.weapon
    open_night = fixtures.NightHUDTests.open_night
    enter = fixtures.NightHUDTests.enter
    open_room = fixtures.NightHUDTests.open_room
    opening = outdoor.OutdoorNightWorldTests.opening

    def assert_middle_controls_reachable(self, window):
        area = window.night_decision_scroll
        for control in (window.night_controlled, window.night_target,
                        window.night_action_buttons['attack'], window.weapon_action_panel,
                        window.night_action_buttons['room_speech'], window.night_inventory_button):
            if control.isVisible():
                area.ensureWidgetVisible(control)
                self.app.processEvents()
                rect = control.rect().translated(control.mapTo(area.viewport(), QPoint()))
                self.assertTrue(area.viewport().rect().contains(rect), (rect, area.viewport().rect()))
        self.assertEqual(area.horizontalScrollBar().maximum(), 0)

    def test_people_rows_choose_canonical_target_and_attack_that_person(self):
        w = self.open_room('knife')
        picker = w.night_target
        target = w.body_id('Dave')
        picker.buttons[picker.findData(target)].click()
        self.assertEqual(picker.currentData(), target)
        self.assertIn('Dave', w.night_action_buttons['attack'].text())
        with patch.object(w, 'enqueue_unlock_celebrations'):
            w.night_action_buttons['attack'].click()
        self.assertFalse(w.characters['Dave']['alive'])
        self.assertTrue(w.characters['Hank']['alive'])

    def test_unmodified_refresh_keeps_rows_focus_and_target_identity(self):
        w = self.open_room()
        picker = w.night_target
        index = picker.findData(w.body_id('Dave'))
        button = picker.buttons[index]
        button.click()
        w.activateWindow()
        w.raise_()
        button.setFocus(Qt.OtherFocusReason)
        self.app.processEvents()
        w.refresh_night_actions()
        self.app.processEvents()
        self.assertIs(picker.buttons[index], button)
        self.assertEqual(picker.currentData(), w.body_id('Dave'))
        self.assertTrue(button.hasFocus())

    def test_stale_row_click_cannot_retarget_a_refreshed_occupant(self):
        w = self.open_room()
        picker = w.night_target
        old = picker.buttons[picker.findData(w.body_id('Dave'))]
        picker.set_people([('Someone else', 'other-body'), ('Last', 'last-body')])
        picker.setCurrentIndex(0)
        old.clicked.emit()
        self.assertEqual(picker.currentData(), 'other-body')

    def test_old_run_row_cannot_retarget_new_run(self):
        w = self.open_room()
        old = w.night_target.buttons[1]
        w.restart_game()
        w.start_game()
        self.open_night('knife')
        self.enter('Kitchen')
        current = w.night_target.currentData()
        old.clicked.emit()
        self.assertEqual(w.night_target.currentData(), current)

    def test_names_are_literal_distinct_and_keyboard_selectable(self):
        w = self.open_room()
        picker = NightPeoplePicker(w.speaker_font)
        picker.set_people([('A&B #1', 'one'), ('A very long & suspicious Debra #2', 'two')])
        picker.resize(180, 81)
        picker.show()
        self.app.processEvents()
        self.addCleanup(picker.deleteLater)
        self.assertIn('&&', picker.buttons[0].text())
        self.assertIn('#1', picker.buttons[0].text())
        self.assertEqual(picker.buttons[0].accessibleName(), 'A&B #1')
        picker.buttons[0].setFocus()
        QTest.keyClick(picker.buttons[0], Qt.Key_Down)
        self.assertEqual(picker.currentData(), 'two')
        self.assertTrue(picker.buttons[1].isChecked())
        self.assertIn('#2', picker.buttons[1].text())

    def test_replaced_compact_rows_keep_full_font_contents_after_resize(self):
        w = self.open_room()
        picker = NightPeoplePicker(w.interject_input.font())
        self.addCleanup(picker.deleteLater)
        picker.show()
        for pixels in (12, 14):
            with self.subTest(pixels=pixels):
                picker.set_pixel_size(pixels)
                picker.set_people([('Jerry', 'jerry'), ('Dave', 'dave')])
                picker.set_people([('Hank', 'hank'), ('Debra', 'debra')])
                # The ordinary refresh does not change an already-current scale.
                picker.set_pixel_size(pixels)
                for scale in (pixels, 16, pixels):
                    picker.set_pixel_size(scale)
                    picker.resize(260, picker.sizeHint().height())
                    self.app.processEvents()
                    for index, button in enumerate(picker.buttons):
                        picker.setCurrentIndex(index)
                        button.setFocus(Qt.OtherFocusReason)
                        for enabled in (True, False):
                            button.setEnabled(enabled)
                            self.app.processEvents()
                            option = QStyleOptionButton()
                            button.initStyleOption(option)
                            contents = button.style().subElementRect(
                                QStyle.SE_PushButtonContents, option, button)
                            self.assertGreaterEqual(contents.height(), button.fontMetrics().height(),
                                (scale, enabled, contents, button.fontMetrics().height()))
                            self.assertEqual(button.font().pixelSize(), scale)
                        button.setEnabled(True)
                self.assertEqual(picker.currentData(), 'debra')

    def test_spent_weapon_keeps_people_without_an_attack_affordance(self):
        w = self.open_room('bare')
        with patch.object(w, 'enqueue_unlock_celebrations'):
            w.night_action_buttons['attack'].click()
        w.tactical_move('Library')
        self.assertFalse(w.night_target.isHidden())
        self.assertTrue(w.night_target.buttons)
        self.assertTrue(all(not button.isEnabled() for button in w.night_target.buttons))
        self.assertTrue(w.night_action_buttons['attack'].isHidden())
        self.assertTrue(w.night_action_buttons['room_speech'].isEnabled())

    def test_all_weapons_have_compact_copy_and_inline_full_rules(self):
        w = self.open_room()
        for weapon_id, summary in WEAPON_WHISPERS.items():
            with self.subTest(weapon=weapon_id):
                w.selected_weapon = self.weapon(weapon_id)
                w.build_weapon_action_panel()
                w.refresh_night_actions()
                self.app.processEvents()
                disclosure = w.night_weapon_disclosure
                self.assertEqual(disclosure.description.text(), summary)
                self.assertFalse(disclosure.toggle.isChecked())
                self.assertTrue(disclosure.details.isHidden())
                self.assertLess(disclosure.height(), 110)
                disclosure.toggle.click()
                self.app.processEvents()
                self.assertFalse(disclosure.details.isHidden())
                self.assertEqual(disclosure.rules.text(), w.NIGHT_WEAPON_DESCRIPTIONS[weapon_id])
                self.assertIsNone(w.overlay_host.current_page)
                disclosure.toggle.click()

    def test_outside_five_people_and_time_controls_fit_supported_sizes(self):
        w = self.opening()
        self.assertEqual(w.night_target.count(), 5)
        for width, height in ((2560, 1440), (1920, 1080), (1280, 720), (800, 600)):
            with self.subTest(size=(width, height)):
                w.resize(width, height)
                self.app.processEvents()
                QTest.qWait(20)
                self.assertEqual((w.width(), w.height()), (width, height))
                for control in (w.night_target, w.loiter_button, w.night_action_buttons['end']):
                    if control is w.night_target:
                        w.night_decision_scroll.ensureWidgetVisible(control)
                        self.app.processEvents()
                    viewport = (w.night_decision_scroll.viewport() if control is w.night_target
                                else w.night_time_group)
                    self.assertTrue(viewport.isAncestorOf(control))
                    rectangle = control.rect().translated(control.mapTo(viewport, QPoint()))
                    self.assertTrue(viewport.rect().contains(rectangle), (rectangle, viewport.rect()))
                self.assert_middle_controls_reachable(w)
                self.assertEqual(w.night_decision_scroll.verticalScrollBar().maximum(), 0)

    def test_expanded_weapon_text_reflows_after_large_small_large_resizes(self):
        w = self.open_room()
        for weapon_id in WEAPON_WHISPERS:
            w.selected_weapon = self.weapon(weapon_id)
            w.build_weapon_action_panel()
            w.refresh_night_actions()
            disclosure = w.night_weapon_disclosure
            disclosure.toggle.setChecked(True)
            for width, height in ((1920, 1080), (1280, 720), (800, 600), (2560, 1440)):
                with self.subTest(weapon=weapon_id, size=(width, height)):
                    w.resize(width, height)
                    self.app.processEvents()
                    QTest.qWait(20)
                    self.assertTrue(disclosure.toggle.isChecked())
                    for label in (disclosure.description, disclosure.rules):
                        self.assertTrue(label.sizePolicy().hasHeightForWidth())
                        self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
                        rectangle = label.rect().translated(label.mapTo(disclosure, QPoint()))
                        self.assertTrue(disclosure.rect().contains(rectangle))

    def test_weapon_change_rebuild_and_run_reset_start_with_compact_details(self):
        w = self.open_room('knife')
        old = w.night_weapon_disclosure
        old.toggle.click()
        self.assertTrue(old.toggle.isChecked())
        w.selected_weapon = self.weapon('pen')
        w.build_weapon_action_panel()
        self.assertFalse(w.night_weapon_disclosure.toggle.isChecked())
        w.build_weapon_action_panel()
        self.assertFalse(w.night_weapon_disclosure.toggle.isChecked())
        old.toggle.toggled.emit(True)
        self.assertFalse(w._weapon_disclosure_expanded)
        w.night_weapon_disclosure.toggle.click()
        w.restart_game()
        self.assertFalse(w._weapon_disclosure_expanded)
        self.assertIsNone(w.night_weapon_disclosure)

    def test_compulsion_label_identifies_victim_without_calling_them_controller(self):
        w = self.open_room('blackmagic')
        w.night_target.setCurrentIndex(w.night_target.findData(w.body_id('Hank')))
        w.night_controlled.setCurrentIndex(w.night_controlled.findData(w.body_id('Dave')))
        self.assertTrue(w.night_action_buttons['attack'].isEnabled())
        self.assertEqual(w.night_action_buttons['attack'].accessibleName(), 'Compel attack on Hank - 2')
        self.assertEqual(w.night_controlled.currentText(), 'Dave')

    def test_busy_people_rows_cannot_change_target_or_spend_actions(self):
        w = self.open_room()
        before = w.night_target.currentData(), w.tactical_night.remaining, w.tactical_night.minute
        other = w.night_target.buttons[1]
        w._tactical_busy = True
        w.refresh_night_actions()
        other.clicked.emit()
        self.assertEqual((w.night_target.currentData(), w.tactical_night.remaining,
                          w.tactical_night.minute), before)
        w._tactical_busy = False
        w.refresh_night_actions()

    def test_empty_room_keeps_inventory_accessible_without_speech(self):
        w = self.open_room('bare')
        with patch.object(w, 'enqueue_unlock_celebrations'):
            w.night_action_buttons['attack'].click()
        self.assertFalse(w.room_speech_audience())
        self.assertTrue(w.night_action_buttons['room_speech'].isHidden())
        self.assertTrue(w.night_inventory_button.isVisible())
        w.night_inventory_button.click()
        self.assertIsNotNone(w.overlay_host.current_page)

    def test_compulsion_placeholder_is_not_a_person_and_controls_fit(self):
        w = self.open_room('blackmagic')
        self.assertIsNone(w.night_target.currentData())
        self.assertTrue(w.night_target.buttons[0].isHidden())
        self.assertFalse(w.night_action_buttons['attack'].isEnabled())
        for width, height in ((1280, 720), (800, 600)):
            w.resize(width, height)
            self.app.processEvents()
            QTest.qWait(20)
            self.assert_middle_controls_reachable(w)
            self.assertEqual(w.night_decision_scroll.verticalScrollBar().maximum(), 0)
            for control in (w.arrival_clock, w.loiter_button, w.night_action_buttons['end']):
                self.assertTrue(w.house_hud.rect().contains(control.rect().translated(control.mapTo(w.house_hud, QPoint()))))

    def test_compact_inspection_keeps_actual_route_in_tooltip_and_accessibility(self):
        w = self.opening()
        w.resize(800, 600)
        self.app.processEvents()
        button = w.house_view.buttons['attic']
        QApplication.sendEvent(button, QEvent(QEvent.Enter))
        self.app.processEvents()
        w.resize_night_decisions()
        caption = w.house_view.route_caption.text()
        self.assertIn('Outside > Entrance hall > Upstairs landing > Attic stairs > Attic', caption)
        self.assertIn(caption, button.accessibleDescription())
        self.assertIn(caption, button.toolTip())
        self.assertIn('Occupants unknown.', button.toolTip())
        w.house_view.set_current_location('kitchen')
        self.assertIn('Route: Kitchen > Upstairs landing > Attic stairs > Attic', button.toolTip())
        self.assertNotIn('Route: Outside', button.toolTip())
        self.assertIn('Route: Kitchen', w.house_view.outside_button.accessibleDescription())


if __name__ == '__main__':
    unittest.main()
