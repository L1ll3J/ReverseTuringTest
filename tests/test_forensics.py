"""Actual fatal-event timing and Super Hard morning disclosure, entirely offline."""

from dataclasses import FrozenInstanceError, replace
import unittest
from unittest.mock import patch

import test_item_integration as item_fixture
import test_item_playstyles_gameplay as playstyle_fixture
import test_night_behavior as night_fixture
from night_arrivals import NightArrivals
import main as game
from fatality_records import FatalityLedger, FatalityRecord
from game_rules import DeathCause
from night_time import EVENING_START, NIGHT_DEADLINE, format_night_time


class FatalityLedgerTests(unittest.TestCase):
    def test_records_are_immutable_and_replays_cannot_rewrite_facts(self):
        ledger = FatalityLedger()
        record = FatalityRecord("attempt", "body", "Dave", 1, "action", 1439, DeathCause.ATTACK)
        self.assertTrue(ledger.record(record))
        self.assertFalse(ledger.record(record))
        with self.assertRaises(FrozenInstanceError):
            record.minute = 1441
        with self.assertRaises(ValueError):
            ledger.record(replace(record, minute=1441))
        self.assertEqual(ledger.records, (record,))
        self.assertEqual(ledger.pending_morning(1), (record,))
        ledger.mark_published(record.attempt_id)
        self.assertFalse(ledger.pending_morning(1))
        with self.assertRaises(ValueError):
            ledger.mark_published("unknown")

    def test_unknown_and_daytime_times_are_never_invented(self):
        ledger = FatalityLedger()
        ledger.record(FatalityRecord("a", "body", "Dave", 1, "conversation", None, DeathCause.ATTACK))
        ledger.record(FatalityRecord("b", "other", "Jerry", 1, "action", None, DeathCause.CURSE))
        self.assertFalse(ledger.pending_morning(1))
        with self.assertRaises(ValueError):
            FatalityRecord("c", "third", "Hank", 1, "voting", 1200, DeathCause.EXECUTION)
        for minute in (True, -1, 2880):
            with self.subTest(minute=minute), self.assertRaises(ValueError):
                FatalityRecord("c", "third", "Hank", 1, "action", minute, DeathCause.ATTACK)

    def test_midnight_keeps_chronological_minutes_and_formats_clock_labels(self):
        ledger = FatalityLedger()
        for attempt, minute in (("before", 1439), ("after", 1442)):
            ledger.record(FatalityRecord(attempt, attempt, "Dave", 1, "action", minute, DeathCause.ATTACK))
        records = ledger.pending_morning(1)
        self.assertEqual(tuple(record.minute for record in records), (1439, 1442))
        self.assertEqual(tuple(format_night_time(record.minute) for record in records), ("23:59", "00:02"))
        self.assertFalse(ledger.pending_morning(2))


