"""Canonical house topology shared by movement, witnesses and presentation.

Passages describe geometry, not action costs. A trip remains one game action
regardless of how many transitional nodes it crosses.
"""

from types import MappingProxyType


NODE_LABELS = MappingProxyType({
    "outside": "Outside", "entrance_hall": "Entrance hall",
    "upstairs_landing": "Upstairs landing", "attic_stairs": "Attic stairs",
    "attic": "Attic", "kitchen": "Kitchen", "library": "Library",
    "basement": "Basement", "cellar": "Cellar",
})
ROOM_IDS = frozenset({"attic", "kitchen", "library", "basement", "cellar"})
TRANSIT_NODES = frozenset({"entrance_hall", "upstairs_landing", "attic_stairs"})
HOUSE_EDGES = (
    ("outside", "entrance_hall"), ("outside", "cellar"),
    ("entrance_hall", "basement"), ("entrance_hall", "upstairs_landing"),
    ("upstairs_landing", "kitchen"), ("upstairs_landing", "library"),
    ("upstairs_landing", "attic_stairs"), ("attic_stairs", "attic"),
)
PASSAGES = frozenset(frozenset(edge) for edge in HOUSE_EDGES)
# Exterior observers can identify these thresholds, not a hidden indoor endpoint.
EXTERIOR_THRESHOLDS = MappingProxyType({
    frozenset(("outside", "entrance_hall")): "front door",
    frozenset(("outside", "cellar")): "Cellar steps",
})
_ADJACENCY = MappingProxyType({
    node: tuple(second if first == node else first
                for first, second in HOUSE_EDGES if node in (first, second))
    for node in NODE_LABELS
})


def node_id(label: str | None) -> str:
    """Translate a gameplay location label; no committed room means Outside."""
    if label is None:
        return "outside"
    for identifier, display_label in NODE_LABELS.items():
        if label == display_label:
            return identifier
    raise ValueError("Unknown house location label")


def node_label(identifier: str) -> str:
    """Translate a canonical node ID to its public location label."""
    try:
        return NODE_LABELS[identifier]
    except KeyError:
        raise ValueError("Unknown house location ID") from None


def canonical_route(origin: str, destination: str) -> tuple[str, ...]:
    """Return the unique full node chain, including both endpoints."""
    if origin not in NODE_LABELS or destination not in NODE_LABELS:
        raise ValueError("A house route requires known node IDs")
    pending = [(origin,)]
    visited = {origin}
    for path in pending:
        if path[-1] == destination:
            return path
        for neighbor in _ADJACENCY[path[-1]]:
            if neighbor not in visited:
                visited.add(neighbor)
                pending.append((*path, neighbor))
    raise RuntimeError("The house topology is disconnected")


def route_edges(route: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """Return oriented physical edges; reject unknown nodes or impossible jumps."""
    route = tuple(route)
    if any(node not in NODE_LABELS for node in route):
        raise ValueError("A house route requires known node IDs")
    edges = tuple(zip(route, route[1:]))
    if any(frozenset(edge) not in PASSAGES for edge in edges):
        raise ValueError("A house route must follow connected passages")
    return edges


def shared_passages(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[frozenset[str], ...]:
    """Return undirected shared edges in the first route's travel order."""
    second_passages = {frozenset(edge) for edge in route_edges(second)}
    return tuple(frozenset(edge) for edge in route_edges(first)
                 if frozenset(edge) in second_passages)


def exterior_thresholds(route: tuple[str, ...]) -> tuple[str, ...]:
    """Return only the exterior-visible thresholds crossed in travel order."""
    return tuple(EXTERIOR_THRESHOLDS[frozenset(edge)] for edge in route_edges(route)
                 if frozenset(edge) in EXTERIOR_THRESHOLDS)


def room_observation_name(room):
    """Fill an existing observation's room slot with an actual location name."""
    return "area outside the house" if room in (None, "Outside") else room
