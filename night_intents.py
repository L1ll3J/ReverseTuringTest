"""A single deferred movement choice, without world or clock side effects."""
from dataclasses import dataclass


@dataclass(frozen=True)
class MovementIntent:
    destination: str
    stamp: tuple


class MovementIntentSlot:
    def __init__(self):
        self.pending = None

    def offer(self, destination, stamp):
        if self.pending is not None:
            return False
        self.pending = MovementIntent(destination, stamp)
        return True

    def cancel(self):
        self.pending = None

    def take(self, stamp):
        intent, self.pending = self.pending, None
        return intent if intent is not None and intent.stamp == stamp else None
