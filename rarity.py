"""Canonical player-facing names for the existing rarity storage identifiers."""
from types import MappingProxyType


RARITY_NAMES = MappingProxyType({
    "green": "Common",
    "blue": "Uncommon",
    "purple": "Epic",
    "gold": "Legendary",
})


def rarity_name(rarity):
    """Resolve a known tier without exposing its internal colour identifier."""
    return RARITY_NAMES[rarity]
