"""Native compact sidebar checks across weapon captions and actual action labels."""
import unittest
from PyQt5.QtCore import QPoint
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QLabel
import test_tactical_weapon_contracts as contracts


class TacticalSidebarLayoutTests(unittest.TestCase):
    setUpClass = contracts.TacticalWeaponContracts.__dict__['setUpClass']
    setUp = contracts.TacticalWeaponContracts.setUp
    tearDown = contracts.TacticalWeaponContracts.tearDown
    weapon = contracts.TacticalWeaponContracts.weapon
    open_night = contracts.TacticalWeaponContracts.open_night
    enter = contracts.TacticalWeaponContracts.enter

    def test_each_weapon_fits_the_compact_sidebar_and_displays_its_full_hint(self):
        for weapon in ('bare','knife','pen','c4','stopwatch','voodoo','blackmagic','love'):
            with self.subTest(weapon=weapon):
                self.open_night(weapon)
                self.window.showNormal()
                self.window.resize(1280,800)
                self.enter('Kitchen')
                self.app.processEvents()
                QTest.qWait(10)
                sidebar = self.window.house_sidebar
                self.assertLessEqual(sidebar.widget().width(), sidebar.viewport().width() + 1)
                clock_viewport = self.window.night_decision_scroll.viewport()
                self.assertTrue(clock_viewport.isAncestorOf(self.window.arrival_clock))
                clock_rectangle = self.window.arrival_clock.rect().translated(
                    self.window.arrival_clock.mapTo(clock_viewport, QPoint()))
                self.assertTrue(clock_viewport.rect().contains(clock_rectangle))
                description = self.window.weapon_action_panel.findChild(QLabel, 'actionWeaponDescription')
                self.assertGreaterEqual(description.height(), description.heightForWidth(description.width()))
                for button in self.window.night_action_buttons.values():
                    if button.isVisible():
                        self.assertGreaterEqual(button.width() - 16,
                            button.fontMetrics().horizontalAdvance(button.text()))
                self.window.restart_game()
                self.window.start_game()
