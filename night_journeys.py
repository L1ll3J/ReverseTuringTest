"""Exact journey geometry and identity-frozen, replay-safe movement encounters.

A journey's edges divide its elapsed time equally. Visibility exists within a
shared passage, or at a shared node at the same instant. It never implies sight
through a junction into a different passage. Callers own text and persistence.
"""

from dataclasses import dataclass, field
from fractions import Fraction
from hashlib import sha256
import json

from house_routes import canonical_route


def _identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Journeys require nonempty identity and receipt identifiers")


def _minute(value):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)) or not 0 <= value < 48 * 60:
        raise ValueError("Journey times require exact minutes within two consecutive days")
    return Fraction(value)


@dataclass(frozen=True)
class FrozenJourney:
    journey_id: str
    night: int
    body_id: str
    mind_id: str
    appearance_name: str
    origin_id: str
    destination_id: str
    depart_minute: Fraction
    arrival_minute: Fraction
    route: tuple[str, ...] = field(init=False)

    def __post_init__(self):
        for value in (self.journey_id, self.body_id, self.mind_id, self.appearance_name,
                      self.origin_id, self.destination_id):
            _identifier(value)
        if type(self.night) is not int or self.night < 1:
            raise ValueError("A journey requires a positive night")
        depart, arrival = _minute(self.depart_minute), _minute(self.arrival_minute)
        route = canonical_route(self.origin_id, self.destination_id)
        if len(route) < 2 or arrival <= depart:
            raise ValueError("A journey requires movement and positive elapsed time")
        object.__setattr__(self, "depart_minute", depart)
        object.__setattr__(self, "arrival_minute", arrival)
        object.__setattr__(self, "route", route)


@dataclass(frozen=True)
class Encounter:
    receipt_id: str
    observer_journey_id: str
    other_journey_id: str
    observer_body_id: str
    observer_mind_id: str
    other_body_id: str
    other_mind_id: str
    other_appearance_name: str
    minute: Fraction
    place_node_id: str | None
    place_edge: tuple[str, str] | None
    visible_origin_id: str
    visible_destination_id: str


def _segments(journey):
    duration = (journey.arrival_minute - journey.depart_minute) / (len(journey.route) - 1)
    return tuple((origin, destination, journey.depart_minute + index * duration,
                  journey.depart_minute + (index + 1) * duration)
                 for index, (origin, destination) in enumerate(zip(journey.route, journey.route[1:])))


def _nodes(journey):
    duration = (journey.arrival_minute - journey.depart_minute) / (len(journey.route) - 1)
    return {node: journey.depart_minute + index * duration for index, node in enumerate(journey.route)}


def _visible_direction(journey, minute):
    for index, (node, instant) in enumerate(_nodes(journey).items()):
        if minute == instant:
            return (journey.route[max(0, index - 1)],
                    journey.route[min(len(journey.route) - 1, index + 1)])
    for origin, destination, start, end in _segments(journey):
        if start < minute < end:
            return origin, destination
    raise ValueError("An encounter must occur during the other journey")


def _encounter(observer, other, minute, node, edge):
    pair = sorted((observer.journey_id, other.journey_id))
    payload = json.dumps([*pair, observer.journey_id], ensure_ascii=True, separators=(",", ":"))
    receipt = "journey-encounter:" + sha256(payload.encode("utf-8")).hexdigest()
    if edge is None:
        origin, destination = _visible_direction(other, minute)
    else:
        origin, destination = next((a, b) for a, b, start, end in _segments(other)
                                   if frozenset((a, b)) == frozenset(edge) and start <= minute <= end)
    return Encounter(receipt, observer.journey_id, other.journey_id,
                     observer.body_id, observer.mind_id, other.body_id, other.mind_id,
                     other.appearance_name, minute, node, edge, origin, destination)


