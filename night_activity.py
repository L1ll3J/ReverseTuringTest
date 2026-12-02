"""Bounded night reaction work, physical transits and attributed personal reports.

The caller owns occupancy and supplies actual observations and live, copresent
report recipients. This state never infers facts from another person's report.
All mutation belongs to the authoritative game thread, not AI worker threads.
"""

from dataclasses import dataclass
from night_time import format_night_time, validate_night_minute

from ai_context import MemoryRecord
from night_decisions import NIGHT_DESTINATIONS, NightPlan, validate_rooms


def _identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Night activity requires nonempty identifiers and text")


def _minute(value):
    validate_night_minute(value)


def _room(value, *, source=False):
    if source and value is None:
        return
    if not isinstance(value, str) or value not in NIGHT_DESTINATIONS:
        raise ValueError("Night movement requires a known room or Outside")


@dataclass(frozen=True)
class NightFact:
    event_id: str
    minute: int
    account: str

    def __post_init__(self):
        _identifier(self.event_id)
        _minute(self.minute)
        _identifier(self.account)


@dataclass(frozen=True)
class NightTrigger:
    event_id: str
    minute: int
    text: str
    must_leave: bool = False

    def __post_init__(self):
        _identifier(self.event_id)
        _minute(self.minute)
        _identifier(self.text)
        if type(self.must_leave) is not bool:
            raise ValueError("A reaction trigger requires an explicit departure flag")


@dataclass(frozen=True)
class ReactionTicket:
    ticket_id: str
    body_id: str
    mind_id: str
    triggers: tuple[NightTrigger, ...]
    facts: tuple[NightFact, ...]

    def __post_init__(self):
        for value in (self.ticket_id, self.body_id, self.mind_id):
            _identifier(value)
        object.__setattr__(self, "triggers", tuple(self.triggers))
        object.__setattr__(self, "facts", tuple(self.facts))
        if not self.triggers or any(not isinstance(trigger, NightTrigger) for trigger in self.triggers):
            raise ValueError("A reaction ticket requires typed triggers")
        if any(not isinstance(fact, NightFact) for fact in self.facts):
            raise ValueError("A reaction ticket requires typed personal facts")
        triggers = {trigger.event_id: trigger for trigger in self.triggers}
        if len(triggers) != len(self.triggers) or len({fact.event_id for fact in self.facts}) != len(self.facts):
            raise ValueError("Reaction ticket event IDs must be unique")
        if any(fact.event_id not in triggers or fact.minute != triggers[fact.event_id].minute for fact in self.facts):
            raise ValueError("Ticket facts must match their observation triggers")

    @property
    def must_leave(self):
        return any(trigger.must_leave for trigger in self.triggers)


@dataclass(frozen=True)
class NightTransit:
    event_id: str
    body_id: str
    mind_id: str
    source_room: str | None
    destination: str
    depart_minute: int
    arrival_minute: int

    def __post_init__(self):
        for value in (self.event_id, self.body_id, self.mind_id):
            _identifier(value)
        _room(self.source_room, source=True)
        _room(self.destination)
        _minute(self.depart_minute)
        _minute(self.arrival_minute)
        if ((self.source_room or "Outside") == self.destination
                or self.arrival_minute <= self.depart_minute):
            raise ValueError("Transit requires a different destination and positive travel time")


@dataclass(frozen=True)
class NightDelivery:
    event_id: str
    body_id: str
    mind_id: str
    source_mind_id: str
    memory: MemoryRecord

    def __post_init__(self):
        for value in (self.event_id, self.body_id, self.mind_id, self.source_mind_id):
            _identifier(value)
        if (not isinstance(self.memory, MemoryRecord) or self.memory.kind != "experience"
                or self.memory.source != "hearsay" or self.mind_id == self.source_mind_id):
            raise ValueError("A report delivery requires attributed hearsay for another mind")


