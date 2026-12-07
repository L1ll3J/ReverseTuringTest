"""Responsive night HUD keeps status and time controls anchored around actions."""
import unittest
from PyQt5.QtCore import QPoint
from PyQt5.QtTest import QTest
import test_night_hud as fixtures
import test_outdoor_night_world as outdoor

class HUDSpaceTests(unittest.TestCase):
    setUpClass = fixtures.NightHUDTests.__dict__['setUpClass']
    setUp = fixtures.NightHUDTests.setUp
    tearDown = fixtures.NightHUDTests.tearDown
    weapon = fixtures.NightHUDTests.weapon
    open_night = fixtures.NightHUDTests.open_night
    enter = fixtures.NightHUDTests.enter
    open_room = fixtures.NightHUDTests.open_room
    opening = outdoor.OutdoorNightWorldTests.opening

    def settle(self, width, height):
        self.window.showNormal()
        self.window.resize(width, height)
        self.app.processEvents()
        QTest.qWait(30)
        self.window.position_weapon_panel()
        self.app.processEvents()

    def test_status_and_footer_use_the_right_column_at_each_resolution(self):
        w = self.open_room('knife')
        for size in ((800,600),(1280,720),(1920,1080),(2560,1440)):
            with self.subTest(size=size):
                self.settle(*size)
                self.assertEqual((w.width(),w.height()),size)
                self.assertLessEqual(w.night_status_panel.y(), 2)
                self.assertGreaterEqual(w.night_time_group.y()+w.night_time_group.height(),w.house_hud.height()-2)
                self.assertTrue(w.house_hud.rect().contains(w.night_time_group.geometry()))
                self.assertEqual(w.arrival_clock.text(),w.night_arrivals.clock)
                self.assertEqual(w.night_step_meter.remaining,w.tactical_night.remaining)
                self.assertEqual(w.night_heading.text(),'Night 1')
                center=w.night_heading.mapTo(w,QPoint(w.night_heading.width()//2,0)).x()
                house_center=w.house_view.mapTo(w,QPoint(w.house_view.width()//2,0)).x()
                self.assertLessEqual(abs(center-house_center),1)
                self.assertGreaterEqual(w.arrival_clock.font().pixelSize(),24)
                self.assertEqual(w.loiter_button.text(),'Wait')
                self.assertFalse(hasattr(w,'night_wait_choice'))

    def test_five_people_use_full_rows_when_space_allows(self):
        w=self.opening()
        self.settle(2560,1440)
        self.assertEqual(w.night_target._columns,1)
        rows=[button for button in w.night_target.buttons if not button.isHidden()]
        self.assertEqual(len(rows),5)
        self.assertEqual(len({button.y() for button in rows}),5)
        self.assertGreaterEqual(rows[0].font().pixelSize(),16)
        self.assertGreaterEqual(w.night_decision_scroll.viewport().height(),400)

    def test_picker_editor_and_wait_stay_visible_in_compact_footer(self):
        w=self.open_room('blackmagic')
        self.settle(800,600)
        w.night_wait_picker.cap_button.click()
        self.app.processEvents()
        QTest.qWait(30)
        self.assertTrue(w.house_hud.rect().contains(w.night_time_group.geometry()))
        self.assertTrue(w.loiter_button.isVisible())
        self.assertEqual(w.night_wait_picker.stage,'hour')
        w.night_wait_picker.hour_buttons[20].click()
        self.assertEqual(w.selected_wait_minute(),1200)

if __name__=='__main__':
    unittest.main()
