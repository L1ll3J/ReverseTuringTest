"""Pure audible facts projected from frozen event-time room and identity snapshots."""

from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from ai_context import MemoryRecord


class SoundKind(str, Enum):
    EXPLOSION = "explosion"
    STRUGGLE = "struggle"
    CRY = "cry"
    CHIME = "chime"
    THUNDER = "thunder"


class SoundDirection(str, Enum):
    NEARBY = "nearby"
    ABOVE = "above"
    BELOW = "below"
    SAME_FLOOR = "same_floor"


# Rooms share an acoustic floor without privileged vertical room pairings.
# Different sound kinds cross different numbers of floors. A None reach covers
# every house room. Relative direction deliberately cannot pinpoint a remote room.
_FLOORS = {"Attic": 2, "Kitchen": 1, "Library": 1, "Basement": 0, "Cellar": 0}
_FLOOR_REACH = {SoundKind.STRUGGLE: 0, SoundKind.CRY: 1, SoundKind.EXPLOSION: None, SoundKind.CHIME: 1, SoundKind.THUNDER: None}


def _identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Sound snapshots require nonempty identifiers")


def _room(value):
    if not isinstance(value, str) or value not in _FLOORS:
        raise ValueError("A sound snapshot requires a known house room")


def _minute(value):
    if type(value) is not int or not 0 <= value < 24 * 60:
        raise ValueError("A sound requires a minute within the day")


@dataclass(frozen=True)
class SoundEvent:
    event_id: str
    night: int
    room: str
    minute: int
    kind: SoundKind

    def __post_init__(self):
        _identifier(self.event_id)
        _room(self.room)
        _minute(self.minute)
        if type(self.night) is not int or self.night < 1:
            raise ValueError("A sound requires a positive night")
        if not isinstance(self.kind, SoundKind):
            raise ValueError("A sound requires a typed sound kind")

    @property
    def time(self) -> str:
        return f"{self.minute // 60:02d}:{self.minute % 60:02d}"


@dataclass(frozen=True)
class SoundObserver:
    body_id: str
    mind_id: str
    room: str
    alive: bool

    def __post_init__(self):
        _identifier(self.body_id)
        _identifier(self.mind_id)
        _room(self.room)
        if type(self.alive) is not bool:
            raise ValueError("A sound observer requires an explicit living status")


@dataclass(frozen=True)
class SoundObservation:
    event_id: str
    recipient_body_id: str
    recipient_mind_id: str
    minute: int
    direction: SoundDirection
    memory: MemoryRecord

    @property
    def receipt_key(self) -> tuple[int, str, str, str]:
        """Persistence can deduplicate without putting private IDs into memory."""
        return (self.memory.round_number, self.event_id,
                self.recipient_body_id, self.recipient_mind_id)


def project_sound(event: SoundEvent, observers: Iterable[SoundObserver]) -> tuple[SoundObservation, ...]:
    """Project one actual sound; never infer a sound, death, or a visible culprit.

    Supply only occupants present at the event's instant, with their then-current
    minds and living status. Dead supplied bodies are excluded. Output follows
    observer order, and repeated identical snapshots produce identical receipts.
    No memory is persisted here; the caller owns receipt deduplication.
    """
    if not isinstance(event, SoundEvent):
        raise ValueError("Projection requires a typed sound event")
    observers = tuple(observers)
    if any(not isinstance(observer, SoundObserver) for observer in observers):
        raise ValueError("Projection requires typed observer snapshots")
    if (len({observer.body_id for observer in observers}) != len(observers)
            or len({observer.mind_id for observer in observers}) != len(observers)):
        raise ValueError("Observers must have unique bodies and minds")
    results = []
    descriptions = {SoundKind.EXPLOSION: "a loud explosion",
                    SoundKind.STRUGGLE: "sounds of a physical struggle",
                    SoundKind.CRY: "a cry of distress",
                    SoundKind.CHIME: "a tin-can chime", SoundKind.THUNDER: "a roll of thunder outside"}
    origins = {SoundDirection.NEARBY: "nearby",
               SoundDirection.ABOVE: "from somewhere above you",
               SoundDirection.BELOW: "from somewhere below you",
               SoundDirection.SAME_FLOOR: "from somewhere else on the same floor"}
    for observer in observers:
        if not observer.alive:
            continue
        difference = _FLOORS[event.room] - _FLOORS[observer.room]
        reach = _FLOOR_REACH[event.kind]
        if reach is not None and abs(difference) > reach:
            continue
        direction = (SoundDirection.NEARBY if event.room == observer.room else
                     SoundDirection.ABOVE if difference > 0 else
                     SoundDirection.BELOW if difference < 0 else SoundDirection.SAME_FLOOR)
        text = (f"At {event.time}, while in the {observer.room}, you heard {descriptions[event.kind]}."
                if event.kind == SoundKind.THUNDER else
                f"At {event.time}, while in the {observer.room}, you heard "
                f"{descriptions[event.kind]} {origins[direction]}.")
        results.append(SoundObservation(
            event.event_id, observer.body_id, observer.mind_id, event.minute, direction,
            MemoryRecord(event.night, "experience", text, "hearing")))
    return tuple(results)
