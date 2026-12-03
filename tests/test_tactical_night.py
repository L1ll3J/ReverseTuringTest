"""Tactical action costs, ordering, replay boundaries and failure atomicity."""

from dataclasses import FrozenInstanceError
import unittest

from tactical_night import NightAction, TacticalNight


class TacticalNightTests(unittest.TestCase):
    def test_move_attack_and_cleanup_compete_for_same_time(self):
        night = TacticalNight(1)
        move = night.perform("move", "move", room="Kitchen")
        self.assertEqual(move, NightAction("move", "move", "Kitchen", 1140, 1141, 1))
        night.perform("attack", "attack", weapon_id="knife")
        self.assertEqual((night.time, night.attacks, night.cleaned), ("19:03", 1, False))
        night.perform("clean", "cleanup", weapon_id="knife")
        self.assertEqual((night.time, night.remaining, night.cleaned), ("19:05", 3, True))
        night.perform("again", "attack", weapon_id="knife")
        self.assertFalse(night.cleaned)
        self.assertFalse(night.can_perform("attack", weapon_id="knife"))
        self.assertTrue(night.can_perform("cleanup", weapon_id="knife"))
        night.perform("clean-again", "cleanup", weapon_id="knife")
        self.assertEqual(night.remaining, 1)

    def test_wait_interruption_preserves_receipts_and_cannot_rewind_completed_actions(self):
        night = TacticalNight(1)
        wait = night.perform('wait', 'wait', until=1440)
        interruption = night.interrupt_wait('wait', 1150)
        self.assertEqual((night.minute, night.remaining), (1150, 6))
        self.assertIs(night.actions[-1], wait)
        self.assertEqual(wait.ended_minute, 1440)
        night.perform('walk', 'move', room='Kitchen')
        self.assertIs(night.interrupt_wait('wait', 1150), interruption)
        self.assertEqual(night.minute, 1151)
        with self.assertRaises(ValueError):
            night.interrupt_wait('wait', 1149)
        with self.assertRaises(ValueError):
            night.interrupt_wait('walk', 1150)
        self.assertEqual(night.minute, 1151)

    def test_weapon_attack_costs_and_allowances(self):
        for weapon in ("bare", "pen", "stopwatch", "voodoo", "blackmagic"):
            with self.subTest(weapon=weapon):
                night = TacticalNight(1)
                night.perform("move", "move", room="Library")
                result = night.perform("attack", "attack", weapon_id=weapon)
                cost = {"bare": 1, "pen": 2, "stopwatch": 2, "voodoo": 3, "blackmagic": 2}[weapon]
                self.assertEqual((result.cost, night.remaining), (cost, 5 - cost))
                self.assertFalse(night.can_perform("attack", weapon_id=weapon))

    def test_replay_never_spends_more_time_or_changes_location(self):
        night = TacticalNight(1)
        first = night.perform("one", "move", room="Kitchen")
        night.perform("two", "move", room="Attic")
        self.assertIs(night.perform("one", "move", room="Kitchen"), first)
        self.assertEqual((night.location, night.remaining), ("Attic", 4))
        ended = night.finish("end")
        self.assertIs(night.perform("one", "move", room="Kitchen"), first)
        self.assertIs(night.finish("end"), ended)
        self.assertEqual((night.time, night.remaining, night.closed), ("19:22", 0, True))
        self.assertFalse(night.can_perform("wait"))
        with self.assertRaises(ValueError):
            night.finish("second-end")
        with self.assertRaises(ValueError):
            night.perform("three", "wait")

    def test_failed_actions_leave_every_state_field_unchanged(self):
        night = TacticalNight(1)
        failures = (("attack", {"weapon_id": "blackmagic"}), ("move", {}), ("search", {}),
                    ("detonate", {"weapon_id": "c4"}), ("unknown", {}))
        for index, (action, arguments) in enumerate(failures):
            before = dict(night.__dict__)
            before["_receipts"] = dict(night._receipts)
            self.assertFalse(night.can_perform(action, **arguments))
            with self.assertRaises(ValueError):
                night.perform(str(index), action, **arguments)
            self.assertEqual(night.__dict__, before)
        night.perform("valid", "move", room="Kitchen")
        with self.assertRaises(ValueError):
            night.perform("valid", "move", room="Library")
        self.assertEqual((night.location, night.remaining), ("Kitchen", 5))

    def test_c4_requires_plant_then_another_action_before_detonation(self):
        night = TacticalNight(1)
        night.perform("move", "move", room="Kitchen")
        night.perform("plant", "plant", weapon_id="c4")
        self.assertEqual(night.planted_room, "Kitchen")
        self.assertFalse(night.can_perform("plant", weapon_id="c4"))
        self.assertFalse(night.can_perform("detonate", weapon_id="c4"))
        night.perform("leave", "move", room="Library")
        shot = night.perform("boom", "detonate", weapon_id="c4")
        self.assertEqual((shot.room, night.location, night.remaining), ("Kitchen", "Library", 1))
        self.assertTrue(night.detonated)
        self.assertFalse(night.can_perform("detonate", weapon_id="c4"))

    def test_detonation_may_happen_in_the_planted_room(self):
        night = TacticalNight(1)
        night.perform("move", "move", room="Kitchen")
        night.perform("plant", "plant", weapon_id="c4")
        night.perform("wait", "wait")
        night.perform("boom", "detonate", room="Kitchen", weapon_id="c4")
        self.assertEqual(night.location, "Kitchen")

    def test_search_and_social_action_use_current_room(self):
        night = TacticalNight(1)
        night.perform("move", "move", room="Kitchen")
        self.assertFalse(night.can_perform("search", room="Attic"))
        self.assertFalse(night.can_perform("socialize"))
        night.perform("social", "socialize", weapon_id="love")
        self.assertFalse(night.can_perform("socialize", weapon_id="love"))
        self.assertEqual(night.perform("search", "search").room, "Kitchen")
        self.assertFalse(night.can_perform("attack", weapon_id="love"))

    def test_explicit_action_rooms_cannot_teleport(self):
        night = TacticalNight(1)
        night.perform("move", "move", room="Kitchen")
        for action, weapon in (("wait", "bare"), ("attack", "knife"),
                               ("plant", "c4"), ("socialize", "love")):
            self.assertFalse(night.can_perform(action, room="Attic", weapon_id=weapon))
        self.assertFalse(night.can_perform("move", room="Kitchen"))

    def test_finish_drains_remaining_time_even_if_no_actions_taken(self):
        night = TacticalNight(2)
        result = night.finish("end")
        self.assertEqual((result.started_minute, result.ended_minute, result.cost), (1140, 1170, 6))
        self.assertIsNone(result.room)

    def test_exhausted_budget_still_requires_finish_and_allows_it_once(self):
        night = TacticalNight(1, beats=1)
        night.perform("move", "move", room="Kitchen")
        self.assertFalse(night.closed)
        self.assertTrue(night.can_perform("wait"))
        end = night.finish("end")
        self.assertEqual((end.cost, end.started_minute, end.ended_minute), (0, 1141, 1141))
        self.assertTrue(night.closed)

    def test_waiting_is_free_positive_and_replay_safe_at_zero_ap(self):
        night = TacticalNight(1, beats=1, deadline_minute=1200)
        night.perform("enter", "move", room="Kitchen")
        self.assertEqual(night.remaining, 0)
        wait = night.perform("wait", "wait")
        self.assertEqual((wait.cost, wait.started_minute, wait.ended_minute), (0, 1141, 1146))
        self.assertEqual(night.remaining, 0)
        self.assertIs(night.perform("wait", "wait"), wait)
        self.assertEqual(night.minute, 1146)
        self.assertFalse(night.can_perform("wait", until=1146))
        self.assertFalse(night.can_perform("wait", until=1141))
        self.assertFalse(night.can_perform("move", room="Outside"))
        night.perform("deadline", "wait", until=1200)
        self.assertEqual(night.remaining, 0)
        self.assertFalse(night.can_perform("wait"))
        self.assertFalse(night.closed)
        night.finish("end")
        self.assertFalse(night.can_perform("wait", until=1201))
        with self.assertRaises(ValueError):
            night.perform("revive", "wait", until=1201)
        self.assertIs(night.perform("wait", "wait"), wait)

    def test_explicit_outside_is_normal_movement_and_supports_free_wait_and_speech(self):
        night = TacticalNight(1)
        self.assertFalse(night.can_perform("move", room="Outside"))
        wait = night.perform("outside-wait", "wait", room="Outside")
        self.assertEqual((wait.room, wait.cost, night.remaining), (None, 0, 6))
        night.perform("enter", "move", room="Kitchen")
        for action in ("wait", "room_speech", "item", "search", "attack"):
            self.assertFalse(night.can_perform(action, room="Outside"))
        leave = night.perform("leave", "move", room="Outside")
        self.assertEqual((leave.room, leave.cost, leave.ended_minute - leave.started_minute), (None, 1, 1))
        self.assertIsNone(night.location)
        self.assertIs(night.perform("leave", "move", room="Outside"), leave)
        speech = night.perform("speak", "room_speech", room="Outside")
        self.assertEqual((speech.room, speech.cost, speech.ended_minute - speech.started_minute), (None, 0, 1))
        self.assertEqual(night.remaining, 4)
        self.assertTrue(night.can_perform("attack", room="Outside"))
        self.assertFalse(night.can_perform("attack", room="Outside", weapon_id="blackmagic"))
        for action in ("search", "plant", "cleanup", "socialize"):
            self.assertFalse(night.can_perform(action, room="Outside"))

    def test_speech_at_zero_steps_is_timed_replay_safe_and_deadline_bounded(self):
        night = TacticalNight(1, beats=1, deadline_minute=1144)
        night.perform("enter", "move", room="Kitchen")
        self.assertEqual(night.remaining, 0)
        for index in range(3):
            self.assertTrue(night.can_perform("room_speech"))
            receipt = f"speech-{index}"
            speech = night.perform(receipt, "room_speech")
            self.assertEqual((speech.cost, speech.ended_minute - speech.started_minute), (0, 1))
            minute = night.minute
            self.assertIs(night.perform(receipt, "room_speech"), speech)
            self.assertEqual((night.remaining, night.minute), (0, minute))
        self.assertFalse(night.can_perform("room_speech"))
        with self.assertRaises(ValueError):
            night.perform("past-deadline", "room_speech")
        night.finish("end")
        self.assertFalse(night.can_perform("room_speech"))
        self.assertIs(night.perform("speech-0", "room_speech"), night.actions[1])

    def test_custom_clock_and_immutable_result(self):
        night = TacticalNight(1, start_minute=23 * 60 + 59, beats=2, minutes_per_beat=2)
        result = night.perform("wait", "wait")
        self.assertEqual(night.time, "00:01")
        with self.assertRaises(FrozenInstanceError):
            result.cost = 42

    def test_constructor_and_receipt_validation(self):
        for kwargs in ({"night": 0}, {"night": True}, {"night": 1, "beats": 0},
                       {"night": 1, "minutes_per_beat": -1}, {"night": 1, "start_minute": 1440}):
            with self.assertRaises(ValueError):
                TacticalNight(**kwargs)
        night = TacticalNight(1)
        for receipt in (None, "", " ", 2):
            with self.assertRaises(ValueError):
                night.perform(receipt, "wait")
        for room in ("", " ", 1):
            self.assertFalse(night.can_perform("move", room=room))
        self.assertEqual(night.remaining, 6)

    def test_earned_bonus_attack_survives_exhausted_time_but_not_finish(self):
        night = TacticalNight(1, beats=2)
        night.perform("move", "move", room="Kitchen")
        night.perform("attack", "attack")
        self.assertFalse(night.can_perform("bonus_attack"))
        self.assertEqual(night.grant_bonus_attack("earned"), 1)
        self.assertEqual(night.grant_bonus_attack("earned"), 1)
        self.assertEqual((night.bonus_attacks, night.remaining), (1, 0))
        self.assertFalse(night.can_perform("bonus_attack", room="Attic"))
        extra = night.perform("extra", "bonus_attack")
        self.assertEqual((extra.cost, extra.started_minute, extra.ended_minute), (0, 1143, 1145))
        self.assertEqual((night.attacks, night.bonus_attacks_used, night.bonus_attacks), (1, 1, 0))
        self.assertIs(night.perform("extra", "bonus_attack"), extra)
        self.assertFalse(night.can_perform("bonus_attack"))
        night.finish("end")
        with self.assertRaises(ValueError):
            night.grant_bonus_attack("late")
        self.assertEqual(night.grant_bonus_attack("earned"), 1)

    def test_free_knife_attacks_at_zero_steps_remain_timed_bounded_and_replay_safe(self):
        night = TacticalNight(1, beats=1, deadline_minute=1147)
        night.perform("enter", "move", room="Kitchen")
        first = night.perform("first", "attack", weapon_id="knife")
        self.assertEqual((first.cost, first.started_minute, first.ended_minute), (0, 1141, 1143))
        second = night.perform("second", "attack", weapon_id="knife")
        self.assertEqual((second.cost, second.started_minute, second.ended_minute), (0, 1143, 1145))
        self.assertEqual((night.remaining, night.attacks), (0, 2))
        self.assertIs(night.perform("first", "attack", weapon_id="knife"), first)
        self.assertFalse(night.can_perform("attack", weapon_id="knife"))
        self.assertFalse(night.can_perform("cleanup", weapon_id="knife"))
        night.finish("end")
        self.assertFalse(night.can_perform("attack", weapon_id="knife"))
        short = TacticalNight(1, beats=1, deadline_minute=1142)
        short.perform("enter", "move", room="Kitchen")
        self.assertFalse(short.can_perform("attack", weapon_id="knife"))
        self.assertEqual((short.remaining, short.attacks), (0, 0))

    def test_committed_actions_are_an_immutable_replay_deduplicated_snapshot(self):
        night = TacticalNight(1)
        enter = night.perform("enter", "move", room="Kitchen")
        first = night.actions
        night.grant_bonus_attack("credit")
        wait = night.perform("wait", "wait")
        self.assertEqual(first, (enter,))
        self.assertEqual(night.actions, (enter, wait))
        self.assertIs(night.perform("enter", "move", room="Kitchen"), enter)
        self.assertEqual(night.actions, (enter, wait))

    def test_settled_world_time_advances_only_an_open_clock_without_action_or_cost(self):
        night = TacticalNight(1, deadline_minute=1500)
        self.assertEqual(night.advance_to(1200), 1200)
        self.assertEqual(night.advance_to(1200), 1200)
        self.assertEqual((night.remaining, night.actions), (6, ()))
        for invalid in (1199, 1501, True, "20:00"):
            with self.assertRaises(ValueError):
                night.advance_to(invalid)
            self.assertEqual((night.minute, night.remaining), (1200, 6))
        night.finish("end")
        with self.assertRaises(ValueError):
            night.advance_to(1500)

    def test_bonus_grant_receipts_cannot_collide_with_actions(self):
        night = TacticalNight(1)
        night.grant_bonus_attack("same")
        with self.assertRaises(ValueError):
            night.perform("same", "wait")
        with self.assertRaises(ValueError):
            night.finish("same")
        self.assertEqual((night.bonus_attacks, night.remaining), (1, 6))

    def test_end_and_perform_cannot_share_receipt(self):
        night = TacticalNight(1)
        night.perform("shared", "wait")
        with self.assertRaises(ValueError):
            night.finish("shared")
        self.assertFalse(night.closed)
        self.assertEqual(night.remaining, 6)


if __name__ == "__main__":
    unittest.main()
