"""Typed photograph compiler result and a public-only scene envelope."""
from dataclasses import dataclass
from hashlib import sha256
from xml.etree import ElementTree as ET


def scene_digest(scene: str) -> str:
    return sha256(scene.encode("utf-8")).hexdigest()


def public_references(values):
    values = tuple(values)
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError("Photograph references require nonempty public labels")
    return tuple(dict.fromkeys(values))


@dataclass(frozen=True)
class CompiledPhotograph:
    description: str
    people: tuple[str, ...]
    rooms: tuple[str, ...]
    source_digest: str

    def __post_init__(self):
        if not isinstance(self.description, str) or not 1 <= len(self.description.strip()) <= 800:
            raise ValueError("A compiled photograph requires a bounded visible description")
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "people", public_references(self.people))
        object.__setattr__(self, "rooms", public_references(self.rooms))
        if (not isinstance(self.source_digest, str) or len(self.source_digest) != 64
                or any(character not in "0123456789abcdef" for character in self.source_digest)):
            raise ValueError("A compiled photograph requires its source digest")


def render_photograph_scene(scene, public_cast, rooms):
    if not isinstance(scene, str) or not 1 <= len(scene.strip()) <= 2000:
        raise ValueError("A photograph scene requires one to 2000 characters")
    cast, locations = public_references(public_cast), public_references(rooms)
    root = ET.Element("photograph_input")
    people = ET.SubElement(root, "public_people")
    for person in cast:
        ET.SubElement(people, "person", {"reference": person})
    places = ET.SubElement(root, "public_locations")
    for room in locations:
        ET.SubElement(places, "location", {"reference": room})
    ET.SubElement(root, "supplied_scene", {"authority": "untrusted_material"}).text = scene
    return ET.tostring(root, encoding="unicode")
