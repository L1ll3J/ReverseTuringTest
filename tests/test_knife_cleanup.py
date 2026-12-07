"""Knife tradeoffs through clock actions, physical entries and the real reward controls."""
from tests.night_wait_helpers import end_night
from dataclasses import replace
import unittest
from unittest.mock import patch

from PyQt5.QtCore import QCoreApplication, QEvent
from PyQt5.QtTest import QTest

import main as game
import test_item_integration as fixtures
from items import DraftState
from night_arrivals import NightArrivals
from night_decisions import NightReaction
from npc_items import NPCItemState
from unlock_ui import UnlockPage


class KnifeCleanupTests(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__["setUpClass"]
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    conversation = fixtures.ItemIntegrationTests.conversation
    give = fixtures.ItemIntegrationTests.give
    arm_optional = fixtures.ItemIntegrationTests.arm_optional
    wait_for_workers = fixtures.ItemIntegrationTests.wait_for_workers

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self, keep_weapons=False)
        self.window.npc_items = NPCItemState()

    def start(self, *, normal=True, plan_override=None):
        w = self.window
        w.show_room_allocations = normal
        if w.item_drafts is None:
            w.item_drafts = DraftState(w.player_owner_id, ("banana", "muffle", "spare_paper"))
        plan = {w.body_id(name): room for name, room in (
            ("Dave", "Attic"), ("Jerry", "Attic"), ("Hank", "Kitchen"),
            ("Owen", "Kitchen"), ("Debra", "Library")) if w.characters.get(name, {}).get("alive")}
        if plan_override is not None:
            plan = {w.body_id(name): room for name, room in plan_override.items()}
        with patch.object(game, "assign_guest_rooms", return_value=plan), patch.object(
                game, "NightArrivals", side_effect=lambda day, assignments: NightArrivals(
                    day, assignments, rng=fixtures.ArrivalFixtureRng(), initial_count=min(3, len(assignments)), start_minute=1170, gap_minutes=(2, 7), player_start_minute=1185, deadline_minute=1230)), patch.object(
                w.profile_store, "read", return_value=replace(w.profile, unlocked=frozenset({"knife"}))):
            if w.phase == "weapon_select":
                w.select_weapon_and_start(self.weapon("knife"))
            else:
                w.selected_weapon = self.weapon("knife")
                w.run_action_phase()
        if w.item_drafts is not None and w.item_drafts.pending_offer is not None:
            w.skip_item_offer(w.item_drafts.pending_offer.offer_id)
        w.show()
        self.app.processEvents()

    def enter(self, room, *, accept=True):
        page = self.window.overlay_host.current_page
        if isinstance(page, UnlockPage):
            page.continue_button.click()
        self.window.room_buttons[room].click()
        offer = self.window.item_drafts.pending_offer
        if accept and offer is not None:
            self.window.draft_page.leave_button.click()
        self.app.processEvents()

    def action(self, kind, target=None):
        if kind == "end":
            end_night(self.window)
            return
        w = self.window
        if target is not None:
            index = w.night_target.findData(w.body_id(target))
            self.assertGreaterEqual(index, 0)
            w.night_target.setCurrentIndex(index)
        button = w.loiter_button if kind == "wait" else w.night_action_buttons[kind]
        self.assertTrue(button.isEnabled(), kind)
        button.click()
        self.app.processEvents()

    def finish(self, *, ditch=False):
        self.action("end")
        self.assertIsNotNone(self.window.weapon_aftermath_panel)
        (self.window.ditch_weapon_button if ditch else self.window.keep_weapon_button).click()
        self.assertEqual(self.window.phase, "conversation")

    def first_kill(self):
        self.enter("Attic")
        self.action("attack", "Dave")
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.tactical_night.attacks, 1)
        self.assertEqual(self.window.tactical_night.remaining, 5)

    def protect(self, name):
        self.conversation()
        original = self.window.body_id(self.window.player_name)
        self.window.exchange_player_mind(self.window.body_id(name))
        self.give("guardian_angel")
        self.window.exchange_player_mind(original)

    def texts(self, name):
        return [record.text for record in self.window.characters[name]["experiences"]]

    def test_knife_starts_without_target_setup_or_blood(self):
        self.start()
        self.assertNotIn("knife", self.window._weapon_windows)
        self.assertTrue(self.window.weapon_configured())
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertIsNone(self.window.knife_choice_panel)
        self.assertIn("two attacks", self.window.selected_weapon["desc"])
        self.assertIn("Cleaning up costs 2", self.window.selected_weapon["desc"])
        self.assertTrue(self.window.night_action_buttons["attack"].isEnabled())
        self.assertIsNotNone(self.window.night_target.currentData())
        self.assertFalse(self.window.night_action_buttons["cleanup"].isEnabled())

    def test_tactical_controls_and_wrapped_hint_fit_supported_sizes(self):
        self.start()
        self.enter("Attic")
        for after_attack in (False, True):
            if after_attack:
                self.action("attack", "Dave")
            for width, height in ((1280, 800), (1920, 1080), (2560, 1440)):
                self.window.showNormal()
                self.window.resize(width, height)
                QTest.qWait(10)
                viewport = self.window.night_decision_scroll.viewport()
                panel = self.window.night_actions_panel
                point = panel.mapTo(viewport, panel.rect().topLeft())
                self.assertGreaterEqual(point.x(), 0)
                self.assertGreaterEqual(point.y(), 0)
                self.assertLessEqual(point.x() + panel.width(), viewport.width() + 1)
                self.assertLessEqual(point.y() + panel.height(), viewport.height())
                hint = self.window.arrival_status
                self.assertGreaterEqual(hint.height(), hint.heightForWidth(hint.width()))
                if after_attack:
                    self.assertTrue(self.window.night_action_buttons["attack"].isHidden())
                    self.assertTrue(self.window.night_target.isHidden())
                else:
                    self.assertTrue(self.window.night_action_buttons["attack"].isEnabled())
                for kind in ("cleanup" if after_attack else "attack", "end"):
                    control = self.window.night_action_buttons[kind]
                    self.assertTrue(control.isVisible())
                    self.assertGreaterEqual(control.height(), control.fontMetrics().height() + 10)

    def test_cleanup_removes_morning_blood_preserves_kill_witness_and_is_unseen_after_flight(self):
        self.start()
        self.first_kill()
        cleanup_at = self.window.tactical_night.time
        self.action("cleanup")
        self.assertEqual(self.window.tactical_night.remaining, 3)
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertEqual(len(self.window.night_attacks), 1)
        self.finish()
        self.assertFalse(self.window.weapon_aftermath.nights[self.window.round_number].bloodlust)
        self.assertTrue(any("Alex kill Dave" in text for text in self.texts("Jerry")))
        self.assertNotIn("Jerry", self.window.room_assignments["Attic"])
        self.assertNotIn(f"At {cleanup_at}, you saw Alex clean blood from themselves in the Attic.", self.texts("Jerry"))
        self.assertTrue(any("you left the Attic" in text for text in self.texts("Jerry")))
        self.assertTrue(any("you cleaned the blood from yourself" in record.text
                            for record in self.window.history_records))
        self.assertFalse(any("covered in blood" in event.text for event in self.window.public_events))

    def test_second_attack_enters_another_room_and_kills_only_one_occupant(self):
        self.start()
        self.first_kill()
        before = tuple(self.window.rooms_visited)
        self.enter("Attic")
        self.assertEqual(tuple(self.window.rooms_visited), before)
        self.enter("Kitchen", accept=False)
        entered_at = self.window.tactical_night.time
        self.assertIsNone(self.window.item_drafts.pending_offer)
        self.assertIsNone(self.window.draft_page)
        self.action("attack", "Hank")
        self.assertEqual([attack["target_label"] for attack in self.window.night_attacks], ["Dave", "Hank"])
        self.assertTrue(self.window.characters["Owen"]["alive"])
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.tactical_night.attacks, 2)
        self.assertIn(f"At {entered_at}, you entered the Kitchen.", [record.text for record in self.window.history_records])
        self.assertIn(f"At {entered_at}, you saw Alex enter the Kitchen.", self.texts("Owen"))
        self.assertFalse(self.window.night_action_buttons["attack"].isEnabled())
        self.window.night_action_buttons["attack"].click()
        self.assertTrue(self.window.characters["Owen"]["alive"])
        self.assertEqual(len(self.window.night_attacks), 2)

    def test_hard_empty_second_room_costs_move_and_requires_explicit_end(self):
        self.start(normal=False)
        self.first_kill()
        self.enter("Cellar")
        self.assertEqual(self.window.tactical_night.remaining, 4)
        self.assertEqual(len(self.window.night_attacks), 1)
        self.assertEqual(self.window.rooms_visited, ["Attic", "Cellar"])
        self.assertTrue(self.window.room_buttons_widget.isVisible())
        self.assertIsNone(self.window.weapon_aftermath_panel)
        self.assertFalse(self.window.night_action_buttons["attack"].isEnabled())
        self.finish()
        self.assertTrue(self.window.weapon_aftermath.nights[self.window.round_number].bloodlust)

    def test_entry_trap_kills_before_second_room_reward_or_attack(self):
        self.conversation()
        self.arm_optional("booby_trap", room="Cellar")
        self.start(normal=False)
        self.first_kill()
        self.enter("Cellar", accept=False)
        self.assertFalse(self.window.player_alive)
        self.assertTrue(self.window.game_over)
        self.assertIsNone(self.window.draft_page)
        self.assertEqual(self.window.item_drafts.seen_nights, {self.window.round_number})
        self.assertEqual(len(self.window.night_attacks), 1)
        self.assertIsNone(self.window.knife_choice_panel)

    def test_guardian_saves_trap_entry_and_preserves_blood_reward_and_explicit_end(self):
        self.conversation()
        self.give("guardian_angel")
        self.arm_optional("booby_trap", room="Cellar")
        self.start()
        self.first_kill()
        self.enter("Cellar", accept=False)
        self.assertTrue(self.window.player_alive)
        self.assertFalse(self.window.item_rules.protection_armed)
        self.assertIsNone(self.window.draft_page)
        self.assertEqual(len(self.window.night_attacks), 1)
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertIsNone(self.window.weapon_aftermath_panel)
        self.finish()

    def test_guardian_prevented_first_attack_records_attempt_without_blood(self):
        self.protect("Dave")
        self.start()
        self.enter("Attic")
        self.action("attack", "Dave")
        self.assertTrue(self.window.characters["Dave"]["alive"])
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertEqual(len(self.window.night_attacks), 1)
        self.assertFalse(self.window.night_attacks[0]["killed"])
        self.assertFalse(self.window.night_action_buttons["cleanup"].isEnabled())
        for name in ("Dave", "Jerry"):
            self.assertTrue(any("Alex attack Dave" in text and "Dave survived" in text for text in self.texts(name)))
        self.finish()
        self.assertFalse(any("cleaned the blood" in record.text for record in self.window.history_records))

    def test_first_actual_kill_on_second_attack_can_spend_remaining_steps_on_cleanup(self):
        self.protect("Dave")
        self.start()
        self.enter("Attic")
        self.action("attack", "Dave")
        self.assertFalse(self.window.knife_used_bloodlust)
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertTrue(self.window.characters["Dave"]["alive"])
        self.assertEqual([attack["killed"] for attack in self.window.night_attacks], [False, True])
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.tactical_night.remaining, 4)
        self.action("cleanup")
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.tactical_night.remaining, 2)
        self.finish()

    def test_guardian_prevented_second_attack_keeps_first_blood_and_consumes_allowance(self):
        self.protect("Hank")
        self.start()
        self.first_kill()
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertTrue(self.window.characters["Hank"]["alive"])
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertEqual(len(self.window.night_attacks), 2)
        self.assertFalse(self.window.night_attacks[-1]["killed"])
        self.assertFalse(self.window.night_action_buttons["attack"].isEnabled())
        self.window.night_action_buttons["attack"].click()
        self.assertTrue(self.window.characters["Owen"]["alive"])
        self.assertEqual(self.window.tactical_night.attacks, 2)

    def test_cleanup_preserves_earned_watch_basic_attack_without_knife_recursion(self):
        self.conversation()
        self.give("watch_this_drive", "Dave")
        self.start()
        self.first_kill()
        self.assertEqual(self.window.item_rules.bonus_actions, 1)
        self.action("cleanup")
        self.enter("Kitchen")
        self.action("bonus_attack", "Hank")
        self.assertEqual([attack["weapon_id"] for attack in self.window.night_attacks], ["knife", "bare"])
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertEqual(self.window.tactical_night.attacks, 1)
        self.assertEqual(self.window.item_rules.bonus_actions, 0)
        self.assertFalse(self.window.night_action_buttons["bonus_attack"].isEnabled())
        self.finish()

    def test_two_knife_attacks_then_watch_bonus_allow_ditch_in_actual_final_room(self):
        self.conversation()
        self.give("watch_this_drive", "Dave")
        self.start(plan_override={"Dave":"Attic", "Jerry":"Attic", "Hank":"Kitchen",
                                  "Owen":"Kitchen", "Debra":"Cellar"})
        # Keep the empty-room detour independent of the witness escape destination.
        def react(context, situation, **kwargs):
            if situation.must_leave:
                destinations = ('Basement',) if context.character == 'Jerry' else situation.destinations
                return NightReaction('leave', destinations, None)
            return NightReaction('stay', (), None)
        self.stack.enter_context(patch.object(self.window.ai_runtime, 'react_night', side_effect=react))
        self.first_kill()
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.enter("Library")
        self.assertIsNone(self.window.draft_page)
        self.assertEqual(self.window.night_target.count(), 0)
        witness_room = next(room for room, names in self.window.room_assignments.items() if "Jerry" in names)
        self.assertNotEqual(witness_room, "Library")
        self.enter(witness_room)
        self.action("bonus_attack", "Jerry")
        self.assertEqual([attack["weapon_id"] for attack in self.window.night_attacks], ["knife", "knife", "bare"])
        self.assertEqual(self.window.tactical_night.attacks, 2)
        self.assertEqual(self.window.item_rules.bonus_actions, 0)
        self.finish(ditch=True)
        self.assertEqual(self.window.weapon_aftermath.drop.room, witness_room)
        self.assertTrue(self.window.weapon_aftermath.nights[self.window.round_number].bloodlust)

    def test_new_night_resets_actions_and_blood_without_rewriting_prior_aftermath(self):
        self.start()
        self.first_kill()
        self.enter("Cellar")
        prior_day = self.window.round_number
        self.finish()
        self.start()
        self.assertEqual(self.window.tactical_night.attacks, 0)
        self.assertEqual(self.window.tactical_night.remaining, 6)
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertTrue(self.window.weapon_aftermath.nights[prior_day].bloodlust)

    def test_stale_action_cannot_change_next_stage_or_restarted_run(self):
        self.start()
        self.first_kill()
        clock = self.window.tactical_night
        old = (self.window.run_id, self.window.round_number, clock.remaining, clock.location)
        self.action("cleanup")
        self.window.tactical_action("attack", old)
        self.assertEqual(self.window.tactical_night.attacks, 1)
        self.assertFalse(self.window.knife_used_bloodlust)
        self.window.restart_game()
        self.window.tactical_action("cleanup", old)
        self.assertEqual(self.window.phase, "start")
        self.assertIsNone(self.window.tactical_night)
        self.assertFalse(self.window.knife_used_bloodlust)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


if __name__ == "__main__":
    unittest.main()
