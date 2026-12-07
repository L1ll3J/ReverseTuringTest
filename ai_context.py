"""Immutable, source-separated inputs for character and reply-selection requests."""

from dataclasses import dataclass
from enum import Enum
from typing import Mapping
from xml.etree import ElementTree as ET

from night_time import format_night_time, validate_night_minute
from house_routes import HOUSE_EDGES, node_label
from house_acoustics import ROOM_LEVELS, VERTICAL_NEIGHBOURS, HORIZONTAL_NEIGHBOURS


@dataclass(frozen=True)
class ObservationContext:
    period: str
    visible_companions: tuple[str, ...] | None = None

    def __post_init__(self):
        if self.period not in ('night', 'day'):
            raise ValueError('An observation requires a night or day period')
        if self.visible_companions is not None and (
                not isinstance(self.visible_companions, tuple)
                or any(not isinstance(name, str) or not name.strip()
                       for name in self.visible_companions)):
            raise ValueError('Visible companions require an immutable tuple of captured names')


@dataclass(frozen=True)
class MemoryRecord:
    round_number: int
    kind: str
    text: str
    source: str = ""
    public_order: int | None = None
    observation_context: ObservationContext | None = None

    def __post_init__(self):
        _validate_public_order(self.public_order)
        if self.observation_context is not None and (
                not isinstance(self.observation_context, ObservationContext)
                or self.kind != 'experience'):
            raise ValueError('Only private experiences may carry observation context')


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
    public_order: int | None = None
    minute: int | None = None
    room: str | None = None

    def __post_init__(self):
        _validate_public_order(self.public_order)
        if self.minute is not None:
            validate_night_minute(self.minute)
        if self.room is not None and (not isinstance(self.room, str) or not self.room.strip()):
            raise ValueError("A dialogue location requires a nonempty name")
        if self.speaker_mind_id is not None and (
                not isinstance(self.speaker_mind_id, str) or not self.speaker_mind_id.strip()):
            raise ValueError("A dialogue author requires a nonempty mind identifier")


def _validate_public_order(order):
    if order is not None and (type(order) is not int or order < 1):
        raise ValueError("Public history order must be a positive integer")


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
    vote_readiness: tuple[tuple[str, bool], ...] = ()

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
        readiness = tuple(tuple(pair) for pair in self.vote_readiness)
        if (any(len(pair) != 2 or not isinstance(pair[0], str) or not pair[0].strip()
                or type(pair[1]) is not bool for pair in readiness)
                or len({pair[0] for pair in readiness}) != len(readiness)):
            raise ValueError("Discussion readiness requires distinct references and boolean values")
        object.__setattr__(self, "vote_readiness", readiness)
        if self.vote_nominees is not None:
            object.__setattr__(self, "vote_nominees", tuple(self.vote_nominees))
            if (len(set(self.vote_nominees)) != len(self.vote_nominees)
                    or any(name not in self.state.alive for name in self.vote_nominees)):
                raise ValueError("Vote nominees must be distinct living references")


@dataclass(frozen=True)
class SpeechProposal:
    addressee: str | None
    speech: str
    ready_to_vote: bool = False

    def __post_init__(self):
        if type(self.ready_to_vote) is not bool:
            raise ValueError("Vote readiness requires a boolean")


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
        observation = record.observation_context
        attributes = {observation.period if observation is not None else "round":
                      str(record.round_number), "kind": record.kind}
        if record.source:
            attributes["source"] = record.source
        element = ET.SubElement(section, "record", attributes)
        if observation is None:
            element.text = record.text
        else:
            ET.SubElement(element, 'observation').text = record.text
            if observation.visible_companions is not None:
                people = ET.SubElement(element, 'visible_people_with_you')
                for name in observation.visible_companions:
                    ET.SubElement(people, 'person', {'name': name})


def _utterance(line: DialogueLine) -> ET.Element:
    attributes = {"round": str(line.round_number), "speaker": line.speaker}
    if line.addressee is not None:
        attributes["addressee"] = line.addressee
    if line.minute is not None:
        attributes["time"] = format_night_time(line.minute)
    if line.room is not None:
        attributes["room"] = line.room
    element = ET.Element("utterance", attributes)
    element.text = line.text
    return element


def _append_dialogue(parent: ET.Element, dialogue: tuple[DialogueLine, ...]) -> None:
    section = ET.SubElement(parent, "public_dialogue")
    section.extend(_utterance(line) for line in dialogue)


