"""The wait cap is selected through stable, actual hour and minute controls."""
import unittest

from PyQt5.QtCore import QPoint, Qt
from PyQt5.QtGui import QFont
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QApplication

from night_wait_ui import NightWaitCapPicker, HOURS, TENS


class NightWaitPickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.picker = NightWaitCapPicker(QFont('Segoe UI'), QFont('Segoe UI'))
        self.picker.resize(260, self.picker.sizeHint().height())
        self.picker.show()
        self.app.processEvents()

    def tearDown(self):
        self.picker.close()
        self.picker.deleteLater()
        self.app.processEvents()

    def open(self):
        self.picker.cap_button.click()
        self.app.processEvents()
        self.assertEqual(self.picker.stage, 'hour')

    def choose(self, hour, tens, minute):
        self.open()
        self.picker.hour_buttons[hour].click()
        self.picker.tens_buttons[tens].click()
        self.picker.minute_buttons[minute].click()

    def test_default_is_the_deadline_without_an_open_editor(self):
        self.assertEqual(self.picker.requested_minute(), 1500)
        self.assertEqual(self.picker.cap_button.text(), 'No later than 01:00')
        self.assertIsNone(self.picker.stage)
        self.assertTrue(self.picker.editor.isHidden())
        self.assertIn('interrupt', self.picker.cap_button.accessibleDescription())

    def test_hour_only_is_immediately_usable_and_retained_after_finish(self):
        self.open()
        self.picker.hour_buttons[21].click()
        self.assertEqual(self.picker.stage, 'tens')
        self.assertEqual(self.picker.requested_minute(), 1260)
        self.assertEqual(self.picker.cap_button.text(), 'No later than 21:00')
        self.picker.finish_editing()
        self.assertIsNone(self.picker.stage)
        self.assertEqual(self.picker.requested_minute(), 1260)
        self.picker.set_bounds(1200, 1500)
        self.assertEqual(self.picker.requested_minute(), 1260)

    def test_tens_only_fills_the_missing_last_digit_with_zero(self):
        self.open()
        self.picker.hour_buttons[22].click()
        self.picker.tens_buttons[40].click()
        self.assertEqual(self.picker.stage, 'minute')
        self.assertEqual(self.picker.requested_minute(), 1360)
        self.picker.finish_editing()
        self.assertEqual(self.picker.requested_minute(), 1360)

    def test_past_partial_cap_clamps_visibly_to_next_minute(self):
        self.picker.set_bounds(1177, 1500)
        self.open()
        self.assertTrue(self.picker.hour_buttons[19].isEnabled())
        self.picker.hour_buttons[19].click()
        self.assertEqual(self.picker.requested_minute(), 1178)
        self.assertEqual(self.picker.cap_button.text(), 'No later than 19:38')
        self.assertTrue(self.picker.tens_buttons[30].isEnabled())
        self.picker.tens_buttons[30].click()
        self.assertEqual(self.picker.requested_minute(), 1178)
        self.assertFalse(self.picker.minute_buttons[7].isEnabled())
        self.assertTrue(self.picker.minute_buttons[8].isEnabled())
        self.picker.minute_buttons[9].click()
        self.assertEqual(self.picker.requested_minute(), 1179)

    def test_disabled_buckets_remain_in_fixed_positions(self):
        self.open()
        original = list(self.picker.hour_buttons.items())
        original_positions = {hour: self.picker._panels['hour'].layout().getItemPosition(index)
                              for index, hour in enumerate(HOURS)}
        self.picker.set_bounds(1344, 1500)
        self.assertEqual(list(self.picker.hour_buttons.items()), original)
        self.assertTrue(all(not self.picker.hour_buttons[h].isEnabled() for h in (19, 20, 21)))
        self.assertTrue(self.picker.hour_buttons[22].isEnabled())
        for index, hour in enumerate(HOURS):
            self.assertEqual(self.picker._panels['hour'].layout().getItemPosition(index), original_positions[hour])
        self.picker.hour_buttons[22].click()
        self.assertFalse(self.picker.tens_buttons[10].isEnabled())
        self.assertTrue(self.picker.tens_buttons[20].isEnabled())
        self.assertEqual(tuple(self.picker.tens_buttons), TENS)

    def test_midnight_uses_the_following_day(self):
        self.picker.set_bounds(1438, 1500)
        self.choose(0, 0, 5)
        self.assertEqual(self.picker.requested_minute(), 1445)
        self.assertEqual(self.picker.cap_button.text(), 'No later than 00:05')
        self.assertIsNone(self.picker.stage)

    def test_deadline_hour_has_only_the_valid_zero_digits(self):
        self.picker.set_bounds(1499, 1500)
        self.open()
        self.assertTrue(self.picker.hour_buttons[1].isEnabled())
        self.picker.hour_buttons[1].click()
        self.assertEqual(self.picker.requested_minute(), 1500)
        self.assertTrue(self.picker.tens_buttons[0].isEnabled())
        self.assertTrue(all(not b.isEnabled() for value, b in self.picker.tens_buttons.items() if value))
        self.picker.tens_buttons[0].click()
        self.assertTrue(self.picker.minute_buttons[0].isEnabled())
        self.assertTrue(all(not b.isEnabled() for value, b in self.picker.minute_buttons.items() if value))
        self.picker.minute_buttons[0].click()
        self.picker.set_bounds(1500, 1500)
        self.assertIsNone(self.picker.requested_minute())
        self.assertFalse(self.picker.cap_button.isEnabled())
        self.assertTrue(all(not b.isEnabled() for b in self.picker.hour_buttons.values()))

    def test_existing_cap_survives_interruption_and_expiry_is_visible(self):
        self.choose(21, 0, 0)
        self.picker.set_bounds(1258, 1500)
        self.assertEqual(self.picker.requested_minute(), 1260)
        self.picker.set_bounds(1263, 1500)
        self.assertEqual(self.picker.requested_minute(), 1264)
        self.assertEqual(self.picker.cap_button.text(), 'No later than 21:04')

    def test_reaching_the_deadline_closes_an_open_editor(self):
        self.open()
        self.picker.hour_buttons[23].click()
        self.assertEqual(self.picker.stage, 'tens')
        changes = QSignalSpy(self.picker.cap_changed)
        self.picker.set_bounds(1500, 1500)
        self.assertIsNone(self.picker.stage)
        self.assertTrue(self.picker.editor.isHidden())
        self.assertIsNone(self.picker.requested_minute())
        self.assertEqual(len(changes), 0)

    def test_cancel_discards_partial_editor_but_keeps_previous_cap(self):
        self.choose(22, 30, 0)
        self.open()
        self.picker.hour_buttons[21].click()
        self.assertEqual(self.picker.requested_minute(), 1260)
        self.picker.cancel_editing()
        self.assertEqual(self.picker.requested_minute(), 1350)
        self.assertIsNone(self.picker.stage)

    def test_numeric_keyboard_and_escape_use_the_same_selection(self):
        self.open()
        QTest.keyClicks(self.picker.hour_buttons[19], '21')
        self.assertEqual(self.picker.stage, 'tens')
        QTest.keyClicks(self.picker.tens_buttons[0], '4')
        self.assertEqual(self.picker.stage, 'minute')
        QTest.keyClicks(self.picker.minute_buttons[0], '7')
        self.assertEqual(self.picker.requested_minute(), 1307)
        self.open()
        QTest.keyClick(self.picker.hour_buttons[19], Qt.Key_Escape)
        self.assertIsNone(self.picker.stage)
        self.assertEqual(self.picker.requested_minute(), 1307)

    def test_back_navigation_and_stale_stage_clicks_do_not_change_cap(self):
        self.open()
        self.picker.hour_buttons[21].click()
        self.picker.hour_buttons[22].clicked.emit()
        self.assertEqual(self.picker.requested_minute(), 1260)
        self.picker.tens_buttons[20].click()
        self.picker.previous_stage()
        self.assertEqual(self.picker.stage, 'tens')
        self.picker.previous_stage()
        self.assertEqual(self.picker.stage, 'hour')
        self.picker.hour_buttons[23].click()
        self.assertEqual(self.picker.requested_minute(), 1380)

    def test_busy_choice_signals_cannot_change_the_draft(self):
        self.open()
        self.picker.hour_buttons[21].click()
        self.picker.set_editing_enabled(False)
        self.picker.tens_buttons[40].clicked.emit()
        self.assertEqual(self.picker.requested_minute(), 1260)
        self.assertFalse(self.picker.cap_button.isEnabled())
        self.picker.set_editing_enabled(True)
        self.assertEqual(self.picker.stage, 'tens')
        self.picker.tens_buttons[40].click()
        self.assertEqual(self.picker.requested_minute(), 1300)

    def test_bounds_updates_are_silent_and_changed_signal_can_refresh_bounds(self):
        changes = QSignalSpy(self.picker.cap_changed)
        self.picker.cap_changed.connect(lambda: self.picker.set_bounds(1140, 1500))
        self.picker.set_bounds(1141, 1500)
        self.assertEqual(len(changes), 0)
        self.open()
        self.picker.hour_buttons[21].click()
        self.picker.finish_editing()
        self.assertEqual(len(changes), 3)
        self.assertEqual(self.picker.requested_minute(), 1260)

    def test_grids_fit_a_narrow_column_and_keep_readable_font(self):
        self.open()
        for stage in ('hour', 'tens', 'minute'):
            if stage == 'tens':
                self.picker.hour_buttons[21].click()
            elif stage == 'minute':
                self.picker.tens_buttons[20].click()
            self.picker.resize(260, self.picker.sizeHint().height())
            self.app.processEvents()
            for button in self.picker._panels[stage].findChildren(type(self.picker.hour_buttons[19])):
                rect = button.rect().translated(button.mapTo(self.picker, QPoint()))
                self.assertTrue(self.picker.rect().contains(rect))
                self.assertGreaterEqual(button.font().pixelSize(), 16)
                self.assertGreaterEqual(button.width() - 8, button.fontMetrics().horizontalAdvance(button.text()))

    def test_invalid_bounds_do_not_mutate_the_selection(self):
        self.choose(21, 20, 5)
        for current, deadline in ((True, 1500), (1140, 1501), (1500, 1499), (1100, 1500)):
            with self.subTest(bounds=(current, deadline)):
                with self.assertRaises(ValueError):
                    self.picker.set_bounds(current, deadline)
                self.assertEqual(self.picker.requested_minute(), 1285)


if __name__ == '__main__':
    unittest.main()
