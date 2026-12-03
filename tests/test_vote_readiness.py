"""Offline consent lifecycle checks over the actual conversation integration."""

from dataclasses import replace
import unittest
from unittest.mock import patch

from PyQt5.QtCore import QCoreApplication

import test_runtime_regressions as fixture
from ai_context import CharacterContext, PublicState, SpeechProposal
from ai_runtime import AIRequestError
from conversation_flow import GroupTurnSnapshot
from conversation_readiness import VoteReadiness


class VoteReadinessTests(unittest.TestCase):
    def test_commit_is_irrevocable_idempotent_and_discussion_scoped(self):
        state = VoteReadiness()
        state.begin(("run", 1))
        self.assertTrue(state.mark("mind"))
        self.assertFalse(state.mark("mind"))
        state.begin(("run", 1))
        self.assertTrue(state.unanimous(("mind",)))
        self.assertFalse(state.unanimous(("mind", "other")))
        self.assertFalse(state.unanimous(()))
        state.begin(("run", 2))
        self.assertFalse(state.unanimous(("mind",)))

    def test_context_readiness_is_an_immutable_validated_snapshot(self):
        source = [["Dave", True]]
        context = CharacterContext("Dave", (), PublicState(1, ("Dave", "Alex"), (), ()),
                                   (), (), (), (), vote_readiness=source)
        source[0][1] = False
        self.assertEqual(context.vote_readiness, (("Dave", True),))
        for invalid in ((("Dave", 1),), (("Dave", True), ("Dave", False)), (("", False),)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                replace(context, vote_readiness=invalid)

    def test_preparation_stops_before_a_new_public_readiness_declaration(self):
        context = CharacterContext("Dave", (), PublicState(1, ("Dave", "Alex"), (), ()),
                                   (), (), (), (), mind_id="dave",
                                   vote_readiness=(("Dave", False), ("Alex", False)))
        snapshot = GroupTurnSnapshot(1, 1, "Alex", (context,), context.state, (), (), (), (), (), ())
        self.assertIsNone(snapshot.after_selected("Dave", SpeechProposal(None, "Enough.", True)))
        ready = replace(context, vote_readiness=(("Dave", True), ("Alex", False)))
        self.assertIsNotNone(replace(snapshot, contexts=(ready,)).after_selected(
            "Dave", SpeechProposal(None, "Another thought.", False)))


class VoteReadinessIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.RuntimeRegressionTests.setUpClass()
        cls.app = fixture.RuntimeRegressionTests.app

    def setUp(self):
        fixture.RuntimeRegressionTests.setUp(self)
        self.window.phase = "conversation"
        self.window.round_number = 1
        self.window.message_log.set_reveal_enabled(False)
        self.patches.enter_context(patch.object(self.window.ai_runtime, "readiness", return_value=False))
        self.window.refresh_vote_readiness_ui()

    def tearDown(self):
        fixture.RuntimeRegressionTests.tearDown(self)

    def mark_all(self):
        for handle, _body, _mind in self.window.readiness_participants():
            self.window.commit_vote_readiness(handle, True)

    def test_message_count_cannot_substitute_for_consent(self):
        for index in range(30):
            self.window.append_speech("Dave", str(index))
        self.window.minimum_to_call_vote = 0
        self.assertFalse(self.window.can_call_vote())
        self.window.call_vote()
        self.assertEqual(self.window.phase, "conversation")
        self.mark_all()
        self.assertTrue(self.window.can_call_vote())

    def test_only_committed_selected_proposal_marks_readiness(self):
        with patch.object(self.window, "run_conversation_loop"):
            self.window.handle_multiple_responses({
                "Dave": SpeechProposal(None, "Wait.", False),
                "Jerry": SpeechProposal(None, "Ready.", True),
            }, self.window.group_turn_snapshot().selector_args)
            fixture.RuntimeRegressionTests.wait_for(self, lambda: not self.window.ai_busy)
        # The selected Dave draft is false; Jerry's unspoken true draft never counts.
        self.assertFalse(self.window.vote_ready_body_ids())
        self.assertFalse(self.window.public_events)
        with patch.object(self.window, "run_conversation_loop"):
            self.window.handle_single_response("Dave", SpeechProposal(None, "Ready now.", True))
        self.assertIn(self.window.body_id("Dave"), self.window.vote_ready_body_ids())
        before = tuple(self.window.public_events)
        with patch.object(self.window, "run_conversation_loop"):
            self.window.handle_single_response("Dave", SpeechProposal(None, "Another thought.", False))
        self.assertIn(self.window.body_id("Dave"), self.window.vote_ready_body_ids())
        self.assertEqual(tuple(self.window.public_events), before)

    def test_prepared_true_reply_cannot_commit_readiness_before_pass(self):
        snapshot = self.window.group_turn_snapshot()
        ticket = self.window.turn_preparation.reserve(snapshot)
        self.assertTrue(self.window.turn_preparation.publish(
            ticket, snapshot, "Dave", SpeechProposal(None, "Ready.", True)))
        self.assertFalse(self.window.vote_ready_body_ids())
        self.assertFalse(self.window.public_events)
        with patch.object(self.window, "run_conversation_loop"):
            self.assertTrue(self.window.consume_prepared_turn(snapshot))
        self.assertIn(self.window.body_id("Dave"), self.window.vote_ready_body_ids())

    def test_public_commit_is_once_and_required_question_still_blocks_vote(self):
        self.window.commit_vote_readiness("Dave", True)
        self.window.commit_vote_readiness("Dave", True)
        self.window.commit_vote_readiness("Dave", False)
        self.assertEqual([r.text for r in self.window.public_events], ["Dave is ready to vote."])
        self.mark_all()
        self.window.append_speech("Dave", "Alex, answer.", "Alex")
        self.assertFalse(self.window.can_call_vote())
        self.window.append_speech("Alex", "My answer.")
        self.assertTrue(self.window.can_call_vote())

    def test_dead_participant_does_not_hold_vote_and_new_discussion_resets(self):
        for name in ("Alex", "Dave", "Jerry"):
            self.window.commit_vote_readiness(name, True)
        self.assertFalse(self.window.vote_readiness_unanimous())
        self.window.characters["Hank"]["alive"] = False
        self.assertTrue(self.window.vote_readiness_unanimous())
        self.window.round_number += 1
        self.assertFalse(self.window.vote_readiness_unanimous())
        self.assertFalse(self.window.vote_ready_body_ids())

    def test_memory_wipe_does_not_rescind_current_public_consent(self):
        self.window.commit_vote_readiness("Dave", True)
        self.window.clear_npc_recollections()
        self.assertIn(self.window.body_id("Dave"), self.window.vote_ready_body_ids())
        context = self.window.build_character_context("Dave")
        self.assertTrue(dict(context.vote_readiness)["Dave"])

    def test_readiness_follows_minds_after_soul_exchange(self):
        self.window.commit_vote_readiness("Dave", True)
        old_body = self.window.body_id("Dave")
        old_mind = self.window.mind_id("Dave")
        self.window.exchange_player_mind(old_body)
        self.assertIn(old_mind, self.window._vote_readiness.ready_minds)
        self.assertNotIn(old_body, self.window.vote_ready_body_ids())

    def test_stale_probe_results_are_ignored(self):
        self.window.commit_vote_readiness("Alex", True)
        callbacks = []
        with patch.object(self.window, "start_ai_request", side_effect=lambda *args, **kwargs: callbacks.append((args, kwargs))):
            self.window.request_vote_readiness()
        args, kwargs = callbacks[0]
        self.assertTrue(kwargs["context_guard"]())
        self.window.append_speech("Jerry", "New evidence.")
        self.assertFalse(kwargs["context_guard"]())
        args[1]({"Dave": True, "Jerry": True, "Hank": True})
        self.assertEqual(self.window.vote_ready_body_ids(), frozenset((self.window.body_id("Alex"),)))
        self.assertFalse(self.window.can_call_vote())

    def test_partial_probe_failure_commits_nobody_and_retry_is_explicit(self):
        def decision(context):
            if context.character == "Jerry":
                raise AIRequestError("Readiness unavailable.")
            return True
        self.window.ai_runtime.readiness.side_effect = decision
        self.window.mark_vote_ready()
        fixture.RuntimeRegressionTests.wait_for(self, lambda: not self.window.ai_busy)
        self.assertEqual(self.window.vote_ready_body_ids(), frozenset((self.window.body_id("Alex"),)))
        self.assertFalse(self.window.readiness_probe_pending)
        self.assertIsNotNone(self.window.retry_action)
        self.window.ai_runtime.readiness.side_effect = None
        self.window.ai_runtime.readiness.return_value = True
        self.window.retry_ai_request()
        fixture.RuntimeRegressionTests.wait_for(self, lambda: not self.window.ai_busy)
        self.assertTrue(self.window.vote_readiness_unanimous())

    def test_pending_probe_label_does_not_leak_to_an_unrelated_speech_job(self):
        self.window._readiness_probe_token = ("failed-probe",)
        with patch.object(self.window, "start_worker"):
            self.window.start_ai_request(lambda: None, lambda _result: None, "...", trace_task="speech")
        self.assertTrue(self.window.ai_busy)
        self.assertFalse(self.window.readiness_probe_pending)
        self.window.ai_busy = False

    def test_quiet_participants_decide_without_any_invented_speech(self):
        for name in ("Dave", "Jerry", "Hank"):
            entry = self.window.inventory.grant("muffle")
            self.assertTrue(self.window.use_inventory_item(entry.instance_id, self.window.body_id(name)))
        self.assertTrue(self.window.all_npcs_muffled())
        self.window.ai_runtime.readiness.return_value = True
        speech_before = tuple(self.window.public_dialogue)
        self.window.mark_vote_ready()
        fixture.RuntimeRegressionTests.wait_for(self, lambda: not self.window.ai_busy)
        self.assertTrue(self.window.vote_readiness_unanimous())
        self.assertEqual(tuple(self.window.public_dialogue), speech_before)
        self.assertEqual(self.window.ai_runtime.readiness.call_count, 3)

    def test_auto_vote_waits_for_draft_overlay_and_reveal(self):
        self.mark_all()
        with patch.object(self.window, "call_vote") as call:
            self.window.interject_input.setText("Unsent defence")
            self.window.schedule_ready_vote()
            self.app.processEvents()
            call.assert_not_called()
            self.window.interject_input.clear()
            with patch.object(type(self.window.message_log), "revealing_record_id", new_callable=property,
                              fget=lambda _self: "pending"):
                self.window.schedule_ready_vote()
                self.app.processEvents()
                call.assert_not_called()
            self.window.schedule_ready_vote()
            self.app.processEvents()
            call.assert_called_once_with()

    def test_unanimous_pass_does_not_request_more_speech_or_discard_a_draft(self):
        self.mark_all()
        self.window.interject_input.setText("My final defence")
        self.window.restore_conversation_decision()
        self.assertFalse(self.window.pass_button.isEnabled())
        with patch.object(self.window, "request_next_group_turn") as request:
            self.window.pass_conversation()
            self.app.processEvents()
            request.assert_not_called()
        self.assertEqual(self.window.interject_input.text(), "My final defence")
        self.assertEqual(self.window.phase, "conversation")

    def test_pending_auto_vote_cannot_enter_a_new_run(self):
        self.mark_all()
        with patch.object(self.window, "call_vote") as call:
            self.window.schedule_ready_vote()
            self.window.run_id = "different-run"
            self.app.processEvents()
            call.assert_not_called()
