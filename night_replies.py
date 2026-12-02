"""Finite free replies tied to committed spending, not elapsed waits."""
from dataclasses import dataclass


@dataclass(frozen=True)
class NightReplyOpportunity:
    event_id: str
    run_id: str
    night: int
    speaker_body_id: str
    speaker_mind_id: str
    player_body_id: str
    room: str | None
    minute: int


class NightReplyBudget:
    def __init__(self, allowance=2):
        if type(allowance) is not int or allowance < 1:
            raise ValueError("A reply allowance requires a positive integer")
        self.allowance = allowance
        self.used = 0
        self.pending = None
        self._spending_receipt = None
        self._seen = set()

    def sync_spending(self, actions):
        paid = next((action.receipt_id for action in reversed(tuple(actions)) if action.cost > 0), None)
        if paid != self._spending_receipt:
            self._spending_receipt = paid
            self.used = 0
            self.pending = None

    def offer(self, opportunity, actions):
        if not isinstance(opportunity, NightReplyOpportunity):
            raise ValueError("A reply opportunity requires a frozen local encounter")
        self.sync_spending(actions)
        if opportunity.event_id in self._seen:
            return False
        self._seen.add(opportunity.event_id)
        if self.pending is not None or self.used >= self.allowance:
            return False
        self.pending = opportunity
        return True

    def resolve(self, opportunity, *, replied):
        if self.pending is not opportunity:
            return False
        self.pending = None
        if replied:
            self.used += 1
        return True
