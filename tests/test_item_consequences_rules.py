"""Offline contracts for consequence timing, tally rules and reward isolation."""
from dataclasses import replace
import random
import unittest
from catalogue_progress import CatalogueProgress
from game_rules import BodyState, DeathCause, ItemRuleError, ItemUseContext, PlayerItemRules
from items import DraftState, Inventory, InventoryError


class ConsequenceRulesTests(unittest.TestCase):
    def setUp(self):
        self.bodies = (BodyState("p", "Pat", True, False, mind_id="pm"),
                       BodyState("a", "Alice", True, True, mind_id="am"),
                       BodyState("b", "Bob", True, True, mind_id="bm"))
        self.inventory = Inventory("owner")
        self.rules = PlayerItemRules("owner", self.inventory, random.Random(1), guardian_scope="body")
        self.context = ItemUseContext(1, "conversation", False, "owner", "p", self.bodies)

    def use(self, item, target=None, **kwargs):
        return self.rules.use_item(self.inventory.grant(item).instance_id, self.context, target, **kwargs)

    def attack(self, attempt="hit", body=None, day=2):
        return self.rules.attempt_death(attempt, body or self.bodies[1], day,
                                       caused_by_owner_id="owner", phase="action", source_id="attack")

    def test_backwards_includes_zero_and_never_nominates_abstention(self):
        self.use("backwards_crown")
        self.use("presidential_decree")
        self.rules.open_vote("skip", self.bodies, "p", day=1)
        self.rules.resolve_vote("skip", {})
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=2)
        self.assertTrue(snapshot.backwards_crown)
        result = self.rules.resolve_vote("v", {"p": "a", "a": "b", "b": "NONE"})
        self.assertEqual(result.executed_body_id, "p")
        self.assertEqual(result.counts["p"], 0)
        self.assertFalse(self.rules.backwards_crown_armed)
        self.assertFalse(self.rules.resolve_vote("v", {"p": "a", "a": "b", "b": "NONE"}).is_new)

    def test_backwards_tie_at_zero_executes_nobody(self):
        self.use("backwards_crown")
        self.rules.open_vote("v", self.bodies, "p", day=1)
        result = self.rules.resolve_vote("v", {"p": "NONE", "a": "NONE", "b": "NONE"})
        self.assertEqual(result.outcome, "tie")
        self.assertEqual(result.tied_targets, ("a", "b", "p"))

    def test_compulsory_rejects_abstention_and_respects_blocked_weights(self):
        self.use("compulsory_attendance")
        self.use("cold_feet", "a")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1)
        self.assertEqual(snapshot.weights["a"], 0)
        with self.assertRaises(ItemRuleError):
            self.rules.resolve_vote("v", {"p": "NONE", "b": "p"})
        result = self.rules.resolve_vote("v", {"p": "a", "b": "a"})
        self.assertEqual(result.counts, {"a": 2})

    def test_compulsory_coalition_uses_legal_explicit_fallback(self):
        self.use("compulsory_attendance")
        self.use("coalition_contract", "a")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1)
        effective = snapshot.effective_ballots({"p": "b", "a": "p", "b": "a"})
        self.assertEqual(effective["p"], "b")
        self.assertEqual(self.rules.resolve_vote("v", effective).outcome, "tie")

    def test_compulsory_coalition_still_copies_legal_subject_target(self):
        self.use("compulsory_attendance")
        self.use("coalition_contract", "a")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1)
        self.assertEqual(snapshot.effective_ballots({"a": "b", "b": "a"})["p"], "b")

    def test_loan_offer_isolated_from_room_progress_extra_pick_and_shared_rerolls(self):
        drafts = DraftState("owner", ("banana", "soul", "guardian_angel", "mass_discombobulator", "backwards_crown"), random.Random(4))
        drafts.arm_extra_pick()
        offered = self.use("loan_shark", drafts=drafts, activation_id="loan")[0]
        self.assertEqual(drafts.pending_offer.source_kind, "loan")
        self.assertEqual(drafts.seen_rooms, frozenset())
        self.assertTrue(drafts.extra_pick_armed)
        rolled = drafts.reroll(offered.offer_id, 0, self.inventory.snapshot())
        self.assertEqual(rolled.source_kind, "loan")
        self.assertEqual(drafts.rerolls_remaining, 0)
        drafts.skip(rolled.offer_id)
        self.assertEqual(drafts.reward_debt, 0)
        self.assertTrue(drafts.extra_pick_armed)

    def test_borrowed_deadline_body_anchor_replay_and_no_early_credit(self):
        self.use("borrowed_time")
        decision = self.attack()
        self.assertEqual(decision.outcome, "deferred")
        self.assertFalse(decision.killed)
        self.assertEqual(self.attack().outcome, "deferred")
        self.assertFalse(self.attack().is_new)
        self.assertFalse(self.rules.resolve_borrowed_time_at_night_end("early", 2, self.bodies).decisions)
        swapped = replace(self.bodies[1], mind_id="pm", is_npc=False)
        ending = self.rules.resolve_borrowed_time_at_night_end("end", 3, (self.bodies[0], swapped, self.bodies[2]))
        self.assertTrue(ending.decisions[0].killed)
        self.assertEqual(ending.decisions[0].target_body_id, "a")
        self.assertFalse(self.rules.resolve_borrowed_time_at_night_end("end", 3, (self.bodies[0], swapped, self.bodies[2])).is_new)
        self.assertFalse(self.rules.deferred_deaths)

    def test_guardian_precedes_borrowed_and_deadline_can_be_protected(self):
        self.rules._body_protections.add("a")
        self.use("borrowed_time")
        self.assertTrue(self.attack().prevented)
        self.assertEqual(self.attack("second").outcome, "deferred")
        self.rules._body_protections.add("a")
        result = self.rules.resolve_borrowed_time_at_night_end("end", 3, self.bodies)
        self.assertTrue(result.decisions[0].prevented)
        self.assertFalse(self.rules.deferred_deaths)

    def test_second_attack_kills_normally_and_cancels_pending_deadline(self):
        self.use("borrowed_time")
        self.attack()
        self.assertTrue(self.attack("second").killed)
        self.assertFalse(self.rules.deferred_deaths)
        self.assertFalse(self.rules.resolve_borrowed_time_at_night_end("end", 3, self.bodies).decisions)

    def test_pocket_bank_validates_slot_and_consumes_target_exactly_once(self):
        pocket = self.inventory.grant("pocket_dimension")
        target = self.inventory.grant("banana")
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(pocket.instance_id, replace(self.context, bank_slot_available=False), target_instance_id=target.instance_id)
        events = self.rules.use_item(pocket.instance_id, self.context, target_instance_id=target.instance_id, activation_id="bank")
        self.assertEqual(events[0].message, "banana")
        self.assertEqual(events[0].target_instance_id, target.instance_id)
        self.assertFalse(self.inventory.entries)
        self.assertEqual(self.rules.use_item(pocket.instance_id, self.context, target_instance_id=target.instance_id, activation_id="bank"), events)

    def test_grant_once_does_not_regrant_after_consumption(self):
        entry = self.inventory.grant_once("receipt", "banana")
        self.inventory.consume(entry.instance_id)
        self.assertEqual(self.inventory.grant_once("receipt", "banana"), entry)
        self.assertFalse(self.inventory.entries)
        with self.assertRaises(InventoryError):
            self.inventory.grant_once("receipt", "soul")

    def test_dowsing_accepts_known_hidden_dead_without_exposing_validation(self):
        dead = replace(self.bodies[1], alive=False)
        context = replace(self.context, phase="action", minute=1230, bodies=(self.bodies[0], dead, self.bodies[2]), known_target_body_ids=("a",))
        event = self.rules.use_item(self.inventory.grant("dowsing_rod").instance_id, context, "a")[0]
        self.assertEqual((event.event_type, event.room_id, event.minute), ("guest_located", None, 1230))

    def test_moustache_requires_soul_then_former_body_voice_and_can_unlock_after_vote(self):
        progress = CatalogueProgress()
        progress.record_items(self.use("soul", "a"))
        self.context = replace(self.context, actor_body_id="a", bodies=(replace(self.bodies[0], is_npc=True, mind_id="am"), replace(self.bodies[1], is_npc=False, mind_id="pm"), self.bodies[2]))
        rewards = progress.record_items(self.use("throw_voice", "p", message="Hello"))
        self.assertIn("former_body_voice_used", rewards)
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1)
        result = self.rules.resolve_vote("v", {"p": "NONE", "a": "NONE", "b": "NONE"})
        self.assertIn("survived_zero_votes", progress.record_survived_vote(snapshot, result, {}, owner_alive=True))
        self.assertIn("banana_after_survived_vote", progress.record_items(self.use("banana", "p")))


if __name__ == "__main__":
    unittest.main()
