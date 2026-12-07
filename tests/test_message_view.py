"""Offline reading and literal-rendering checks using real Qt documents."""

import os
from pathlib import Path
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QCoreApplication, QEvent, Qt
from PyQt5.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QApplication, QTextEdit

from conversation_widgets import DialogueView
from message_view import DisplayRecord, MessageLog


class MessageViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["message-view-tests"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.editor = DialogueView()
        self.editor.setReadOnly(True)
        self.original_flags = self.editor.textInteractionFlags()
        body = QFont("Sans Serif")
        body.setPixelSize(18)
        heading = QFont("Monospace")
        heading.setPixelSize(12)
        self.view = MessageLog(self.editor, body_font=body, speaker_font=heading)
        self.view.resize(520, 320)
        self.view.show()
        self.app.processEvents()

    def tearDown(self):
        self.view.close()
        self.view.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def fill(self):
        self.view.append_records(DisplayRecord(str(i), "speech", f"Line {i}: " + "A witness account. " * 8,
                                               speaker="Dave", speaker_id="body-dave", round_number=1,
                                               phase="discussion") for i in range(24))
        self.app.processEvents()
        self.assertGreater(self.editor.verticalScrollBar().maximum(), 0)

    def test_resizing_text_preserves_selection_reading_anchor_and_records(self):
        self.fill()
        bar = self.editor.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        before = self.view.records
        cursor = self.editor.cursorForPosition(self.editor.viewport().rect().center())
        cursor.movePosition(QTextCursor.NextWord, QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cursor)
        selected = cursor.selectedText()
        body, heading = QFont(self.view.body_font), QFont(self.view.speaker_font)
        body.setPixelSize(12)
        heading.setPixelSize(8)
        self.view.set_text_fonts(body, heading)
        self.app.processEvents()
        self.assertEqual(self.editor.textCursor().selectedText(), selected)
        self.assertEqual(self.view.records, before)
        self.assertFalse(self.view._follow_tail)
        self.assertGreater(bar.value(), 0)
        self.assertEqual(self.editor.document().find('A witness account.').charFormat().font().pixelSize(), 12)
        self.view.jump_to_latest()
        body.setPixelSize(18)
        self.view.set_text_fonts(body, heading)
        self.assertEqual(bar.value(), bar.maximum())

    def test_recipient_is_literal_frozen_header_metadata_and_not_a_speaker_anchor(self):
        def header(record):
            fmt = QTextCharFormat()
            fmt.setAnchor(True)
            fmt.setAnchorHref("npc:" + record.speaker_id)
            return fmt
        self.view.name_format = header
        record = DisplayRecord("addressed", "speech", "Where were you?", speaker="Dave",
                               speaker_id="body-dave", recipient="Debra <one>", recipient_id="body-debra")
        self.view.append_record(record)
        self.assertEqual(self.editor.toPlainText(), "Dave  to Debra <one>\nWhere were you?")
        recipient = self.editor.document().find("Debra <one>")
        self.assertFalse(recipient.charFormat().isAnchor())
        self.assertEqual(self.editor.document().find("Dave").charFormat().anchorHref(), "npc:body-dave")
        self.view.set_records((record,))
        self.assertEqual(self.editor.toPlainText(), "Dave  to Debra <one>\nWhere were you?")
        self.assertEqual(self.view.records[0].recipient_id, "body-debra")

    def test_literal_text_and_trusted_name_anchors_keep_existing_click_handler(self):
        self.assertEqual(self.editor.textInteractionFlags(), self.original_flags)
        def header(record):
            fmt = QTextCharFormat()
            fmt.setAnchor(True)
            fmt.setAnchorHref("npc:" + record.speaker_id)
            fmt.setForeground(QColor("blue"))
            return fmt

        self.view.name_format = header
        text = "Jerry's <b>body</b> & a literal <a href='npc:wrong'>claim</a>.\nA second line."
        record = DisplayRecord("speech-1", "speech", text, speaker="Dave", speaker_id="opaque-body-id")
        self.view.append_record(record)
        self.app.processEvents()
        self.assertEqual(self.editor.toPlainText(), "Dave\n" + text)
        header_cursor = QTextCursor(self.editor.document())
        header_cursor.setPosition(2)
        self.assertEqual(header_cursor.charFormat().anchorHref(), "npc:opaque-body-id")
        body_cursor = self.editor.document().find("Jerry")
        self.assertFalse(body_cursor.charFormat().isAnchor())
        self.assertEqual(body_cursor.charFormat().anchorHref(), "")
        self.assertEqual(body_cursor.charFormat().font().pixelSize(), 18)
        self.assertEqual(header_cursor.charFormat().font().pixelSize(), 12)
        self.assertEqual(header_cursor.charFormat().foreground().color(), QColor(Qt.white))
        self.assertFalse(body_cursor.charFormat().hasProperty(QTextCharFormat.ForegroundBrush))
        clicked = QSignalSpy(self.editor.speaker_chosen)
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(1)
        point = self.editor.cursorRect(cursor).center()
        QTest.mouseClick(self.editor.viewport(), Qt.LeftButton, pos=point)
        self.assertEqual(list(clicked), [["opaque-body-id"]])

    def test_detective_event_heading_is_literal_and_not_a_speaker_link(self):
        def header(record):
            fmt = QTextCharFormat()
            fmt.setAnchor(True)
            fmt.setAnchorHref("npc:wrong")
            return fmt
        self.view.name_format = header
        self.view.append_record(DisplayRecord("camera", "event", "Dave's photograph & <evidence>.", speaker="Detective"))
        self.assertEqual(self.editor.toPlainText(), "Detective\nDave's photograph & <evidence>.")
        cursor = self.editor.document().find("Detective")
        self.assertFalse(cursor.charFormat().isAnchor())
        self.assertEqual(cursor.charFormat().anchorHref(), "")
        body = self.editor.document().find("Dave's photograph")
        self.assertEqual(cursor.blockFormat().leftMargin(), 0)
        self.assertNotEqual(cursor.blockFormat().background(), body.blockFormat().background())

    def test_multiline_event_is_one_native_block_with_literal_line_breaks(self):
        text = "Initial room arrivals;\nAttic: Jerry\nKitchen: Dave\nCellar: EMPTY"
        record = DisplayRecord("arrivals", "event", text)
        self.view.append_record(record)
        self.assertEqual(self.editor.toPlainText(), text)
        self.assertEqual(self.editor.document().blockCount(), 1)
        self.assertEqual(self.view.records, (record,))
        self.view.set_records((record,))
        self.assertEqual(self.editor.toPlainText(), text)
        self.assertEqual(self.editor.document().blockCount(), 1)

    def test_action_blocks_are_inset_without_changing_literal_records_or_speech(self):
        records = (
            DisplayRecord("before", "speech", "A spoken account.", speaker="Dave"),
            DisplayRecord("gift", "event", "Alex gave Dave a banana."),
            DisplayRecord("discovery", "event", "A <literal> discovery.\nIts second line.", speaker="Detective"),
            DisplayRecord("after", "speech", "Another spoken account.", speaker="Hank"),
        )
        self.view.append_records(records)
        self.app.processEvents()
        self.assertEqual(self.editor.toPlainText(), "Dave\nA spoken account.\nAlex gave Dave a banana.\n"
                         "Detective\nA <literal> discovery.\nIts second line.\nHank\nAnother spoken account.")
        speech = self.editor.document().find("A spoken account.")
        action = self.editor.document().find("Alex gave Dave")
        later_speech = self.editor.document().find("Another spoken account.")
        self.assertGreater(action.blockFormat().leftMargin(), speech.blockFormat().leftMargin())
        self.assertEqual(later_speech.blockFormat().leftMargin(), speech.blockFormat().leftMargin())
        self.assertNotEqual(action.blockFormat().background(), speech.blockFormat().background())
        self.assertTrue(action.charFormat().hasProperty(QTextCharFormat.ForegroundBrush))
        self.assertFalse(later_speech.charFormat().hasProperty(QTextCharFormat.ForegroundBrush))
        self.assertFalse(action.charFormat().isAnchor())
        live_formats = [self.editor.document().find(text).blockFormat()
                        for text in ("A spoken account.", "Alex gave Dave", "A <literal>", "Another spoken account.")]
        self.view.set_records(records)
        transcript_formats = [self.editor.document().find(text).blockFormat()
                              for text in ("A spoken account.", "Alex gave Dave", "A <literal>", "Another spoken account.")]
        self.assertEqual(live_formats, transcript_formats)
        self.assertEqual(self.view.records, records)

    def test_action_marker_tracks_native_wrapping_and_scrolling_without_intercepting_input(self):
        self.editor.setStyleSheet("background: black; color: #e0e0e0;")
        self.view.append_records((DisplayRecord("before", "speech", "An account. " * 30, speaker="Dave"),
                                  DisplayRecord("event", "event", "A long observed event. " * 30),
                                  DisplayRecord("after", "speech", "Another account. " * 30, speaker="Hank")))
        marker = self.view._event_markers
        self.assertTrue(marker.testAttribute(Qt.WA_TransparentForMouseEvents))
        for width in (520, 380):
            self.view.resize(width, 320)
            cursor = self.editor.document().find("A long observed event.")
            cursor.setPosition(cursor.selectionStart())
            self.editor.setTextCursor(cursor)
            self.editor.ensureCursorVisible()
            self.app.processEvents()
            self.assertEqual(marker.geometry(), self.editor.viewport().geometry())
            position = self.editor.cursorRect(cursor)
            image = self.editor.grab(self.editor.viewport().geometry()).toImage()
            marker_color = image.pixelColor(position.left() - 11, position.center().y())
            gutter_color = image.pixelColor(position.left() - 15, position.center().y())
            self.assertGreater(marker_color.lightness(), gutter_color.lightness())
            self.assertEqual(self.editor.horizontalScrollBar().maximum(), 0)

    def test_tail_follows_append_without_moving_a_selection(self):
        self.fill()
        bar = self.editor.verticalScrollBar()
        self.assertEqual(bar.value(), bar.maximum())
        self.view.append_record(DisplayRecord("tail", "event", "A new discovery."))
        self.app.processEvents()
        self.assertEqual(bar.value(), bar.maximum())
        self.assertEqual(self.view.unread_count, 0)
        self.assertTrue(self.view.latest_button.isHidden())

    def test_grouping_only_collapses_opted_in_observations_and_keeps_outcomes_and_speech(self):
        records = (DisplayRecord('route1', 'event', 'First visible passage.', group_id='action'),
                   DisplayRecord('route2', 'event', 'Second visible passage.', group_id='action'),
                   DisplayRecord('kill', 'event', 'You killed Dave.'),
                   DisplayRecord('guardian', 'event', 'Against all expectation, Hank survives.'),
                   DisplayRecord('question', 'speech', 'What happened?', speaker='Hank'))
        self.view.set_event_grouping(True)
        self.view.append_records(records)
        text = self.editor.toPlainText()
        self.assertNotIn('First visible passage.', text)
        self.assertIn('Second visible passage.', text)
        self.assertIn('2 observations - Show details', text)
        for expected in ('You killed Dave.', 'Against all expectation, Hank survives.', 'What happened?'):
            self.assertIn(expected, text)
        self.assertEqual(self.view.records, records)
        self.view.details_button.click()
        self.assertIn('First visible passage.', self.editor.toPlainText())
        self.assertEqual(self.view.records, records)
        self.view.set_event_grouping(False)
        self.assertIn('First visible passage.', self.editor.toPlainText())
        self.assertNotIn('observations -', self.editor.toPlainText())

    def test_grouped_night_speech_still_reveals_and_details_control_requires_a_group(self):
        self.view.set_event_grouping(True)
        self.view.set_reveal_enabled(True)
        self.assertTrue(self.view.details_button.isHidden())
        self.view.append_record(DisplayRecord('answer', 'speech', 'What happened in the cellar?', speaker='Hank'))
        self.assertEqual(self.view.revealing_record_id, 'answer')
        self.assertIn('What happened in the cellar?', self.editor.toPlainText())
        self.view.finish_reveal()

    def test_wrapping_populated_editor_preserves_history_reading_after_resize(self):
        editor = QTextEdit()
        editor.resize(500, 300)
        editor.setPlainText("\n".join(f"Witness account {i}." for i in range(100)))
        editor.show()
        self.app.processEvents()
        cursor = editor.document().find("Witness account 4.")
        editor.setTextCursor(cursor)
        editor.verticalScrollBar().setValue(0)
        before = (cursor.anchor(), cursor.position(), cursor.selectedText())
        self.assertGreater(editor.verticalScrollBar().maximum(), 0)
        wrapper = MessageLog(editor)
        try:
            wrapper.resize(520, 320)
            wrapper.show()
            self.app.processEvents()
            wrapper.resize(450, 280)
            self.app.processEvents()
            self.assertFalse(wrapper.follows_tail)
            self.assertEqual(editor.verticalScrollBar().value(), 0)
            after = editor.textCursor()
            self.assertEqual((after.anchor(), after.position(), after.selectedText()), before)
        finally:
            wrapper.close()
            wrapper.deleteLater()

    def test_scrolled_reading_position_and_selection_survive_new_records(self):
        self.fill()
        cursor = self.editor.document().find("Line 4:")
        self.editor.setTextCursor(cursor)
        self.editor.verticalScrollBar().setValue(0)
        self.app.processEvents()
        before = self.editor.textCursor()
        selected, anchor, position = before.selectedText(), before.anchor(), before.position()
        self.view.append_records((DisplayRecord("new-1", "event", "One event."),
                                  DisplayRecord("new-2", "speech", "An answer.", speaker="Hank")))
        self.app.processEvents()
        after = self.editor.textCursor()
        self.assertEqual((after.selectedText(), after.anchor(), after.position()), (selected, anchor, position))
        self.assertEqual(self.editor.verticalScrollBar().value(), 0)
        self.assertEqual(self.view.unread_count, 2)
        self.assertFalse(self.view.latest_button.isHidden())
        QTest.mouseClick(self.view.latest_button, Qt.LeftButton)
        self.app.processEvents()
        self.assertEqual(self.editor.verticalScrollBar().value(), self.editor.verticalScrollBar().maximum())
        self.assertEqual(self.editor.textCursor().selectedText(), selected)
        self.assertEqual(self.view.unread_count, 0)

    def test_selection_ending_at_document_end_does_not_absorb_new_text(self):
        self.fill()
        cursor = QTextCursor(self.editor.document())
        cursor.select(QTextCursor.Document)
        self.editor.setTextCursor(cursor)
        self.editor.verticalScrollBar().setValue(0)
        before = self.editor.textCursor()
        selected, anchor, position = before.selectedText(), before.anchor(), before.position()
        self.view.append_record(DisplayRecord("not-selected", "event", "This was not selected."))
        self.app.processEvents()
        after = self.editor.textCursor()
        self.assertEqual((after.selectedText(), after.anchor(), after.position()), (selected, anchor, position))
        self.assertEqual(self.editor.verticalScrollBar().value(), 0)

    def test_scrolling_back_to_tail_clears_unread_and_resumes_following(self):
        self.fill()
        bar = self.editor.verticalScrollBar()
        bar.setValue(0)
        self.view.append_record(DisplayRecord("waiting", "event", "Waiting below."))
        self.assertEqual(self.view.unread_count, 1)
        bar.setValue(bar.maximum())
        self.app.processEvents()
        self.assertEqual(self.view.unread_count, 0)
        self.assertTrue(self.view.follows_tail)
        self.view.append_record(DisplayRecord("next", "event", "Now following."))
        self.app.processEvents()
        self.assertEqual(bar.value(), bar.maximum())

    def test_duplicate_ids_are_idempotent_and_bad_batches_preserve_the_log(self):
        record = DisplayRecord("a", "event", "Original event")
        self.assertTrue(self.view.append_record(record))
        self.assertFalse(self.view.append_record(record))
        before = self.editor.toPlainText()
        with self.assertRaises(ValueError):
            self.view.append_records((DisplayRecord("b", "event", "Do not partly append"),
                                      DisplayRecord("a", "event", "Conflicting content")))
        self.assertEqual(self.editor.toPlainText(), before)
        self.assertEqual(self.view.records, (record,))
        self.view.name_format = lambda _record: "untrusted html is not a format"
        with self.assertRaises(TypeError):
            self.view.append_record(DisplayRecord("bad-format", "speech", "A body", speaker="Dave"))
        self.assertEqual(self.editor.toPlainText(), before)

    def test_explicit_snapshot_replaces_without_parsing_and_can_start_at_top(self):
        self.editor.setPlainText("Existing editor content <not parsed>")
        self.view.append_record(DisplayRecord("a", "section", "Morning 1", round_number=1, phase="discussion"))
        self.assertIn("Existing editor content <not parsed>", self.editor.toPlainText())
        records = tuple(DisplayRecord(str(i), "event", f"Recorded fact {i}. " * 5) for i in range(30))
        self.view.set_records(records, follow_tail=False)
        self.app.processEvents()
        self.assertNotIn("Existing editor", self.editor.toPlainText())
        self.assertEqual(self.view.records, records)
        self.assertEqual(self.editor.verticalScrollBar().value(), 0)
        self.assertEqual(self.view.unread_count, 0)
        self.view.clear()
        self.assertEqual(self.view.records, ())
        self.assertEqual(self.editor.toPlainText(), "")
        self.assertTrue(self.view.latest_button.isHidden())

    def test_unread_listener_can_jump_without_leaving_a_stale_button(self):
        self.fill()
        self.editor.verticalScrollBar().setValue(0)
        self.view.unread_changed.connect(lambda count: self.view.jump_to_latest() if count else None)
        self.view.append_record(DisplayRecord("observed", "event", "A new line."))
        self.app.processEvents()
        self.assertEqual(self.view.unread_count, 0)
        self.assertTrue(self.view.latest_button.isHidden())
        self.assertEqual(self.editor.verticalScrollBar().value(), self.editor.verticalScrollBar().maximum())

    def test_live_reveal_keeps_canonical_text_complete_and_finishes_quickly(self):
        self.view.set_reveal_enabled(True)
        text = "A new account, with punctuation & <literal text>. " * 4
        record = DisplayRecord("reveal", "speech", text, speaker="Dave")
        started = QSignalSpy(self.view.reveal_started)
        finished = QSignalSpy(self.view.reveal_finished)
        self.view.append_record(record)
        self.assertEqual(self.view.records, (record,))
        self.assertEqual(self.editor.toPlainText(), "Dave\n" + text)
        self.assertEqual(self.view.revealing_record_id, "reveal")
        self.assertEqual(list(started), [["reveal"]])
        self.assertTrue(self.editor.extraSelections())
        initial = self.editor.viewport().grab().toImage()
        QTest.qWait(800)
        self.assertIsNone(self.view.revealing_record_id)
        self.assertEqual(list(finished), [["reveal"]])
        self.assertEqual(self.editor.extraSelections(), [])
        self.assertNotEqual(initial, self.editor.viewport().grab().toImage())
        self.assertEqual(self.view.unread_count, 0)

    def test_reveal_uses_grapheme_boundaries_and_preserves_existing_selection_formats(self):
        self.view.set_reveal_enabled(True)
        self.view.append_record(DisplayRecord("unicode", "speech", "A\U0001f600e\u0301Z", speaker="Dave"))
        positions = self.view._reveal_positions
        self.assertEqual([b - a for a, b in zip(positions, positions[1:])], [1, 2, 2, 1])
        cursor = self.editor.document().find("Dave")
        self.editor.setTextCursor(cursor)
        self.assertIsNone(self.view.revealing_record_id)
        self.assertEqual(self.editor.textCursor().selectedText(), "Dave")
        self.assertEqual(self.editor.toPlainText(), "Dave\nA\U0001f600e\u0301Z")

    def test_append_clear_snapshot_and_scrolled_reading_cancel_or_skip_reveal(self):
        self.view.set_reveal_enabled(True)
        self.view.append_record(DisplayRecord("first", "speech", "First spoken line.", speaker="Dave"))
        self.view.append_record(DisplayRecord("next", "speech", "Next spoken line.", speaker="Hank"))
        self.assertEqual(self.view.revealing_record_id, "next")
        self.assertIn("First spoken line.", self.editor.toPlainText())
        self.view.clear()
        self.assertIsNone(self.view.revealing_record_id)
        QTest.qWait(40)
        self.assertEqual(self.editor.toPlainText(), "")
        self.fill()
        self.editor.verticalScrollBar().setValue(0)
        self.view.append_record(DisplayRecord("below", "speech", "New speech below.", speaker="Dave"))
        self.assertIsNone(self.view.revealing_record_id)
        self.assertEqual(self.editor.verticalScrollBar().value(), 0)
        self.assertEqual(self.view.unread_count, 1)
        self.view.set_records([DisplayRecord("snapshot", "speech", "Full transcript.", speaker="Dave")])
        self.assertIsNone(self.view.revealing_record_id)
        self.assertEqual(self.editor.toPlainText(), "Dave\nFull transcript.")


if __name__ == "__main__":
    unittest.main()