def _ordered_public_history(public_events, dialogue):
    """Merge committed records; unsequenced events are opening observations.

    Entirely unsequenced legacy snapshots retain their existing representation.
    A partial speech sequence cannot establish chronology and fails closed.
    """
    if any(not isinstance(record, MemoryRecord) or record.kind != "public_event"
           for record in public_events):
        raise ValueError("Public history requires public event records")
    if any(not isinstance(line, DialogueLine) for line in dialogue):
        raise ValueError("Public history requires dialogue records")
    records = tuple(record for record in (*public_events, *dialogue) if record.public_order is not None)
    if not records:
        return None
    if any(line.public_order is None for line in dialogue):
        raise ValueError("Ordered public history requires an order for every utterance")
    orders = [record.public_order for record in records]
    if len(set(orders)) != len(orders):
        raise ValueError("Public history order must be unique")
    return tuple(sorted(records, key=lambda record: record.public_order))


def _public_history_element(record):
    if isinstance(record, DialogueLine):
        return _utterance(record)
    action = ET.Element("action")
    action.text = record.text
    return action


def _append_public_history(parent, history):
    section = ET.SubElement(parent, "public_history")
    section.extend(_public_history_element(record) for record in history)


def house_layout_element():
    root = ET.Element('house_layout')
    for origin, destination in HOUSE_EDGES:
        ET.SubElement(root, 'passage', {'from': node_label(origin),
            'to': node_label(destination), 'two_way': 'true'})
    for room, level in ROOM_LEVELS.items():
        position = ET.SubElement(root, 'room', {'name': room, 'level': str(level)})
        for lower, upper in VERTICAL_NEIGHBOURS:
            if room == lower:
                ET.SubElement(position, 'below', {'room': upper})
            elif room == upper:
                ET.SubElement(position, 'above', {'room': lower})
        for first, second in HORIZONTAL_NEIGHBOURS:
            if room in (first, second):
                ET.SubElement(position, 'beside', {'room': second if room == first else first})
    return root


def render_character_context(context: CharacterContext, *, include_dialogue: bool = True) -> str:
    history = _ordered_public_history(context.public_events, context.dialogue)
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
    root.append(house_layout_element())
    if context.vote_nominees is not None:
        nominees = ET.SubElement(root, "vote_nominees")
        for name in context.vote_nominees:
            ET.SubElement(nominees, "person", {"reference": name})
    rules = ET.SubElement(root, "vote_rules", {
        "abstention_allowed": str(context.abstention_allowed).lower(),
        "fewest_votes_execute": str(context.vote_reversed).lower()})
    if context.vote_reversed:
        rules.text = "The living nominee with the fewest weighted votes, including zero, is executed. A tie executes nobody."
    if not context.abstention_allowed:
        ET.SubElement(rules, "participation").text = "Every eligible voter must choose another living body."
    if context.vote_readiness:
        readiness = ET.SubElement(root, "discussion_readiness")
        for reference, ready in context.vote_readiness:
            ET.SubElement(readiness, "person", {"reference": reference, "ready_to_vote": str(ready).lower()})
    _append_records(
        root, "private_experiences", context.experiences, "experience", context.reference
    )
    _append_records(
        root, "dispositions", context.dispositions, "disposition", context.reference
    )
    opening_events = (context.public_events if history is None else
                      tuple(record for record in context.public_events if record.public_order is None))
    _append_records(root, "public_events", opening_events, "public_event")
    if include_dialogue:
        if history is None:
            _append_dialogue(root, context.dialogue)
        else:
            _append_public_history(root, history)
    return ET.tostring(root, encoding="unicode")


def render_character_messages(context: CharacterContext) -> list[dict[str, str]]:
    """Replay perceived actions and speech in commit order, without exposing author IDs."""
    messages = [{"role": "user", "content": render_character_context(context, include_dialogue=False)}]
    history = _ordered_public_history(context.public_events, context.dialogue)
    entries = context.dialogue if history is None else history
    for record in entries:
        own_speech = (isinstance(record, DialogueLine) and context.mind_id is not None
                      and record.speaker_mind_id == context.mind_id)
        messages.append({"role": "assistant" if own_speech else "user",
                         "content": ET.tostring(_public_history_element(record), encoding="unicode")})
    return messages


def render_selector_context(
    state: PublicState,
    public_events: tuple[MemoryRecord, ...],
    dialogue: tuple[DialogueLine, ...],
    proposals: Mapping[str, SpeechProposal],
) -> str:
    root = ET.Element("reply_selection_context", {"round": str(state.round_number)})
    _append_public_state(root, state)
    public_events, dialogue = tuple(public_events), tuple(dialogue)
    history = _ordered_public_history(public_events, dialogue)
    if history is None:
        _append_records(root, "public_events", public_events, "public_event")
        _append_dialogue(root, dialogue)
    else:
        _append_records(root, "public_events", tuple(record for record in public_events
                        if record.public_order is None), "public_event")
        _append_public_history(root, history)
    section = ET.SubElement(root, "proposals")
    for speaker, proposal in tuple(proposals.items()):
        attributes = {"speaker": speaker}
        if proposal.addressee is not None:
            attributes["addressee"] = proposal.addressee
        ET.SubElement(section, "proposal", attributes).text = proposal.speech
    return ET.tostring(root, encoding="unicode")
