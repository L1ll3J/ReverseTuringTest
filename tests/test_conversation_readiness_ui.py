"""Offline native presentation checks for committed recipients and vote consent."""

import unittest
from unittest.mock import patch

from PyQt5.QtCore import QPoint

import test_conversation_integration as fixtures


class ConversationReadinessUITests(unittest.TestCase):
    setUpClass = fixtures.ConversationIntegrationTests.__dict__["setUpClass"]
    setUp = fixtures.ConversationIntegrationTests.setUp
    tearDown = fixtures.ConversationIntegrationTests.tearDown
    wait_for = fixtures.ConversationIntegrationTests.wait_for
    reply = staticmethod(fixtures.ConversationIntegrationTests.reply)

    def test_explicit_recipient_is_visible_without_guessing_from_spoken_names(self):
        window = self.window
        window.refresh_conversation_stage()
        window.append_speech("Dave", "Jerry mentioned Hank earlier.")
        self.assertIsNone(window.history_records[-1].recipient)
        self.assertIsNone(window.conversation_stage.addressed_participant)
        window.append_speech("Dave", "What did you see?", "Jerry")
        record = window.history_records[-1]
        self.assertEqual((record.speaker, record.recipient), ("Dave", "Jerry"))
        self.assertEqual(record.recipient_id, window.body_id("Jerry"))
        self.assertEqual(window.conversation_stage.exchange_notice.text(), "Dave to Jerry")
        self.assertTrue(window.conversation_stage._buttons[window.body_id("Jerry")].addressed)
        self.assertIn("Dave  to Jerry", window.output_area.toPlainText())

    def test_readiness_markers_count_living_people_and_player_ready_stays_disabled(self):
        window = self.window
        window.refresh_conversation_stage()
        window.commit_vote_readiness("Dave", True)
        self.assertEqual(window.vote_readiness_summary.text(), "1/4 ready to vote")
        self.assertTrue(window.conversation_stage._buttons[window.body_id("Dave")].ready_to_vote)
        window.commit_vote_readiness(window.player_name, True)
        window.refresh_vote_readiness_ui()
        self.assertEqual(window.vote_button.text(), "Ready")
        self.assertFalse(window.vote_button.isEnabled())
        self.assertEqual(window.vote_readiness_summary.text(), "2/4 ready to vote")
        window.commit_vote_readiness("Dave", False)
        self.assertTrue(window.conversation_stage._buttons[window.body_id("Dave")].ready_to_vote)
        window.characters["Hank"]["alive"] = False
        window.refresh_conversation_stage()
        self.assertEqual(window.vote_readiness_summary.text(), "2/3 ready to vote")

    def test_unanimous_draft_notice_updates_when_draft_is_cleared(self):
        window = self.window
        window.interject_input.setText("An unfinished thought")
        for name in (*window.characters, window.player_name):
            window.commit_vote_readiness(name, True)
        self.assertIn("Send or clear your draft", window.vote_readiness_summary.text())
        with patch.object(window, "call_vote") as vote:
            window.interject_input.clear()
            self.app.processEvents()
            self.assertEqual(window.vote_readiness_summary.text(), "Everyone is ready to vote.")
            vote.assert_called_once()

    def test_ready_control_recovers_after_using_an_item_and_closing_inventory(self):
        window = self.window
        window.append_speech("Dave", "My account.")
        window.restore_conversation_decision()
        item = window.inventory.grant("muffle")
        window.open_inventory()
        self.assertTrue(window.use_inventory_item(item.instance_id, window.body_id("Dave")))
        self.assertFalse(window.vote_button.isEnabled())
        self.assertFalse(window.can_mark_vote_ready())
        window.overlay_host.close_page()
        self.app.processEvents()
        self.assertTrue(window.can_mark_vote_ready())
        self.assertTrue(window.vote_button.isEnabled())
        self.assertEqual(window.vote_button.text(), "Ready to vote")

    def test_bottom_notice_and_ready_control_fit_supported_window_sizes(self):
        window = self.window
        window.showNormal()
        window.set_action_output_mode(False)
        window.refresh_conversation_stage()
        window.append_speech("Dave", "Where were you?", window.player_name)
        window.run_conversation_loop()
        for width, height in ((800, 600), (1280, 720), (2560, 1440)):
            with self.subTest(width=width):
                window.resize(width, height)
                self.app.processEvents()
                self.assertEqual((window.width(), window.height()), (width, height))
                notice = window.required_reply_notice
                self.assertFalse(notice.isHidden())
                notice_bottom = notice.mapTo(window, notice.rect().bottomLeft()).y()
                input_top = window.interject_input.mapTo(window, QPoint()).y()
                self.assertLess(notice_bottom, input_top)
                self.assertGreater(notice_bottom, height // 2)
                vote = window.vote_button
                self.assertLessEqual(vote.fontMetrics().horizontalAdvance(vote.text()), vote.width() - 24)
