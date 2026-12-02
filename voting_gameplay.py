"""Frozen ballot controls and the nonbinding Straw Poll lifecycle."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from ai_runtime import AIRequestError
from dev_trace import call_with_trace
from game_rules import VoteSnapshot


class VotingGameplay:
    def ballot_abstention_allowed(self):
        if getattr(self, "vote_mode", "real") == "poll":
            return True
        snapshot = getattr(self, "vote_snapshot", None)
        return not (snapshot.compulsory_attendance if snapshot is not None
                    else self.item_rules.compulsory_attendance_armed)

    def legal_ballot(self, voter, target):
        if target == "NONE":
            return self.ballot_abstention_allowed()
        return (isinstance(target, str) and target != voter
                and any(body.label == target and body.body_id in self.vote_nominee_ids
                        for body in self.vote_bodies))

    def synchronize_coalition_ballot(self):
        if self.ballot_abstention_allowed():
            return
        snapshot = getattr(self, "vote_snapshot", None)
        subject_id = (snapshot.coalition_subject_id if snapshot is not None
                      else self.item_rules.coalition_subject_id)
        blocked = snapshot.blocked_voters if snapshot is not None else self.item_rules.blocked_voters
        if subject_id is None or self.body_id(self.player_name) in blocked:
            return
        subject = next((body.label for body in self.vote_bodies if body.body_id == subject_id), None)
        if subject not in self.votes:
            return
        target = self.votes[subject]
        if self.legal_ballot(self.player_name, target):
            self.votes[self.player_name] = target
        elif self.votes.get(self.player_name) == "NONE" and self.vote_nominee_ids - {self.body_id(self.player_name)}:
            del self.votes[self.player_name]
            self.append_output_text(
                "Your Coalition Contract cannot supply a legal compulsory ballot. Choose your own vote below.")

    def publish_vote_rules(self):
        if self.item_rules.backwards_crown_armed:
            self.add_public_event(
                "Backwards Crown: the living nominee with the fewest weighted votes will be executed, "
                "including nominees with zero votes. A tie for fewest means no execution. "
                "Abstention is never an execution nominee.", "Voting")
        if self.item_rules.compulsory_attendance_armed:
            self.add_public_event(
                "Compulsory Attendance: every eligible voter must vote for another living nominee. "
                "Abstention and self-voting are forbidden. Blocked voters remain blocked. "
                "A voter with no legal nominee cannot cast a ballot.", "Voting")

    @staticmethod
    def request_ballot_batch(runtime, contexts, routes, scope=None, *, strict=False):
        # Validate the complete batch before applying any ballot, so retry is atomic.
        with ThreadPoolExecutor(max_workers=len(contexts)) as executor:
            futures = {context.character: executor.submit(
                call_with_trace, runtime.vote, context, trace_scope=scope) for context in contexts}
            votes = {voter: future.result() for voter, future in futures.items()}
        for context in contexts:
            if strict or not context.abstention_allowed:
                vote = votes[context.character]
                nominees = context.state.alive if context.vote_nominees is None else context.vote_nominees
                if (not isinstance(vote, str) or vote == context.reference
                        or (vote == "NONE" and not context.abstention_allowed)
                        or (vote != "NONE" and (vote not in nominees or vote not in routes))):
                    raise AIRequestError("The response contained an invalid ballot. Please retry.")
        return votes

    def start_straw_poll(self):
        if self.phase != "conversation" or self.game_over or self.ai_busy:
            return False
        self.cancel_item_offer()
        self.invalidate_prepared_turn("poll_started", changed=True)
        self.cancel_dictation()
        self._poll_reply_anchor = self.required_reply_anchor
        self._poll_direct_reply = self.pending_direct_reply
        controls = (self.interject_input, self.say_button, self.conversation_buttons_widget,
                    self.secondary_output_area)
        self._poll_control_visibility = tuple((widget, not widget.isHidden()) for widget in controls)
        for widget in controls:
            widget.hide()
        self.phase = "voting"
        self.vote_mode = "poll"
        self.vote_id = uuid4().hex
        self.vote_bodies = tuple(body for body in self.body_states() if body.alive)
        self.vote_nominee_ids = frozenset(body.body_id for body in self.vote_bodies)
        self.vote_snapshot = VoteSnapshot(
            self.vote_id, self.vote_bodies, self.body_id(self.player_name),
            max(1, self.round_number), 0, nominee_ids=tuple(self.vote_nominee_ids))
        self.vote_reveal_first = False
        self.vote_ballots_revealed = False
        self.vote_published_voters = set()
        self.vote_requests_started = False
        self.proxy_voters = set()
        self.voting_resolved = False
        self.expected_voters = {body.label for body in self.vote_bodies}
        self.votes = {}
        self.ballot_actor = self.player_name
        self.refresh_conversation_stage()
        self.update_inventory_button()
        self.add_public_event("Vote called! Choose your vote below.", "Voting")
        self.advance_controlled_ballot()
        self.start_vote_requests()
        return True

    def start_poll_requests(self):
        self.vote_requests_started = True
        contexts = tuple(self.build_character_context(body.label) for body in self.vote_bodies
                         if body.label != self.player_name)
        if not contexts:
            self.tally_votes()
            return
        runtime, routes = self.ai_runtime, self.ai_reference_routes()
        vote_id, identity, state = self.vote_id, self.identity_state, self.public_state()
        def current():
            return (self.phase == "voting" and not self.game_over
                    and self.vote_id == vote_id and not self.voting_resolved
                    and self.identity_state == identity and self.public_state() == state)
        def commit(votes):
            if not current():
                return
            for voter, vote in votes.items():
                self.collect_ai_vote(voter, vote, reference_routes=routes)
        self.start_ai_request(
            lambda scope=None: self.request_ballot_batch(runtime, contexts, routes, scope, strict=True), commit,
            "The group is deciding how to vote...", context_guard=current,
            **self.trace_job_options("votes"))

    def finish_straw_poll(self):
        self.voting_resolved = True
        self.retry_action = None
        self.retry_button.hide()
        self.vote_buttons_widget.hide()
        names = {body.label: body.perceived_name for body in self.vote_bodies}
        for body in self.vote_bodies:
            target = self.votes[body.label]
            text = (f"{body.perceived_name} voted to skip." if target == "NONE" else
                    f"{body.perceived_name} voted for "
                    f"{names[target]}.")
            self.add_public_event(text, "Voting")
        self.add_public_event(
            "The Detective reveals that this was a Straw Poll. The ballots are public, "
            "but the result is nonbinding. Nobody will be executed. Discussion resumes.", "Voting")
        self.phase = "conversation"
        self.vote_mode = "real"
        self.required_reply_anchor = self._poll_reply_anchor
        self.pending_direct_reply = self._poll_direct_reply
        for widget, visible in self._poll_control_visibility:
            widget.setVisible(visible)
        self.refresh_conversation_stage()
        self.restore_conversation_decision()
