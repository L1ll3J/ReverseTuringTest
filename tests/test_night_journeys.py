"""Journey visibility follows exact local geometry and frozen event identities."""

from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
import unittest

from house_routes import NODE_LABELS, PASSAGES
from night_journeys import FrozenJourney, JourneyJournal, project_encounters


def journey(identifier, origin="outside", destination="attic", start=1140,
            duration=1, *, body=None, mind=None, name=None, night=1):
    return FrozenJourney(identifier, night, body or identifier + ":body",
                         mind or identifier + ":mind", name or identifier,
                         origin, destination, Fraction(start), Fraction(start) + duration)


class JourneyGeometryTests(unittest.TestCase):
    def test_route_and_identity_are_frozen_and_times_are_exact(self):
        trip = journey("one")
        self.assertEqual(trip.route, ("outside", "entrance_hall", "upstairs_landing", "attic_stairs", "attic"))
        self.assertIsInstance(trip.depart_minute, Fraction)
        with self.assertRaises(FrozenInstanceError):
            trip.appearance_name = "new name"
        for changes in ({"arrival_minute": 1140}, {"destination_id": "outside"},
                        {"origin_id": "garage"}, {"depart_minute": True},
                        {"mind_id": ""}, {"night": True}, {"arrival_minute": 1141.0}):
            with self.assertRaises(ValueError):
                replace(trip, **changes)

    def test_opposing_shared_passage_is_reciprocal_without_hidden_endpoint(self):
        outgoing = journey("outgoing", "kitchen", "outside")
        incoming = journey("incoming", "outside", "attic")
        events = project_encounters(outgoing, incoming)
        self.assertEqual(len(events), 2)
        self.assertEqual({event.minute for event in events}, {Fraction(1140) + Fraction(1, 3)})
        self.assertEqual({event.place_edge for event in events}, {("entrance_hall", "upstairs_landing")})
        self.assertTrue(all(event.place_node_id is None for event in events))
        seen = next(event for event in events if event.observer_journey_id == "outgoing")
        self.assertEqual((seen.visible_origin_id, seen.visible_destination_id),
                         ("entrance_hall", "upstairs_landing"))
        self.assertNotEqual(seen.visible_destination_id, incoming.destination_id)
        reverse = next(event for event in events if event.observer_journey_id == "incoming")
        self.assertEqual((reverse.visible_origin_id, reverse.visible_destination_id),
                         ("upstairs_landing", "entrance_hall"))

    def test_same_direction_only_trailing_observes_without_position_crossing(self):
        leader = journey("leader")
        trailer = journey("trailer", destination="kitchen", start=Fraction(1140) + Fraction(1, 10))
        event, = project_encounters(leader, trailer)
        self.assertEqual((event.observer_journey_id, event.other_journey_id), ("trailer", "leader"))
        self.assertEqual(event.minute, Fraction(1140) + Fraction(1, 10))
        self.assertEqual(event.place_edge, ("entrance_hall", "outside"))
        self.assertEqual((event.visible_origin_id, event.visible_destination_id), ("outside", "entrance_hall"))

    def test_faster_trailer_is_seen_by_leader_at_exact_position_crossing(self):
        leader = journey("leader", duration=2)
        trailer = journey("trailer", destination="kitchen", start=Fraction(1140) + Fraction(1, 5),
                          duration=Fraction(3, 5))
        events = {event.observer_journey_id: event for event in project_encounters(leader, trailer)}
        self.assertEqual(events["trailer"].minute, Fraction(1140) + Fraction(1, 5))
        self.assertEqual(events["leader"].minute, Fraction(1140) + Fraction(1, 3))
        self.assertEqual(events["leader"].place_edge, ("entrance_hall", "outside"))

    def test_same_position_parallel_departures_are_reciprocal_at_shared_node(self):
        events = project_encounters(journey("one"), journey("two", destination="kitchen"))
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.minute == 1140 and event.place_node_id == "outside"
                            and event.place_edge is None for event in events))

    def test_exact_doorway_arrival_and_departure_counts(self):
        arriving = journey("arrival", "outside", "kitchen")
        departing = journey("departure", "kitchen", "library", start=1141)
        events = project_encounters(arriving, departing)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.minute == 1141 and event.place_node_id == "kitchen"
                            and event.place_edge is None for event in events))
        incoming_view = next(event for event in events if event.observer_journey_id == "arrival")
        self.assertEqual((incoming_view.visible_origin_id, incoming_view.visible_destination_id),
                         ("kitchen", "upstairs_landing"))

    def test_common_junction_requires_matching_instant(self):
        first = journey("first", "kitchen", "library")
        second = journey("second", "attic", "outside")
        events = project_encounters(first, second)
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.minute == Fraction(2281, 2) and event.place_node_id == "upstairs_landing"
                            for event in events))
        self.assertEqual(project_encounters(first, replace(second, depart_minute=1142, arrival_minute=1143)), ())

    def test_overlapping_whole_trips_on_different_branches_do_not_see_each_other(self):
        self.assertEqual(project_encounters(journey("cellar", destination="cellar"),
                                            journey("upstairs", "kitchen", "library")), ())
        # Both touch the landing, but at different times and on different edges.
        self.assertEqual(project_encounters(journey("kitchen", "kitchen", "upstairs_landing"),
                                            journey("attic", "attic", "library")), ())

    def test_endpoint_only_overlap_on_same_edge_requires_same_point(self):
        first = journey("first", "outside", "cellar")
        # At 19:01 the first is in Cellar, while the second starts Outside.
        different = journey("second", "outside", "cellar", start=1141)
        self.assertEqual(project_encounters(first, different), ())
        same = journey("second", "cellar", "outside", start=1141)
        self.assertEqual(len(project_encounters(first, same)), 2)

    def test_cancellation_removes_its_instant_and_future_but_preserves_past(self):
        first = journey("one", "outside", "kitchen")
        second = journey("two", "kitchen", "library", start=1141)
        self.assertEqual(project_encounters(first, second, first_cancelled_at=1141), ())
        self.assertEqual(len(project_encounters(first, second, first_cancelled_at=1142)), 2)
        self.assertEqual(project_encounters(first, second, second_cancelled_at=1140), ())
        self.assertEqual(project_encounters(first, second, until=Fraction(1140) + Fraction(1, 2)), ())

    def test_all_route_pairs_are_order_independent_and_keep_places_on_both_routes(self):
        trips = [journey(f"{a}:{b}", a, b) for a in NODE_LABELS for b in NODE_LABELS if a != b]
        for index, first in enumerate(trips):
            for second in trips[index + 1:]:
                events = project_encounters(first, second)
                reversed_events = project_encounters(second, first)
                self.assertEqual(set(events), set(reversed_events))
                for event in events:
                    self.assertTrue(first.depart_minute <= event.minute <= first.arrival_minute)
                    self.assertTrue(second.depart_minute <= event.minute <= second.arrival_minute)
                    if event.place_node_id is not None:
                        self.assertIsNone(event.place_edge)
                        self.assertIn(event.place_node_id, first.route)
                        self.assertIn(event.place_node_id, second.route)
                    else:
                        self.assertEqual({event.visible_origin_id, event.visible_destination_id},
                                         set(event.place_edge))
                        self.assertIn(frozenset(event.place_edge), PASSAGES)
                        self.assertTrue(set(event.place_edge) <= set(first.route))
                        self.assertTrue(set(event.place_edge) <= set(second.route))

    def test_other_nights_and_same_identity_do_not_create_self_sightings(self):
        first = journey("one")
        for second in (journey("two", night=2), journey("two", body=first.body_id),
                       journey("two", mind=first.mind_id)):
            self.assertEqual(project_encounters(first, second), ())


