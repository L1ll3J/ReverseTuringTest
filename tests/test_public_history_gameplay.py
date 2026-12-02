"""Engine commit order, perceived authorship and recall boundaries without services."""
from unittest.mock import patch
from xml.etree import ElementTree as ET
import unittest

from ai_context import SpeechProposal, render_character_messages
import test_love_potion_integration as love
import test_night_behavior as night


class PublicHistoryGameplayTests(unittest.TestCase):
    setUpClass = love.LovePotionIntegrationTests.__dict__["setUpClass"]
    setUp = love.LovePotionIntegrationTests.setUp
    tearDown = love.LovePotionIntegrationTests.tearDown

    def entries(self, character="Dave"):
        return render_character_messages(self.window.build_character_context(character))[1:]

    def test_actual_actions_share_order_with_speech_and_ignore_private_ui_history(self):
        window = self.window
        window.append_speech("Dave", "Before the gift.")
        window.record_history("PRIVATE_PLAYER_HISTORY", display=False)
        window.add_public_event("Alex gave Jerry a banana.", "Observed event")
        window.append_speech("Jerry", "After the gift.")
        messages = self.entries()
        self.assertEqual([message["role"] for message in messages], ["assistant", "user", "user"])
        self.assertEqual([ET.fromstring(message["content"]).text for message in messages],
                         ["Before the gift.", "Alex gave Jerry a banana.", "After the gift."])
        orders = (window.public_dialogue[0].public_order, window.public_events[0].public_order,
                  window.public_dialogue[1].public_order)
        self.assertEqual(orders, (1, 2, 3))
        self.assertNotIn("PRIVATE_PLAYER_HISTORY", str(messages))

    def test_body_exchange_retains_earlier_names_orders_and_actual_mind_roles(self):
        window = self.window
        window.append_speech("Dave", "Before changing bodies.")
        window.add_public_event("An earlier public event.", "Observed event")
        earlier = tuple(window.recalled_dialogue())
        window.exchange_player_mind(window.body_id("Dave"))
        window.append_speech("Alex", "Still the same person speaking.")
        messages = self.entries("Alex")
        self.assertEqual([message["role"] for message in messages], ["assistant", "user", "assistant"])
        self.assertEqual([ET.fromstring(messages[index]["content"]).get("speaker") for index in (0, 2)],
                         ["Dave", "Alex"])
        self.assertEqual(window.recalled_dialogue()[0], earlier[0])
        self.assertEqual([line.public_order for line in window.recalled_dialogue()], [1, 3])

    def test_throw_voice_as_own_appearance_is_external_between_real_speech(self):
        window = self.window
        window.append_speech("Dave", "My actual words.")
        voice = window.inventory.grant("throw_voice")
        self.assertTrue(window.use_inventory_item(voice.instance_id, window.body_id("Dave"),
                        message="Words I never said.", activation_id="voice"))
        window.add_public_event("An observed event after the voice.", "Observed event")
        messages = self.entries()
        self.assertEqual([message["role"] for message in messages], ["assistant", "user", "user"])
        self.assertEqual(ET.fromstring(messages[1]["content"]).tag, "utterance")
        self.assertEqual(ET.fromstring(messages[1]["content"]).text, "Words I never said.")
        self.assertEqual(ET.fromstring(messages[2]["content"]).tag, "action")

    def test_wipe_keeps_transcript_but_new_history_continues_after_old_order(self):
        window = self.window
        window.append_speech("Dave", "OLD_SPEECH")
        window.add_public_event("OLD_EVENT", "Observed event")
        window.clear_npc_recollections()
        window.round_number = 2
        window.add_public_event("NEW_EVENT", "Observed event")
        window.append_speech("Dave", "NEW_SPEECH")
        messages = self.entries()
        self.assertNotIn("OLD_", str(messages))
        self.assertEqual([ET.fromstring(message["content"]).text for message in messages],
                         ["NEW_EVENT", "NEW_SPEECH"])
        self.assertEqual([window.public_events[-1].public_order, window.public_dialogue[-1].public_order], [3, 4])
        self.assertTrue(any(record.text == "OLD_EVENT" for record in window.history_records))

    def test_observation_invalidates_prepared_reply_and_changes_actual_snapshot(self):
        window = self.window
        window.append_speech("Dave", "A committed account.")
        before = window.group_turn_snapshot()
        ticket = window.turn_preparation.reserve(before)
        self.assertTrue(window.turn_preparation.publish(ticket, before, "Dave", SpeechProposal(None, "Stale.")))
        window.add_public_event("A new public action.", "Observed event")
        after = window.group_turn_snapshot()
        self.assertNotEqual(before, after)
        self.assertFalse(window.ai_snapshot_is_current(before))
        self.assertIsNone(window.turn_preparation.take(after))
        self.assertFalse(window.turn_preparation.publish(ticket, after, "Dave", SpeechProposal(None, "Stale.")))

    def test_same_window_reset_starts_a_new_order_without_old_history(self):
        window = self.window
        window.add_public_event("OLD_EVENT", "Observed event")
        window.restart_game()
        self.assertEqual(window.public_history_order, 0)
        self.assertEqual(window.public_events, [])
        self.assertEqual(window.public_dialogue, [])
        window.add_public_event("NEW_EVENT", "Observed event")
        self.assertEqual(window.public_events[0].public_order, 1)


class FrozenNightHistoryTests(unittest.TestCase):
    setUpClass = night.NightBehaviorTests.__dict__["setUpClass"]
    setUp = night.NightBehaviorTests.setUp
    tearDown = night.NightBehaviorTests.tearDown
    weapon = night.NightBehaviorTests.weapon
    open_night = night.NightBehaviorTests.open_night

    def test_frozen_night_context_preserves_order_and_cannot_see_later_public_events(self):
        window = self.window
        window.append_speech("Dave", "Before the night.")
        window.add_public_event("Before-night event.", "Observed event")
        self.open_night()
        frozen = render_character_messages(window.build_night_context("Dave"))
        window.add_public_event("LATER_PUBLIC_SENTINEL", "Observed event")
        later = render_character_messages(window.build_night_context("Dave"))
        self.assertEqual(frozen, later)
        self.assertNotIn("LATER_PUBLIC_SENTINEL", str(later))
        self.assertEqual([ET.fromstring(message["content"]).tag for message in later[1:]],
                         ["utterance", "action"])


if __name__ == "__main__":
    unittest.main()
