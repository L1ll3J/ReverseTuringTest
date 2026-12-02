"""Physical room relationships, independent of the house's walking passages."""
from types import MappingProxyType


ROOM_LEVELS = MappingProxyType({
    "Attic": 2, "Kitchen": 1, "Library": 1, "Basement": 0, "Cellar": 0,
})
# Each vertical pair is ordered from lower room to upper room.
VERTICAL_NEIGHBOURS = (("Kitchen", "Attic"), ("Library", "Attic"),
                       ("Basement", "Kitchen"), ("Cellar", "Library"))
HORIZONTAL_NEIGHBOURS = (("Kitchen", "Library"), ("Basement", "Cellar"))
ROOM_NEIGHBOURS = MappingProxyType({
    room: tuple(other for other in ROOM_LEVELS if other != room and any(
        frozenset((room, other)) == frozenset(pair)
        for pair in (*VERTICAL_NEIGHBOURS, *HORIZONTAL_NEIGHBOURS)))
    for room in ROOM_LEVELS
})


def adjacent_rooms(room):
    """Return rooms sharing a wall or ceiling, excluding the source room itself."""
    if not isinstance(room, str) or room not in ROOM_NEIGHBOURS:
        raise ValueError("Acoustic adjacency requires a known house room")
    return ROOM_NEIGHBOURS[room]