class JourneyJournalTests(unittest.TestCase):
    def test_registration_replays_identically_and_rejects_changed_receipt(self):
        journal = JourneyJournal()
        original = journey("one")
        self.assertIs(journal.register(original), original)
        self.assertIs(journal.register(replace(original)), original)
        with self.assertRaises(ValueError):
            journal.register(replace(original, appearance_name="different"))
        self.assertEqual(journal.journeys, (original,))
        self.assertIs(journal.get("one"), original)

    def test_incremental_projection_emits_once_and_freezes_seen_identity(self):
        journal = JourneyJournal()
        original = journey("first", "outside", "kitchen", name="Hank", mind="mind-before")
        second = journey("second", "kitchen", "library", start=1141)
        journal.register(original)
        journal.register(second)
        self.assertEqual(journal.project(1140), ())
        events = journal.project(1141)
        self.assertEqual(len(events), 2)
        self.assertEqual(journal.project(1141), ())
        self.assertEqual(journal.project(1142), ())
        seen = next(event for event in events if event.observer_journey_id == "second")
        self.assertEqual((seen.other_body_id, seen.other_mind_id, seen.other_appearance_name),
                         (original.body_id, "mind-before", "Hank"))
        self.assertEqual(events, tuple(sorted(project_encounters(second, original),
                                             key=lambda event: (event.minute, event.receipt_id))))
        with self.assertRaises(FrozenInstanceError):
            seen.other_mind_id = "mind-after"

    def test_strict_boundary_does_not_consume_equal_time_receipts(self):
        journal = JourneyJournal()
        journal.register(journey("one"))
        journal.register(journey("two", destination="kitchen"))
        self.assertEqual(journal.project(1140, inclusive=False), ())
        self.assertEqual(len(journal.project(1140)), 2)
        self.assertEqual(journal.project(1141), ())

    def test_cancel_before_projection_prevents_future_and_cannot_be_revived(self):
        journal = JourneyJournal()
        first = journal.register(journey("first", "outside", "kitchen"))
        journal.register(journey("second", "kitchen", "library", start=1141))
        self.assertEqual(journal.active_at(1140), (first,))
        self.assertEqual(journal.cancel("first", 1141), 1141)
        self.assertEqual(journal.cancel("first", 1142), 1141)
        self.assertNotIn(first, journal.active_at(1141))
        self.assertEqual(journal.project(1142), ())
        self.assertEqual(journal.cancel("second", 1139), 1139)
        self.assertEqual(journal.active_at(1141), ())

    def test_cancellation_preserves_delivered_past_and_registration_retry(self):
        journal = JourneyJournal()
        first = journal.register(journey("first"))
        journal.register(journey("second", destination="kitchen"))
        past = journal.project(1140)
        self.assertEqual(len(past), 2)
        journal.cancel("first", Fraction(1140) + Fraction(1, 10))
        self.assertIs(journal.register(first), first)
        self.assertEqual(journal.project(1141), ())
        self.assertEqual(past[0].minute, 1140)


if __name__ == "__main__":
    unittest.main()