class NightActivity:
    """One night's receipts and bounded reactions, independently of room occupancy.

    Call queue_move before acknowledge for a new decision. Identical move retries
    replay their original transit after acknowledgment or arrival. cancel removes
    a mind's outstanding work but preserves historical deduplication receipts.
    """

    def __init__(self, night, max_moves=2, travel_minutes=2, departure_minutes=0):
        for name, value, minimum in (("night", night, 1), ("max_moves", max_moves, 0),
                                     ("travel_minutes", travel_minutes, 1),
                                     ("departure_minutes", departure_minutes, 0)):
            if type(value) is not int or value < minimum:
                raise ValueError(f"{name} must be an integer of at least {minimum}")
        self.night = night
        self.max_moves = max_moves
        self.travel_minutes = travel_minutes
        self.departure_minutes = departure_minutes
        self._departed = set()
        self._observed = {}
        self._facts = {}
        self._pending = {}
        self._bodies = {}
        self._tickets = {}
        self._issued = {}
        self._sequence = 0
        self._move_receipts = {}
        self._moves = {}
        self._emergencies = set()
        self._transits = {}
        self._arrived = {}
        self._cancelled_transits = set()
        self._sharing = {}
        self._delivered = set()

    def _event_id(self, kind):
        self._sequence += 1
        return f"night:{self.night}:{kind}:{self._sequence}"

    def observe(self, body_id, mind_id, trigger, *, fact=None):
        """Remember one actual event once per mind; changed receipt payloads fail."""
        _identifier(body_id)
        _identifier(mind_id)
        if not isinstance(trigger, NightTrigger):
            raise ValueError("Observation requires a typed trigger")
        if fact is not None and (not isinstance(fact, NightFact) or fact.event_id != trigger.event_id
                                 or fact.minute != trigger.minute):
            raise ValueError("A personal fact must match its actual observation")
        key = mind_id, trigger.event_id
        payload = body_id, trigger, fact
        if key in self._observed:
            if self._observed[key] != payload:
                raise ValueError("This observation receipt already has a different payload")
            return False
        self._observed[key] = payload
        self._pending.setdefault(mind_id, {})[trigger.event_id] = trigger
        self._bodies[mind_id] = body_id
        self._tickets.pop(mind_id, None)
        if fact is not None:
            self._facts.setdefault(mind_id, {})[fact.event_id] = fact
        return True

    def has_observations(self, mind_id):
        """Whether this mind has perceived a reactive event during this night."""
        _identifier(mind_id)
        return any(observer == mind_id for observer, _ in self._observed)

    def pending_tickets(self):
        result = []
        for mind_id, pending in self._pending.items():
            if not pending:
                continue
            if mind_id not in self._tickets:
                triggers = tuple(sorted(pending.values(), key=lambda trigger: (trigger.minute, trigger.event_id)))
                facts = self._facts.get(mind_id, {})
                ticket = ReactionTicket(self._event_id("reaction"), self._bodies[mind_id], mind_id,
                                        triggers, tuple(facts[t.event_id] for t in triggers if t.event_id in facts))
                self._tickets[mind_id] = ticket
                self._issued[ticket.ticket_id] = ticket
            result.append(self._tickets[mind_id])
        return tuple(result)

    def _validate_ticket(self, ticket):
        if not isinstance(ticket, ReactionTicket) or self._issued.get(ticket.ticket_id) != ticket:
            raise ValueError("The reaction ticket was not issued by this activity")

    def acknowledge(self, ticket):
        self._validate_ticket(ticket)
        pending = self._pending.get(ticket.mind_id, {})
        changed = False
        for trigger in ticket.triggers:
            if trigger.event_id in pending:
                del pending[trigger.event_id]
                changed = True
        if changed:
            self._tickets.pop(ticket.mind_id, None)

    def cancel(self, mind_id):
        _identifier(mind_id)
        self._pending.pop(mind_id, None)
        self._tickets.pop(mind_id, None)
        self._sharing.pop(mind_id, None)
        for event_id, transit in tuple(self._transits.items()):
            if transit.mind_id == mind_id:
                self._cancelled_transits.add(event_id)
                del self._transits[event_id]

    def forget_observations(self):
        """Forget recalled causes and unsaid accounts while physical travel continues."""
        self._observed.clear()
        self._facts.clear()
        self._pending.clear()
        self._tickets.clear()
        self._sharing.clear()

    def moves_used(self, mind_id) -> int:
        """Count departures already committed, including an extra emergency escape."""
        _identifier(mind_id)
        return self._moves.get(mind_id, 0) + int(mind_id in self._emergencies)

    def can_depart(self, mind_id, *, must_leave=False) -> bool:
        """Check movement eligibility; at the cap only Outside may be selected.

        This query does not infer occupancy, current hazards or valid destinations.
        It reports budget eligibility for the caller's actual situation.
        """
        _identifier(mind_id)
        if type(must_leave) is not bool:
            raise ValueError("Departure eligibility requires an explicit departure flag")
        if any(transit.mind_id == mind_id for transit in self._transits.values()):
            return False
        return (self.moves_used(mind_id) < self.max_moves
                or (must_leave and mind_id not in self._emergencies))

    def queue_move(self, ticket, source_room, destination, minute, *, share=False):
        self._validate_ticket(ticket)
        _room(source_room, source=True)
        _room(destination)
        _minute(minute)
        if type(share) is not bool:
            raise ValueError("Movement sharing requires an explicit boolean")
        request = ticket, source_room, destination, minute, share
        previous = self._move_receipts.get(ticket.ticket_id)
        if previous is not None:
            if previous[0] != request:
                raise ValueError("This movement receipt already has a different payload")
            return previous[1]
        pending = self._pending.get(ticket.mind_id, {})
        if (not all(trigger.event_id in pending for trigger in ticket.triggers)
                or self._bodies.get(ticket.mind_id) != ticket.body_id):
            raise ValueError("The movement ticket is no longer pending for this body")
        if any(transit.mind_id == ticket.mind_id for transit in self._transits.values()):
            raise ValueError("This mind is already travelling")
        if minute < max(trigger.minute for trigger in ticket.triggers):
            raise ValueError("Movement cannot precede its observation")
        emergency = self.moves_used(ticket.mind_id) >= self.max_moves
        if emergency and (not ticket.must_leave or destination != "Outside"
                          or ticket.mind_id in self._emergencies):
            raise ValueError("This mind's movement allowance is exhausted")
        # Validate the entire transit before changing receipts, counts or sharing.
        transit = NightTransit(f"{ticket.ticket_id}:move", ticket.body_id, ticket.mind_id,
                               source_room, destination, minute + self.departure_minutes,
                               minute + self.departure_minutes + self.travel_minutes)
        if share:
            self.intend_share(ticket.mind_id, ticket.facts)
        self._transits[transit.event_id] = transit
        self._move_receipts[ticket.ticket_id] = request, transit
        if emergency:
            self._emergencies.add(ticket.mind_id)
        else:
            self._moves[ticket.mind_id] = self._moves.get(ticket.mind_id, 0) + 1
        return transit

    @property
    def transits(self):
        return tuple(sorted(self._transits.values(), key=lambda transit: (transit.arrival_minute, transit.event_id)))

    @property
    def departures(self):
        return tuple(transit for transit in self.transits if transit.event_id not in self._departed)

    @property
    def travelling(self):
        return tuple(transit for transit in self.transits if transit.event_id in self._departed)

    def depart(self, event_id):
        if event_id in self._departed or event_id in self._cancelled_transits:
            return None
        transit = self._transits.get(event_id)
        if transit is not None:
            self._departed.add(event_id)
        return transit

    def arrive(self, event_id):
        _identifier(event_id)
        if event_id in self._cancelled_transits:
            return None
        if event_id in self._arrived:
            return self._arrived[event_id]
        transit = self._transits.pop(event_id, None)
        if transit is not None:
            self._arrived[event_id] = transit
        return transit

    def intend_share(self, mind_id, facts):
        _identifier(mind_id)
        facts = tuple(facts)
        known = self._facts.get(mind_id, {})
        if any(not isinstance(fact, NightFact) or known.get(fact.event_id) != fact for fact in facts):
            raise ValueError("Only this mind's actual personal facts can be shared")
        sharing = self._sharing.setdefault(mind_id, {})
        for fact in facts:
            sharing[fact.event_id] = fact

    def deliver(self, mind_id, speaker_name, recipients, minute):
        """Deliver each intended fact once to actual recipients supplied by caller.

        No automatic relay: deliveries do not become recipients' personal facts.
        The speaker name is the appearance actually perceived at this encounter.
        """
        _identifier(mind_id)
        _identifier(speaker_name)
        _minute(minute)
        recipients = tuple(recipients)
        bodies, minds = set(), set()
        for recipient in recipients:
            if not isinstance(recipient, (tuple, list)) or len(recipient) != 2:
                raise ValueError("Report recipients require body and mind pairs")
            body_id, recipient_mind = recipient
            _identifier(body_id)
            _identifier(recipient_mind)
            if body_id in bodies or recipient_mind in minds:
                raise ValueError("Report recipients require unique bodies and minds")
            bodies.add(body_id)
            minds.add(recipient_mind)
        facts = tuple(self._sharing.get(mind_id, {}).values())
        if any(fact.minute > minute for fact in facts):
            raise ValueError("A report cannot precede its actual observation")
        result = []
        for body_id, recipient_mind in recipients:
            if recipient_mind == mind_id:
                continue
            for fact in facts:
                key = recipient_mind, fact.event_id
                if key in self._delivered or key in self._observed:
                    continue
                time = format_night_time(minute)
                memory = MemoryRecord(self.night, "experience",
                                      f'At {time}, {speaker_name} told you: "{fact.account}"', "hearsay")
                delivery = NightDelivery(self._event_id("report"), body_id, recipient_mind, mind_id, memory)
                self._delivered.add(key)
                result.append(delivery)
        return tuple(result)


