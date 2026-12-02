"""Actual room speech controls, cost boundaries and stale composer protection."""
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_night_behavior as behavior
from room_speech_ui import MAX_ROOM_SPEECH, RoomSpeechPage


class RoomSpeechTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__["setUpClass"]
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    open_night = behavior.NightBehaviorTests.open_night
    enter = behavior.NightBehaviorTests.enter

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self)
        self.commit = self.stack.enter_context(patch.object(self.window, "commit_room_speech", create=True))
        self.open_night()
        w = self.window
        # An established, physically occupied room without randomized later arrivals.
        w.room_assignments = {room: [] for room in w.rooms}
        w.room_assignments["Kitchen"] = ["Hank", "Dave"]
        w.room_assignments["Library"] = ["Debra"]
        w.night_arrivals.cursor = len(w.night_arrivals.events)
        w._camera_due.clear()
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

    def test_cancel_has_no_time_or_action_cost(self):
        page = self.compose()
        w = self.window
        before = w.tactical_night.minute, w.tactical_night.remaining
        page.editor.setPlainText("Stay here with me.")
        page.cancel_button.click()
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
        self.assertEqual((clock.minute, clock.remaining), (minute + 1, remaining - 1))
        self.assertTrue(w.tactical_available())
        page.submitted.emit("A duplicate signal.")
        self.commit.assert_called_once()
        self.assertEqual(clock.remaining, remaining - 1)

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