def project_encounters(first, second, *, first_cancelled_at=None,
                       second_cancelled_at=None, until=None, after=None):
    """Return each observer's first visible contact, using only local geometry.

    Opposing travelers see each other while sharing a passage. In the same
    direction only the trailing traveler sees the leader, until their exact
    positions coincide. A mere common time interval on different branches does
    not grant sight. Cancellation excludes its instant and all later instants.
    """
    if not isinstance(first, FrozenJourney) or not isinstance(second, FrozenJourney):
        raise ValueError("Encounter projection requires frozen journeys")
    limit = _minute(until) if until is not None else max(first.arrival_minute, second.arrival_minute)
    boundary = _minute(after) if after is not None else None
    cancellations = tuple(_minute(value) if value is not None else None
                          for value in (first_cancelled_at, second_cancelled_at))
    if (first.night != second.night or first.body_id == second.body_id
            or first.mind_id == second.mind_id):
        return ()
    if first.journey_id == second.journey_id:
        raise ValueError("Different journeys require different receipt identifiers")
    candidates = []

    def add(observer, other, minute, node=None, edge=None):
        if minute > limit or any(cutoff is not None and minute >= cutoff for cutoff in cancellations):
            return
        # A later decision cannot revisit an instantaneous position already
        # presented. A shared passage can remain visible beyond that boundary.
        if boundary is not None and (minute < boundary or minute == boundary and edge is None):
            return
        candidates.append(_encounter(observer, other, minute, node, edge))

    first_nodes, second_nodes = _nodes(first), _nodes(second)
    for node in first_nodes.keys() & second_nodes.keys():
        if first_nodes[node] == second_nodes[node]:
            add(first, second, first_nodes[node], node=node)
            add(second, first, first_nodes[node], node=node)
    for a, b, start_a, end_a in _segments(first):
        for c, d, start_b, end_b in _segments(second):
            if frozenset((a, b)) != frozenset((c, d)):
                continue
            low = max(start_a, start_b) if boundary is None else max(start_a, start_b, boundary)
            high = min(end_a, end_b)
            if low > high:
                continue
            edge = tuple(sorted((a, b)))
            # A zero-duration overlap grants sight only at an identical point.
            if low == high:
                continue  # Equal endpoint positions were handled as shared nodes.
            if a != c:
                add(first, second, low, edge=edge)
                add(second, first, low, edge=edge)
                continue
            position_a = (low - start_a) / (end_a - start_a)
            position_b = (low - start_b) / (end_b - start_b)
            if position_a <= position_b:
                add(first, second, low, edge=edge)
            if position_b <= position_a:
                add(second, first, low, edge=edge)
            slope = 1 / (end_a - start_a) - 1 / (end_b - start_b)
            if slope:
                crossing = low + (position_b - position_a) / slope
                if low < crossing < high:
                    add(first, second, crossing, edge=edge)
                    add(second, first, crossing, edge=edge)
    # Shared nodes win ties over passage visibility, because they locate contact
    # exactly. Receipt identity is stable even when only one observer sees first.
    candidates.sort(key=lambda event: (event.minute, event.place_node_id is None,
                                       event.observer_journey_id, event.receipt_id))
    first_contacts = {}
    for event in candidates:
        first_contacts.setdefault(event.observer_journey_id, event)
    return tuple(first_contacts.values())


class JourneyJournal:
    """Frozen journey receipts, cancellation cutoffs and encounter delivery state."""

    def __init__(self):
        self._journeys = {}
        self._cancelled = {}
        self._emitted = set()
        self._decision_epoch = 0
        self._decision_boundary = None
        self._journey_epochs = {}

    def seal_decision_boundary(self, minute):
        """Order the next decision after the physical scene already presented.

        This is a causal boundary, not elapsed time. Journeys started within
        one uninterrupted world batch may still meet at the same instant.
        """
        minute = _minute(minute)
        if self._decision_boundary is not None and minute < self._decision_boundary:
            raise ValueError("A presented journey boundary cannot move backwards")
        self._decision_epoch += 1
        self._decision_boundary = minute

    @property
    def journeys(self):
        return tuple(self._journeys.values())

    def get(self, journey_id):
        return self._journeys[journey_id]

    def register(self, journey):
        if not isinstance(journey, FrozenJourney):
            raise ValueError("A journal requires frozen journeys")
        existing = self._journeys.get(journey.journey_id)
        if existing is not None:
            if existing != journey:
                raise ValueError("That journey receipt already identifies different movement")
            return existing
        self._journeys[journey.journey_id] = journey
        self._journey_epochs[journey.journey_id] = self._decision_epoch, self._decision_boundary
        return journey

    def cancel(self, journey_id, minute):
        """End visibility at an instant, including before a planned departure.

        Earlier repeated cutoffs may shorten a still-pending trip; later retries
        cannot revive it. Already delivered observations belong to the caller's
        event history, so callers must cancel before projecting future instants.
        """
        self.get(journey_id)
        minute = _minute(minute)
        self._cancelled[journey_id] = min(minute, self._cancelled.get(journey_id, minute))
        return self._cancelled[journey_id]

    def active_at(self, minute):
        minute = _minute(minute)
        return tuple(journey for journey in self._journeys.values()
                     if journey.depart_minute <= minute <= journey.arrival_minute
                     and (journey.journey_id not in self._cancelled
                          or minute < self._cancelled[journey.journey_id]))

    def project(self, until, *, inclusive=True):
        """Return only new encounters through an exact causal time boundary."""
        until = _minute(until)
        if type(inclusive) is not bool:
            raise ValueError("A projection boundary requires an explicit inclusive flag")
        journeys = tuple(self._journeys.values())
        pending = []
        for index, first in enumerate(journeys):
            for second in journeys[index + 1:]:
                first_epoch = self._journey_epochs[first.journey_id]
                second_epoch = self._journey_epochs[second.journey_id]
                boundary = (max(first_epoch, second_epoch)[1]
                            if first_epoch[0] != second_epoch[0] else None)
                pending.extend(project_encounters(
                    first, second, until=until,
                    first_cancelled_at=self._cancelled.get(first.journey_id),
                    second_cancelled_at=self._cancelled.get(second.journey_id), after=boundary))
        pending.sort(key=lambda event: (event.minute, event.receipt_id))
        fresh = tuple(event for event in pending if event.receipt_id not in self._emitted
                      and (inclusive or event.minute < until))
        self._emitted.update(event.receipt_id for event in fresh)
        return fresh
