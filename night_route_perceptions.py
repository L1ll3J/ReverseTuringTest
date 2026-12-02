"""Perceive actual route encounters without exposing plans or hidden destinations."""
from fractions import Fraction

from house_routes import node_id, node_label
from night_journeys import FrozenJourney, JourneyJournal
from night_time import format_night_time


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


class NightRoutePerceptions:
    def initialize_route_journal(self):
        self.night_journeys = JourneyJournal()
        self._route_recall_boundaries = {}

    def register_route_journey(self, journey_id, body, origin, destination, depart_minute, arrival_minute):
        journal = getattr(self, 'night_journeys', None)
        if journal is None:
            self.initialize_route_journal()
            journal = self.night_journeys
        replay = any(trip.journey_id == journey_id for trip in journal.journeys)
        trip = journal.register(FrozenJourney(journey_id, self.round_number, body,
            self.identity_state.mind_for_body(body), self.perceived_name(body), node_id(origin),
            node_id(destination), depart_minute, arrival_minute))
        if not replay and trip.origin_id == 'outside':
            time = format_night_time(int(trip.depart_minute))
            text = (f'At {time}, you saw {trip.appearance_name} go down the outside steps into the Cellar.'
                    if trip.route[1] == 'cellar' else
                    f'At {time}, you saw {trip.appearance_name} enter the house through the front door.')
            for observer, mind, _ in self.night_people(None):
                if observer == body:
                    continue
                receipt = trip.journey_id + ':outside-threshold'
                self.remember_night_record(mind, receipt, text, 'eyewitness', body_id=observer)
                self._night_known_names.setdefault(mind, {})[body] = trip.appearance_name
                self.notice_night_event(observer, receipt, int(trip.depart_minute), text,
                    persist=False, react=self.encounter_has_relevant_context(mind))
        return trip

    def mark_route_recall_boundary(self):
        if getattr(self, 'night_journeys', None) is None:
            return
        for mind in self.mind_data:
            if mind != self.player_owner_id:
                self._route_recall_boundaries[mind] = Fraction(self._night_world_minute)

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
        for event in journal.project(until, inclusive=inclusive):
            if event.minute < self._route_recall_boundaries.get(event.observer_mind_id, Fraction(0)):
                continue
            minute = int(event.minute)
            text = (f'At {format_night_time(minute)}, in the {encounter_place(event)}, '
                    f'you saw {event.other_appearance_name} moving from '
                    f'{node_label(event.visible_origin_id)} towards {node_label(event.visible_destination_id)}.')
            self.remember_night_record(event.observer_mind_id, event.receipt_id, text, 'eyewitness',
                                       body_id=event.observer_body_id)
            self._night_known_names.setdefault(event.observer_mind_id, {})[
                event.other_body_id] = event.other_appearance_name
            current_body = self.identity_state.body_for_mind(event.observer_mind_id)
            if current_body == event.observer_body_id:
                self.notice_night_event(current_body, event.receipt_id + ':reaction', minute, text,
                    persist=False, react=self.encounter_has_relevant_context(event.observer_mind_id))
            self.trace.record('route_encounter_observed', {'receipt_id': event.receipt_id,
                'observer_body_id': event.observer_body_id, 'observer_mind_id': event.observer_mind_id,
                'other_body_id': event.other_body_id, 'minute': float(event.minute),
                'place': encounter_place(event)})
