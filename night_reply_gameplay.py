"""Local, bounded player responses that pause the existing night continuation."""
from collections import deque
from uuid import uuid4

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton

from night_replies import NightReplyBudget, NightReplyOpportunity
from room_speech_ui import MAX_ROOM_SPEECH, RoomSpeechPage


class NightReplyGameplay:
    def initialize_night_replies(self):
        self.night_reply_budget = NightReplyBudget()
        self._night_speech_pending = deque()
        self._night_reply_paused = False
        self._night_reply_deferred = False
        self._night_reply_delay_until = None
        self._night_reply_boundary_reaction = False
        previous = getattr(self, 'night_reply_panel', None)
        if previous is not None:
            self.night_decision_layout.removeWidget(previous)
            previous.deleteLater()
        panel = self.night_reply_panel = QWidget()
        panel.setObjectName('nightReplyPanel')
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 4, 0, 8)
        layout.setSpacing(8)
        self.night_reply_label = QLabel()
        self.night_reply_label.setWordWrap(True)
        self.night_reply_label.setTextFormat(Qt.PlainText)
        layout.addWidget(self.night_reply_label)
        self.night_reply_allowance_label = QLabel()
        layout.addWidget(self.night_reply_allowance_label)
        buttons = QHBoxLayout()
        self.night_reply_button = QPushButton('Reply')
        self.night_reply_pass_button = QPushButton('Stay silent')
        for widget in (self.night_reply_label, self.night_reply_allowance_label,
                       self.night_reply_button, self.night_reply_pass_button):
            widget.setFont(self.message_log.body_font)
            family = self.message_log.body_font.family().replace('"', '')
            widget.setStyleSheet(f'font-family:"{family}"; font-size:17px; color:#eee; background:transparent;')
        for button in (self.night_reply_button, self.night_reply_pass_button):
            button.setMinimumHeight(40)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(button.styleSheet() +
                'QPushButton { border:1px solid #444; padding:8px; } '
                'QPushButton:hover { background:#222; } QPushButton:disabled { color:#666; }')
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.night_reply_button.clicked.connect(self.open_night_reply)
        self.night_reply_pass_button.clicked.connect(self.pass_night_reply)
        self.night_decision_layout.addWidget(panel)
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
        budget = getattr(self, 'night_reply_budget', None)
        if budget is None:
            return False
        opportunity = NightReplyOpportunity(event_id, self.run_id, self.round_number,
            speaker_body, speaker_mind, player_body, room, minute)
        if not self.night_reply_valid(opportunity) or not budget.offer(opportunity, self.tactical_night.actions):
            return False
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
        budget = self.night_reply_budget
        budget.sync_spending(self.tactical_night.actions)
        opportunity = budget.pending
        valid = self._night_reply_paused and self.night_reply_valid(opportunity)
        panel.setVisible(valid)
        if valid:
            speaker = self.display_label(opportunity.speaker_body_id)
            self.night_reply_label.setText(f'{speaker} addressed you.')
            self.night_reply_allowance_label.setText(f'Replies remaining: {budget.allowance - budget.used}')
            self.night_reply_button.setEnabled(not self.player_is_muffled() and not self.ai_busy)
            self.night_reply_pass_button.setEnabled(not self.ai_busy)

    def pause_for_night_reply(self, *, active_settled=False):
        budget = getattr(self, 'night_reply_budget', None)
        if budget is None or budget.pending is None:
            return False
        budget.sync_spending(self.tactical_night.actions)
        opportunity = budget.pending
        if not self.night_reply_valid(opportunity):
            budget.resolve(opportunity, replied=False)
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
        self._night_until = None
        self._night_resume = None
        self._night_finalizing = False
        self._night_speech_pending.clear()
        self.night_movement_intents.cancel()
        self._night_work_busy = False
        self._tactical_busy = False

    def dismiss_night_reply(self):
        budget = getattr(self, 'night_reply_budget', None)
        if budget is not None and budget.pending is not None:
            budget.resolve(budget.pending, replied=False)
        self._night_reply_paused = False
        self._night_reply_deferred = False
        self._night_speech_pending.clear()

    def queue_night_speech(self, body, mind, utterance, event_id, minute, room, addressee_body):
        self._night_speech_pending.append((body, mind, utterance, event_id, minute, room, addressee_body))

    def drain_night_speeches(self):
        while self._night_speech_pending:
            if self.pause_for_night_reply():
                return False
            body, mind, words, event, minute, room, addressee = self._night_speech_pending.popleft()
            if (self.identity_state.mind_for_body(body) == mind and self.night_location(body) == room
                    and self._night_world_minute == minute):
                self.commit_room_speech(body, words, event, minute, addressee_body=addressee)
        return not self.pause_for_night_reply()

    def night_reply_stamp(self):
        opportunity = self.night_reply_budget.pending
        audience = tuple(sorted((body, mind) for body, mind, _ in self.night_people(opportunity.room)))
        return (opportunity, self.run_id, self.round_number, self.tactical_night, self.night_activity,
                self._night_world_minute, self.body_id(self.player_name), audience)

    def open_night_reply(self):
        opportunity = self.night_reply_budget.pending
        if (not self._night_reply_paused or not self.night_reply_valid(opportunity)
                or self.ai_busy or self.player_is_muffled()):
            return
        stamp = self.night_reply_stamp()
        people = tuple(self.perceived_name(body) for body, _ in stamp[-1]
                       if body != opportunity.player_body_id)
        page = RoomSpeechPage(opportunity.room or 'Outside', people,
            body_font=self.message_log.body_font, title_font=self.speaker_font, reply=True)
        page.cancelled.connect(lambda: self.overlay_host.close_page()
            if self.overlay_host.current_page is page else None)
        page.submitted.connect(lambda words: self.submit_night_reply(page, stamp, words))
        if self.open_overlay_page(page, 'Reply'):
            self.room_speech_page = page

    def submit_night_reply(self, page, stamp, words):
        if self.overlay_host.current_page is not page:
            return
        opportunity = self.night_reply_budget.pending
        if (not isinstance(words, str) or not words.strip() or len(words) > MAX_ROOM_SPEECH):
            return
        if (not self._night_reply_paused or not self.night_reply_valid(opportunity)
                or self.ai_busy or self.player_is_muffled() or stamp != self.night_reply_stamp()):
            self.overlay_host.close_page()
            return
        minute = self._night_world_minute
        receipt = uuid4().hex
        self._night_display_group = receipt
        if not self.commit_room_speech(opportunity.player_body_id, words.strip(), receipt, minute):
            return
        self.night_reply_budget.resolve(opportunity, replied=True)
        self._night_reply_paused = False
        # Unspoken frozen proposals predate the player's reply and cannot answer it.
        self._night_speech_pending.clear()
        self.overlay_host.close_page()
        reply_end = minute + 1
        if reply_end > self.tactical_night.minute:
            self.tactical_night.advance_to(reply_end)
        self._night_reply_delay_until = reply_end
        self._night_impacts[receipt] = (reply_end, 2, self.complete_night_reply_minute)
        self.trace_action('night_reply_committed', event_id=receipt, minute=minute,
                          ended_minute=reply_end, remaining=self.tactical_night.remaining)
        self.refresh_night_reply_controls()
        if self._night_until is None:
            self.advance_reactive_world(reply_end, self.finish_tactical_action)
        else:
            self._night_until = max(self._night_until, reply_end)
            self._process_night_events()

    def complete_night_reply_minute(self):
        self._night_reply_delay_until = None
        self._night_reply_boundary_reaction = True

    def pass_night_reply(self):
        if not self._night_reply_paused:
            return
        self.dismiss_night_reply()
        self.refresh_night_actions()