def allocate_plans(body_ids, rooms, reservations, plans, *, order=None):
    """Honor bookings first, then preferences and stable fallback, capacity two.

    The caller chooses allocation order, independently of private model context.
    Missing plans use the supplied room order. Invalid supplied plans fail.
    """
    if isinstance(body_ids, str):
        raise ValueError("Allocation requires a sequence of body identifiers")
    bodies = tuple(body_ids)
    for body_id in bodies:
        _identifier(body_id)
    if len(set(bodies)) != len(bodies):
        raise ValueError("Allocation requires unique bodies")
    rooms = validate_rooms(rooms)
    if len(bodies) > 2 * len(rooms):
        raise ValueError("Allocation exceeds house capacity")
    reservations, plans = dict(reservations), dict(plans)
    if set(reservations) - set(bodies) or set(plans) - set(bodies):
        raise ValueError("Bookings and plans must identify supplied bodies")
    if any(room not in rooms for room in reservations.values()):
        raise ValueError("Bookings must identify available rooms")
    if any(not isinstance(plan, NightPlan) or set(plan.room_order) - set(rooms) for plan in plans.values()):
        raise ValueError("Plans must rank available rooms")
    allocation_order = bodies if order is None else tuple(order)
    if len(allocation_order) != len(bodies) or set(allocation_order) != set(bodies):
        raise ValueError("Allocation order must include each body exactly once")
    counts = {room: sum(value == room for value in reservations.values()) for room in rooms}
    if any(count > 2 for count in counts.values()):
        raise ValueError("Bookings exceed room capacity")
    assigned = dict(reservations)
    for body_id in allocation_order:
        if body_id in assigned:
            continue
        preferences = plans[body_id].room_order if body_id in plans else ()
        room = next(room for room in dict.fromkeys((*preferences, *rooms)) if counts[room] < 2)
        assigned[body_id] = room
        counts[room] += 1
    return {body_id: assigned[body_id] for body_id in bodies}
