"""Committed discussion consent, with full-context checks for quiet participants."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from PyQt5.QtCore import QTimer

from ai_runtime import AIRequestError
from dev_trace import call_with_trace


@dataclass
class VoteReadiness:
    discussion: object = None
    ready_minds: set[str] = field(default_factory=set)

    def begin(self, discussion):
        if discussion != self.discussion:
            self.discussion = discussion
            self.ready_minds.clear()

    def mark(self, mind_id):
        if not isinstance(mind_id, str) or not mind_id:
            raise ValueError("Readiness requires a participant identity")
        if mind_id in self.ready_minds:
            return False
        self.ready_minds.add(mind_id)
        return True

    def unanimous(self, minds):
        minds = frozenset(minds)
        return bool(minds) and minds.issubset(self.ready_minds)


class ConversationReadiness:
    def reset_vote_readiness(self):
        self._vote_readiness = VoteReadiness()
        self._readiness_probe_token = None
        self._last_readiness_probe = None
        self._readiness_vote_scheduled = None

    def readiness_participants(self):
        if self.phase not in {"conversation", "voting"} or self.game_over:
            return ()
        self.ensure_body_ids()
        self._vote_readiness.begin((self.run_id, self.round_number))
        return tuple((handle, self.body_id(handle), self.mind_id(handle))
                     for handle in self.living_actor_handles())

    def vote_readiness_eligible_body_ids(self):
        return frozenset(body for _handle, body, _mind in self.readiness_participants())

    def vote_ready_body_ids(self):
        return frozenset(body for _handle, body, mind in self.readiness_participants()
                         if mind in self._vote_readiness.ready_minds)

    def readiness_context(self):
        return tuple((self.display_actor(handle), mind in self._vote_readiness.ready_minds)
                     for handle, _body, mind in self.readiness_participants())

    def player_vote_ready(self):
        return any(handle == self.player_name and mind in self._vote_readiness.ready_minds
                   for handle, _body, mind in self.readiness_participants())

    def vote_readiness_unanimous(self):
        return self._vote_readiness.unanimous(mind for _handle, _body, mind in self.readiness_participants())

    @property
    def readiness_probe_pending(self):
        return self.ai_busy and self._readiness_probe_token is not None

    def can_mark_vote_ready(self):
        return (self.phase == "conversation" and not self.game_over and self.player_alive
                and not self.ai_busy and not self.player_reply_required()
                and not self.player_vote_ready()
                and self.overlay_host.current_page is None)

    def commit_vote_readiness(self, handle, ready):
        if type(ready) is not bool:
            raise ValueError("Readiness decisions must be boolean")
        participants = {name: mind for name, _body, mind in self.readiness_participants()}
        if self.phase != "conversation" or handle not in participants or not ready:
            return False
        if not self._vote_readiness.mark(participants[handle]):
            return False
        self.add_public_event(f"{self.perceived_actor(handle)} is ready to vote.", "Discussion")
        self.refresh_vote_readiness_ui()
        return True

    def mark_vote_ready(self):
        if not self.can_mark_vote_ready():
            return
        self.commit_vote_readiness(self.player_name, True)
        if self.vote_readiness_unanimous():
            self.schedule_ready_vote()
        else:
            self.request_vote_readiness()

    def request_vote_readiness(self):
        if (self.phase != "conversation" or self.game_over or self.ai_busy
                or self.player_reply_required() or not self.player_vote_ready()):
            return False
        participants = self.readiness_participants()
        contexts = tuple(self.build_character_context(handle) for handle, _body, mind in participants
                         if handle != self.player_name and mind not in self._vote_readiness.ready_minds)
        if not contexts:
            self.schedule_ready_vote()
            return False
        runtime, run, discussion = self.ai_runtime, self.run_id, self.round_number
        config = runtime.config
        stamp = (run, discussion, participants, contexts, id(runtime), runtime.config)
        if stamp == self._last_readiness_probe:
            return False
        self._readiness_probe_token = stamp

        def current():
            return (self.run_id == run and self.round_number == discussion
                    and self.phase == "conversation" and not self.game_over
                    and self.ai_runtime is runtime and runtime.config == config
                    and self.readiness_participants() == participants
                    and tuple(self.build_character_context(context.character) for context in contexts) == contexts)

        def decide(scope=None):
            with ThreadPoolExecutor(max_workers=len(contexts)) as executor:
                pending = {context.character: executor.submit(call_with_trace, runtime.readiness,
                           context, trace_scope=scope) for context in contexts}
                decisions = {name: future.result() for name, future in pending.items()}
            if any(type(value) is not bool for value in decisions.values()):
                raise AIRequestError("The readiness check could not be completed. Please retry.")
            return decisions

        def commit(decisions):
            self._readiness_probe_token = None
            if not current():
                return
            self._last_readiness_probe = stamp
            # All decisions share the same frozen evidence. Commit the batch on the GUI thread.
            for handle, ready in decisions.items():
                self.commit_vote_readiness(handle, ready)
            self.restore_conversation_decision()
            self.schedule_ready_vote()

        self.start_ai_request(decide, commit, "...", trace_task="vote_readiness", context_guard=current)
        self.refresh_vote_readiness_ui()
        return True

    def readiness_vote_block_reason(self):
        if not self.vote_readiness_unanimous():
            return ""
        if self.player_reply_required():
            return "Reply to the question before voting."
        if self.interject_input.text().strip():
            return "Everyone is ready. Send or clear your draft to proceed."
        if self.dictation_recorder.is_recording or self.dictation_worker is not None:
            return "Everyone is ready. Finish or cancel your recording to proceed."
        return ""

    def schedule_ready_vote(self, *_args):
        if self.phase != "conversation" or self.game_over or not self.vote_readiness_unanimous():
            return
        stamp = (self.run_id, self.round_number)
        if self._readiness_vote_scheduled == stamp:
            return
        self._readiness_vote_scheduled = stamp

        def begin():
            if self._readiness_vote_scheduled != stamp:
                return
            self._readiness_vote_scheduled = None
            if ((self.run_id, self.round_number) != stamp or self.phase != "conversation" or self.game_over):
                return
            self.refresh_vote_readiness_ui()
            if (not self.can_call_vote() or self.retry_action is not None
                    or self.overlay_host.current_page is not None
                    or self.message_log.revealing_record_id is not None
                    or self.readiness_vote_block_reason()):
                return
            self.call_vote()
        QTimer.singleShot(0, begin)