class ForensicNightTests(unittest.TestCase):
    setUpClass = playstyle_fixture.NightPlaystyleTests.__dict__["setUpClass"]
    setUp = playstyle_fixture.NightPlaystyleTests.setUp
    tearDown = playstyle_fixture.NightPlaystyleTests.tearDown
    open_night = playstyle_fixture.NightPlaystyleTests.open_night
    enter = playstyle_fixture.NightPlaystyleTests.enter
    action = playstyle_fixture.NightPlaystyleTests.action
    weapon = playstyle_fixture.NightPlaystyleTests.weapon
    conversation = playstyle_fixture.NightPlaystyleTests.conversation
    arm_optional = item_fixture.ItemIntegrationTests.arm_optional
    vote = item_fixture.ItemIntegrationTests.vote
    wait_for_workers = item_fixture.ItemIntegrationTests.wait_for_workers

    def report_texts(self):
        return [event.text for event in self.window.public_events if event.text.startswith("The coroner places ")]

    def morning(self):
        self.action("end")
        panel = self.window.weapon_aftermath_panel
        if panel is not None and not panel.isHidden():
            self.window.keep_weapon_button.click()
        self.assertEqual(self.window.phase, "conversation")

    def test_real_attack_reports_actual_impact_once_in_hard_morning_and_context(self):
        self.open_night()
        self.enter("Kitchen")
        self.action("attack", "Dave")
        window = self.window
        record, = window.fatalities.records
        self.assertEqual(record.minute, window.night_attacks[-1]["minute"])
        self.assertEqual((record.body_id, record.name, record.room_id), (window.body_id("Dave"), "Dave", "Kitchen"))
        self.assertFalse(self.report_texts())
        self.morning()
        expected = f"The coroner places Dave's time of death at {format_night_time(record.minute)}."
        self.assertEqual(self.report_texts(), [expected])
        window.publish_forensic_deaths()
        self.assertEqual(self.report_texts(), [expected])
        self.assertIn(expected, [event.text for event in window.build_character_context("Hank").public_events])
        self.assertIn(expected, window.output_area.toPlainText())

    def test_easy_retains_fatal_facts_without_disclosing_them(self):
        self.open_night()
        self.window.show_room_allocations = True
        self.enter("Kitchen")
        self.action("attack", "Dave")
        self.morning()
        self.assertEqual(len(self.window.fatalities.records), 1)
        self.assertFalse(self.report_texts())
        self.assertFalse(any("The coroner places " in event.text
                             for event in self.window.build_character_context("Hank").public_events))

    def test_guardian_and_deferred_attack_have_no_fatality(self):
        self.conversation()
        self.arm_optional("guardian_angel")
        window = self.window
        window.phase = "action"
        decision = window.resolve_death(window.player_name, "protected", minute=1220)
        self.assertTrue(decision.prevented)
        self.assertFalse(window.fatalities.records)
        self.open_night()
        self.enter("Kitchen")
        item = window.inventory.grant("borrowed_time")
        self.assertTrue(window.use_inventory_item(item.instance_id))
        self.action("attack", "Dave")
        self.assertTrue(window.night_attacks[-1]["deferred"])
        self.assertFalse(window.fatalities.records)

    def test_due_curse_uses_new_evening_not_previous_night_clock_and_is_replay_safe(self):
        self.conversation()
        self.arm_optional("occult_ritual", target="Dave")
        window = self.window
        window.phase = "action"
        window.round_number = 3
        window._night_world_minute = NIGHT_DEADLINE
        window.resolve_action_curses()
        window.resolve_action_curses()
        record, = window.fatalities.records
        self.assertEqual((record.minute, record.day, record.cause), (EVENING_START, 3, DeathCause.CURSE))
        window.show_room_allocations = False
        window.run_conversation_phase()
        self.assertEqual(self.report_texts(), ["The coroner places Dave's time of death at 19:00."])

    def test_borrowed_time_reports_following_night_collapse_not_original_attack(self):
        self.open_night()
        self.enter("Kitchen")
        window = self.window
        item = window.inventory.grant("borrowed_time")
        self.assertTrue(window.use_inventory_item(item.instance_id))
        self.action("attack", "Dave")
        original_minute = window.night_attacks[-1]["minute"]
        self.morning()
        self.assertFalse(self.report_texts())
        self.open_night()
        self.morning()
        record, = window.fatalities.records
        self.assertEqual(record.day, 2)
        self.assertEqual(record.minute, window._night_world_minute)
        self.assertNotEqual(record.minute, original_minute)
        self.assertEqual(self.report_texts(), [f"The coroner places Dave's time of death at {format_night_time(record.minute)}."])
        window.resolve_borrowed_night_deadlines()
        self.assertEqual(window.fatalities.records, (record,))

    def test_replay_and_later_appearance_changes_do_not_rename_the_record(self):
        self.open_night()
        self.enter("Kitchen")
        window = self.window
        decision = window.resolve_death("Dave", "captured", minute=1221, room_id="Kitchen")
        record, = window.fatalities.records
        self.assertFalse(window.apply_resolved_death(decision, minute=1500, observed_name="Somebody else"))
        window.identity_state = window.identity_state.clone_appearance(window.body_id("Dave"), window.body_id("Hank"))
        self.morning()
        self.assertEqual(window.fatalities.records, (record,))
        self.assertEqual(self.report_texts(), ["The coroner places Dave's time of death at 20:21."])

    def test_discussion_revolver_does_not_borrow_the_previous_night_clock(self):
        self.conversation()
        window = self.window
        window._night_world_minute = 1222
        item = window.inventory.grant("revolver")
        self.assertTrue(window.use_inventory_item(item.instance_id, window.body_id("Dave")))
        record, = window.fatalities.records
        self.assertEqual((record.minute, record.phase), (None, "conversation"))
        window.show_room_allocations = False
        window.publish_forensic_deaths()
        self.assertFalse(self.report_texts())

    def test_trap_uses_actual_entry_time_and_no_early_disclosure(self):
        self.conversation()
        self.arm_optional("booby_trap", room="Kitchen")
        self.open_night()
        window = self.window
        window.night_wait_choice.addItem("Until guests arrive", "60")
        window.night_wait_choice.setCurrentIndex(window.night_wait_choice.count() - 1)
        self.action("wait")
        record, = window.fatalities.records
        arrival = next(event for event in window.night_arrivals.events if event.body_id == record.body_id)
        self.assertEqual((record.minute, record.cause), (arrival.minute, DeathCause.TRAP))
        self.assertFalse(self.report_texts())
        self.morning()
        self.assertEqual(self.report_texts(), [f"The coroner places {record.name}'s time of death at {format_night_time(arrival.minute)}."])

    def test_resolved_execution_does_not_receive_a_stale_night_time(self):
        self.conversation()
        window = self.window
        window._night_world_minute = 1222
        self.vote({"Alex": "Jerry", "Dave": "Jerry", "Jerry": "NONE",
                   "Hank": "Jerry", "Owen": "Jerry", "Debra": "Jerry"})
        record, = window.fatalities.records
        self.assertEqual((record.minute, record.phase, record.cause), (None, "voting", DeathCause.EXECUTION))
        self.assertFalse(window.fatalities.pending_morning(window.round_number))
        self.assertFalse(self.report_texts())

    def test_actual_c4_detonation_records_all_deaths_including_player_at_one_instant(self):
        self.open_night()
        window = self.window
        window.selected_weapon = self.weapon("c4")
        self.enter("Kitchen")
        self.action("plant")
        self.action("wait")
        minute = window.tactical_night.minute
        self.action("detonate")
        records = window.fatalities.records
        self.assertEqual({record.name for record in records}, {"Dave", "Hank", "Alex"})
        self.assertEqual({record.minute for record in records}, {minute})
        self.assertTrue(window.game_over)
        self.assertFalse(self.report_texts())

    def test_c4_morning_reports_only_actual_deaths_when_guardian_saves_player(self):
        self.conversation()
        self.arm_optional("guardian_angel")
        self.open_night()
        window = self.window
        window.selected_weapon = self.weapon("c4")
        self.enter("Kitchen")
        self.action("plant")
        self.action("wait")
        minute = window.tactical_night.minute
        self.action("detonate")
        self.assertTrue(window.player_alive)
        self.assertEqual({record.name for record in window.fatalities.records}, {"Dave", "Hank"})
        self.morning()
        self.assertEqual(set(self.report_texts()), {
            f"The coroner places {name}'s time of death at {format_night_time(minute)}." for name in ("Dave", "Hank")})

    def test_voodoo_records_former_body_death_and_preserves_victim_appearance(self):
        self.open_night()
        window = self.window
        old_body = window.body_id(window.player_name)
        window.selected_weapon = self.weapon("voodoo")
        self.enter("Kitchen")
        self.action("attack", "Dave")
        record, = window.fatalities.records
        self.assertEqual((record.body_id, record.name), (old_body, "Alex"))
        self.assertTrue(window.player_alive)
        self.assertEqual(window.perceived_actor(window.player_name), "Dave")
        self.morning()
        self.assertEqual(self.report_texts(), [f"The coroner places Alex's time of death at {format_night_time(record.minute)}."])

    def test_protected_voodoo_duplicate_has_no_death_to_report(self):
        self.conversation()
        window = self.window
        original = window.body_id(window.player_name)
        window.exchange_player_mind(window.body_id("Dave"))
        self.arm_optional("guardian_angel")
        window.exchange_player_mind(original)
        self.open_night()
        window.selected_weapon = self.weapon("voodoo")
        self.enter("Kitchen")
        self.action("attack", "Dave")
        self.assertTrue(window.player_alive)
        self.assertTrue(window.characters["Dave"]["alive"])
        self.assertFalse(window.fatalities.records)
        self.morning()
        self.assertFalse(self.report_texts())

    def test_real_after_midnight_attack_preserves_the_clock_minute(self):
        def schedule(day, placements):
            return NightArrivals(day, placements, rng=item_fixture.ArrivalFixtureRng(),
                                 initial_count=1, start_minute=1170, gap_minutes=(2, 2),
                                 player_start_minute=1185, deadline_minute=1500)
        with patch.object(game, "NightArrivals", side_effect=schedule):
            night_fixture.NightBehaviorTests.open_night(self)
        window = self.window
        window.night_wait_choice.addItem("Until midnight", str(1440 - window.tactical_night.minute))
        window.night_wait_choice.setCurrentIndex(window.night_wait_choice.count() - 1)
        self.action("wait")
        self.enter("Kitchen")
        self.action("attack", "Dave")
        record, = window.fatalities.records
        self.assertGreaterEqual(record.minute, 1440)
        self.assertLess(record.minute, 1500)
        self.morning()
        self.assertEqual(self.report_texts(), [f"The coroner places Dave's time of death at {format_night_time(record.minute)}."])


if __name__ == "__main__":
    unittest.main()
