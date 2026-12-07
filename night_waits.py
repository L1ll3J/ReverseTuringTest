"""Passive waits stop at new perceptions without changing committed receipts."""

from math import ceil
from fractions import Fraction


class NightWaitGameplay:
    def begin_night_wait(self, action):
        self._night_wait_action = action
        self._night_wait_identity = (self.run_id, self.round_number, self.tactical_night,
                                     self.body_id(self.player_name))
        self._night_wait_stop = None

    def night_wait_identity_is_current(self, identity):
        return (self.phase == 'action' and not self.game_over and self.player_alive
                and identity == (self.run_id, self.round_number, self.tactical_night,
                                  self.body_id(self.player_name))
                and not self.tactical_night.closed)

    def active_night_wait(self):
        action = getattr(self, '_night_wait_action', None)
        identity = getattr(self, '_night_wait_identity', None)
        if (action is None or identity is None or not self.night_wait_identity_is_current(identity)
                or self._night_until is None or self._night_finalizing):
            return None
        return action

    def notice_wait_activity(self, minute=None):
        """Called only after a new, actually perceived observation is validated."""
        action = self.active_night_wait()
        if action is None:
            return
        # Route encounters have exact fractional moments. Settle after the contact,
        # within the engine's existing integer-minute clock, never before it.
        perceived_minute = self._night_world_minute if minute is None else minute
        boundary = max(self._night_world_minute, ceil(perceived_minute))
        if not action.started_minute <= boundary <= action.ended_minute:
            return
        self._night_wait_stop = (self._night_wait_identity, action.receipt_id, boundary)
        # Publish the actual elapsed interval before the observation that stopped it.
        self.record_completed_night_wait(int(perceived_minute))
        exact = Fraction(perceived_minute)
        self.trace_action('night_wait_activity_noticed', receipt_id=action.receipt_id,
                          perceived_time={'numerator': exact.numerator, 'denominator': exact.denominator},
                          settled_minute=boundary)

    def settle_observed_night_wait(self):
        pending = getattr(self, '_night_wait_stop', None)
        if pending is None:
            return False
        identity, receipt, minute = pending
        if not self.night_wait_identity_is_current(identity):
            self._night_wait_stop = None
            return False
        latest = self.tactical_night.actions[-1] if self.tactical_night.actions else None
        if latest is None or latest.receipt_id != receipt or latest.kind != 'wait':
            self._night_wait_stop = None
            return False
        if self._night_world_minute < minute:
            return False
        self._night_wait_stop = None
        self.settle_night_decision_boundary()
        opportunity = getattr(self, 'night_reply_opportunity', None)
        self._night_reply_paused = self.night_reply_valid(opportunity)
        self._night_reply_deferred = False
        self.trace_action('night_activity_wait_settled', receipt_id=receipt, minute=minute)
        self.refresh_night_actions()
        return True
