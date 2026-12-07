"""Explicit night choices and public crime-scene projections."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

import test_item_integration as fixtures
import test_night_arrivals_integration as arrivals
from house_view import observation_text


class NightControlTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    open_night = arrivals.NightArrivalIntegrationTests.open_night
    enter = arrivals.NightArrivalIntegrationTests.enter

    def control_night(self):
        self.open_night(initial_count=3)
        self.window.selected_weapon = self.weapon('blackmagic')
        self.enter('Kitchen')
        self.window.refresh_night_actions()
        return self.window

    def choose(self, combo, name):
        index = combo.findData(self.window.body_id(name))
        self.assertGreater(index, 0)
        combo.setCurrentIndex(index)

    def test_control_requires_two_deliberate_distinct_choices_before_spending_time(self):
        w = self.control_night()
        self.assertIsNone(w.night_controlled.currentData())
        self.assertIsNone(w.night_target.currentData())
        button = w.night_action_buttons['attack']
        self.assertFalse(button.isEnabled())
        self.choose(w.night_target, 'Hank')
        self.assertFalse(button.isEnabled())
        self.choose(w.night_controlled, 'Hank')
        self.assertFalse(button.isEnabled())
        before = w.tactical_night.remaining
        stamp = (w.run_id, w.round_number, before, w.tactical_night.location)
        w.tactical_action('attack', stamp)
        self.assertEqual(w.tactical_night.remaining, before)
        self.assertTrue(w.characters['Hank']['alive'])
        self.choose(w.night_controlled, 'Dave')
        self.assertTrue(button.isEnabled())
        button.click()
        self.assertEqual(w.tactical_night.remaining, before - 2)
        self.assertFalse(w.characters['Hank']['alive'])
        self.assertEqual(w.night_attacks[-1]['attacker_label'], 'Dave')
        w.tactical_action('attack', stamp)
        self.assertEqual(w.tactical_night.remaining, before - 2)

    def test_moving_clears_absent_targets_and_card_uses_visible_controls(self):
        w = self.control_night()
        self.choose(w.night_controlled, 'Dave')
        self.choose(w.night_target, 'Hank')
        self.enter('Library')
        self.assertIsNone(w.night_controlled.currentData())
        self.assertIsNone(w.night_target.currentData())
        self.assertFalse(w.night_action_buttons['attack'].isEnabled())
        # The legacy remote-target editor is no longer the tactical interaction.
        with patch.object(w, 'open_blackmagic_dialog') as legacy:
            w.build_weapon_action_panel()
            card = w.night_weapon_disclosure
            with patch.object(w.night_controlled, 'setFocus', wraps=w.night_controlled.setFocus) as focus:
                QTest.mouseClick(card.toggle, Qt.LeftButton, pos=card.toggle.rect().center())
            legacy.assert_not_called()
            focus.assert_called_once_with(Qt.MouseFocusReason)
            self.assertFalse(card.details.isHidden())
            self.assertIsNone(w.overlay_host.current_page)

    def test_only_actual_closed_rooms_get_tape_and_status_survives_busy_controls(self):
        self.open_night(initial_count=3)
        w = self.window
        w.old_crime_scenes = ['Library']
        w.night_rooms = tuple(room for room in w.rooms if room != 'Library')
        w.refresh_night_actions()
        record = w.house_view.observations['library']
        self.assertTrue(record.crime_scene)
        self.assertFalse(record.available)
        self.assertIn('Crime scene: closed tonight.', observation_text(record))
        self.assertFalse(w.house_view.observations['kitchen'].crime_scene)
        QApplication.sendEvent(w.house_view.buttons['library'], QEvent(QEvent.Enter))
        self.assertIn('Crime scene', w.house_view.info_body.text())
        self.assertFalse(w.house_view.buttons['library'].isEnabled())
        before = w.house_view.grab().toImage()
        records = tuple(replace(r, crime_scene=False) for r in w.house_view.observations.values())
        w.house_view.set_observations(records)
        self.assertNotEqual(before, w.house_view.grab().toImage())
        w._tactical_busy = True
        w.refresh_night_actions()
        self.assertFalse(w.house_view.observations['kitchen'].available)
        self.assertFalse(w.house_view.observations['kitchen'].crime_scene)
        w.old_crime_scenes = []
        w.night_rooms = tuple(w.rooms)
        w._tactical_busy = False
        w.refresh_night_actions()
        self.assertFalse(w.house_view.observations['library'].crime_scene)
        self.assertTrue(w.house_view.observations['library'].available)


if __name__ == '__main__':
    unittest.main()
