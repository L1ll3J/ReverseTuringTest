"""Immutable decisions and personally observed night situations, without actor IDs."""

from dataclasses import dataclass
from night_time import format_night_time, validate_night_minute
from xml.etree import ElementTree as ET


NIGHT_ROOMS = ("Attic", "Kitchen", "Library", "Basement", "Cellar")
NIGHT_DESTINATIONS = (*NIGHT_ROOMS, "Outside")


def validate_rooms(rooms, *, outside=False, allow_empty=False):
    if isinstance(rooms, str):
        raise ValueError("Room choices require a sequence of rooms")
    rooms = tuple(rooms)
    allowed = NIGHT_DESTINATIONS if outside else NIGHT_ROOMS
    if ((not rooms and not allow_empty)
            or any(not isinstance(room, str) or room not in allowed for room in rooms)
            or len(set(rooms)) != len(rooms)):
        raise ValueError("Room choices must be unique known destinations")
    return rooms


@dataclass(frozen=True)
class NightPlan:
    room_order: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "room_order", validate_rooms(self.room_order))


@dataclass(frozen=True)
class NightReaction:
    action: str
    room_order: tuple[str, ...]
    utterance: str | None
    addressee: str | None = None

    def __post_init__(self):
        if self.action not in ("stay", "leave"):
            raise ValueError("A night reaction requires a known action")
        rooms = validate_rooms(self.room_order, outside=True, allow_empty=True)
        object.__setattr__(self, "room_order", rooms)
        if (self.action == "stay" and rooms) or (self.action == "leave" and not rooms):
            raise ValueError("Only departure selects ranked destinations")
        if self.utterance is not None and (
                not isinstance(self.utterance, str) or not self.utterance.strip()
                or len(self.utterance) > 1200):
            raise ValueError("Speech requires nonempty spoken words of at most 1200 characters")
        if self.addressee is not None and (
                not isinstance(self.addressee, str) or not self.addressee.strip()
                or self.utterance is None):
            raise ValueError("An addressee requires spoken words and a perceived reference")


@dataclass(frozen=True)
class NightSituation:
    minute: int
    room: str | None
    destinations: tuple[str, ...]
    people_here: tuple[str, ...]
    trigger: str
    must_leave: bool = False

    def __post_init__(self):
        validate_night_minute(self.minute)
        if self.room is not None:
            validate_rooms((self.room,), outside=True)
        object.__setattr__(self, "destinations", validate_rooms(
            self.destinations, outside=True, allow_empty=True))
        if (self.room or "Outside") in self.destinations:
            raise ValueError("Leaving requires a different destination")
        if isinstance(self.people_here, str):
            raise ValueError("People present require a sequence of perceived names")
        object.__setattr__(self, "people_here", tuple(self.people_here))
        if any(not isinstance(name, str) or not name.strip() for name in self.people_here):
            raise ValueError("People present require perceived names")
        if not isinstance(self.trigger, str) or not self.trigger.strip():
            raise ValueError("A night situation requires a personally perceived trigger")
        if type(self.must_leave) is not bool or (self.must_leave and not self.destinations):
            raise ValueError("Mandatory departure requires a destination")

    @property
    def time(self):
        return format_night_time(self.minute)


def render_night_plan(available_rooms, reserved_room=None):
    rooms = validate_rooms(available_rooms)
    if reserved_room is not None and reserved_room not in rooms:
        raise ValueError("A booking must identify an available room")
    root = ET.Element("night_plan_context")
    available = ET.SubElement(root, "available_rooms")
    for room in rooms:
        ET.SubElement(available, "room").text = room
    if reserved_room is not None:
        ET.SubElement(root, "your_booking").text = reserved_room
    return ET.tostring(root, encoding="unicode")


def render_night_situation(situation: NightSituation):
    if not isinstance(situation, NightSituation):
        raise ValueError("A night reaction requires a typed situation")
    root = ET.Element("night_situation", {"time": situation.time,
                                        "must_leave": str(situation.must_leave).lower()})
    hours = ET.SubElement(root, "night_hours")
    ET.SubElement(hours, "current_time").text = situation.time
    ET.SubElement(hours, "usual_bedtime").text = "01:00"
    ET.SubElement(root, "your_location").text = situation.room or "Outside"
    people = ET.SubElement(root, "people_here")
    for name in situation.people_here:
        ET.SubElement(people, "person").text = name
    ET.SubElement(root, "your_observation").text = situation.trigger
    destinations = ET.SubElement(root, "available_destinations")
    for room in situation.destinations:
        ET.SubElement(destinations, "destination").text = room
    return ET.tostring(root, encoding="unicode")
