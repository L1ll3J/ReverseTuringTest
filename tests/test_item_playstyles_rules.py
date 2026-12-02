"""Offline contracts for item playstyles, physical entry and voting boundaries."""

from dataclasses import replace
import random
import unittest

from ai_context import CharacterContext, PublicState, render_character_context
from catalogue_progress import CatalogueProgress
from content import CONTENT_CATALOGUE
from game_rules import BodyState, ItemRuleError, ItemUseContext, PlayerItemRules
from items import DraftState, Inventory, ITEM_CATALOGUE, eligible_item_pool
from tactical_night import TacticalNight


class PlaystyleRulesTests(unittest.TestCase):
    def setUp(self):
        self.bodies = (BodyState("p", "Pat", True, False, mind_id="pm"),
                       BodyState("a", "Alice", True, True, mind_id="am"),
                       BodyState("b", "Bob", True, True, mind_id="bm"))
        self.inventory = Inventory("owner")
        self.rules = PlayerItemRules("owner", self.inventory, random.Random(1))
        self.context = ItemUseContext(1, "conversation", False, "owner", "p", self.bodies, ("Kitchen", "Cellar"))

    def use(self, item, target=None, **kwargs):
        return self.rules.use_item(self.inventory.grant(item).instance_id, self.context, target, **kwargs)

    def test_retired_items_cannot_reenter_saved_enabled_pools(self):
        retired = {key for key, item in ITEM_CATALOGUE.items() if item.retired}
        self.assertEqual(retired, {"majority_charter", "letter_of_introduction", "cold_feet", "coalition_contract", "cold_shower", "round_robin_bell", "shortlist_stamp", "hot_potato"})
        self.assertFalse(retired.intersection(eligible_item_pool(retired)))
        self.assertFalse(retired.intersection(item.content_id for item in CONTENT_CATALOGUE))
        self.assertIn("cupids_dare", eligible_item_pool())

    def test_night_physical_use_requires_actual_copresence_and_captures_time(self):
        entry = self.inventory.grant("cupids_dare")
        night = replace(self.context, phase="action", minute=1200,
                        body_rooms=(("p", "Kitchen"), ("a", "Kitchen"), ("b", "Cellar")))
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(entry.instance_id, night, "a", secondary_body_id="b")
        self.assertIn(entry, self.inventory.entries)
        night = replace(night, body_rooms=(("p", "Kitchen"), ("a", "Kitchen"), ("b", "Kitchen")))
        event = self.rules.use_item(entry.instance_id, night, "a", secondary_body_id="b")[0]
        self.assertEqual((event.phase, event.minute, event.actor_room), ("action", 1200, "Kitchen"))
        self.assertEqual((event.recipient_mind_id, event.subject_mind_id), ("am", "bm"))

    def test_context_rejects_ambiguous_room_snapshots(self):
        with self.assertRaises(ItemRuleError):
            replace(self.context, body_rooms=(("p", "Kitchen"), ("p", "Cellar")))
        with self.assertRaises(ItemRuleError):
            replace(self.context, minute=True)

    def test_shortlist_includes_player_restricts_proxy_and_normal_ballots(self):
        self.use("shortlist_stamp", "p", secondary_body_id="a")
        self.use("mail_in_ballot", "a")
        with self.assertRaises(ItemRuleError):
            self.rules.open_vote("bad", self.bodies, "p", day=1, proxy_ballots={"a": "b"})
        vote = self.rules.open_vote("v", self.bodies, "p", day=1, proxy_ballots={"a": "p"})
        self.assertEqual(vote.nominee_ids, ("p", "a"))
        with self.assertRaises(ItemRuleError):
            self.rules.resolve_vote("v", {"p": "b", "b": "a"})
        self.assertTrue(self.rules.resolve_vote("v", {"p": "NONE", "b": "a"}).is_new)

    def test_shortlist_fallback_and_skipped_vote_preserve_pending_rules(self):
        self.use("shortlist_stamp", "a", secondary_body_id="b")
        self.use("show_of_hands")
        self.use("presidential_decree")
        self.rules.open_vote("skip", self.bodies, "p", day=1)
        self.rules.resolve_vote("skip", {})
        only_player = (self.bodies[0],)
        snapshot = self.rules.open_vote("actual", only_player, "p", day=2)
        self.assertTrue(snapshot.shortlist_fallback)
        self.assertTrue(snapshot.reveal_first)
        self.assertEqual(snapshot.nominee_ids, ("p",))
        self.rules.resolve_vote("actual", {"p": "NONE"})
        following = self.rules.open_vote("later", self.bodies, "p", day=3)
        self.assertFalse(following.reveal_first)
        self.assertFalse(following.shortlist_fallback)

    def test_invalid_shortlist_does_not_consume(self):
        entry = self.inventory.grant("shortlist_stamp")
        for other in ("p", "unknown", None):
            with self.assertRaises(ItemRuleError):
                self.rules.use_item(entry.instance_id, self.context, "p", secondary_body_id=other)
            self.assertIn(entry, self.inventory.entries)

    def test_loan_requires_real_legendary_and_debt_counts_new_rooms_once(self):
        entry = self.inventory.grant("loan_shark")
        empty = DraftState("owner", ("banana",))
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(entry.instance_id, self.context, drafts=empty)
        self.assertIn(entry, self.inventory.entries)
        drafts = DraftState("owner", ("banana", "soul"))
        event = self.rules.use_item(entry.instance_id, self.context, drafts=drafts, activation_id="loan")[0]
        self.assertEqual(event.event_type, "legendary_loan_offered")
        self.assertEqual(drafts.reward_debt, 0)
        self.assertEqual(drafts.choose(event.offer_id, 0, self.inventory).item_id, "soul")
        self.assertEqual(drafts.reward_debt, 2)
        self.rules.use_item(entry.instance_id, self.context, drafts=drafts, activation_id="loan")
        self.assertEqual(drafts.reward_debt, 2)
        for room in ("Kitchen", "Kitchen", "Cellar"):
            self.assertIsNone(drafts.enter_room(room, self.inventory.snapshot()))
        self.assertEqual(drafts.reward_debt, 0)
        self.assertIsNotNone(drafts.enter_room("Attic", self.inventory.snapshot()))

    def test_long_stick_disarms_real_trap_only_and_stays_on_body(self):
        self.use("long_stick")
        self.rules.resolve_entry("safe", "Kitchen", (self.bodies[0],), 2)
        self.use("booby_trap", room_id="Cellar")
        occupied = replace(self.bodies[0], is_npc=True, mind_id="am")
        result = self.rules.resolve_entry("armed", "Cellar", (occupied,), 2, minute=1200)
        self.assertEqual([event.event_type for event in result.events], ["room_trap_disarmed"])
        self.assertFalse(result.decisions)
        self.assertFalse(self.rules.resolve_entry("armed", "Cellar", (occupied,), 2, minute=1200).is_new)

    def test_chime_precedes_trap_and_peel_only_affects_living_entrant(self):
        for item in ("tin_can_chime", "banana_peel"):
            self.rules.use_item(self.inventory.grant(item).instance_id,
                                replace(self.context, phase="action", body_rooms=(("p", "Cellar"),)))
        self.use("booby_trap", room_id="Cellar")
        first = self.rules.resolve_entry("one", "Cellar", (self.bodies[1],), 2)
        self.assertTrue(first.decisions[0].killed)
        self.assertEqual(first.events[0].event_type, "entry_chime_triggered")
        self.assertNotIn("entrant_slipped", [event.event_type for event in first.events])
        second = self.rules.resolve_entry("two", "Cellar", (self.bodies[2],), 2)
        self.assertEqual(second.events[0].event_type, "entrant_slipped")
        self.assertEqual(second.events[0].recipient_mind_id, "bm")
        self.assertFalse(self.rules.resolve_entry("two", "Cellar", (self.bodies[2],), 2).is_new)

    def test_unused_preparations_persist_and_cannot_be_replaced(self):
        for item, trigger in (("tin_can_chime", "entry_chime_triggered"),
                              ("banana_peel", "entrant_slipped")):
            with self.subTest(item=item):
                inventory = Inventory("owner")
                rules = PlayerItemRules("owner", inventory)
                context = replace(self.context, phase="action", body_rooms=(("p", "Cellar"),))
                rules.use_item(inventory.grant(item).instance_id, context)
                rules.begin_night(4, self.bodies)
                duplicate = inventory.grant(item)
                with self.assertRaises(ItemRuleError):
                    rules.use_item(duplicate.instance_id, replace(context, day=4))
                self.assertIn(duplicate, inventory.entries)
                result = rules.resolve_entry("later", "Cellar", (self.bodies[0],), 4)
                self.assertEqual([event.event_type for event in result.events], [trigger])
                self.assertEqual(result.events[0].origin, "pm")
                self.assertIn("own_placed_hazard_triggered", CatalogueProgress().record_items(result.events))

    def test_sound_cover_is_body_bound_once_per_attack_and_night(self):
        self.use("thunder_bottle")
        self.assertFalse(self.rules.consume_sound_cover("early", "p", 1))
        self.assertTrue(self.rules.consume_sound_cover("attack", "p", 2))
        self.assertTrue(self.rules.consume_sound_cover("attack", "p", 2))
        self.assertFalse(self.rules.consume_sound_cover("next", "p", 2))
        with self.assertRaises(ItemRuleError):
            self.rules.consume_sound_cover("attack", "a", 2)

    def test_item_night_action_and_forced_retreat_have_stable_cost(self):
        night = TacticalNight(1)
        item = night.perform("item", "item")
        self.assertEqual(item.cost, 1)
        night.perform("enter", "move", room="Kitchen")
        minute, remaining = night.minute, night.remaining
        retreat = night.retreat_outside("peel")
        self.assertEqual((night.location, night.minute, night.remaining), (None, minute, remaining))
        self.assertEqual(night.retreat_outside("peel"), retreat)

    def test_new_challenges_follow_committed_uses_and_actual_vote(self):
        progress = CatalogueProgress()
        self.assertIn("cupid_used", progress.record_items(self.use("cupids_dare", "a", secondary_body_id="b")))
        progress.record_items(self.use("throw_voice", "a", message="Hello."))
        third = progress.record_items(self.use("red_glove", "a", secondary_body_id="p"))
        self.assertIn("three_item_types_used", third)
        self.use("mail_in_ballot", "a")
        self.use("spare_paper")
        snapshot = self.rules.open_vote("v", self.bodies, "p", day=1, proxy_ballots={"a": "NONE"})
        result = self.rules.resolve_vote("v", {"p": "NONE", "b": "NONE"})
        rewards = progress.record_survived_vote(snapshot, result, {"p": "NONE"}, owner_alive=True)
        self.assertTrue({"survived_punched_vote", "survived_throw_voice_vote", "survived_proxy_paper_vote"} <= set(rewards))
        self.assertEqual(progress.record_survived_vote(snapshot, result, {}, owner_alive=True), ())

    def test_vote_nominee_context_is_explicit_and_validated(self):
        state = PublicState(1, ("Pat", "Alice", "Bob"), (), ("Kitchen",))
        context = CharacterContext("Alice", (), state, (), (), (), (), vote_nominees=("Pat",))
        self.assertIn('<vote_nominees><person reference="Pat"', render_character_context(context))
        with self.assertRaises(ValueError):
            replace(context, vote_nominees=("Ghost",))


if __name__ == "__main__":
    unittest.main()
