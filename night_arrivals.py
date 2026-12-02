"""Deterministic, body-based night arrival scheduling without UI or item effects."""

from dataclasses import dataclass
import random
from night_time import EVENING_START, NIGHT_DEADLINE, format_night_time, validate_night_minute


ARRIVAL_ROUTES = {
    "Attic": "headed upstairs towards the attic",
    "Kitchen": "went through the front door towards the kitchen",
    "Library": "went through the front door towards the library",
    "Basement": "went down the steps towards the basement",
    "Cellar": "went down the outside steps into the cellar",
}


def room_capacity(rooms, closed_rooms, guest_count):
    """Reopen only the oldest closures needed to hold at most two guests per room."""
    rooms = tuple(rooms)
    closed = tuple(dict.fromkeys(room for room in closed_rooms if room in rooms))
    if guest_count < 0 or guest_count > 2 * len(rooms):
        raise ValueError("Guest count exceeds house capacity")
    available = [room for room in rooms if room not in closed]
    needed = max(0, (guest_count + 1) // 2 - len(available))
    reopened = closed[:needed]
    return tuple(room for room in rooms if room in available or room in reopened), reopened


def assign_guest_rooms(body_ids, rooms, reservations=None, *, rng=None, first_night=False, plans=None):
    """Apply caller-resolved reservations before random, capacity-bounded placements."""
    if plans is not None:
        from night_activity import allocate_plans
        return allocate_plans(body_ids, rooms, reservations or {}, plans)
    rng = rng if rng is not None else random
    guests, rooms = tuple(body_ids), tuple(rooms)
    if len(set(guests)) != len(guests) or not rooms or len(guests) > 2 * len(rooms):
        raise ValueError("Guest placement requires unique guests and sufficient rooms")
    reservations = dict(reservations or {})
    if set(reservations) - set(guests) or set(reservations.values()) - set(rooms):
        raise ValueError("Reservations must identify supplied guests and available rooms")
    assigned = dict(reservations)
    counts = {room: sum(value == room for value in assigned.values()) for room in rooms}
    if any(count > 2 for count in counts.values()):
        raise ValueError("Reservations exceed room capacity")
    single_pair = first_night and len(rooms) >= len(guests) - 1
    for body_id in guests:
        if body_id in assigned:
            continue
        candidates = [room for room in rooms if counts[room] < 2]
        if single_pair and 2 in counts.values():
            candidates = [room for room in candidates if counts[room] == 0]
        room = rng.choice(candidates)
        assigned[body_id] = room
        counts[room] += 1
    return assigned


def flight_destination(rooms, closed_rooms, bookings, living_body_ids, fleeing_body_id,
                       excluded_rooms, *, rng=None):
    """Reserve flight space against present guests and every still-pending booking."""
    rng = rng if rng is not None else random
    rooms, closed = tuple(rooms), tuple(dict.fromkeys(closed_rooms))
    living, excluded = set(living_body_ids), set(excluded_rooms)
    counts = {room: sum(body in living and body != fleeing_body_id and destination == room
                        for body, destination in bookings.items()) for room in rooms}
    candidates = [room for room in rooms if room not in closed and room not in excluded and counts[room] < 2]
    if candidates:
        return rng.choice(candidates), ()
    reopened = next((room for room in closed if room in rooms and room not in excluded and counts[room] < 2), None)
    if reopened is None:
        raise ValueError("No safe room has space for this fleeing guest")
    return reopened, (reopened,)


@dataclass(frozen=True)
class Arrival:
    event_id: str
    body_id: str
    room: str
    minute: int
    route: str

    @property
    def time(self):
        return format_night_time(self.minute)


class NightArrivals:
    """One schedule with replay-safe waiting and a single irreversible room commitment."""

    def __init__(self, night, assignments, *, rng=None, initial_count=0,
                 start_minute=EVENING_START, gap_minutes=(30, 70),
                 player_start_minute=None, deadline_minute=NIGHT_DEADLINE):
        rng = rng if rng is not None else random
        if type(night) is not int or night < 1:
            raise ValueError("A night must be a positive integer")
        assignments = dict(assignments)
        if any(not body_id or room not in ARRIVAL_ROUTES for body_id, room in assignments.items()):
            raise ValueError("Arrivals require body identifiers and known rooms")
        if any(sum(value == room for value in assignments.values()) > 2 for room in ARRIVAL_ROUTES):
            raise ValueError("No room can receive more than two guests")
        order = list(assignments)
        rng.shuffle(order)
        if type(initial_count) is not int or not 0 <= initial_count <= min(3, len(order)):
            raise ValueError("The initial batch must contain between zero and three available guests")
        validate_night_minute(start_minute)
        validate_night_minute(deadline_minute)
        if deadline_minute <= start_minute:
            raise ValueError("The night deadline must follow arrivals")
        if (not isinstance(gap_minutes, tuple) or len(gap_minutes) != 2
                or any(type(value) is not int or value < 1 for value in gap_minutes)
                or gap_minutes[0] > gap_minutes[1]):
            raise ValueError("Arrival gaps require ordered positive minute bounds")
        if player_start_minute is not None:
            validate_night_minute(player_start_minute)
            if not start_minute <= player_start_minute < deadline_minute:
                raise ValueError("The player must arrive during the night")
        minute = start_minute
        if order and not initial_count:
            minute = player_start_minute if player_start_minute is not None else start_minute
            latest_first = deadline_minute - 1 - gap_minutes[0] * (len(order) - 1)
            grace_max = min(20, latest_first - minute)
            if grace_max < 10:
                raise ValueError("Arrival schedule has no room for the opening grace period")
            minute += rng.randint(10, grace_max)
        events = []
        for index, body_id in enumerate(order):
            if index:
                if player_start_minute is not None and index == initial_count:
                    minute = max(minute, player_start_minute)
                # Reserve the minimum gap for every remaining guest before sampling.
                latest_gap = deadline_minute - 1 - minute - gap_minutes[0] * (len(order) - index - 1)
                if latest_gap < gap_minutes[0]:
                    raise ValueError("Arrival schedule exceeds the night deadline")
                minute += rng.randint(gap_minutes[0], min(gap_minutes[1], latest_gap))
            if minute >= deadline_minute:
                raise ValueError("Arrival schedule exceeds the night deadline")
            room = assignments[body_id]
            events.append(Arrival(f"night:{night}:arrival:{index}", body_id, room, minute, ARRIVAL_ROUTES[room]))
        self.player_start_minute = (player_start_minute if player_start_minute is not None
                                    else (events[initial_count - 1].minute + 5 if initial_count else start_minute))
        if self.player_start_minute >= deadline_minute:
            raise ValueError("The player must arrive before the night deadline")
        self.start_minute = start_minute
        self.deadline_minute = deadline_minute
        self.night = night
        self.events = tuple(events)
        self.destinations = dict(assignments)
        self.initial_count = initial_count
        self.cursor = initial_count
        self.committed_room = None
        self._wait_receipts = {}
        self.exhausted_observed = False
        self._minute = self.player_start_minute
        self._clock = format_night_time(self._minute)

    @property
    def initial(self):
        return self.events[:self.initial_count]

    @property
    def arrived(self):
        return self.events[:self.cursor]

    @property
    def complete(self):
        return self.cursor == len(self.events)

    @property
    def clock(self):
        return self._clock

    @property
    def minute(self):
        return self._minute

    def set_clock(self, minute):
        """Synchronise the visible arrival clock with the authoritative night action clock."""
        validate_night_minute(minute)
        self._minute = minute
        self._clock = format_night_time(minute)

    def advance(self, request_id):
        if not isinstance(request_id, str) or not request_id:
            raise ValueError("Waiting requires a stable request identifier")
        if request_id in self._wait_receipts:
            return self._wait_receipts[request_id]
        event = None
        if self.committed_room is None and not self.complete:
            event = self.events[self.cursor]
            self.cursor += 1
            self.set_clock(event.minute)
        elif self.committed_room is None:
            self.exhausted_observed = True
        self._wait_receipts[request_id] = event
        return event

    def commit(self, room):
        if room not in ARRIVAL_ROUTES:
            raise ValueError("A room commitment requires a known room")
        if self.committed_room is not None:
            return self.committed_room == room
        self.committed_room = room
        return True

    def finish(self):
        if self.committed_room is None:
            raise ValueError("Enter a room before resolving unseen arrivals")
        remaining = self.events[self.cursor:]
        self.cursor = len(self.events)
        if remaining:
            self.set_clock(remaining[-1].minute)
        return remaining
