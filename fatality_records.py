"""Immutable fatal-event facts, independent of appearances and later discoveries."""

from dataclasses import dataclass

from game_rules import DeathCause
from night_time import validate_night_minute


@dataclass(frozen=True)
class FatalityRecord:
    attempt_id: str
    body_id: str
    name: str
    day: int
    phase: str
    minute: int | None
    cause: DeathCause
    room_id: str | None = None
    source_id: str | None = None

    def __post_init__(self):
        if any(not isinstance(value, str) or not value
               for value in (self.attempt_id, self.body_id, self.name, self.phase)):
            raise ValueError("A fatality requires its attempt, body, captured name and phase")
        if type(self.day) is not int or self.day < 1 or not isinstance(self.cause, DeathCause):
            raise ValueError("A fatality requires a valid day and cause")
        if self.minute is not None:
            validate_night_minute(self.minute)
            if self.phase != "action":
                raise ValueError("A night timestamp belongs only to an action-phase fatality")
        for value in (self.room_id, self.source_id):
            if value is not None and (not isinstance(value, str) or not value):
                raise ValueError("A fatality location or source must be nonempty when known")


class FatalityLedger:
    def __init__(self):
        self._records = {}
        self._published = set()

    @property
    def records(self):
        return tuple(self._records.values())

    @property
    def published(self):
        return frozenset(self._published)

    def record(self, record):
        if not isinstance(record, FatalityRecord):
            raise TypeError("A fatality ledger requires immutable event records")
        previous = self._records.get(record.attempt_id)
        if previous is not None:
            if previous != record:
                raise ValueError("A fatal attempt cannot be rewritten")
            return False
        self._records[record.attempt_id] = record
        return True

    def pending_morning(self, day):
        return tuple(record for record in self.records
                     if record.day == day and record.phase == "action" and record.minute is not None
                     and record.attempt_id not in self._published)

    def mark_published(self, attempt_id):
        if attempt_id not in self._records:
            raise ValueError("Only a recorded fatality can be published")
        self._published.add(attempt_id)
