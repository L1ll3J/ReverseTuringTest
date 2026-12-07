"""Actual night controls remain readable, inspectable and honest about free waiting."""
from threading import Event
from time import monotonic
from types import MethodType
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
from test_outdoor_night_world import OutdoorNightWorldTests
from night_behavior import NightBehavior
from night_decisions import NightReaction
from house_routes import canonical_route
from tests.night_wait_helpers import wait_until, set_wait_until
from PyQt5.QtCore import QEvent, QPoint, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication


class NightSidebarUITests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__['setUpClass']
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    opening = OutdoorNightWorldTests.opening

    def hover(self, room):
        for button in self.window.house_view.buttons.values():
            QApplication.sendEvent(button, QEvent(QEvent.Leave))
        QApplication.sendEvent(self.window.house_view.buttons[room], QEvent(QEvent.Enter))
        self.app.processEvents()

    def assert_in_sidebar(self, widget):
        if self.window.night_decision_scroll.isAncestorOf(widget):
            area = self.window.night_decision_scroll
        elif self.window.house_sidebar.isAncestorOf(widget):
            area = self.window.house_sidebar
        else:
            self.assertTrue(self.window.night_time_group.isAncestorOf(widget))
            area = None
        if area is not None:
            area.ensureWidgetVisible(widget)
        self.app.processEvents()
        viewport = area.viewport() if area is not None else self.window.night_time_group
        self.assertTrue(viewport.isAncestorOf(widget))
        point = widget.mapTo(viewport, QPoint())
        self.assertTrue(viewport.rect().contains(widget.rect().translated(point)),
                        (widget.objectName(), point, widget.size(), viewport.size()))

    def test_wait_and_route_caption_fit_without_horizontal_clipping(self):
        w = self.opening()
        for width, height in ((800, 600), (1280, 720), (1920, 1080), (2560, 1440)):
            with self.subTest(size=(width, height)):
                w.resize(width, height)
                self.app.processEvents()
                self.hover('attic')
                for widget in (w.loiter_button, w.night_wait_picker.cap_button):
                    self.assert_in_sidebar(widget)
                self.assertLessEqual(w.night_wait_picker.minimumSizeHint().width(),
                                     w.night_time_group.width())
                if height >= 720 and w.house_sidebar.height() > 0:
                    self.assert_in_sidebar(w.house_view.route_caption)

    def test_zero_ap_still_allows_selecting_and_performing_free_wait(self):
        w = self.opening()
        for room in ('Kitchen', 'Outside') * 3:
            w.tactical_move(room)
        self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), (0, 1146))
        self.assertTrue(w.night_wait_picker.cap_button.isEnabled())
        set_wait_until(w, 1161)
        self.assertTrue(w.loiter_button.isEnabled())
        self.assertEqual(w.loiter_button.text(), 'Wait')
        self.assertEqual(w.night_wait_picker.cap_button.text(), 'No later than 19:21')
        self.assertNotIn('free', w.arrival_status.text().lower())
        self.assertEqual(w.arrival_clock.text(), '19:06')
        self.assertEqual(w.night_step_meter.remaining, 0)
        self.assertEqual(w.night_step_meter.accessibleName(), '0 of 6 steps remaining')
        wait_until(w, 1161)
        self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), (0, 1161))
        self.assertTrue(w.night_arrivals.complete)

    def test_full_queue_allows_hover_inspection_without_replacing_or_spending(self):
        w = self.opening()
        w.resize(1280, 720)
        self.app.processEvents()
        release, started = Event(), Event()
        self.addCleanup(release.set)
        def delayed(context, situation, **kwargs):
            started.set()
            if not release.wait(8):
                raise RuntimeError('Offline UI worker gate timed out')
            return NightReaction('stay', (), None)
        with patch.object(w.ai_runtime, 'react_night', side_effect=delayed), patch.object(
                w, 'submit_night_decision', MethodType(NightBehavior.submit_night_decision, w)):
            w.night_action_buttons['room_speech'].click()
            page = w.overlay_host.current_page
            page.editor.setPlainText('I will wait here.')
            page.send_button.click()
            limit = monotonic() + 4
            while not started.is_set() and monotonic() < limit:
                QTest.qWait(5)
            self.assertTrue(started.is_set())
            self.assertTrue(w.ai_busy)
            try:
                w.room_buttons['Library'].click()
                before = (w.tactical_night.remaining, w.tactical_night.minute)
                self.assertEqual(w.night_movement_intents.pending.destination, 'Library')
                self.assertFalse(w.room_buttons['Attic'].isEnabled())
                self.hover('attic')
                self.assertEqual(w.house_view.route_preview, canonical_route('outside', 'attic'))
                self.assertTrue(w.house_view.route_caption.isVisible())
                if w.house_sidebar.height() == 0:
                    route = w.house_view.route_caption.text()
                    self.assertIn(route, w.house_view.buttons['attic'].toolTip())
                    self.assertIn(route, w.house_view.buttons['attic'].accessibleDescription())
                else:
                    self.assert_in_sidebar(w.house_view.route_caption)
                self.assert_in_sidebar(w.night_movement_cancel)
                w.room_buttons['Attic'].click()
                self.assertEqual(w.night_movement_intents.pending.destination, 'Library')
                self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), before)
            finally:
                release.set()
            limit = monotonic() + 4
            while w.ai_busy and monotonic() < limit:
                QTest.qWait(5)
            self.assertFalse(w.ai_busy)


# The imported fixture class must not be collected a second time.
del OutdoorNightWorldTests

if __name__ == '__main__':
    unittest.main()
