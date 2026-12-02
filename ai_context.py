"""Immutable, source-separated inputs for character and reply-selection requests."""

from dataclasses import dataclass
from enum import Enum
from typing import Mapping
from xml.etree import ElementTree as ET


@dataclass(frozen=True)
class MemoryRecord:
    round_number: int
    kind: str
    text: str
    source: str = ""


class FeelingKind(str, Enum):
    INFATUATION = "infatuation"
    BITTERNESS = "bitterness"
    SPITE = "spite"


@dataclass(frozen=True)
class CurrentFeeling:
    kind: FeelingKind
    giver: str

    def __post_init__(self):
        if not isinstance(self.kind, FeelingKind):
            raise ValueError("A current feeling requires a known kind")
        if not isinstance(self.giver, str) or not self.giver.strip():
            raise ValueError("A current feeling requires its original subject name")


@dataclass(frozen=True)
class DialogueLine:
    round_number: int
    speaker: str
    text: str
    addressee: str | None = None
    speaker_mind_id: str | None = None

    def __post_init__(self):
        if self.speaker_mind_id is not None and (
                not isinstance(self.speaker_mind_id, str) or not self.speaker_mind_id.strip()):
            raise ValueError("A dialogue author requires a nonempty mind identifier")


APPEARANCE_LABELS = """<appearance_labels>
  Several people may share an identical appearance. References distinguish
  the people currently present for addressing and voting. They are not part
  of anyone's name, and do not reveal who is the original.
  Speak using people's names and what you actually perceived.
</appearance_labels>"""


@dataclass(frozen=True)
class PersonPresent:
    name: str
    reference: str

    def __post_init__(self):
        if any(not isinstance(value, str) or not value.strip() for value in (self.name, self.reference)):
            raise ValueError("A present person requires an appearance name and current reference")


