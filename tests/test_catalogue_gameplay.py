"""Offline Qt integration for social items, active feelings, voting and progression."""
from dataclasses import replace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from ai_context import FeelingKind
from ai_runtime import AIRuntime
from dev_trace import prompt_fingerprints
from private_experiences import PrivateExperienceStore
import test_love_potion_integration as love_tests


class CatalogueGameplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        love_tests.LovePotionIntegrationTests.setUpClass.__func__(cls)

    setUp = love_tests.LovePotionIntegrationTests.setUp
    tearDown = love_tests.LovePotionIntegrationTests.tearDown

    def use(self, item, target=None, secondary=None, *, activation=None):
        entry = self.window.inventory.grant(item)
        with patch.object(self.window, "run_single_response"):
            accepted = self.window.use_inventory_item(
                entry.instance_id, self.window.body_id(target) if target else None,
                secondary_body_id=self.window.body_id(secondary) if secondary else None,
                activation_id=activation)
        self.assertTrue(accepted)
        self.assertNotIn(entry, self.window.inventory.entries)
        return entry

    def vote(self, own="NONE", npc=None, proxies=None):
        window=self.window
        window.overlay_host.close_page()
        window.direct_replies = type(window.direct_replies)()
        with patch.object(window, "start_ai_request"):
            window.run_voting_phase()
            if window.player_name not in window.votes:
                window.player_vote(own)
            for voter,target in (proxies or {}).items():
                self.assertEqual(window.ballot_actor,voter)
                window.player_vote(target)
            for voter in sorted(window.expected_voters):
                if voter not in window.votes:
                    target=(npc or {}).get(voter,"NONE")
                    window.collect_ai_vote(voter,window.display_actor(target) if target != "NONE" else "NONE")
        self.assertTrue(window.voting_resolved)
        return window.vote_snapshot

    def test_pair_dropdowns_use_distinct_body_targets_and_click_real_effect(self):
        entry=self.window.inventory.grant("red_glove")
        self.window.open_inventory()
        page=self.window.inventory_page
        first=page.target_boxes[entry.instance_id]
        second=page.secondary_target_boxes[entry.instance_id]
        first.setCurrentIndex(first.findData(self.window.body_id("Dave")))
        self.assertEqual(second.findData(self.window.body_id("Dave")),-1)
        second.setCurrentIndex(second.findData(self.window.body_id("Jerry")))
        with patch.object(self.window,"run_single_response"):
            page.use_buttons[entry.instance_id].click()
        self.assertNotIn(entry,self.window.inventory.entries)
        self.assertTrue(any("Dave punches Jerry" in event.text for event in self.window.public_events))
        self.assertTrue(any("impulse" in record.text for record in self.window.characters["Dave"]["experiences"]))
        self.assertTrue(any("Dave abruptly punched you" in record.text for record in self.window.characters["Jerry"]["experiences"]))
        self.assertTrue(self.window.characters["Jerry"]["alive"])

    def test_cupid_observers_and_participants_remember_an_action_without_forced_love(self):
        entry=self.use("cupids_dare","Dave","Jerry",activation="kiss")
        self.assertTrue(any("Dave abruptly kisses Jerry" in event.text for event in self.window.public_events))
        self.assertEqual(self.window.build_character_context("Dave").current_feelings,())
        self.assertEqual(self.window.build_character_context("Jerry").current_feelings,())
        self.assertTrue(any("kissed you" in record.text for record in self.window.characters["Jerry"]["experiences"]))
        before=len(self.window.characters["Dave"]["experiences"])
        receipt=self.window.item_rules.use_item(
            entry.instance_id,self.window.item_activation_contexts["kiss"],self.window.body_id("Dave"),
            secondary_body_id=self.window.body_id("Jerry"),activation_id="kiss")
        self.window.apply_item_events(receipt)
        self.assertEqual(len(self.window.characters["Dave"]["experiences"]),before)

    def test_intro_creates_mild_mutual_disposition_and_distinct_mind_banana_unlock(self):
        self.use("letter_of_introduction","Dave","Jerry")
        self.assertIn("Jerry",self.window.characters["Dave"]["dispositions"][-1].text)
        self.assertIn("Dave",self.window.characters["Jerry"]["dispositions"][-1].text)
        self.use("banana","Dave")
        self.use("banana","Dave")
        self.assertNotIn("letter_of_introduction",self.window.profile.unlocked)
        self.use("banana","Jerry")
        self.assertNotIn("letter_of_introduction",self.window.profile.unlocked)

    def test_spite_is_trusted_named_current_feeling_and_never_invents_devotion(self):
        self.use("spite_powder","Dave","Jerry")
        context=self.window.build_character_context("Dave")
        self.assertEqual([(feeling.kind,feeling.giver) for feeling in context.current_feelings],[(FeelingKind.SPITE,"Jerry")])
        instructions=self.window.ai_runtime._character_instructions("speech",context)
        feelings=ElementTree.fromstring(instructions).findall("current_feelings")
        self.assertEqual([(feeling.get("kind")) for feeling in feelings],["spite"])
        self.assertIn("Jerry",feelings[0].text)
        self.assertNotIn("devotion",feelings[0].text)
        self.assertTrue(prompt_fingerprints(self.window.ai_runtime.prompt_root)["prompts/current_spite.xml"])
        self.assertEqual(self.window.build_character_context("Jerry").current_feelings,())
        self.window.round_number=2
        self.window.apply_item_events(self.window.item_rules.begin_night(2,self.window.body_states()))
        after=self.window.build_character_context("Dave")
        self.assertEqual(after.current_feelings,())
        self.assertTrue(any("resentment towards Jerry" in record.text for record in after.experiences))
        self.assertFalse(any("devotion" in record.text for record in after.experiences))

    def test_latest_emotion_wins_and_preserves_only_actually_lived_stages(self):
        self.use("love_potion","Dave")
        self.use("spite_powder","Dave","Jerry")
        context=self.window.build_character_context("Dave")
        self.assertEqual([feeling.kind for feeling in context.current_feelings],[FeelingKind.SPITE])
        self.assertTrue(any("madly in love with Alex" in record.text for record in context.experiences))
        self.assertIsNone(self.window.characters["Dave"]["love_history"].pending)
        self.window.round_number=2
        self.window.advance_love_histories(discussion=False)
        self.window.apply_item_events(self.window.item_rules.begin_night(2,self.window.body_states()))
        self.window.advance_love_histories(discussion=True)
        self.assertEqual(self.window.build_character_context("Dave").current_feelings,())
        self.use("spite_powder","Dave","Jerry")
        self.use("love_potion","Dave")
        after=self.window.build_character_context("Dave")
        self.assertEqual([feeling.kind for feeling in after.current_feelings],[FeelingKind.INFATUATION])
        self.assertTrue(any("resentment" in record.text for record in after.experiences))

    def test_visible_blood_survives_memory_wipe_but_clears_before_next_night(self):
        self.use("blood_capsule","Dave")
        self.window.clear_npc_recollections()
        context=self.window.build_character_context("Jerry")
        visible=[record for record in context.public_events if record.source == "Visible condition"]
        self.assertEqual(len(visible),1)
        self.assertIn("Dave",visible[0].text)
        self.assertNotIn("Capsule",visible[0].text)
        self.window.round_number=2
        self.window.apply_item_events(self.window.item_rules.begin_night(2,self.window.body_states()))
        self.assertFalse(any(record.source == "Visible condition" for record in self.window.build_character_context("Jerry").public_events))

    def test_spite_memory_follows_mind_and_active_wipe_retains_current_feeling(self):
        self.use("spite_powder","Dave","Jerry")
        self.window.clear_npc_recollections()
        self.assertEqual(self.window.build_character_context("Dave").current_feelings[0].kind,FeelingKind.SPITE)
        self.use("soul","Dave")
        moved=self.window.build_character_context("Alex")
        self.assertEqual(moved.current_feelings[0].giver,"Jerry")
        self.window.round_number=2
        self.window.apply_item_events(self.window.item_rules.begin_night(2,self.window.body_states()))
        self.assertEqual(self.window.build_character_context("Alex").current_feelings,())

    def test_cold_feet_overrides_proxy_and_remains_a_legal_nominee(self):
        self.use("mail_in_ballot","Dave")
        self.use("cold_feet","Dave")
        snapshot=self.vote()
        self.assertEqual(snapshot.weights[self.window.body_id("Dave")],0)
        self.assertEqual(snapshot.proxy_votes,())
        self.assertEqual(self.window.votes["Dave"],"NONE")
        self.assertTrue(any("Dave cannot cast a ballot" in event.text for event in self.window.public_events))
        self.assertNotIn("cold_feet",self.window.profile.unlocked)

    def test_majority_charter_prevents_plurality_execution_and_reports_actual_rule(self):
        self.use("majority_charter")
        self.vote(own="Dave",npc={"Jerry":"Dave", "Hank":"Owen", "Owen":"Hank", "Debra":"Jerry"})
        self.assertTrue(self.window.characters["Dave"]["alive"])
        self.assertTrue(any("No nominee received more than half" in event.text for event in self.window.public_events))

    def test_coalition_effective_ballot_public_tally_and_proxy_self_vote_challenge(self):
        self.use("coalition_contract","Dave")
        self.use("spare_paper")
        self.use("mail_in_ballot","Dave")
        self.vote(proxies={"Dave":"Jerry"})
        self.assertEqual(self.window.votes[self.window.player_name],"Jerry")
        self.assertTrue(any("Alex voted for Jerry" in event.text for event in self.window.public_events))
        self.assertFalse(any("Alex voted to skip" in event.text for event in self.window.public_events))
        self.assertNotIn("coalition_contract",self.window.profile.unlocked)
        self.assertIn("presidential_decree",self.window.profile.unlocked)

    def test_stolen_self_vote_unlocks_only_after_survival(self):
        self.use("mail_in_ballot","Dave")
        self.vote(proxies={"Dave":"Alex"})
        self.assertTrue(self.window.player_alive)
        self.assertIn("red_glove",self.window.profile.unlocked)

    def test_blocked_voter_is_not_asked_for_a_model_ballot(self):
        self.use("cold_feet","Dave")
        contexts=[]
        def fake_vote(context, **kwargs):
            contexts.append(context.character)
            return "NONE"
        def request(operation, commit, *args, **kwargs):
            commit(operation())
        with patch.object(self.window.ai_runtime,"vote",side_effect=fake_vote), patch.object(self.window,"start_ai_request",side_effect=request):
            self.window.run_voting_phase()
            self.window.player_vote("NONE")
        self.assertNotIn("Dave",contexts)
        self.assertEqual(set(contexts),set(self.window.characters)-{"Dave"})
        self.assertTrue(self.window.voting_resolved)

    def check_blocked_player_ballot_routing(self, proxies):
        self.use("cold_feet", "Dave")
        for voter in proxies:
            self.use("mail_in_ballot", voter)
        self.use("soul", "Dave")
        window = self.window
        self.assertEqual(window.player_name, "Dave")
        contexts = []
        def fake_vote(context, **kwargs):
            contexts.append(context.character)
            return "NONE"
        def request(operation, commit, *args, **kwargs):
            commit(operation())
        with patch.object(window.ai_runtime, "vote", side_effect=fake_vote), patch.object(
                window, "start_ai_request", side_effect=request):
            window.run_voting_phase()
            self.assertEqual(window.votes["Dave"], "NONE")
            for voter in sorted(proxies):
                self.assertTrue(window.awaiting_player_vote)
                self.assertEqual(window.ballot_actor, voter)
                self.assertFalse(window.vote_requests_started)
                from PyQt5.QtWidgets import QPushButton
                button, = [button for button in window.vote_buttons_widget.findChildren(QPushButton)
                           if button.text() == "Vote to skip"]
                button.click()
        self.assertTrue(window.voting_resolved)
        self.assertFalse(window.awaiting_player_vote)
        self.assertIsNone(window.ballot_actor)
        self.assertEqual(set(contexts), set(window.characters) - set(proxies))
        self.assertEqual(window.votes["Dave"], "NONE")
        for voter in proxies:
            self.assertEqual(window.votes[voter], "NONE")

    def test_blocked_player_after_soul_swap_advances_through_all_proxy_ballots(self):
        self.check_blocked_player_ballot_routing(("Jerry", "Hank"))

    def test_blocked_player_without_proxies_starts_character_votes_without_own_input(self):
        self.check_blocked_player_ballot_routing(())

    def test_all_blocked_bodies_complete_vote_without_input_or_ai_and_unearned_paper_unlock(self):
        for character in tuple(self.window.characters):
            self.use("cold_feet", character)
        self.use("spare_paper")
        self.use("majority_charter")
        self.use("soul", "Dave")
        self.use("cold_feet", "Alex")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
        self.assertTrue(self.window.voting_resolved)
        self.assertFalse(self.window.awaiting_player_vote)
        self.assertIsNone(self.window.ballot_actor)
        self.assertFalse(requests.called)
        self.assertTrue(all(vote == "NONE" for vote in self.window.votes.values()))
        self.assertTrue(any("No one could cast a ballot" in event.text for event in self.window.public_events))
        self.assertNotIn("coalition_contract", self.window.profile.unlocked)
        self.assertNotIn("presidential_decree", self.window.profile.unlocked)
        self.assertNotIn("cold_feet", self.window.profile.unlocked)

    def test_skipped_vote_does_not_award_survival_challenges_or_consume_armed_ballot_rules(self):
        self.use("cold_feet","Dave")
        self.use("coalition_contract","Jerry")
        self.use("majority_charter")
        self.use("presidential_decree")
        with patch.object(self.window,"start_ai_request") as requests:
            self.window.run_voting_phase()
        self.assertTrue(self.window.voting_resolved)
        self.assertFalse(requests.called)
        self.assertNotIn("cold_feet",self.window.profile.unlocked)
        self.assertIn(self.window.body_id("Dave"),self.window.item_rules.blocked_voters)
        self.assertEqual(self.window.item_rules.coalition_subject_id,self.window.body_id("Jerry"))

    def test_cupid_is_default_and_no_longer_needs_love_and_soul(self):
        self.use("love_potion","Dave")
        self.assertNotIn("cupids_dare",self.window.profile.unlocked)
        self.use("soul","Jerry")
        self.assertNotIn("cupids_dare",self.window.profile.unlocked)
        self.assertIn("cupids_dare",self.window.profile_store.item_pool())


if __name__ == "__main__":
    unittest.main()
