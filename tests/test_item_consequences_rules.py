"""Offline contracts for consequence timing, tally rules and reward isolation."""
from dataclasses import FrozenInstanceError, replace
import random
import unittest
from unittest.mock import patch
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

    def test_dagger_public_action_is_exact_immutable_and_replays_without_rerolling(self):
        entry = self.inventory.grant("spin_the_dagger")
        with patch.object(self.rules._rng, "choice", return_value=self.bodies[1]) as choose:
            events = self.rules.use_item(entry.instance_id, self.context, activation_id="spin")
            replay = self.rules.use_item(entry.instance_id, self.context, activation_id="spin")
        event = events[0]
        self.assertEqual(event.public_text,
            "Pat takes a dagger from their pocket, lays it flat on the ground and spins it.\n\n"
            "The blade slows until its point settles on Alice.\n\n"
            "Without a word, Alice reaches for the dagger. They turn the blade towards themselves and drive it into their body.")
        self.assertEqual(event.subject_body_id, "a")
        self.assertTrue(event.death_decision.killed)
        self.assertEqual(event.death_decision.cause, DeathCause.GAMBLE)
        self.assertEqual(replay[0].event_id, event.event_id)
        self.assertEqual(replay[0].public_text, event.public_text)
        self.assertEqual(replay[0].subject_body_id, event.subject_body_id)
        self.assertFalse(replay[0].death_decision.is_new)
        self.assertEqual(replace(replay[0].death_decision, is_new=True), event.death_decision)
        choose.assert_called_once()
        with self.assertRaises(FrozenInstanceError):
            event.public_text = "Changed"

    def test_dagger_can_select_player_and_guardian_preserves_stabbing_without_claiming_death(self):
        for protected in (False, True):
            with self.subTest(protected=protected):
                inventory = Inventory("owner")
                rules = PlayerItemRules("owner", inventory, random.Random(1), guardian_scope="body")
                if protected:
                    rules.use_item(inventory.grant("guardian_angel").instance_id, self.context)
                with patch.object(rules._rng, "choice", return_value=self.bodies[0]):
                    events = rules.use_item(inventory.grant("spin_the_dagger").instance_id, self.context)
                event = events[0]
                self.assertEqual(event.subject_body_id, "p")
                self.assertIn("its point settles on Pat.", event.public_text)
                self.assertIn("Without a word, Pat reaches for the dagger.", event.public_text)
                self.assertNotIn("dies", event.public_text)
                self.assertEqual(event.death_decision.prevented, protected)
                self.assertEqual(event.death_decision.killed, not protected)
                self.assertEqual(event.death_decision.cause, DeathCause.GAMBLE)
                self.assertEqual(any(value.event_type == "guardian_intervened" for value in events), protected)
                observations = [value for value in events if value.event_type == "item_observation"]
                self.assertEqual(len(observations), int(protected))
                if protected:
                    self.assertEqual([value.event_type for value in events],
                                     ["immediate_death_resolved", "guardian_intervened", "item_observation", "item_used"])
                    self.assertEqual(observations[0].public_text, "The dagger is gone. There is no stab wound.")
                    self.assertEqual((observations[0].target_body_id, observations[0].target_name), ("p", "Pat"))
                    self.assertIsNone(observations[0].death_decision)

    def test_dagger_guardian_followup_captures_selected_guest_and_replays_once(self):
        self.rules._body_protections.add("a")
        entry = self.inventory.grant("spin_the_dagger")
        with patch.object(self.rules._rng, "choice", return_value=self.bodies[1]) as choose:
            events = self.rules.use_item(entry.instance_id, self.context, activation_id="saved-spin")
            replay = self.rules.use_item(entry.instance_id, self.context, activation_id="saved-spin")
        observation, = (value for value in events if value.event_type == "item_observation")
        self.assertEqual((observation.target_body_id, observation.target_name), ("a", "Alice"))
        self.assertEqual(observation.public_text, "The dagger is gone. There is no stab wound.")
        self.assertEqual(tuple(value for value in replay if value.event_type == "item_observation"), (observation,))
        self.assertFalse(self.rules.guardian_body_ids)
        choose.assert_called_once()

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
        self.assertEqual(drafts.seen_nights, frozenset())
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
        self.assertNotIn("survived_unanimous_vote", progress.record_survived_vote(snapshot, result, {}, owner_alive=True))
        self.assertIn("banana_after_survived_vote", progress.record_items(self.use("banana", "p")))

    def test_crown_unlock_after_unanimous_vote_survived_through_guardian_and_replay(self):
        self.use("guardian_angel")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1)
        ballots = {"p": "a", "a": "p", "b": "p"}
        result = self.rules.resolve_vote("v", ballots)
        death = self.rules.attempt_death("execution", self.bodies[0], 1, "owner",
                                        cause=DeathCause.EXECUTION, source_id="v")
        self.assertTrue(death.prevented)
        progress = CatalogueProgress()
        self.assertIn("survived_unanimous_vote", progress.record_survived_vote(
            snapshot, result, ballots, owner_alive=not death.killed))
        self.assertEqual(progress.record_survived_vote(snapshot, result, ballots, owner_alive=True), ())

    def test_crown_unlock_does_not_require_protection_or_execution_of_owner(self):
        self.use("spare_paper")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1)
        ballots = {"p": "a", "a": "p", "b": "p"}
        result = self.rules.resolve_vote("v", ballots)
        self.assertEqual(result.executed_body_id, "a")
        self.assertIn("survived_unanimous_vote", CatalogueProgress().record_survived_vote(
            snapshot, result, ballots, owner_alive=True))

    def test_crown_unlock_uses_effective_proxy_votes(self):
        self.use("mail_in_ballot", "a")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1, proxy_ballots={"a": "p"})
        ballots = {"p": "NONE", "b": "p"}
        result = self.rules.resolve_vote("v", ballots)
        self.assertIn("survived_unanimous_vote", CatalogueProgress().record_survived_vote(
            snapshot, result, ballots, owner_alive=True))

    def test_crown_unlock_excludes_blocked_voters_but_requires_two_distinct_others(self):
        for eligible_others in (1, 2):
            with self.subTest(eligible_others=eligible_others):
                bodies = self.bodies + (BodyState("c", "Cathy", True, True, mind_id="cm"),)
                rules = PlayerItemRules("owner", Inventory("owner"), guardian_scope="body")
                rules._blocked_voters = {"c"} if eligible_others == 2 else {"b", "c"}
                snapshot = rules.open_vote("v", bodies, "p", day=1)
                ballots = {"p": "a", "a": "p"}
                if eligible_others == 2:
                    ballots["b"] = "p"
                result = rules.resolve_vote("v", ballots)
                rewards = CatalogueProgress().record_survived_vote(snapshot, result, ballots, owner_alive=True)
                self.assertEqual("survived_unanimous_vote" in rewards, eligible_others == 2)

    def test_crown_unlock_rejects_partial_votes_abstention_zero_votes_and_dead_owner(self):
        for ballots, owner_alive in (({"p": "a", "a": "p", "b": "NONE"}, True),
                                      ({"p": "a", "a": "b", "b": "p"}, True),
                                      ({"p": "NONE", "a": "NONE", "b": "NONE"}, True),
                                      ({"p": "a", "a": "p", "b": "p"}, False)):
            with self.subTest(ballots=ballots, owner_alive=owner_alive):
                rules = PlayerItemRules("owner", Inventory("owner"), guardian_scope="body")
                snapshot = rules.open_vote("v", self.bodies, "p", day=1)
                result = rules.resolve_vote("v", ballots)
                self.assertNotIn("survived_unanimous_vote", CatalogueProgress().record_survived_vote(
                    snapshot, result, ballots, owner_alive=owner_alive))

    def test_crown_unlock_never_counts_weighted_copies_as_distinct_voters_or_skipped_vote(self):
        self.use("spare_paper")
        snapshot = self.rules.open_vote("v", self.bodies[:2], "p", day=1)
        ballots = {"p": "a", "a": "p"}
        result = self.rules.resolve_vote("v", ballots)
        self.assertEqual(snapshot.weights["p"], 3)
        self.assertNotIn("survived_unanimous_vote", CatalogueProgress().record_survived_vote(
            snapshot, result, ballots, owner_alive=True))
        self.use("presidential_decree")
        skipped = self.rules.open_vote("skip", self.bodies, "p", day=2)
        result = self.rules.resolve_vote("skip", {})
        self.assertNotIn("survived_unanimous_vote", CatalogueProgress().record_survived_vote(
            skipped, result, {"a": "p", "b": "p"}, owner_alive=True))


if __name__ == "__main__":
    unittest.main()
