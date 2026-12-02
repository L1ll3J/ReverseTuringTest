"""Mechanical catalogue effects and challenges, with no live AI or application."""
from dataclasses import replace
import unittest
import tempfile
from pathlib import Path
from progression import ProfileStore, ProgressEvent

from catalogue_progress import CatalogueProgress
from content import CONTENT_CATALOGUE, ITEM_UNLOCK_RULES
from game_rules import BodyState, ItemRuleError, ItemUseContext, PlayerItemRules
from items import ITEM_CATALOGUE, Inventory, eligible_item_pool


class CatalogueExpansionTests(unittest.TestCase):
    def setUp(self):
        self.bodies = (BodyState("p", "Player", True, False, mind_id="pm"),
                       BodyState("a", "Alice", True, True, mind_id="am"),
                       BodyState("b", "Bob", True, True, mind_id="bm"),
                       BodyState("c", "Cathy", True, True, mind_id="cm"))
        self.inventory = Inventory("owner")
        self.rules = PlayerItemRules("owner", self.inventory, guardian_scope="body")
        self.context = ItemUseContext(1, "conversation", False, "owner", "p", self.bodies)

    def use(self, item, target=None, **kwargs):
        entry = self.inventory.grant(item)
        return self.rules.use_item(entry.instance_id, self.context, target, **kwargs)

    def vote(self, name="v", ballots=None, **kwargs):
        snapshot = self.rules.open_vote(name, self.bodies, "p", day=1, **kwargs)
        result = self.rules.resolve_vote(name, ballots or {"p":"a", "a":"p", "b":"p", "c":"NONE"})
        return snapshot, result

    def test_default_purple_pool_and_optional_unlock_contracts(self):
        for item in ("blood_capsule", "spite_powder", "straw_poll", "compulsory_attendance",
                     "booby_trap", "revolver", "loan_shark", "stay_of_execution", "love_potion"):
            self.assertIn(item, eligible_item_pool())
            self.assertEqual(ITEM_CATALOGUE[item].rarity, "purple")
        for item in ("red_glove", "proposal_ring", "false_moustache",
                     "long_stick", "golden_handshake", "deepfake_photo", "borrowed_time",
                     "pocket_dimension", "backwards_crown", "can_of_laughter"):
            self.assertNotIn(item, eligible_item_pool())
            self.assertIn(item, ITEM_UNLOCK_RULES)
            self.assertIn(item, {definition.content_id for definition in CONTENT_CATALOGUE})
            self.assertIn(item, eligible_item_pool((item,)))
            self.assertNotIn(item, eligible_item_pool((item,), ()))
        for item in ("majority_charter", "letter_of_introduction", "cold_feet", "coalition_contract",
                     "cold_shower", "shortlist_stamp", "round_robin_bell", "hot_potato"):
            self.assertNotIn(item, eligible_item_pool((item,)))
            self.assertNotIn(item, {definition.content_id for definition in CONTENT_CATALOGUE})
        self.assertIn("cupids_dare", eligible_item_pool())

    def test_pair_validation_does_not_consume_or_mutate(self):
        for item in ("spite_powder", "red_glove", "cupids_dare", "letter_of_introduction"):
            entry = self.inventory.grant(item)
            for second in (None, "a", "missing"):
                with self.assertRaises(ItemRuleError):
                    self.rules.use_item(entry.instance_id, self.context, "a", secondary_body_id=second)
                self.assertIn(entry, self.inventory.entries)
            self.inventory.consume(entry.instance_id)

    def test_actual_social_actions_freeze_names_and_minds_and_never_kill(self):
        for item, kind in (("red_glove", "public_punch"), ("cupids_dare", "public_kiss"),
                           ("letter_of_introduction", "people_introduced")):
            entry = self.inventory.grant(item)
            event = self.rules.use_item(entry.instance_id, self.context, "a", secondary_body_id="b", activation_id=item)[0]
            self.assertEqual((event.event_type,event.recipient_mind_id,event.subject_mind_id), (kind,"am","bm"))
            self.assertEqual((event.target_name,event.subject_name), ("Alice","Bob"))
            self.assertIsNone(event.death_decision)
            self.assertEqual(self.rules.guardian_body_ids, ())
            replay = self.rules.use_item(entry.instance_id, self.context,
                                         "a", secondary_body_id="b", activation_id=item)
            self.assertEqual(replay[0],event)

    def test_public_punch_preserves_guardian_and_does_not_authorize_lethal_damage(self):
        self.use("guardian_angel")
        event = self.use("red_glove", "a", secondary_body_id="p")[0]
        self.assertEqual(event.subject_mind_id, "pm")
        self.assertEqual(self.rules.guardian_body_ids, ("p",))
        decision = self.rules.attempt_death("later-real-attack", self.bodies[0], 1, "owner")
        self.assertTrue(decision.prevented)
        self.assertEqual(self.rules.guardian_body_ids, ())

    def test_dead_targets_and_changed_retry_payload_never_consume_another_item(self):
        entry = self.inventory.grant("red_glove")
        context = replace(self.context, bodies=tuple(replace(body,alive=False) if body.body_id == "b" else body
                                                    for body in self.bodies))
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(entry.instance_id, context, "a", secondary_body_id="b")
        self.assertIn(entry,self.inventory.entries)
        self.rules.use_item(entry.instance_id,self.context,"a",secondary_body_id="b",activation_id="punch")
        other = self.inventory.grant("red_glove")
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(entry.instance_id,self.context,"a",secondary_body_id="c",activation_id="punch")
        self.assertIn(other,self.inventory.entries)

    def test_stain_and_spite_expire_once_and_love_supersedes_spite(self):
        stain = self.use("blood_capsule", "a")[0]
        spite = self.use("spite_powder", "a", secondary_body_id="b")[0]
        self.assertEqual(self.rules.bloodstained_body_ids, ("a",))
        self.assertEqual(self.rules.spite_effects, (spite,))
        duplicate = self.inventory.grant("blood_capsule")
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(duplicate.instance_id,self.context,"a")
        self.assertIn(duplicate,self.inventory.entries)
        changed = tuple(replace(body,appearance_name="Someone else") for body in self.bodies)
        self.assertIn("Alice",stain.public_text)
        expired = self.rules.begin_night(2,changed)
        self.assertEqual({event.event_type for event in expired},{"bloodstain_cleared","spite_expired"})
        self.assertEqual(self.rules.begin_night(2,changed),())
        self.use("spite_powder", "a", secondary_body_id="b")
        self.use("love_potion","a")
        self.assertEqual(self.rules.spite_effects,())

    def test_majority_requires_strict_half_and_expires_on_actual_vote(self):
        self.use("majority_charter")
        snapshot,result = self.vote()
        self.assertTrue(snapshot.majority_required)
        self.assertEqual(result.outcome,"no_majority")
        self.assertIsNone(result.executed_body_id)
        self.assertFalse(self.rules.open_vote("next",self.bodies,"p",day=2).majority_required)

    def test_cold_feet_excludes_weight_and_reserved_proxy_and_replays(self):
        self.use("mail_in_ballot","a")
        self.use("cold_feet","a")
        snapshot,result = self.vote(ballots={"p":"a","b":"a","c":"p"})
        self.assertEqual(snapshot.weights["a"],0)
        self.assertEqual(snapshot.proxy_votes,())
        self.assertEqual(result.counts,{"a":2,"p":1})
        self.assertEqual([event.event_type for event in result.events],["ballot_withheld"])
        replay = self.rules.resolve_vote("v",{"p":"a","b":"a","c":"p"})
        self.assertFalse(replay.is_new)
        self.assertEqual(replay.events,result.events)

    def test_all_blocked_vote_resolves_once_and_consumes_actual_vote_effects(self):
        for target in ("a", "b", "c"):
            self.use("cold_feet", target)
        self.use("spare_paper")
        self.use("majority_charter")
        self.use("coalition_contract", "b")
        self.use("stay_of_execution", "b")
        swapped = tuple(replace(body, is_npc=True, mind_id="am") if body.body_id == "p" else
                        replace(body, is_npc=False, mind_id="pm") if body.body_id == "a" else body
                        for body in self.bodies)
        self.context = replace(self.context, actor_body_id="a", bodies=swapped)
        self.use("cold_feet", "p")
        snapshot = self.rules.open_vote("blocked", swapped, "a", day=1)
        self.assertTrue(all(weight == 0 for weight in snapshot.weights.values()))
        result = self.rules.resolve_vote("blocked", {})
        self.assertEqual(result.outcome, "no_ballots")
        self.assertEqual(dict(result.counts), {})
        self.assertIsNone(result.executed_body_id)
        self.assertEqual(result.tied_targets, ())
        self.assertEqual([event.event_type for event in result.events], ["ballot_withheld"] * 4)
        replay = self.rules.resolve_vote("blocked", {})
        self.assertFalse(replay.is_new)
        self.assertEqual(replay.events, result.events)
        following = self.rules.open_vote("following", swapped, "a", day=2)
        self.assertTrue(all(weight == 1 for weight in following.weights.values()))
        self.assertEqual(following.bonus, 0)
        self.assertFalse(following.majority_required)
        self.assertEqual(following.execution_stays, ())
        self.assertIsNone(following.coalition_subject_id)

    def test_coalition_uses_proxy_ballot_and_own_extra_copies(self):
        self.use("coalition_contract","a")
        self.use("spare_paper")
        self.use("mail_in_ballot","a")
        snapshot,result = self.vote(proxy_ballots={"a":"b"},ballots={"p":"c","b":"c","c":"NONE"})
        self.assertEqual(result.counts,{"b":4,"c":1,"NONE":1})
        self.assertEqual(snapshot.coalition_subject_id,"a")
        replay=self.rules.resolve_vote("v",{"p":"c","b":"c","c":"NONE"})
        self.assertFalse(replay.is_new)

    def test_blocked_owner_cannot_regain_a_ballot_from_coalition_and_replay_is_stable(self):
        self.use("coalition_contract", "b")
        self.use("cold_feet", "a")
        swapped = tuple(replace(body, is_npc=True, mind_id="am") if body.body_id == "p" else
                        replace(body, is_npc=False, mind_id="pm") if body.body_id == "a" else body
                        for body in self.bodies)
        snapshot = self.rules.open_vote("blocked-owner", swapped, "a", day=1)
        ballots = {"p": "NONE", "b": "c", "c": "NONE"}
        effective = dict(snapshot.effective_ballots(ballots))
        self.assertEqual(effective["a"], "NONE")
        self.assertEqual(dict(snapshot.effective_ballots(effective)), effective)
        result = self.rules.resolve_vote("blocked-owner", ballots)
        replay = self.rules.resolve_vote("blocked-owner", effective)
        self.assertFalse(replay.is_new)
        self.assertEqual(replay.counts, result.counts)
        self.assertEqual(replay.events, result.events)

    def test_coalition_self_vote_becomes_abstention_and_cannot_stack_or_cycle(self):
        self.use("coalition_contract","a")
        entry=self.inventory.grant("coalition_contract")
        with self.assertRaises(ItemRuleError):
            self.rules.use_item(entry.instance_id,self.context,"b")
        self.assertIn(entry,self.inventory.entries)
        _,result=self.vote()
        self.assertEqual(result.counts,{"NONE":2,"p":2})

    def test_skipped_vote_preserves_new_armed_vote_effects(self):
        self.use("cold_feet","a")
        self.use("majority_charter")
        self.use("coalition_contract","b")
        self.use("presidential_decree")
        skipped=self.rules.open_vote("skip",self.bodies,"p",day=1)
        self.rules.resolve_vote("skip",{})
        actual=self.rules.open_vote("actual",self.bodies,"p",day=2)
        self.assertEqual(actual.blocked_voters,("a",))
        self.assertTrue(actual.majority_required)
        self.assertEqual(actual.coalition_subject_id,"b")

    def test_challenges_use_unique_actual_recipients_and_committed_uses(self):
        progress=CatalogueProgress()
        events=self.use("banana","a")
        self.assertEqual(progress.record_items(events),())
        self.assertEqual(progress.record_items(events),())
        self.assertEqual(progress.record_items(self.use("banana","a")),())
        self.assertEqual(progress.record_items(self.use("banana","b")),("two_banana_recipients",))
        self.assertEqual(progress.record_items(self.use("love_potion","a")),())
        self.assertEqual(set(progress.record_items(self.use("soul","b"))), {"three_item_types_used", "love_and_soul_used"})

    def test_new_unlocks_persist_and_run_pool_stays_frozen(self):
        frozen = eligible_item_pool()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profile.json"
            store = ProfileStore(path, CONTENT_CATALOGUE)
            unlocked = {"red_glove", "proposal_ring", "deepfake_photo", "false_moustache"}
            for sequence, item in enumerate(sorted(unlocked), 1):
                store.record(ProgressEvent("run", sequence, ITEM_UNLOCK_RULES[item].event_type))
            reloaded = ProfileStore(path, CONTENT_CATALOGUE).read()
            self.assertTrue(unlocked <= reloaded.unlocked)
            self.assertNotIn("red_glove", frozen)
            self.assertIn("red_glove", eligible_item_pool(reloaded.unlocked))

    def test_surviving_vote_challenges_cannot_be_farmed_by_replay(self):
        self.use("mail_in_ballot","a")
        snapshot,result=self.vote(proxy_ballots={"a":"p"},ballots={"p":"NONE","b":"a","c":"NONE"})
        progress=CatalogueProgress()
        self.assertEqual(set(progress.record_survived_vote(snapshot,result,{"p":"NONE"},owner_alive=True)),
                         {"survived_stolen_self_vote","survived_voluntary_abstention"})
        self.assertEqual(progress.record_survived_vote(snapshot,result,{"p":"NONE"},owner_alive=True),())
        self.assertEqual(CatalogueProgress().record_survived_vote(snapshot,result,{"p":"NONE"},owner_alive=False),())


if __name__ == "__main__":
    unittest.main()
