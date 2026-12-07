"""Perceive actual route encounters without exposing plans or hidden destinations."""
from dataclasses import replace
from fractions import Fraction
from math import ceil

from house_routes import node_id, node_label
from night_journeys import FrozenJourney, JourneyJournal
from night_time import format_night_time
from night_evidence import NightEvidence
from night_perceptions import SoundObserver
from ai_context import ObservationContext


def encounter_place(event):
    if event.place_node_id is not None:
        return ('area outside the house' if event.place_node_id == 'outside'
                else node_label(event.place_node_id))
    edge = frozenset(event.place_edge)
    if edge == frozenset(('outside', 'cellar')):
        return 'outside steps to the Cellar'
    if edge == frozenset(('outside', 'entrance_hall')):
        return 'front entrance'
    if edge == frozenset(('entrance_hall', 'upstairs_landing')):
        return 'stairs between the Entrance hall and Upstairs landing'
    return 'passage between the ' + ' and '.join(node_label(node) for node in event.place_edge)


class NightRoutePerceptions(NightEvidence):
    def travelling_sound_observers(self, minute, exclude_bodies=()):
        journal = getattr(self, 'night_journeys', None)
        if journal is None:
            return ()
        levels = {'outside': 0, 'entrance_hall': 0, 'basement': 0, 'cellar': 0,
                  'upstairs_landing': 1, 'kitchen': 1, 'library': 1,
                  'attic_stairs': 1, 'attic': 2}
        living = {body.body_id for body in self.body_states() if body.alive}
        observers = {}
        for trip in journal.active_at(minute):
            if (trip.body_id not in living or trip.body_id in exclude_bodies
                    or self.identity_state.mind_for_body(trip.body_id) != trip.mind_id):
                continue
            offset = ((Fraction(minute) - trip.depart_minute) * (len(trip.route) - 1)
                      / (trip.arrival_minute - trip.depart_minute))
            index = min(int(offset), len(trip.route) - 1)
            first = trip.route[index]
            if offset == index:
                if first == 'outside':
                    continue
                place, level = node_label(first), Fraction(levels[first])
            else:
                second = trip.route[index + 1]
                # Exterior steps are outside the house-wide indoor scream audience.
                if 'outside' in (first, second):
                    continue
                place = 'passage between the ' + ' and '.join((node_label(first), node_label(second)))
                level = levels[first] + (levels[second] - levels[first]) * (offset - index)
            observers[trip.body_id] = SoundObserver(trip.body_id, trip.mind_id, place, True, level)
        return tuple(observers.values())

    def initialize_route_journal(self):
        self.night_journeys = JourneyJournal()
        self._route_recall_boundaries = {}
        self._route_threshold_receipts = set()

    def seal_route_decision_boundary(self):
        journal = getattr(self, 'night_journeys', None)
        if journal is not None:
            journal.seal_decision_boundary(self._night_world_minute)

    def register_route_journey(self, journey_id, body, origin, destination, depart_minute, arrival_minute):
        journal = getattr(self, 'night_journeys', None)
        if journal is None:
            self.initialize_route_journal()
            journal = self.night_journeys
        previous = next((trip for trip in journal.journeys if trip.journey_id == journey_id), None)
        if previous is not None:
            # Retried receipts retain the identity captured at actual departure.
            return journal.register(replace(previous, night=self.round_number, body_id=body,
                origin_id=node_id(origin), destination_id=node_id(destination),
                depart_minute=depart_minute, arrival_minute=arrival_minute))
        trip = journal.register(FrozenJourney(journey_id, self.round_number, body,
            self.identity_state.mind_for_body(body), self.perceived_name(body), node_id(origin),
            node_id(destination), depart_minute, arrival_minute))
        if trip.origin_id == 'outside':
            self.notice_route_threshold(trip, trip.depart_minute)
        return trip

    def notice_route_threshold(self, trip, minute):
        receipt = trip.journey_id + ':outside-threshold'
        if receipt in self._route_threshold_receipts:
            return
        self._route_threshold_receipts.add(receipt)
        outside_index = trip.route.index('outside')
        time = format_night_time(int(minute))
        text = (f'At {time}, you saw {trip.appearance_name} go down the outside steps into the Cellar.'
                if trip.route[outside_index + 1] == 'cellar' else
                f'At {time}, you saw {trip.appearance_name} enter the house through the front door.')
        waiting = tuple((body, mind, self.perceived_name(body))
                        for body, mind, _ in self.night_people(None) if body != trip.body_id)
        for observer, mind, _ in waiting:
            if minute >= self._route_recall_boundaries.get(mind, Fraction(0)):
                self.remember_night_record(mind, receipt, text, 'eyewitness', body_id=observer,
                    display_detail=True, minute=minute, observation_context=ObservationContext(
                        'night', tuple(name for body, _, name in waiting if body != observer)))
                self._night_known_names.setdefault(mind, {})[trip.body_id] = trip.appearance_name
                self.observe_night_blood(observer, trip.body_id, int(minute),
                    observer_mind=mind, subject_name=trip.appearance_name)
                novelty = getattr(self, 'night_reaction_origins', None)
                origins = novelty.encounter(mind, (trip.appearance_name,), ()) if novelty is not None else ()
                self.notice_night_event(observer, receipt, int(minute), text,
                    persist=False, react=bool(origins), origins=origins, reconsider=True)
            if minute >= self._route_recall_boundaries.get(trip.mind_id, Fraction(0)):
                seen_name = self.perceived_name(observer)
                own_text = f'At {time}, you saw {seen_name} outside the house.'
                self.remember_night_record(trip.mind_id, receipt + ':waiting:' + observer,
                    own_text, 'eyewitness', body_id=trip.body_id, display_detail=True,
                    observation_context=ObservationContext('night', tuple(name for _, _, name in waiting)))
                self._night_known_names.setdefault(trip.mind_id, {})[observer] = seen_name
                self.observe_night_blood(trip.body_id, observer, int(minute),
                    observer_mind=trip.mind_id, subject_name=seen_name)

    def mark_route_recall_boundary(self):
        if getattr(self, 'night_journeys', None) is None:
            return
        for mind in self.mind_data:
            if mind != self.player_owner_id:
                self._route_recall_boundaries[mind] = Fraction(self._night_world_minute)

    def next_wait_route_boundary(self, until):
        """Find a visible outside crossing without consuming journal observations.

        A waiting player is stationary, so their new route perceptions come from
        guests crossing the outside threshold, not remote indoor intersections.
        """
        if (self.active_night_wait() is None or self._night_player_in_transit
                or self.night_arrivals.committed_room is not None):
            return None
        journal = getattr(self, 'night_journeys', None)
        if journal is None:
            return None
        player = self.body_id(self.player_name)
        if not any(body == player for body, _, _ in self.night_people(None)):
            return None
        boundaries = []
        for trip in journal.journeys:
            if trip.origin_id == 'outside' or 'outside' not in trip.route[:-1]:
                continue
            if trip.journey_id + ':outside-threshold' in self._route_threshold_receipts:
                continue
            body = next((body for body in self.body_states() if body.body_id == trip.body_id), None)
            if (body is None or not body.alive
                    or self.identity_state.mind_for_body(trip.body_id) != trip.mind_id):
                continue
            index = trip.route.index('outside')
            minute = trip.depart_minute + (trip.arrival_minute - trip.depart_minute) * index / (len(trip.route) - 1)
            boundary = ceil(minute)
            if (self._night_world_minute <= boundary <= until and trip in journal.active_at(minute)):
                boundaries.append(boundary)
        return min(boundaries) if boundaries else None

    def publish_route_observations(self, until, *, inclusive=True):
        journal = getattr(self, 'night_journeys', None)
        if journal is None:
            return
        # Capture endings at the actual world instant, never at a future projected end.
        now = Fraction(self._night_world_minute)
        states = {body.body_id: body for body in self.body_states()}
        for journey in journal.journeys:
            body = states.get(journey.body_id)
            if (body is None or not body.alive
                    or self.identity_state.mind_for_body(journey.body_id) != journey.mind_id):
                journal.cancel(journey.journey_id, now)
        updates = [(event.minute, event.receipt_id, event)
                   for event in journal.project(until, inclusive=inclusive)]
        for trip in journal.journeys:
            if trip.origin_id == 'outside' or 'outside' not in trip.route[:-1]:
                continue
            index = trip.route.index('outside')
            minute = trip.depart_minute + (trip.arrival_minute - trip.depart_minute) * index / (len(trip.route) - 1)
            receipt = trip.journey_id + ':outside-threshold'
            if (receipt not in self._route_threshold_receipts
                    and (minute < until or inclusive and minute == until)
                    and trip in journal.active_at(minute)):
                updates.append((minute, receipt, trip))
        # The scheduler calls this before changing occupancy at the next boundary.
        # Waiting observers therefore belong to the physical interval being replayed.
        for minute, _, event in sorted(updates, key=lambda update: (update[0], update[1])):
            if isinstance(event, FrozenJourney):
                self.notice_route_threshold(event, minute)
                continue
            if event.minute < self._route_recall_boundaries.get(event.observer_mind_id, Fraction(0)):
                continue
            minute = int(event.minute)
            text = (f'At {format_night_time(minute)}, in the {encounter_place(event)}, '
                    f'you saw {event.other_appearance_name} moving from '
                    f'{node_label(event.visible_origin_id)} towards {node_label(event.visible_destination_id)}.')
            self.remember_night_record(event.observer_mind_id, event.receipt_id, text, 'eyewitness',
                                       body_id=event.observer_body_id, display_detail=True, minute=event.minute)
            self._night_known_names.setdefault(event.observer_mind_id, {})[
                event.other_body_id] = event.other_appearance_name
            self.observe_night_blood(event.observer_body_id, event.other_body_id, minute,
                observer_mind=event.observer_mind_id, subject_name=event.other_appearance_name)
            current_body = self.identity_state.body_for_mind(event.observer_mind_id)
            if current_body == event.observer_body_id:
                novelty = getattr(self, 'night_reaction_origins', None)
                origins = (novelty.encounter(event.observer_mind_id, (event.other_appearance_name,), ())
                           if novelty is not None else ())
                self.notice_night_event(current_body, event.receipt_id + ':reaction', minute, text,
                    persist=False, react=bool(origins), origins=origins, reconsider=True)
            self.trace.record('route_encounter_observed', {'receipt_id': event.receipt_id,
                'observer_body_id': event.observer_body_id, 'observer_mind_id': event.observer_mind_id,
                'other_body_id': event.other_body_id, 'minute': float(event.minute),
                'place': encounter_place(event)})