@dataclass(frozen=True)
class PublicState:
    round_number: int
    alive: tuple[str, ...]
    dead: tuple[str, ...]
    available_rooms: tuple[str, ...]
    people_present: tuple[PersonPresent, ...] = ()

    def __post_init__(self):
        for name in ("alive", "dead", "available_rooms", "people_present"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if any(not isinstance(person, PersonPresent) for person in self.people_present):
            raise ValueError("Present people must be typed snapshots")
        references = tuple(person.reference for person in self.people_present)
        if references and (len(set(references)) != len(references)
                           or len(self.alive) != len(references) or set(references) != set(self.alive)):
            raise ValueError("Present references must identify each living person exactly once")


@dataclass(frozen=True)
class SelfIdentity:
    name: str
    body: str
    reference: str

    def __post_init__(self):
        if any(not isinstance(value, str) or not value.strip()
               for value in (self.name, self.body, self.reference)):
            raise ValueError("Self identity requires original name, body name and current reference")


@dataclass(frozen=True)
class CharacterContext:
    character: str
    persona: tuple[str, ...]
    state: PublicState
    experiences: tuple[MemoryRecord, ...]
    dispositions: tuple[MemoryRecord, ...]
    public_events: tuple[MemoryRecord, ...]
    dialogue: tuple[DialogueLine, ...]
    current_feelings: tuple[CurrentFeeling, ...] = ()
    self_identity: SelfIdentity | None = None
    mind_id: str | None = None
    vote_nominees: tuple[str, ...] | None = None
    abstention_allowed: bool = True
    vote_reversed: bool = False

    @property
    def reference(self) -> str:
        return self.self_identity.reference if self.self_identity is not None else self.character

    def __post_init__(self):
        for name in ("persona", "experiences", "dispositions", "public_events", "dialogue", "current_feelings"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if self.self_identity is not None and not isinstance(self.self_identity, SelfIdentity):
            raise ValueError("Self identity must be a typed snapshot")
        if any(not isinstance(feeling, CurrentFeeling) for feeling in self.current_feelings):
            raise ValueError("Current feelings must be typed snapshots")
        if self.mind_id is not None and (not isinstance(self.mind_id, str) or not self.mind_id.strip()):
            raise ValueError("A character author requires a nonempty mind identifier")
        if self.vote_nominees is not None:
            object.__setattr__(self, "vote_nominees", tuple(self.vote_nominees))
            if (len(set(self.vote_nominees)) != len(self.vote_nominees)
                    or any(name not in self.state.alive for name in self.vote_nominees)):
                raise ValueError("Vote nominees must be distinct living references")


@dataclass(frozen=True)
class SpeechProposal:
    addressee: str | None
    speech: str


def _append_public_state(parent: ET.Element, state: PublicState) -> None:
    if state.people_present:
        parent.append(ET.fromstring(APPEARANCE_LABELS))
        people = ET.SubElement(parent, "people_present")
        for person in state.people_present:
            ET.SubElement(people, "person", {"name": person.name, "reference": person.reference})
    element = ET.SubElement(parent, "public_state", {"round": str(state.round_number)})
    for tag, names in (("alive", state.alive), ("dead", state.dead)):
        group = ET.SubElement(element, tag)
        for name in names:
            ET.SubElement(group, "character", {"name": name})
    rooms = ET.SubElement(element, "available_rooms")
    for name in state.available_rooms:
        ET.SubElement(rooms, "room", {"name": name})


def _append_records(
    parent: ET.Element,
    tag: str,
    records: tuple[MemoryRecord, ...],
    kind: str,
    recipient: str | None = None,
) -> None:
    attributes = {"recipient": recipient} if recipient is not None else {}
    section = ET.SubElement(parent, tag, attributes)
    for record in records:
        if record.kind != kind:
            raise ValueError(f"{tag} requires {kind} records")
        attributes = {"round": str(record.round_number), "kind": record.kind}
        if record.source:
            attributes["source"] = record.source
        ET.SubElement(section, "record", attributes).text = record.text


def _utterance(line: DialogueLine) -> ET.Element:
    attributes = {"round": str(line.round_number), "speaker": line.speaker}
    if line.addressee is not None:
        attributes["addressee"] = line.addressee
    element = ET.Element("utterance", attributes)
    element.text = line.text
    return element


def _append_dialogue(parent: ET.Element, dialogue: tuple[DialogueLine, ...]) -> None:
    section = ET.SubElement(parent, "public_dialogue")
    section.extend(_utterance(line) for line in dialogue)


def render_character_context(context: CharacterContext, *, include_dialogue: bool = True) -> str:
    root = ET.Element(
        "character_context",
        {"character": context.reference, "round": str(context.state.round_number)},
    )
    if context.self_identity is not None:
        identity = context.self_identity
        ET.SubElement(root, "self", {"name": identity.name, "body": identity.body,
                                    "reference": identity.reference})
    persona = ET.SubElement(root, "persona")
    for trait in context.persona:
        ET.SubElement(persona, "trait").text = trait
    _append_public_state(root, context.state)
    if context.vote_nominees is not None:
        nominees = ET.SubElement(root, "vote_nominees")
        for name in context.vote_nominees:
            ET.SubElement(nominees, "person", {"reference": name})
    if context.vote_nominees is not None or not context.abstention_allowed or context.vote_reversed:
        rules = ET.SubElement(root, "vote_rules", {
            "abstention_allowed": str(context.abstention_allowed).lower(),
            "fewest_votes_execute": str(context.vote_reversed).lower()})
        if context.vote_reversed:
            rules.text = "The living nominee with the fewest weighted votes, including zero, is executed. A tie executes nobody."
        if not context.abstention_allowed:
            ET.SubElement(rules, "participation").text = "Every eligible voter must choose another living body."
    _append_records(
        root, "private_experiences", context.experiences, "experience", context.reference
    )
    _append_records(
        root, "dispositions", context.dispositions, "disposition", context.reference
    )
    _append_records(root, "public_events", context.public_events, "public_event")
    if include_dialogue:
        _append_dialogue(root, context.dialogue)
    return ET.tostring(root, encoding="unicode")


def render_character_messages(context: CharacterContext) -> list[dict[str, str]]:
    """Replay committed speech from this mind's perspective, without exposing author IDs."""
    messages = [{"role": "user", "content": render_character_context(context, include_dialogue=False)}]
    for line in context.dialogue:
        own_speech = context.mind_id is not None and line.speaker_mind_id == context.mind_id
        messages.append({"role": "assistant" if own_speech else "user",
                         "content": ET.tostring(_utterance(line), encoding="unicode")})
    return messages


def render_selector_context(
    state: PublicState,
    public_events: tuple[MemoryRecord, ...],
    dialogue: tuple[DialogueLine, ...],
    proposals: Mapping[str, SpeechProposal],
) -> str:
    root = ET.Element("reply_selection_context", {"round": str(state.round_number)})
    _append_public_state(root, state)
    _append_records(root, "public_events", tuple(public_events), "public_event")
    _append_dialogue(root, tuple(dialogue))
    section = ET.SubElement(root, "proposals")
    for speaker, proposal in tuple(proposals.items()):
        attributes = {"speaker": speaker}
        if proposal.addressee is not None:
            attributes["addressee"] = proposal.addressee
        ET.SubElement(section, "proposal", attributes).text = proposal.speech
    return ET.tostring(root, encoding="unicode")
