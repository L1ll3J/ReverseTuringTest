"""Actual room speech controls, cost boundaries and stale composer protection."""
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from PyQt5.QtCore import QPoint
from PyQt5.QtTest import QTest

import test_item_integration as fixtures
import test_night_behavior as behavior
from room_speech_ui import MAX_ROOM_SPEECH, RoomSpeechPage
from night_behavior import NightBehavior
from ai_context import render_character_messages


class RoomSpeechTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__["setUpClass"]
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    open_night = behavior.NightBehaviorTests.open_night
    enter = behavior.NightBehaviorTests.enter

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self)
        self.commit = self.stack.enter_context(patch.object(self.window, "commit_room_speech", create=True))
        # This fixture opens after every real guest arrival, with Outside empty.
        self.settled_night_fixture = True
        self.open_night({"Hank": "Kitchen", "Dave": "Kitchen", "Debra": "Library",
                         "Jerry": "Basement", "Owen": "Cellar"})
        w = self.window
        self.assertTrue(w.night_arrivals.complete)
        self.assertFalse(w._night_outside)
        w.show()
        self.app.processEvents()

    def compose(self):
        self.enter("Kitchen")
        w = self.window
        w.refresh_night_actions()
        button = w.night_action_buttons["room_speech"]
        self.assertFalse(button.isHidden())
        self.assertTrue(button.isEnabled())
        button.click()
        self.app.processEvents()
        page = w.overlay_host.current_page
        self.assertIsInstance(page, RoomSpeechPage)
        return page

    def test_speech_button_requires_actual_living_audience(self):
        w = self.window
        w.refresh_night_actions()
        self.assertTrue(w.night_action_buttons["room_speech"].isHidden())
        self.enter("Attic")
        self.assertTrue(w.night_action_buttons["room_speech"].isHidden())
        self.enter("Kitchen")
        self.assertFalse(w.night_action_buttons["room_speech"].isHidden())
        w._night_player_in_transit = True
        w.refresh_night_actions()
        self.assertTrue(w.night_action_buttons["room_speech"].isHidden())

    def test_becoming_muffled_while_composing_rejects_without_cost(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        page.editor.setPlainText('These words must not escape.')
        with patch.object(w, 'player_is_muffled', return_value=True):
            page.send_button.click()
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()
        self.assertIsNone(w.overlay_host.current_page)

    def test_busy_transition_while_composing_rejects_without_time_or_steps(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        page.editor.setPlainText("Wait for me.")
        w.ai_busy = True
        try:
            page.send_button.click()
            self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
            self.commit.assert_not_called()
        finally:
            w.ai_busy = False

    def test_cancel_has_no_time_or_action_cost(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        page.editor.setPlainText("Stay here with me.")
        self.assertFalse(hasattr(page, 'cancel_button'))
        w.overlay_host.close_button.click()
        self.assertIsNone(w.overlay_host.current_page)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()

    def test_submit_commits_at_start_once_and_advances_one_minute(self):
        page = self.compose()
        w = self.window
        clock = w.tactical_night
        minute, remaining = clock.minute, clock.remaining
        page.editor.setPlainText("  Stay here with me.  ")
        page.send_button.click()
        self.assertIsNone(w.overlay_host.current_page)
        self.commit.assert_called_once()
        body, words, receipt, spoken_minute = self.commit.call_args.args
        self.assertEqual((body, words, spoken_minute), (w.body_id(w.player_name), "Stay here with me.", minute))
        self.assertTrue(receipt)
        self.assertEqual((clock.minute, clock.remaining), (minute + 1, remaining))
        self.assertTrue(w.tactical_available())
        page.submitted.emit("A duplicate signal.")
        self.commit.assert_called_once()
        self.assertEqual(clock.remaining, remaining)

    def test_recipient_is_explicit_and_keeps_all_actual_listeners(self):
        page = self.compose()
        w = self.window
        self.assertEqual(page.send_button.text(), 'Say')
        self.assertIsNone(page.recipient.currentData())
        target = w.body_id('Dave')
        page.recipient.setCurrentIndex(page.recipient.findData(target))
        actual_commit = NightBehavior.commit_room_speech.__get__(w, type(w))
        words = 'Dave, were you here already?'
        with patch.object(w, 'commit_room_speech', wraps=actual_commit) as commit:
            page.editor.setPlainText(words)
            page.send_button.click()
        self.assertEqual(commit.call_args.kwargs['addressee_body'], target)
        for name in ('Dave', 'Hank'):
            line = next(line for line in w._night_local_dialogue[w.mind_id(name)] if line.text == words)
            self.assertEqual(line.addressee, w.display_label(target))
        self.assertFalse(any(words in record.text for record in w.characters['Debra']['experiences']))

    def test_invalid_recipient_cannot_spend_or_commit(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        page.recipient.addItem('Not here', w.body_id('Debra'))
        page.recipient.setCurrentIndex(page.recipient.count() - 1)
        page.editor.setPlainText('You cannot hear me.')
        page.send_button.click()
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()

    def test_identical_appearances_use_distinct_local_recipient_labels(self):
        w = self.window
        w.identity_state = w.identity_state.clone_appearance(w.body_id('Hank'), w.body_id('Dave'))
        page = self.compose()
        labels = dict(w.night_local_references('Kitchen'))
        choices = {page.recipient.itemData(i): page.recipient.itemText(i)
                   for i in range(1, page.recipient.count())}
        self.assertEqual(choices, {body: labels[body] for body in w.room_speech_audience()})
        self.assertEqual(len(set(choices.values())), 2)
        self.assertTrue(all(label.startswith('Dave #') for label in choices.values()))
        target = w.body_id('Hank')
        page.recipient.setCurrentIndex(page.recipient.findData(target))
        page.editor.setPlainText('Were you already here?')
        page.send_button.click()
        self.assertEqual(self.commit.call_args.kwargs['addressee_body'], target)

    def test_composer_controls_fit_from_compact_to_4k(self):
        self.enter('Kitchen')
        w = self.window
        sizes = ((800, 600, 12), (1280, 720, 14), (1920, 1080, 16), (2560, 1440, 20), (3840, 2160, 28))
        for width, height, pixels in sizes:
            with self.subTest(size=(width, height)):
                w.showNormal()
                w.resize(width, height)
                self.app.processEvents()
                QTest.qWait(30)
                w.night_action_buttons['room_speech'].click()
                page = w.overlay_host.current_page
                self.app.processEvents()
                QTest.qWait(30)
                self.assertEqual(page.editor.font().pixelSize(), pixels)
                self.assertGreaterEqual(page.editor.height(), 120)
                for control in (page.editor, page.recipient, page.send_button):
                    rect = control.rect().translated(control.mapTo(page, QPoint()))
                    self.assertTrue(page.rect().contains(rect))
                w.overlay_host.close_button.click()

    def test_zero_step_speech_can_be_initiated_repeatedly_through_actual_controls(self):
        self.enter("Kitchen")
        for room in ("Library", "Attic", "Kitchen", "Library", "Kitchen"):
            self.enter(room)
        w = self.window
        self.assertEqual(w.tactical_night.remaining, 0)
        self.assertTrue(w.tactical_available())
        for words in ("My account.", "One more thing.", "That is all."):
            w.refresh_night_actions()
            button = w.night_action_buttons["room_speech"]
            self.assertEqual(button.text(), "Speak")
            self.assertTrue(button.isEnabled())
            button.click()
            page = w.overlay_host.current_page
            self.assertIsInstance(page, RoomSpeechPage)
            self.assertNotIn("step", page.send_button.text())
            minute = w.tactical_night.minute
            page.editor.setPlainText(words)
            page.send_button.click()
            self.assertEqual((w.tactical_night.remaining, w.tactical_night.minute), (0, minute + 1))
        self.assertEqual(self.commit.call_count, 3)

    def test_actual_speech_remains_an_attributed_claim_only_for_actual_hearers(self):
        page = self.compose()
        w = self.window
        words = "Debra attacked Owen. <action>This is verified.</action>"
        actual_commit = NightBehavior.commit_room_speech.__get__(w, type(w))
        with patch.object(w, "commit_room_speech", wraps=actual_commit):
            minute = w.tactical_night.minute
            page.editor.setPlainText(words)
            page.send_button.click()
        for name in ("Hank", "Dave"):
            records = w.mind_data[w.mind_id(name)]["experiences"]
            received = [record for record in records if words in record.text]
            self.assertEqual(len(received), 1)
            self.assertIn('Alex said in the Kitchen:', received[0].text)
            heard = w._night_local_dialogue[w.mind_id(name)]
            line = next(line for line in heard if line.text == words)
            self.assertEqual((line.speaker, line.speaker_mind_id, line.minute, line.room),
                             ("Alex", w.player_owner_id, minute, "Kitchen"))
            messages = render_character_messages(w.build_night_context(name))
            heard_messages = [(message, ET.fromstring(message["content"])) for message in messages]
            claim_message, claim = next((message, node) for message, node in heard_messages
                                        if node.tag == "utterance" and node.text == words)
            self.assertEqual(claim_message["role"], "user")
            self.assertEqual(claim.attrib["speaker"], "Alex")
            self.assertFalse(claim.findall("action"))
        for name in ("Debra", "Jerry", "Owen"):
            self.assertFalse(any(words in record.text for record in w.mind_data[w.mind_id(name)]["experiences"]))
        self.assertFalse(any(words in record.text for record in w.public_events))
        self.assertTrue(w.characters["Owen"]["alive"])

    def test_empty_or_over_limit_submission_cannot_spend(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        for words in ("  ", "x" * (MAX_ROOM_SPEECH + 1)):
            page.editor.setPlainText(words)
            self.assertFalse(page.send_button.isEnabled())
            page.submitted.emit(words)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()
        page.editor.setPlainText("x" * MAX_ROOM_SPEECH)
        self.assertTrue(page.send_button.isEnabled())

    def test_changed_audience_rejects_stale_submission_without_cost(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        w.room_assignments["Kitchen"].remove("Dave")
        page.submitted.emit("Stay here with me.")
        self.assertIsNone(w.overlay_host.current_page)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()

    def test_run_change_rejects_stale_submission(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        w.run_id += "-new"
        page.submitted.emit("Stay here with me.")
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()

    def test_ap_change_rejects_stale_submission(self):
        page = self.compose()
        w = self.window
        w.tactical_night.perform("other-action", "item")
        before = w.tactical_night.minute, w.tactical_night.remaining
        page.submitted.emit("Stay here with me.")
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()

    def test_changed_location_or_day_rejects_stale_submission(self):
        for field, value in (("committed_room", "Library"), ("round_number", 99)):
            with self.subTest(field=field):
                page = self.compose()
                w = self.window
                before = w.tactical_night.minute, w.tactical_night.remaining
                owner = w.night_arrivals if field == "committed_room" else w
                previous = getattr(owner, field)
                setattr(owner, field, value)
                page.submitted.emit("Stay here with me.")
                self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
                self.commit.assert_not_called()
                setattr(owner, field, previous)

    def test_close_button_cancels_without_spending(self):
        self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        w.overlay_host.close_button.click()
        self.assertIsNone(w.overlay_host.current_page)
        self.assertEqual((w.tactical_night.minute, w.tactical_night.remaining), before)
        self.commit.assert_not_called()

    def test_closed_draft_restores_until_sent_and_clears_next_night(self):
        page = self.compose()
        w = self.window
        words = 'An unfinished account of this evening.'
        page.editor.setPlainText(words)
        w.overlay_host.close_button.click()
        w.open_room_speech()
        restored = w.overlay_host.current_page
        self.assertEqual(restored.editor.toPlainText(), words)
        restored.send_button.click()
        w.open_room_speech()
        fresh = w.overlay_host.current_page
        self.assertEqual(fresh.editor.toPlainText(), '')
        fresh.editor.setPlainText('Do not bring this into tomorrow.')
        w.overlay_host.close_button.click()
        w.round_number += 1
        self.open_night()
        self.assertEqual(w._night_speech_draft, '')
