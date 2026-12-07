"""Offline weapon playstyles through the real tactical controls and memory adapters."""
from dataclasses import replace
import unittest
from tests.night_wait_helpers import wait_until, end_night
from unittest.mock import patch

import main as game
import test_item_integration as fixtures
from ai_context import render_character_messages
from items import DraftState
from night_arrivals import NightArrivals
from npc_items import NPCItemState


class TacticalWeaponContracts(unittest.TestCase):
    setUpClass = fixtures.ItemIntegrationTests.__dict__["setUpClass"]
    tearDown = fixtures.ItemIntegrationTests.tearDown
    weapon = fixtures.ItemIntegrationTests.weapon
    conversation = fixtures.ItemIntegrationTests.conversation
    give = fixtures.ItemIntegrationTests.give
    wait_for_workers = fixtures.ItemIntegrationTests.wait_for_workers

    def setUp(self):
        fixtures.ItemIntegrationTests.setUp(self, keep_weapons=False)
        self.window.npc_items = NPCItemState()

    def open_night(self, weapon="bare", *, initial=3, late_dave=False):
        w = self.window
        plan = {w.body_id(name): room for name, room in (
            ("Hank", "Kitchen"), ("Dave", "Kitchen"), ("Jerry", "Attic"),
            ("Debra", "Library"), ("Owen", "Cellar"))}

        def schedule(day, assignments):
            state = NightArrivals(day, assignments, rng=fixtures.ArrivalFixtureRng(), initial_count=initial, start_minute=1170, gap_minutes=(2, 7), player_start_minute=1185, deadline_minute=1230)
            if late_dave:
                state.events = tuple(replace(event, minute=20 * 60 + 2 + index)
                                     if index else event for index, event in enumerate(state.events))
            return state

        with patch.object(game, "assign_guest_rooms", return_value=plan), patch.object(game, "NightArrivals", side_effect=schedule), patch.object(
                w.profile_store, "read", return_value=replace(w.profile, unlocked=frozenset(weapon["id"] for weapon in w.weapons))):
            w.select_weapon_and_start(self.weapon(weapon))
        if w.item_drafts is not None and w.item_drafts.pending_offer is not None:
            w.skip_item_offer(w.item_drafts.pending_offer.offer_id)
        w.show()
        self.app.processEvents()

    def enter(self, room):
        while isinstance(self.window.overlay_host.current_page, game.UnlockPage):
            self.window.overlay_host.current_page.continue_button.click()
        self.window.room_buttons[room].click()
        offer = self.window.item_drafts.pending_offer
        if offer is not None:
            self.window.draft_page.leave_button.click()
        self.app.processEvents()

    def action(self, kind, target=None):
        if kind == "end":
            end_night(self.window)
            return
        if kind == "wait":
            clock = self.window.tactical_night
            self.assertGreater(self.window.night_arrivals.deadline_minute, clock.minute)
            wait_until(self.window, min(clock.minute + 5, self.window.night_arrivals.deadline_minute))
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

    def finish(self):
        self.action("end")
        panel = self.window.weapon_aftermath_panel
        if panel is not None:
            self.window.keep_weapon_button.click()
        self.assertEqual(self.window.phase, "conversation")

    def protect(self, name):
        w = self.window
        self.conversation()
        old_body = w.body_id(w.player_name)
        if name != w.player_name:
            w.exchange_player_mind(w.body_id(name))
        self.give("guardian_angel")
        if w.body_id(w.player_name) != old_body:
            w.exchange_player_mind(old_body)
        w.phase = "weapon_select"

    def texts(self, name, section="experiences"):
        return [record.text for record in self.window.characters[name][section]]

    def test_bare_attack_costs_one_step_and_cannot_repeat(self):
        self.open_night()
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertEqual(self.window.tactical_night.remaining, 4)
        self.assertFalse(self.window.characters["Hank"]["alive"])
        self.assertTrue(self.window.characters["Dave"]["alive"])
        self.assertFalse(self.window.night_action_buttons["attack"].isEnabled())
        self.assertTrue(any("Alex kill Hank" in text for text in self.texts("Dave")))

    def test_knife_cleanup_spends_time_preserves_witness_and_hides_morning_blood(self):
        self.open_night("knife")
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertEqual(self.window.tactical_night.remaining, 5)
        self.assertTrue(self.window.knife_used_bloodlust)
        self.action("cleanup")
        self.assertEqual(self.window.tactical_night.remaining, 3)
        self.finish()
        self.assertFalse(self.window.knife_used_bloodlust)
        self.assertTrue(any("Alex kill Hank" in text for text in self.texts("Dave")))
        self.assertFalse(any("covered in blood" in event.text for event in self.window.public_events))

    def test_knife_can_use_two_fast_attacks_but_second_kill_restores_blood(self):
        self.open_night("knife")
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.action("cleanup")
        self.assertNotIn("Dave", self.window.room_assignments["Kitchen"])
        self.assertTrue(any("Alex kill Hank" in text for text in self.texts("Dave")))
        destination = next(room for room, names in self.window.room_assignments.items() if "Dave" in names)
        self.enter(destination)
        self.action("attack", "Dave")
        self.assertEqual(self.window.tactical_night.attacks, 2)
        self.assertEqual(self.window.tactical_night.remaining, 2)
        self.assertTrue(self.window.knife_used_bloodlust)
        self.assertTrue(self.window.night_action_buttons["cleanup"].isEnabled())
        self.finish()
        self.assertTrue(any("covered in blood" in event.text for event in self.window.public_events))

    def test_pen_note_and_signature_survive_manual_night_end(self):
        self.open_night("pen")
        self.window.pending_pen_note_text = "The library holds the answer."
        self.enter("Kitchen")
        self.action("attack", "Hank")
        with patch.object(game.random, "random", return_value=0.5):
            self.finish()
        self.assertEqual(self.window.tactical_night.remaining, 0)
        self.assertTrue(any("The library holds the answer." in event.text and "Hank" in event.text
                            for event in self.window.public_events))

    def test_stopwatch_costs_two_steps_and_blurs_only_actual_witness(self):
        self.open_night("stopwatch")
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertEqual(self.window.tactical_night.remaining, 3)
        self.assertTrue(any("details are blurred" in text for text in self.texts("Dave")))
        self.assertTrue(any("vouch for Alex" in text for text in self.texts("Dave", "dispositions")))
        self.assertFalse(any("vouch for Alex" in text for text in self.texts("Jerry", "dispositions")))

    def test_voodoo_keeps_authorship_with_the_mind_and_freezes_visible_old_names(self):
        w = self.window
        self.conversation()
        w.append_speech("Hank", "I remember my own account.")
        hank_mind = w.mind_id("Hank")
        w.phase = "weapon_select"
        self.open_night("voodoo")
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertEqual(w.tactical_night.remaining, 2)
        self.assertEqual(w.player_name, "Hank")
        self.assertEqual(w.identity_state.mind_for_body(w.body_id("Alex")), hank_mind)
        self.assertFalse(w.characters["Alex"]["alive"])
        self.assertEqual(w.selected_weapon["id"], "voodoo")
        messages = render_character_messages(w.build_character_context("Alex"))
        self.assertTrue(any(message["role"] == "assistant" and "I remember my own account." in message["content"]
                            for message in messages))
        self.assertTrue(any("Alex stab Hank" in text for text in self.texts("Dave")))

    def test_love_creates_real_shared_memory_and_lasting_affection_without_attack(self):
        self.open_night("love")
        self.enter("Kitchen")
        self.assertFalse(self.window.night_action_buttons["attack"].isEnabled())
        self.action("socialize")
        self.assertEqual(self.window.tactical_night.remaining, 3)
        self.assertTrue(all(self.window.characters[name]["alive"] for name in ("Hank", "Dave")))
        for name in ("Hank", "Dave"):
            self.assertTrue(any("spent time with Alex" in text for text in self.texts(name)))
            self.assertTrue(any("feel warmly towards them" in text for text in self.texts(name, "dispositions")))
        self.finish()
        self.assertTrue(any("feel warmly towards them" in text for text in self.texts("Hank", "dispositions")))

    def test_dark_magic_requires_two_copresent_guests_and_exposes_control_to_actor(self):
        self.open_night("blackmagic")
        self.enter("Attic")
        self.assertFalse(self.window.night_action_buttons["attack"].isEnabled())
        self.assertEqual(self.window.night_target.count(), 2)
        self.enter("Kitchen")
        self.window.night_controlled.setCurrentIndex(
            self.window.night_controlled.findData(self.window.body_id("Dave")))
        self.action("attack", "Hank")
        self.assertEqual(self.window.tactical_night.remaining, 2)
        self.assertFalse(self.window.characters["Hank"]["alive"])
        self.assertEqual(self.window.night_attacks[0]["attacker_label"], "Dave")
        self.assertTrue(any("compelled by Alex" in text for text in self.texts("Dave")))

    def test_c4_must_be_planted_then_separated_by_an_action_and_hits_actual_room(self):
        self.open_night("c4")
        self.enter("Kitchen")
        self.action("plant")
        self.assertFalse(self.window.night_action_buttons["detonate"].isEnabled())
        self.enter("Library")
        self.action("detonate")
        self.assertEqual(self.window.tactical_night.remaining, 1)
        self.assertTrue(self.window.player_alive)
        self.assertFalse(self.window.characters["Hank"]["alive"])
        self.assertFalse(self.window.characters["Dave"]["alive"])
        self.assertTrue(self.window.characters["Debra"]["alive"])
        self.assertTrue(any("Dave died in the blast" in text for text in self.texts("Hank")))
        self.assertTrue(any("Hank died in the blast" in text for text in self.texts("Dave")))
        self.assertEqual(self.window.c4_cooldown_nights, 2)

    def test_c4_detonating_in_own_room_kills_player(self):
        self.open_night("c4")
        self.enter("Kitchen")
        self.action("plant")
        self.action("wait")
        self.action("detonate")
        self.assertFalse(self.window.player_alive)
        self.assertTrue(self.window.game_over)

    def test_guardian_can_save_player_from_own_blast_and_is_consumed(self):
        self.protect("Alex")
        self.open_night("c4")
        self.enter("Kitchen")
        self.action("plant")
        self.action("wait")
        self.action("detonate")
        self.assertTrue(self.window.player_alive)
        self.assertFalse(self.window.item_rules.guardian_protects(self.window.body_id("Alex"), self.window.player_owner_id))

    def test_guardian_prevented_attack_is_remembered_by_survivor_and_witness(self):
        self.protect("Hank")
        self.open_night()
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.assertTrue(self.window.characters["Hank"]["alive"])
        self.assertEqual(len(self.window.night_attacks), 1)
        self.assertFalse(self.window.night_attacks[0]["killed"])
        for name in ("Hank", "Dave"):
            self.assertTrue(any("Alex attack Hank" in text and "Hank survived" in text for text in self.texts(name)))

    def test_camera_owner_killed_before_capture_cannot_take_a_posthumous_picture(self):
        self.window.npc_items = NPCItemState({"Jerry": "camera"})
        self.open_night("knife", initial=2)
        self.action("wait")
        self.enter("Attic")
        self.action("attack", "Jerry")
        self.action("wait")
        self.assertFalse(self.window.characters["Jerry"]["alive"])
        self.assertEqual(self.window.npc_items.present_morning(self.window.round_number, lambda text: None), ())
        self.assertFalse(any("you took a photograph" in text for text in self.texts("Jerry")))

    def test_late_arrival_discovers_ordinary_corpse_without_becoming_a_murder_witness(self):
        self.open_night("knife", initial=1, late_dave=True)
        self.enter("Kitchen")
        self.action("attack", "Hank")
        self.action("wait")
        self.action("wait")
        self.action("wait")
        self.action("wait")
        dave_text = self.texts("Dave")
        self.assertTrue(any("Hank's body lying dead" in text for text in dave_text))
        self.assertFalse(any("Alex kill Hank" in text for text in dave_text))
        self.assertNotIn("Dave", self.window.room_assignments["Kitchen"])
