"""Physical action durations and pursuit through the actual Qt night adapter."""
import unittest
from unittest.mock import patch

import test_item_integration as fixtures
import test_night_behavior as behavior
from night_decisions import NightReaction
from tactical_night import TacticalNight
from npc_items import NPCItemState


class NightTimingTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__["setUpClass"]
    setUp = fixtures.ItemIntegrationTests.setUp
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    open_night = behavior.NightBehaviorTests.open_night
    enter = behavior.NightBehaviorTests.enter

    def press(self, kind, target=None):
        w = self.window
        if target is not None:
            index = w.night_target.findData(w.body_id(target))
            self.assertGreaterEqual(index, 0)
            w.night_target.setCurrentIndex(index)
        w.tactical_action(kind, (w.run_id, w.round_number, w.tactical_night.remaining, w.tactical_night.location))

    def setup_pursuit(self):
        w = self.window
        self.open_night({"Hank":"Kitchen", "Debra":"Kitchen", "Jerry":"Attic", "Dave":"Library", "Owen":"Cellar"})
        w.selected_weapon = self.weapon("knife")
        # Place the initial cohort physically, independently of randomized late arrivals.
        for event in w.night_arrivals.events[w.night_arrivals.cursor:]:
            w.resolve_guest_entry(event)
        w.night_arrivals.cursor = len(w.night_arrivals.events)
        self.stack.enter_context(patch.object(w.ai_runtime, "react_night", side_effect=
            lambda context, situation, **kw: NightReaction("leave", "Attic" if "Attic" in situation.destinations else situation.destinations[0], False)
            if situation.must_leave else NightReaction("stay", None, False)))
        self.enter("Kitchen")

    def test_correct_pursuit_catches_witness_after_first_escape(self):
        self.setup_pursuit()
        w = self.window
        start = w.tactical_night.minute
        self.press("attack", "Hank")
        self.assertFalse(w.characters["Hank"]["alive"])
        self.assertNotIn("Debra", w.room_assignments["Kitchen"])
        self.assertEqual(w.tactical_night.minute, start + 2)
        self.enter("Attic")
        self.assertIn("Debra", w.room_assignments["Attic"])
        self.assertTrue(w.tactical_available())
        self.press("attack", "Debra")
        self.assertFalse(w.characters["Debra"]["alive"])
        self.assertEqual(w.night_attacks[-1]["minute"], start + 4)
        self.assertEqual(w.tactical_night.remaining, 2)

    def test_earlier_committed_escape_beats_later_attack(self):
        self.setup_pursuit()
        w = self.window
        self.press("attack", "Hank")
        self.enter("Attic")
        # Spend a minute before attacking; a prior departure must not be rewound.
        w.notice_night_event(w.body_id("Debra"), "second-flight", w._night_world_minute,
            "Existing observation", must_leave=True, persist=False)
        w.night_wait_choice.addItem("One minute", "1")
        w.night_wait_choice.setCurrentIndex(w.night_wait_choice.count() - 1)
        self.press("wait")
        self.assertNotIn("Debra", w.room_assignments["Attic"])
        self.assertTrue(w.characters["Debra"]["alive"])

    def test_committed_departure_before_impact_spares_target(self):
        self.setup_pursuit()
        w = self.window
        w.selected_weapon = self.weapon("bare")
        w.notice_night_event(w.body_id("Hank"), "flight", w._night_world_minute,
            "Existing observation", must_leave=True, persist=False)
        ticket = next(ticket for ticket in w.night_activity.pending_tickets() if ticket.body_id == w.body_id("Hank"))
        w.night_activity.queue_move(ticket, "Kitchen", "Library", w._night_world_minute)
        w.night_activity.acknowledge(ticket)
        self.press("attack", "Hank")
        self.assertTrue(w.characters["Hank"]["alive"])
        self.assertEqual(w.night_attacks, [])
        self.assertNotIn("Hank", w.room_assignments["Kitchen"])

    def test_player_arrival_is_visible_to_same_minute_camera(self):
        self.setup_pursuit()
        w = self.window
        w.npc_items = NPCItemState({"Jerry":"camera"})
        w._camera_checked.discard(w.body_id("Jerry"))
        w._camera_due[w.body_id("Jerry")] = w.tactical_night.minute + 1
        self.enter("Attic")
        photo, = w.npc_items._photos_by_night[w.round_number]
        self.assertIn(w.body_id(w.player_name), photo.occupant_body_ids)
        self.assertEqual(photo.captured_at, w.tactical_night.time)

    def test_target_death_during_windup_prevents_second_attack(self):
        self.setup_pursuit()
        w = self.window
        w.selected_weapon = self.weapon("bare")
        w._night_impacts["scheduled-death"] = (w.tactical_night.minute + 1, 0,
            lambda: w.resolve_death("Hank", "scheduled-death"))
        self.press("attack", "Hank")
        self.assertFalse(w.characters["Hank"]["alive"])
        self.assertEqual(w.night_attacks, [])

    def test_ap_and_minutes_are_independent(self):
        clock = TacticalNight(1)
        move = clock.perform("move", "move", room="Kitchen")
        attack = clock.perform("attack", "attack", weapon_id="knife")
        clean = clock.perform("clean", "cleanup", weapon_id="knife")
        self.assertEqual((move.ended_minute - move.started_minute, move.cost), (1, 1))
        self.assertEqual((attack.ended_minute - attack.started_minute, attack.cost), (2, 1))
        self.assertEqual((clean.ended_minute - clean.started_minute, clean.cost), (2, 2))
        self.assertEqual(clock.remaining, 2)
