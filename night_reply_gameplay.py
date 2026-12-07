"""Actual direct addresses pause night progression beside the ordinary Speak control."""
from collections import deque

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QSizePolicy

from night_replies import NightReplyOpportunity
from night_waits import NightWaitGameplay


class NightReplyGameplay(NightWaitGameplay):
    def initialize_night_replies(self):
        self.night_reply_opportunity = None
        self._night_speech_pending = deque()
        self._night_reply_paused = False
        self._night_reply_deferred = False
        previous = getattr(self, 'night_reply_panel', None)
        if previous is not None:
            previous.hide()
            previous.deleteLater()
        panel = self.night_reply_panel = QWidget()
        panel.setObjectName('nightReplyPanel')
        panel.setMinimumWidth(0)
        policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        policy.setRetainSizeWhenHidden(True)
        panel.setSizePolicy(policy)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        self.night_reply_label = QLabel()
        self.night_reply_label.setWordWrap(True)
        self.night_reply_label.setMinimumWidth(0)
        self.night_reply_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.night_reply_label.setTextFormat(Qt.PlainText)
        self.night_reply_label.setFont(self.message_log.body_font)
        family = self.message_log.body_font.family().replace('"', '')
        self.night_reply_label.setStyleSheet(
            f'font-family:"{family}"; font-size:15px; color:#e2ddd1; background:transparent; border:none;')
        self.night_reply_label.ensurePolished()
        line_height = self.night_reply_label.fontMetrics().height()
        self.night_reply_label.setMinimumHeight(line_height)
        panel.setFixedHeight(line_height)
        layout.addWidget(self.night_reply_label)
        self.night_speech_layout.insertWidget(1, panel)
        panel.hide()

    def night_reply_valid(self, opportunity):
        clock = getattr(self, 'tactical_night', None)
        if (opportunity is None or clock is None or self.game_over or self.phase != 'action'
                or not self.player_alive or clock.closed
                or opportunity.run_id != self.run_id or opportunity.night != self.round_number
                or opportunity.player_body_id != self.body_id(self.player_name)
                or self._night_player_in_transit
                or self.night_arrivals.committed_room != opportunity.room
                or self.identity_state.mind_for_body(opportunity.speaker_body_id) != opportunity.speaker_mind_id):
            return False
        if clock.deadline_minute is not None and self._night_world_minute + 1 > clock.deadline_minute:
            return False
        present = {body for body, _, _ in self.night_people(opportunity.room)}
        return opportunity.player_body_id in present and opportunity.speaker_body_id in present

    def offer_night_reply(self, event_id, speaker_body, speaker_mind, player_body, room, minute):
        opportunity = NightReplyOpportunity(event_id, self.run_id, self.round_number,
            speaker_body, speaker_mind, player_body, room, minute)
        if not self.night_reply_valid(opportunity):
            return False
        # Speaking is unrestricted now. This pending opportunity is a pause and
        # addressed notice, not a separate allowance of free replies.
        self.night_reply_opportunity = opportunity
        actions = self.tactical_night.actions
        latest = actions[-1] if actions else None
        self._night_reply_deferred = (not self._night_finalizing and self._night_until is not None
                                     and latest is not None and latest.kind != 'wait'
                                     and latest.ended_minute == self._night_until)
        return True

    def refresh_night_reply_controls(self):
        panel = getattr(self, 'night_reply_panel', None)
        if panel is None:
            return
        opportunity = self.night_reply_opportunity
        valid = self._night_reply_paused and self.night_reply_valid(opportunity)
        panel.setVisible(valid)
        if valid:
            speaker = self.display_label(opportunity.speaker_body_id)
            self.night_reply_label.setText(f'{speaker} addressed you.')

    def pause_for_night_reply(self, *, active_settled=False):
        opportunity = getattr(self, 'night_reply_opportunity', None)
        if opportunity is None:
            return False
        if not self.night_reply_valid(opportunity):
            self.night_reply_opportunity = None
            self._night_reply_paused = False
            self.refresh_night_reply_controls()
            return False
        if self._night_reply_deferred and not active_settled:
            return False
        self._night_reply_deferred = False
        self._night_reply_paused = True
        self.settle_night_decision_boundary()
        self.refresh_night_actions()
        return True

    def settle_night_decision_boundary(self):
        """Expose the current physical scene, cancelling only unelapsed passive advance."""
        clock = self.tactical_night
        minute = self._night_world_minute
        if minute < clock.minute:
            latest = clock.actions[-1]
            interruption = clock.interrupt_wait(latest.receipt_id, minute)
            self.trace_action('night_wait_interrupted', interruption=interruption)
        elif minute > clock.minute:
            clock.advance_to(minute)
        self.record_completed_night_wait(minute)
        self.seal_route_decision_boundary()
        self._night_until = None
        self._night_resume = None
        self._night_finalizing = False
        self._night_speech_pending.clear()
        self.night_movement_intents.cancel()
        self._night_work_busy = False
        self._tactical_busy = False

    def dismiss_night_reply(self):
        self.night_reply_opportunity = None
        self._night_reply_paused = False
        self._night_reply_deferred = False
        self._night_speech_pending.clear()

    def queue_night_speech(self, body, mind, utterance, event_id, minute, room, addressee_body):
        self._night_speech_pending.append((body, mind, utterance, event_id, minute, room, addressee_body))

    def drain_night_speeches(self):
        while self._night_speech_pending:
            if self.settle_observed_night_wait():
                return False
            if self.pause_for_night_reply():
                return False
            body, mind, words, event, minute, room, addressee = self._night_speech_pending.popleft()
            if (self.identity_state.mind_for_body(body) == mind and self.night_location(body) == room
                    and self._night_world_minute == minute):
                self.commit_room_speech(body, words, event, minute, addressee_body=addressee)
        if self.settle_observed_night_wait():
            return False
        return not self.pause_for_night_reply()
