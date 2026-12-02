"""Offline Qt checks for nonbinding ballots and compulsory participation."""
from unittest.mock import patch
from xml.etree import ElementTree
from ai_context import render_character_context
import unittest

from PyQt5.QtWidgets import QPushButton
from ai_runtime import AIRequestError
from tests import test_playstyle_voting as voting_fixtures


class ConsequencesVotingTests(unittest.TestCase):
    setUpClass = classmethod(voting_fixtures.PlaystyleVotingTests.setUpClass.__func__)
    setUp = voting_fixtures.PlaystyleVotingTests.setUp
    tearDown = voting_fixtures.PlaystyleVotingTests.tearDown
    arm = voting_fixtures.PlaystyleVotingTests.arm
    complete_npc_requests = voting_fixtures.PlaystyleVotingTests.complete_npc_requests

    def test_compulsory_controls_proxies_context_and_invalid_retry(self):
        self.arm("compulsory_attendance")
        self.arm("mail_in_ballot", "Dave")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.assertFalse(any(button.text() == "Vote to skip" for button in
                                 self.window.vote_buttons_widget.findChildren(QPushButton)))
            self.window.player_vote("NONE")
            self.assertNotIn("Alex", self.window.votes)
            self.window.player_vote("Dave")
            self.window.player_vote("NONE")
            self.assertEqual(self.window.ballot_actor, "Dave")
            self.window.player_vote("Alex")
            operation, commit = requests.call_args.args[:2]
            with patch.object(self.window.ai_runtime, "vote", return_value="NONE"):
                with self.assertRaises(AIRequestError):
                    operation()
            self.assertEqual(set(self.window.votes), {"Alex", "Dave"})
            contexts = []
            def cast(context, **kwargs):
                contexts.append(context)
                return "Alex"
            with patch.object(self.window.ai_runtime, "vote", side_effect=cast):
                commit(operation())
        self.assertTrue(all(not context.abstention_allowed for context in contexts))
        self.assertTrue(self.window.voting_resolved)

    def test_poll_keeps_real_modifiers_clock_and_required_reply(self):
        for item, target in (("compulsory_attendance", None), ("backwards_crown", None),
                             ("spare_paper", None), ("mail_in_ballot", "Dave"),
                             ("cold_feet", "Jerry"), ("presidential_decree", None)):
            self.arm(item, target)
        self.window.append_speech("Detective", "Alex, account for your evening.", "Alex")
        anchor = self.window.required_reply_anchor
        length = self.window.conversation_length
        before = (dict(self.window.item_rules.proxy_voters), self.window.item_rules.blocked_voters,
                  self.window.item_rules.skip_next_vote)
        with patch.object(self.window, "start_ai_request") as requests, patch.object(
                self.window, "queue_progress") as progress:
            self.assertTrue(self.window.start_straw_poll())
            snapshot = self.window.vote_snapshot
            self.assertEqual(set(snapshot.weights.values()), {1})
            self.assertFalse(snapshot.compulsory_attendance)
            self.assertEqual(self.window.proxy_voters, set())
            self.window.player_vote("Dave")
            contexts = self.complete_npc_requests(requests)
            callback = requests.call_args.args[1]
            events = tuple(self.window.public_events)
            callback({"Dave": "Alex"})
            self.assertEqual(tuple(self.window.public_events), events)
            progress.assert_not_called()
        self.assertEqual(self.window.phase, "conversation")
        self.assertEqual(self.window.required_reply_anchor, anchor)
        self.assertTrue(self.window.player_reply_required())
        self.assertFalse(self.window.pass_button.isEnabled())
        self.assertEqual(self.window.conversation_length, length)
        self.assertTrue(all(context.abstention_allowed and not context.vote_reversed for context in contexts))
        for context in contexts:
            rules = ElementTree.fromstring(render_character_context(context)).find("vote_rules")
            self.assertIsNotNone(rules)
            self.assertEqual(rules.get("abstention_allowed"), "true")
            self.assertEqual(rules.get("fewest_votes_execute"), "false")
        self.assertEqual(before, (dict(self.window.item_rules.proxy_voters), self.window.item_rules.blocked_voters,
                                  self.window.item_rules.skip_next_vote))
        self.assertTrue(self.window.item_rules.backwards_crown_armed)
        self.assertTrue(self.window.item_rules.compulsory_attendance_armed)
        texts = [event.text for event in self.window.public_events]
        self.assertEqual(sum("voted to skip" in text or "voted for" in text for text in texts),
                         len(snapshot.voter_bodies))
        self.assertIn("nonbinding", texts[-1])

    def test_compulsory_coalition_subject_can_choose_owner_then_owner_votes(self):
        self.arm("coalition_contract", "Dave")
        self.arm("compulsory_attendance")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.assertIsNone(self.window.ballot_actor)
            self.complete_npc_requests(requests, {name: "Alex" for name in self.window.characters})
            self.assertFalse(self.window.voting_resolved)
            self.assertEqual(self.window.ballot_actor, "Alex")
            self.window.player_vote("Dave")
            self.assertTrue(self.window.voting_resolved)
            self.assertEqual(self.window.votes["Alex"], "Dave")
        self.assertEqual(requests.call_count, 1)

    def test_compulsory_coalition_copies_legal_subject_ballot(self):
        self.arm("coalition_contract", "Dave")
        self.arm("compulsory_attendance")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.complete_npc_requests(requests, {name: ("Jerry" if name == "Dave" else "Alex")
                                                  for name in self.window.characters})
        self.assertTrue(self.window.voting_resolved)
        self.assertEqual(self.window.votes["Alex"], "Jerry")
        self.assertFalse(self.window.awaiting_player_vote)

    def test_compulsory_coalition_does_not_request_blocked_owner(self):
        self.arm("coalition_contract", "Dave")
        self.arm("compulsory_attendance")
        self.arm("cold_feet", "Jerry")
        entry = self.window.inventory.grant("soul")
        with patch.object(self.window, "run_single_response"):
            self.assertTrue(self.window.use_inventory_item(entry.instance_id, self.window.body_id("Jerry")))
        self.window.pending_direct_reply = None
        self.window.required_reply_anchor = None
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
            self.complete_npc_requests(requests, {name: "Jerry" for name in self.window.characters})
        self.assertTrue(self.window.voting_resolved)
        self.assertEqual(self.window.votes["Jerry"], "NONE")
        self.assertFalse(self.window.awaiting_player_vote)

    def test_poll_stale_batch_and_invalid_ballot_do_not_publish(self):
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.start_straw_poll()
            operation, callback = requests.call_args.args[:2]
            with patch.object(self.window.ai_runtime, "vote", side_effect=lambda context, **kw: context.reference):
                with self.assertRaises(AIRequestError):
                    operation()
            self.assertEqual(self.window.votes, {})
            self.window.vote_id = "replacement"
            callback({"Dave": "Alex"})
        self.assertEqual(self.window.votes, {})
        self.assertFalse(any("nonbinding" in event.text for event in self.window.public_events))

    def test_backwards_rule_public_before_proxy_ballots(self):
        self.arm("backwards_crown")
        self.arm("mail_in_ballot", "Dave")
        with patch.object(self.window, "start_ai_request") as requests:
            self.window.run_voting_phase()
        self.assertFalse(requests.called)
        self.assertTrue(any("fewest weighted votes" in event.text for event in self.window.public_events))


if __name__ == "__main__":
    unittest.main()
