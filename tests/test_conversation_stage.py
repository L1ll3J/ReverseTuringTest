"""Native stage body identity, input, and artwork rendering checks."""
import os
from pathlib import Path
import sys
import unittest
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QPixmap
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QApplication
from conversation_widgets import ConversationStage, RequiredReplyNotice, StageParticipant, character_art_path


class ConversationStageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["stage-tests"])

    def setUp(self):
        self.stage = ConversationStage()
        self.stage.resize(900, 200)
        self.stage.show()

    def tearDown(self):
        self.stage.close()
        self.stage.deleteLater()

    def test_body_identity_drives_clicks_even_with_duplicate_names(self):
        self.stage.set_participants([StageParticipant("body-a", "Dave"), StageParticipant("body-b", "Dave")])
        spy = QSignalSpy(self.stage.speaker_chosen)
        self.app.processEvents()
        button = self.stage._buttons["body-b"]
        QTest.mouseClick(button, Qt.LeftButton)
        button.setFocus()
        QTest.keyClick(button, Qt.Key_Space)
        self.assertEqual(list(spy), [["body-b"], ["body-b"]])

    def test_active_body_is_cleared_when_removed_and_invalid_snapshot_is_atomic(self):
        self.stage.set_participants([StageParticipant("one", "One"), StageParticipant("two", "Two")])
        self.stage.set_active_speaker("two")
        self.assertTrue(self.stage._buttons["two"].active)
        with self.assertRaises(ValueError):
            self.stage.set_participants([StageParticipant("one", "One"), StageParticipant("one", "Other")])
        self.assertEqual(len(self.stage.participants), 2)
        self.assertEqual(self.stage.active_speaker, "two")
        self.stage.set_participants([StageParticipant("one", "One")])
        self.assertIsNone(self.stage.active_speaker)
        self.stage.set_participants([])
        self.assertEqual(self.stage.participants, ())

    def test_active_art_is_brighter_and_missing_art_keeps_name_available(self):
        photo = QPixmap(20, 40)
        photo.fill(QColor("#cccccc"))
        self.stage.set_participants([StageParticipant("one", "One", photo), StageParticipant("two", "Two", "missing.png")])
        self.app.processEvents()
        button = self.stage._buttons["one"]
        sample_x = button.x() + button.width() // 2
        before = self.stage.grab().toImage().pixelColor(sample_x, button.y() + 70).lightness()
        self.stage.set_active_speaker("one")
        self.app.processEvents()
        after = self.stage.grab().toImage().pixelColor(sample_x, button.y() + 70).lightness()
        self.assertGreater(after, before)
        self.assertEqual(self.stage._buttons["two"].text(), "Two")
        self.assertTrue(self.stage._buttons["two"].uses_fallback_art)
        self.assertFalse(self.stage._buttons["two"].photo.isNull())
        self.assertIsNone(character_art_path("Unknown"))
        self.assertTrue(Path(character_art_path("Dave")).is_file())

    def test_revised_cast_art_is_loadable_with_transparent_corners(self):
        for name in ("Dave", "Debra", "Hank"):
            with self.subTest(name=name):
                path = character_art_path(name)
                self.assertTrue(path.endswith("-candidate-v2.png"))
                image = QPixmap(path).toImage()
                self.assertTrue(image.hasAlphaChannel())
                for x, y in ((0, 0), (image.width()-1, 0),
                             (0, image.height()-1), (image.width()-1, image.height()-1)):
                    self.assertEqual(image.pixelColor(x, y).alpha(), 0)
        self.assertTrue(character_art_path("Jerry").endswith("-candidate-v1.png"))
        self.assertTrue(character_art_path("Owen").endswith("-candidate-v1.png"))

    def test_required_reply_notice_is_separate_from_stage_and_clears(self):
        notice = RequiredReplyNotice()
        notice.set_required_reply("Dave")
        self.assertIn("Dave, you have been addressed", notice.text())
        self.assertFalse(notice.isHidden())
        self.assertFalse(hasattr(self.stage, "reply_notice"))
        notice.set_required_reply(None)
        self.assertTrue(notice.isHidden())
        with self.assertRaises(ValueError):
            notice.set_required_reply("")
        notice.deleteLater()

    def test_addressing_and_ready_states_use_body_ids_with_duplicate_names(self):
        self.stage.set_participants([StageParticipant("one", "Dave #1"), StageParticipant("two", "Dave #2")])
        self.stage.set_active_speaker("one")
        self.stage.set_addressed_participant("two")
        self.stage.set_vote_readiness({"two"})
        self.assertEqual(self.stage.exchange_notice.text(), "Dave #1 to Dave #2")
        self.assertFalse(self.stage._buttons["one"].addressed)
        self.assertTrue(self.stage._buttons["two"].addressed)
        self.assertFalse(self.stage._buttons["one"].ready_to_vote)
        self.assertTrue(self.stage._buttons["two"].ready_to_vote)
        self.assertIn("ready to vote", self.stage._buttons["two"].accessibleDescription())
        self.stage.set_participants([StageParticipant("one", "Dave #1")])
        self.assertIsNone(self.stage.addressed_participant)
        self.assertEqual(self.stage.exchange_notice.text(), "")
        self.assertFalse(self.stage._buttons["one"].ready_to_vote)

    def test_other_participants_remain_painted_across_speaker_changes(self):
        photo = QPixmap(20, 40)
        photo.fill(QColor("#cccccc"))
        self.stage.set_participants([StageParticipant(name, name, photo) for name in ("one", "two", "three")])
        self.stage.set_active_speaker("two")
        self.app.processEvents()
        other = self.stage._buttons["one"]
        area = other.geometry().adjusted(0, other.height()-30, 0, 0)
        before = self.stage.grab().toImage().copy(area)
        self.stage.set_active_speaker("three")
        self.app.processEvents()
        after = self.stage.grab().toImage().copy(area)
        def readable_pixels(image):
            return sum(image.pixelColor(x, y).lightness() > 100
                       for x in range(image.width()) for y in range(image.height()))
        self.assertGreater(readable_pixels(before), 0)
        self.assertEqual(readable_pixels(before), readable_pixels(after))

if __name__ == "__main__":
    unittest.main()
