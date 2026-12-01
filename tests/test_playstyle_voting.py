"""Offline real-Qt checks for frozen Shortlist and Show of Hands ballots."""

from unittest.mock import patch
import unittest

from PyQt5.QtWidgets import QPushButton
from tests import test_love_potion_integration as fixtures


class PlaystyleVotingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.LovePotionIntegrationTests.setUpClass.__func__(cls)

    setUp = fixtures.LovePotionIntegrationTests.setUp
    tearDown = fixtures.LovePotionIntegrationTests.tearDown

    def arm(self, item, target=None, secondary=None):
        window = self.window
        entry = window.inventory.grant(item)
        return window.item_rules.use_item(entry.instance_id, window.item_use_context(),
                                         window.body_id(target) if target else None,
                                         secondary_body_id=window.body_id(secondary) if secondary else None)

    def complete_npc_requests(self, requests, votes=None):
        self.assertEqual(requests.call_count, 1)
        operation, commit = requests.call_args.args[:2]
        contexts = []
        def cast(context, **kwargs):
            contexts.append(context)
            return (votes or {}).get(context.character, "NONE")
        with patch.object(self.window.ai_runtime, "vote", side_effect=cast):
            result = operation()
        commit(result)
        return contexts

    def test_shortlist_constrains_actual_buttons_proxy_and_character_contexts(self):
        self.arm("shortlist_stamp", "Alex", "Dave")
        self.arm("mail_in_ballot", "Jerry")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            buttons = self.window.vote_buttons_widget.findChildren(QPushButton)
            self.assertEqual({button.text() for button in buttons}, {"Vote for Dave", "Vote to skip"})
            self.window.player_vote("Hank")
            self.assertEqual(self.window.votes["Alex"], "NONE")
            self.assertEqual(self.window.ballot_actor, "Jerry")
            self.window.player_vote("Owen")
            self.assertEqual(self.window.votes["Jerry"], "NONE")
            contexts = self.complete_npc_requests(requests, {"Hank": "Owen"})
        self.assertTrue(self.window.voting_resolved)
        self.assertTrue(all(set(context.vote_nominees) == {"Alex", "Dave"} for context in contexts))
        self.assertEqual(self.window.votes["Hank"], "NONE")
        self.assertEqual(set(self.window.vote_snapshot.nominee_ids),
                         {self.window.body_id("Alex"), self.window.body_id("Dave")})

    def test_show_hands_locks_proxies_then_reveals_once_before_own_ballot(self):
        self.arm("show_of_hands")
        self.arm("mail_in_ballot", "Dave")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.assertEqual(self.window.ballot_actor, "Dave")
            self.assertFalse(requests.called)
            stale = next(button for button in self.window.vote_buttons_widget.findChildren(QPushButton)
                         if button.text() == "Vote for Hank")
            self.window.player_vote("NONE", voter="Dave", vote_id=self.window.vote_id)
            self.assertIsNone(self.window.ballot_actor)
            self.assertFalse(self.window.awaiting_player_vote)
            self.window.player_vote("Hank")
            self.assertNotIn("Alex", self.window.votes)
            contexts = self.complete_npc_requests(requests)
            self.assertNotIn("Dave", {context.character for context in contexts})
            self.assertEqual(self.window.ballot_actor, "Alex")
            self.assertTrue(self.window.vote_ballots_revealed)
            revealed = tuple(event.text for event in self.window.public_events if "voted to skip" in event.text)
            self.assertEqual(len(revealed), len(self.window.characters))
            frozen = dict(self.window.votes)
            stale.click()
            self.assertEqual(self.window.votes, frozen)
            self.window.advance_controlled_ballot()
            self.assertEqual(revealed, tuple(event.text for event in self.window.public_events if "voted to skip" in event.text))
            self.window.player_vote("NONE")
            self.window.start_vote_requests()
        self.assertEqual(requests.call_count, 1)
        self.assertTrue(self.window.voting_resolved)
        self.assertEqual(len([event for event in self.window.public_events if "voted to skip" in event.text]),
                         len(self.window.expected_voters))

    def test_show_hands_with_coalition_automatically_resolves_without_own_input(self):
        self.arm("show_of_hands")
        self.arm("coalition_contract", "Dave")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.complete_npc_requests(requests, {"Dave": "Jerry"})
        self.assertTrue(self.window.voting_resolved)
        self.assertFalse(self.window.awaiting_player_vote)
        self.assertEqual(self.window.votes["Alex"], "Jerry")

    def test_show_hands_with_blocked_owner_still_collects_proxies_and_resolves(self):
        self.arm("show_of_hands")
        self.arm("mail_in_ballot", "Dave")
        self.arm("cold_feet", "Jerry")
        # Apply the actual swap through the existing adapter, keeping the armed body effect.
        entry = self.window.inventory.grant("soul")
        with patch.object(self.window, "run_single_response"):
            self.assertTrue(self.window.use_inventory_item(entry.instance_id, self.window.body_id("Jerry")))
        self.assertEqual(self.window.player_name, "Jerry")
        self.window.pending_direct_reply = None
        self.window.required_reply_anchor = None
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.assertEqual(self.window.ballot_actor, "Dave")
            self.window.player_vote("NONE")
            self.complete_npc_requests(requests)
        self.assertTrue(self.window.voting_resolved)
        self.assertFalse(self.window.awaiting_player_vote)

    def test_show_hands_skipped_vote_preserves_rule_for_next_actual_vote(self):
        self.arm("show_of_hands")
        self.arm("shortlist_stamp", "Alex", "Dave")
        self.arm("presidential_decree")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
        self.assertFalse(requests.called)
        self.assertTrue(self.window.voting_resolved)
        self.assertTrue(self.window.item_rules.reveal_first_armed)
        self.assertEqual(set(self.window.item_rules.current_nominee_ids(self.window.body_states())),
                         {self.window.body_id("Alex"), self.window.body_id("Dave")})

    def test_reserved_ballot_on_swapped_player_body_is_locked_before_reveal(self):
        self.arm("mail_in_ballot", "Jerry")
        self.arm("show_of_hands")
        entry = self.window.inventory.grant("soul")
        with patch.object(self.window, "run_single_response"):
            self.assertTrue(self.window.use_inventory_item(entry.instance_id, self.window.body_id("Jerry")))
        self.window.pending_direct_reply = None
        self.window.required_reply_anchor = None
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.assertEqual(self.window.ballot_actor, "Jerry")
            self.assertFalse(requests.called)
            self.window.player_vote("NONE")
            self.complete_npc_requests(requests)
        self.assertTrue(self.window.voting_resolved)
        self.assertTrue(self.window.vote_ballots_revealed)
        self.assertEqual(self.window.vote_snapshot.proxy_ballots[self.window.body_id("Jerry")], "NONE")

    def test_dead_shortlist_explicitly_falls_back_once(self):
        self.arm("shortlist_stamp", "Dave", "Jerry")
        self.window.characters["Dave"]["alive"] = False
        self.window.characters["Jerry"]["alive"] = False
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.assertTrue(self.window.vote_snapshot.shortlist_fallback)
            self.window.start_vote_requests()
            fallback = [event for event in self.window.public_events if "Neither shortlisted" in event.text]
            self.assertEqual(len(fallback), 1)
            self.window.player_vote("NONE")
            self.complete_npc_requests(requests)
        self.assertTrue(self.window.voting_resolved)

    def test_show_hands_ignores_stale_vote_batch(self):
        self.arm("show_of_hands")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
        callback = requests.call_args.args[1]
        self.window.vote_id = "replacement"
        callback({"Dave": "Alex"})
        self.assertEqual(self.window.votes, {})
        self.assertFalse(self.window.vote_ballots_revealed)


if __name__ == "__main__":
    unittest.main()
