"""Route previews follow public origins and end with native hover/focus."""

from dataclasses import replace
import os
from pathlib import Path
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PyQt5.QtCore import QCoreApplication, QEvent, QPointF, Qt
from PyQt5.QtTest import QSignalSpy
from PyQt5.QtWidgets import QApplication
from house_view import HouseView, ROOM_LABELS, ROUTE_EDGE_POINTS, unknown_observations
from house_routes import HOUSE_EDGES, canonical_route


class HouseRoutePreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.view = HouseView(ROOT / "House_images/house-cutaway-v1.png")
        self.view.resize(1280, 720)
        self.view.show()
        self.view.activateWindow()
        self.app.processEvents()
        for button in self.view.buttons.values():
            button.clearFocus()
        self.view.set_current_location("outside")

    def tearDown(self):
        self.view.close()
        self.view.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def enter(self, room):
        QApplication.sendEvent(self.view.buttons[room], QEvent(QEvent.Enter))

    def leave(self, room):
        QApplication.sendEvent(self.view.buttons[room], QEvent(QEvent.Leave))

    def test_hover_caption_is_full_path_and_never_dispatches_move(self):
        selected = QSignalSpy(self.view.room_selected)
        self.enter("attic")
        self.assertEqual(self.view.route_preview, canonical_route("outside", "attic"))
        self.assertEqual(self.view.route_caption.text(),
                         "Route: Outside > Entrance hall > Upstairs landing > Attic stairs > Attic")
        self.view.set_current_location("cellar")
        self.assertEqual(self.view.route_preview, canonical_route("cellar", "attic"))
        self.assertEqual(len(selected), 0)
        self.assertEqual(set(self.view.buttons), set(ROOM_LABELS))
        self.leave("attic")
        self.assertEqual(self.view.route_preview, ())
        self.assertTrue(self.view.route_caption.isHidden())

    def test_hover_takes_precedence_then_keyboard_focus_resumes(self):
        self.view.buttons["kitchen"].setFocus(Qt.TabFocusReason)
        self.assertEqual(self.view.route_preview[-1], "kitchen")
        self.enter("library")
        self.assertEqual(self.view.route_preview[-1], "library")
        self.leave("library")
        self.assertEqual(self.view.route_preview[-1], "kitchen")
        self.assertEqual(self.view.info_title.text(), "KITCHEN")
        self.view.buttons["kitchen"].clearFocus()
        self.assertEqual(self.view.route_preview, ())

    def test_unavailable_target_remains_inspectable_and_reset_hide_clear_preview(self):
        self.enter("attic")
        records = tuple(replace(record, available=False) if record.room_id == "attic" else record
                        for record in unknown_observations())
        self.view.set_observations(records)
        self.assertEqual(self.view.route_preview, canonical_route("outside", "attic"))
        selected = QSignalSpy(self.view.room_selected)
        self.view.buttons["attic"].click()
        self.assertEqual(len(selected), 0)
        self.enter("library")
        self.view.reset_observations(unknown_observations())
        self.assertEqual(self.view.route_preview, ())
        self.assertTrue(self.view.route_caption.isHidden())
        self.enter("library")
        self.view.hide()
        self.assertEqual(self.view.route_preview, ())

    def test_same_room_and_no_origin_do_not_draw_movement(self):
        self.view.set_current_location("library")
        self.enter("library")
        self.assertEqual(self.view.route_preview, ("library",))
        self.assertEqual(self.view.route_caption.text(), "You are here.")
        self.view.set_current_location(None)
        self.assertEqual(self.view.route_preview, ())
        with self.assertRaises(ValueError):
            self.view.set_current_location("garage")
        self.assertIsNone(self.view.current_location)

    def test_artwork_route_and_caption_fit_at_target_sizes(self):
        self.assertEqual(set(ROUTE_EDGE_POINTS), set(HOUSE_EDGES))
        self.view.set_current_location("cellar")
        self.enter("attic")
        for width, height in ((1280, 720), (1920, 1080), (2560, 1440)):
            with self.subTest(size=(width, height)):
                self.view.resize(width, height)
                self.app.processEvents()
                self.assertTrue(self.view.rect().contains(self.view.info_panel.geometry()))
                self.assertGreaterEqual(self.view.route_caption.height(),
                                        self.view.route_caption.heightForWidth(self.view.route_caption.width()))
                for points in ROUTE_EDGE_POINTS.values():
                    for x, y in points:
                        self.assertTrue(self.view.image_rect.contains(
                            self.view.image_transform.map(QPointF(x, y))))
                self.assertFalse(self.view.grab().isNull())


if __name__ == "__main__":
    unittest.main()
