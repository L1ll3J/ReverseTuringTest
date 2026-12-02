"""Canonical geometry has one route and honest exterior sightlines."""

from itertools import combinations
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from house_routes import (HOUSE_EDGES, NODE_LABELS, PASSAGES, ROOM_IDS,
                          TRANSIT_NODES, canonical_route, exterior_thresholds,
                          node_id, node_label, route_edges, shared_passages)


class HouseRouteTests(unittest.TestCase):
    def test_fixed_tree_has_unique_route_between_every_pair(self):
        self.assertEqual(len(HOUSE_EDGES), len(NODE_LABELS) - 1)
        self.assertEqual(len(PASSAGES), len(HOUSE_EDGES))
        for first, second in combinations(NODE_LABELS, 2):
            route = canonical_route(first, second)
            self.assertEqual(route[0], first)
            self.assertEqual(route[-1], second)
            self.assertEqual(len(set(route)), len(route))
            self.assertEqual(tuple(reversed(route)), canonical_route(second, first))
            self.assertTrue(all(frozenset(edge) in PASSAGES for edge in route_edges(route)))
            # In a tree removing any edge on this route disconnects its endpoints.
            for removed in route_edges(route):
                reachable = {first}
                for _ in NODE_LABELS:
                    for a, b in HOUSE_EDGES:
                        if frozenset((a, b)) == frozenset(removed):
                            continue
                        if a in reachable or b in reachable:
                            reachable.update((a, b))
                self.assertNotIn(second, reachable)

    def test_cellar_always_uses_outside_and_never_hall_shortcut(self):
        self.assertEqual(canonical_route("cellar", "basement"),
                         ("cellar", "outside", "entrance_hall", "basement"))
        self.assertEqual(canonical_route("outside", "cellar"), ("outside", "cellar"))
        self.assertNotIn(frozenset(("cellar", "entrance_hall")), PASSAGES)
        self.assertEqual(canonical_route("kitchen", "attic"),
                         ("kitchen", "upstairs_landing", "attic_stairs", "attic"))
        self.assertFalse(ROOM_IDS & TRANSIT_NODES)
        self.assertEqual(len(ROOM_IDS), 5)

    def test_exterior_observer_gets_thresholds_not_hidden_final_room(self):
        self.assertEqual(exterior_thresholds(canonical_route("outside", "library")), ("front door",))
        self.assertEqual(exterior_thresholds(canonical_route("cellar", "attic")),
                         ("Cellar steps", "front door"))
        self.assertEqual(exterior_thresholds(canonical_route("library", "kitchen")), ())

    def test_shared_passages_are_undirected_and_keep_travel_order(self):
        first = canonical_route("cellar", "attic")
        second = canonical_route("kitchen", "outside")
        self.assertEqual(shared_passages(first, second),
                         (frozenset(("outside", "entrance_hall")),
                          frozenset(("entrance_hall", "upstairs_landing"))))
        self.assertEqual(shared_passages(("attic",), first), ())
        with self.assertRaises(ValueError):
            route_edges(("cellar", "entrance_hall"))

    def test_labels_are_canonical_and_invalid_routes_rejected(self):
        self.assertEqual(node_id(None), "outside")
        for identifier, label in NODE_LABELS.items():
            self.assertEqual(node_id(label), identifier)
            self.assertEqual(node_label(identifier), label)
            self.assertEqual(canonical_route(identifier, identifier), (identifier,))
        for first, second in (("unknown", "attic"), ("kitchen", "unknown")):
            with self.assertRaises(ValueError):
                canonical_route(first, second)
        with self.assertRaises(ValueError):
            node_id("Garage")
        with self.assertRaises(ValueError):
            node_label("garage")


if __name__ == "__main__":
    unittest.main()
