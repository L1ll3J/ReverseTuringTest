"""Tea memories keep the actual shared interval, participants and event-time names."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from game_rules import ItemEvent
from item_playstyles_gameplay import ItemPlaystylesGameplay
from night_behavior import NightBehavior
from night_time import format_night_time


class TeaHarness(ItemPlaystylesGameplay):
    remember_night_record = NightBehavior.remember_night_record
    format_night_time = staticmethod(format_night_time)

    def __init__(self):
        self.round_number = 1
        self.player_owner_id = "mind-host"
        self.people = (("body-host", "mind-host", "Alex"),
                       ("body-guest", "mind-guest", "Dave"),
                       ("body-onlooker", "mind-onlooker", "Hank"))
        self.mind_data = {mind: {"experiences": []} for _body, mind, _name in self.people}
        self._night_observation_receipts = set()
        self._tea_interval = None
        self.history = []
        self.public_events = []
        self.record_history = lambda text, **kwargs: self.history.append(text)
        self.invalidate_prepared_turn = Mock()
        self.trace = SimpleNamespace(record=Mock())

    def night_people(self, room):
        return self.people if room == "Kitchen" else ()


class TeaMemoryTests(unittest.TestCase):
    def setUp(self):
        self.host = TeaHarness()
        self.event = ItemEvent("tea-1", "tea_started", 1, actor_body_id="body-host",
                               target_body_id="body-guest", actor_room="Kitchen", minute=1200)

    def start(self, event=None):
        self.host.apply_playstyles_event(event or self.event, None, None)

    def test_host_and_guest_receive_exact_distinct_memories_without_onlooker_or_public_broadcast(self):
        self.start()
        self.host.close_tea_interval(1205)
        self.assertEqual(self.host.history, [
            "From 20:00 until 20:05, you shared tea with Dave in the Kitchen. "
            "You had offered them a hot cup and a little respite from the chaos and uncertainty in the house. "
            "You remember the soothing tea and a thoroughly enjoyable moment of peaceful company."])
        guest = self.host.mind_data["mind-guest"]["experiences"]
        self.assertEqual([record.text for record in guest], [
            "From 20:00 until 20:05, you shared tea with Alex in the Kitchen. "
            "Alex had offered you a hot cup and a little respite from the chaos and uncertainty in the house. "
            "You remember the warmth between your hands, the soothing tea and a thoroughly enjoyable moment of peaceful company."])
        self.assertEqual((guest[0].round_number, guest[0].source), (1, "self"))
        self.assertFalse(self.host.mind_data["mind-onlooker"]["experiences"])
        self.assertFalse(self.host.public_events)

    def test_early_departure_closes_only_the_actual_interval_once(self):
        self.start()
        self.host.close_tea_interval(1201, leaving_body="body-onlooker")
        self.assertIsNotNone(self.host._tea_interval)
        self.assertFalse(self.host.history)
        self.host.close_tea_interval(1202, leaving_body="body-guest")
        self.host.close_tea_interval(1210)
        self.assertEqual(len(self.host.history), 1)
        self.assertIn("From 20:00 until 20:02", self.host.history[0])
        self.assertEqual(len(self.host.mind_data["mind-guest"]["experiences"]), 1)

    def test_no_elapsed_shared_time_creates_no_warm_memory(self):
        for end in (1199, 1200):
            with self.subTest(end=end):
                self.start()
                self.host.close_tea_interval(end)
                self.assertIsNone(self.host._tea_interval)
                self.assertFalse(self.host.history)
                self.assertFalse(self.host.mind_data["mind-guest"]["experiences"])

    def test_absent_guest_or_missing_timestamp_cannot_create_a_shared_tea_memory(self):
        for event in (replace(self.event, target_body_id="not-present"), replace(self.event, minute=None)):
            with self.subTest(event=event):
                self.start(event)
                self.host.close_tea_interval(1205)
                self.assertIsNone(self.host._tea_interval)
                self.assertFalse(self.host.history)
                self.assertFalse(self.host.mind_data["mind-guest"]["experiences"])

    def test_later_body_and_appearance_exchange_does_not_rename_or_reassign_memories(self):
        self.start()
        self.host.people = (("body-host", "mind-guest", "Owen"),
                            ("body-guest", "mind-host", "Jerry"))
        self.host.close_tea_interval(1205)
        self.assertIn("shared tea with Dave", self.host.history[0])
        guest = self.host.mind_data["mind-guest"]["experiences"]
        self.assertIn("shared tea with Alex", guest[0].text)
        self.assertNotIn("Owen", guest[0].text)
        self.assertNotIn("Jerry", self.host.history[0])
        recipient_ids = [(call.args[1]["recipient_mind_id"], call.args[1]["recipient_body_id"])
                         for call in self.host.trace.record.call_args_list]
        self.assertEqual(recipient_ids, [("mind-host", "body-host"), ("mind-guest", "body-guest")])

    def test_replayed_completion_does_not_duplicate_permanent_memories(self):
        self.start()
        self.host.close_tea_interval(1205)
        self.start()
        self.host.close_tea_interval(1210)
        self.assertEqual(len(self.host.history), 1)
        self.assertEqual(len(self.host.mind_data["mind-guest"]["experiences"]), 1)
        self.assertIn("until 20:05", self.host.history[0])

    def test_controlled_host_memory_belongs_to_the_host_mind_not_the_remote_player(self):
        self.host.player_owner_id = "remote-controller"
        self.start()
        self.host.close_tea_interval(1205)
        self.assertFalse(self.host.history)
        self.assertIn("You had offered them", self.host.mind_data["mind-host"]["experiences"][0].text)
        self.assertIn("Alex had offered you", self.host.mind_data["mind-guest"]["experiences"][0].text)

    def test_interval_across_midnight_uses_the_recorded_clock_without_truncating_it(self):
        self.start(replace(self.event, minute=1439))
        self.host.close_tea_interval(1442)
        self.assertIn("From 23:59 until 00:02", self.host.history[0])


if __name__ == "__main__":
    unittest.main()
