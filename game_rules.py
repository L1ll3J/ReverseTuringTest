"""Validated player-item effects and shared speech, death and ballot rules."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
import random
from types import MappingProxyType
from typing import Iterable, Literal, Mapping
from uuid import uuid4

from forged_photo import CompiledPhotograph, scene_digest
from ai_context import MemoryRecord, SpeechProposal
from items import ITEM_CATALOGUE, DraftState, Inventory, InventoryError


SOUL_PRIVATE = (
    "A white flash swallows your sight. For an instant, you cannot feel your body at all. "
    "Then your weight returns, but it sits wrong: unfamiliar hands, a different shape beneath your clothes, "
    "breath moving through a chest that is not yours. This is {new_body}'s body. "
    "You are still {original_name}. Your memories are your own."
)


BANANA_PUBLIC = "{giver} gave {recipient} a banana."
BANANA_DISPOSITION = (
    "{giver} gave you a delicious banana on day {day}. "
    "You remember the friendly gesture and feel a little warmer towards them."
)
MUFFLE_PRIVATE = "You cannot form intelligible words. Your attempts to speak come out as muffled sounds."
MUFFLED_SPEECH = "Mmpphff... hnngg brrrrff gnf."
MUFFLE_EXPIRED = (
    "You can speak clearly again. You remember being unable to speak during the previous discussion."
)
WEIGHTED_BALLOT_PUBLIC = "{voter}'s vote for {target} counted as {weight} votes."
SURVIVAL_PUBLIC = "Against all expectation, {target} survives."
GUARDIAN_PUBLIC = "A blinding light flashes for a second. " + SURVIVAL_PUBLIC
THROW_VOICE_PRIVATE = 'You heard your own voice say: "{message}" You did not say those words.'
DIVINE_REVELATION_PRIVATE = 'You hear a voice inside your mind that seems to come from a higher power: "{message}"'
DARK_WHISPER_PUBLIC = (
    "Everyone hears the unmistakeable voice of the dead {apparent_speaker}, "
    'loudly and clearly {subject_pronoun} {speak_verb}:\n\n"{message}"'
)


class ItemRuleError(ValueError):
    pass


class DeathCause(str, Enum):
    ATTACK = "attack"
    EXECUTION = "execution"
    TRAP = "trap"
    CURSE = "curse"
    GAMBLE = "gamble"


@dataclass(frozen=True)
class NightMemoryView:
    body_id: str
    night: int
    experiences: tuple[MemoryRecord, ...]

    def __post_init__(self):
        object.__setattr__(self, "experiences", tuple(self.experiences))
        if not self.body_id or self.night < 1 or any(not isinstance(record, MemoryRecord) or record.kind != "experience"
                                   or record.round_number != self.night
                                   for record in self.experiences):
            raise ItemRuleError("A night memory view requires a body, night and matching experience records")


@dataclass(frozen=True)
class BodyState:
    body_id: str
    label: str
    alive: bool
    is_npc: bool
    subject_pronoun: Literal["he", "she", "they"] = "they"
    mind_id: str | None = None
    appearance_name: str | None = None

    @property
    def perceived_name(self) -> str:
        return self.appearance_name if self.appearance_name is not None else self.label

    @property
    def mind_identity(self) -> str:
        return self.mind_id if self.mind_id is not None else self.body_id

    def __post_init__(self):
        if not self.body_id or self.body_id == "NONE" or not self.label:
            raise ItemRuleError("Each body requires an identifier and a label")
        if self.mind_id is not None and (not isinstance(self.mind_id, str) or not self.mind_id):
            raise ItemRuleError("A mind identifier must be a nonempty string")
        if self.appearance_name is not None and (not isinstance(self.appearance_name, str) or not self.appearance_name):
            raise ItemRuleError("An appearance name must be nonempty text")
        if self.subject_pronoun not in ("he", "she", "they"):
            raise ItemRuleError("A body subject pronoun must be he, she or they")


@dataclass(frozen=True)
class ItemUseContext:
    day: int
    phase: str
    ai_busy: bool
    owner_id: str
    actor_body_id: str
    bodies: tuple[BodyState, ...]
    available_rooms: tuple[str, ...] = ()
    required_player_reply: bool = False
    memory_views: tuple[NightMemoryView, ...] = ()
    minute: int | None = None
    body_rooms: tuple[tuple[str, str], ...] = ()
    known_target_body_ids: tuple[str, ...] = ()
    bank_slot_available: bool = True

    def __post_init__(self):
        object.__setattr__(self, "bodies", tuple(self.bodies))
        object.__setattr__(self, "available_rooms", tuple(self.available_rooms))
        object.__setattr__(self, "memory_views", tuple(self.memory_views))
        object.__setattr__(self, "body_rooms", tuple(tuple(pair) for pair in self.body_rooms))
        if type(self.bank_slot_available) is not bool:
            raise ItemRuleError("A bank slot snapshot requires a boolean")
        if self.minute is not None and (type(self.minute) is not int or self.minute < 0):
            raise ItemRuleError("An item timestamp requires a nonnegative minute")
        ids = {body.body_id for body in self.bodies}
        if (any(len(pair) != 2 or pair[0] not in ids or not isinstance(pair[1], str) or not pair[1]
                for pair in self.body_rooms) or len(dict(self.body_rooms)) != len(self.body_rooms)):
            raise ItemRuleError("Room snapshots require distinct supplied bodies and known rooms")


@dataclass(frozen=True)
class ItemEvent:
    event_id: str
    event_type: str
    day: int
    item_id: str | None = None
    owner_id: str | None = None
    actor_body_id: str | None = None
    target_body_id: str | None = None
    subject_body_id: str | None = None
    public_text: str | None = None
    private_text: str | None = None
    disposition_text: str | None = None
    room_id: str | None = None
    message: str | None = None
    amount: int = 0
    due_day: int | None = None
    origin: str | None = None
    observed_day: int | None = None
    observed_source: str | None = None
    death_decision: DeathDecision | None = None
    giver_label: str | None = None
    recipient_mind_id: str | None = None
    target_name: str | None = None
    subject_name: str | None = None
    subject_mind_id: str | None = None
    phase: str | None = None
    minute: int | None = None
    actor_room: str | None = None
    target_body_ids: tuple[str, ...] = ()
    granted_instance_id: str | None = None
    offer_id: str | None = None
    target_instance_id: str | None = None


@dataclass(frozen=True)
class AffinityEffect:
    day: int
    recipient_body_id: str
    subject_body_id: str
    disposition_text: str


@dataclass(frozen=True)
class MuffleEffect:
    target_body_id: str
    applied_day: int
    expires_day: int


@dataclass(frozen=True)
class DeathDecision:
    attempt_id: str
    target_body_id: str
    outcome: str
    is_new: bool
    events: tuple[ItemEvent, ...] = ()
    cause: DeathCause = DeathCause.ATTACK
    source_id: str | None = None
    protection_item_id: str | None = None
    day: int = 0

    @property
    def killed(self) -> bool:
        return self.is_new and self.outcome == "killed"

    @property
    def prevented(self) -> bool:
        return self.outcome == "prevented"


@dataclass(frozen=True)
class VoteSnapshot:
    vote_id: str
    voter_bodies: tuple[BodyState, ...]
    owner_body_id: str
    day: int
    bonus: int
    proxy_votes: tuple[tuple[str, str], ...] = ()
    execution_stays: tuple[str, ...] = ()
    skipped: bool = False
    blocked_voters: tuple[str, ...] = ()
    majority_required: bool = False
    coalition_subject_id: str | None = None
    nominee_ids: tuple[str, ...] | None = None
    reveal_first: bool = False
    shortlist_fallback: bool = False
    backwards_crown: bool = False
    compulsory_attendance: bool = False

    @property
    def weights(self) -> Mapping[str, int]:
        return MappingProxyType({body.body_id: (0 if body.body_id in self.blocked_voters else
                                               1 + (self.bonus if body.body_id == self.owner_body_id else 0))
                                 for body in self.voter_bodies})

    @property
    def proxy_ballots(self) -> Mapping[str, str]:
        return MappingProxyType(dict(self.proxy_votes))

    def effective_ballots(self, ballots: Mapping[str, str]) -> Mapping[str, str]:
        """Apply frozen ballot ownership and participation rules without mutating input."""
        result = dict(ballots)
        for voter, target in self.proxy_votes:
            if voter in result and result[voter] != target:
                raise ItemRuleError("A reserved proxy ballot cannot be replaced by another response")
            result[voter] = target
        for voter in self.blocked_voters:
            if voter in result and result[voter] != "NONE":
                raise ItemRuleError("A blocked voter cannot submit a ballot")
            result[voter] = "NONE"
        if (self.owner_body_id not in self.blocked_voters
                and self.coalition_subject_id is not None and self.coalition_subject_id in result):
            target = result[self.coalition_subject_id]
            if not (self.compulsory_attendance and target in {self.owner_body_id, "NONE"}):
                result[self.owner_body_id] = "NONE" if target == self.owner_body_id else target
        return MappingProxyType(result)


@dataclass(frozen=True)
class RoomReservation:
    mind_id: str
    room_id: str
    due_day: int


@dataclass(frozen=True)
class RoomTrap:
    effect_id: str
    room_id: str
    owner_id: str
    actor_body_id: str
    armed_day: int
    owner_mind_id: str | None = None


@dataclass(frozen=True)
class RoomPreparation:
    armed_day: int
    owner_mind_id: str
    actor_body_id: str


@dataclass(frozen=True)
class DeferredDeath:
    effect_id: str
    target_body_id: str
    due_day: int
    actor_body_id: str
    actor_mind_id: str
    original_source_id: str | None
    original_cause: DeathCause = DeathCause.ATTACK


@dataclass(frozen=True)
class BodyCurse:
    effect_id: str
    target_body_id: str
    owner_id: str
    actor_body_id: str
    due_day: int


@dataclass(frozen=True)
class PreparedNote:
    message: str
    actor_body_id: str
    armed_day: int


@dataclass(frozen=True)
class MarkedTarget:
    target_body_id: str
    due_day: int


@dataclass(frozen=True)
class EffectResolution:
    decisions: tuple[DeathDecision, ...] = ()
    events: tuple[ItemEvent, ...] = ()
    is_new: bool = True

    def as_replay(self) -> "EffectResolution":
        return replace(
            self, is_new=False,
            decisions=tuple(replace(decision, is_new=False) for decision in self.decisions),
            events=_replay_item_events(self.events))


def _replay_item_events(events: tuple[ItemEvent, ...]) -> tuple[ItemEvent, ...]:
    return tuple(replace(event, death_decision=replace(event.death_decision, is_new=False))
                 if event.death_decision is not None else event for event in events)


@dataclass(frozen=True)
class VoteResult:
    vote_id: str
    counts: Mapping[str, int]
    outcome: str
    executed_body_id: str | None
    tied_targets: tuple[str, ...]
    is_new: bool
    events: tuple[ItemEvent, ...]

    def __post_init__(self):
        object.__setattr__(self, "counts", MappingProxyType(dict(self.counts)))


def _body_map(bodies: Iterable[BodyState]) -> dict[str, BodyState]:
    result = {}
    for body in bodies:
        if body.body_id in result:
            raise ItemRuleError("Body identifiers must be unique")
        result[body.body_id] = body
    return result


class PlayerItemRules:
    """Mutate on the authoritative game thread; workers receive snapshots only.

    New item effects emit mechanical payloads. Their NPC-facing rendering belongs
    to an independently approved narrative adapter, not this rules component.
    """

    def __init__(self, owner_id: str, inventory: Inventory, rng=None, *, guardian_scope="owner"):
        if guardian_scope not in {"owner", "body"}:
            raise ItemRuleError("Guardian protection requires owner or body scope")
        self._guardian_scope = guardian_scope
        self._body_protections: set[str] = set()
        if not owner_id or inventory.owner_id != owner_id:
            raise ItemRuleError("Item rules and inventory must have the same owner")
        self._owner_id = owner_id
        self._inventory = inventory
        self._namespace = uuid4().hex
        self._event_sequence = 0
        self._protection_armed = False
        self._pending_ballot_bonus = 0
        self._muffles: dict[str, MuffleEffect] = {}
        self._affinities: list[AffinityEffect] = []
        self._death_decisions: dict[str, tuple[tuple, DeathDecision]] = {}
        self._votes: dict[str, VoteSnapshot] = {}
        self._resolved_votes: dict[str, tuple[tuple, VoteResult]] = {}
        self._active_vote_id: str | None = None
        self._rng = rng if rng is not None else random.Random()
        self._activation_receipts: dict[str, tuple[tuple, tuple[ItemEvent, ...]]] = {}
        self._known_dead: set[str] = set()
        self._execution_stays: set[str] = set()
        self._execution_attempts: dict[str, DeathDecision] = {}
        self._proxy_voters: dict[str, int] = {}
        self._skip_next_vote = False
        self._early_vote_day: int | None = None
        self._reservations: dict[str, RoomReservation] = {}
        self._reserved_assignments: dict[str, RoomReservation] = {}
        self._traps: dict[str, RoomTrap] = {}
        self._curses: dict[str, BodyCurse] = {}
        self._entry_receipts: dict[str, tuple[tuple, EffectResolution]] = {}
        self._curse_receipts: dict[str, tuple[tuple, EffectResolution]] = {}
        self._prepared_note: PreparedNote | None = None
        self._marked_target: MarkedTarget | None = None
        self._bonus_actions = 0
        self._bonus_action_day: int | None = None
        self._bonus_receipts: dict[str, int] = {}
        self._bloodstains: dict[str, int] = {}
        self._spite: dict[str, ItemEvent] = {}
        self._blocked_voters: set[str] = set()
        self._majority_required = False
        self._coalition_subject_id: str | None = None
        self._shortlist: tuple[str, ...] | None = None
        self._reveal_first = False
        self._entry_chimes: dict[str, RoomPreparation] = {}
        self._peels: dict[str, RoomPreparation] = {}
        self._backwards_crown = False
        self._compulsory_attendance = False
        self._trap_probes: set[str] = set()
        self._sound_covers: dict[str, int] = {}
        self._sound_receipts: dict[str, tuple[str, int, bool]] = {}
        self._borrowed_time_actor: tuple[str, str] | None = None
        self._deferred_deaths: dict[str, DeferredDeath] = {}
        self._deadline_receipts: dict[str, tuple[tuple, EffectResolution]] = {}

    @property
    def owner_id(self) -> str:
        return self._owner_id

    @property
    def inventory(self) -> Inventory:
        return self._inventory

    @property
    def protection_armed(self) -> bool:
        return bool(self._body_protections) if self._guardian_scope == "body" else self._protection_armed

    @property
    def guardian_body_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._body_protections))

    @property
    def pending_ballot_bonus(self) -> int:
        return self._pending_ballot_bonus

    @property
    def reveal_first_armed(self) -> bool:
        return self._reveal_first

    @property
    def backwards_crown_armed(self) -> bool:
        return self._backwards_crown

    @property
    def compulsory_attendance_armed(self) -> bool:
        return self._compulsory_attendance

    @property
    def affinities(self) -> tuple[AffinityEffect, ...]:
        return tuple(self._affinities)

    @property
    def muffles(self) -> tuple[MuffleEffect, ...]:
        return tuple(self._muffles.values())

    @property
    def execution_stays(self) -> tuple[str, ...]:
        return tuple(sorted(self._execution_stays))

    @property
    def proxy_voters(self) -> Mapping[str, int]:
        return MappingProxyType(dict(self._proxy_voters))

    @property
    def blocked_voters(self) -> tuple[str, ...]:
        return tuple(sorted(self._blocked_voters))

    @property
    def coalition_subject_id(self) -> str | None:
        return self._coalition_subject_id

    @property
    def skip_next_vote(self) -> bool:
        return self._skip_next_vote

    @property
    def reservations(self) -> tuple[RoomReservation, ...]:
        return tuple(self._reservations.values())

    def reserved_room_assignments(self, day: int, bodies: Iterable[BodyState],
                                  available_rooms: Iterable[str]) -> Mapping[str, str]:
        body_map = _body_map(bodies)
        rooms = set(available_rooms)
        assigned = {}
        for body in body_map.values():
            reservation = self._reservations.get(body.mind_identity)
            if (reservation is not None and reservation.due_day == day and body.alive
                    and body.is_npc and body.body_id not in self._known_dead and reservation.room_id in rooms):
                assigned[body.body_id] = reservation.room_id
                self._reserved_assignments[body.body_id] = reservation
        return MappingProxyType(assigned)

    @property
    def traps(self) -> tuple[RoomTrap, ...]:
        return tuple(self._traps.values())

    @property
    def curses(self) -> tuple[BodyCurse, ...]:
        return tuple(self._curses.values())

    @property
    def prepared_note(self) -> PreparedNote | None:
        return self._prepared_note

    @property
    def marked_target(self) -> MarkedTarget | None:
        return self._marked_target

    @property
    def bonus_actions(self) -> int:
        return self._bonus_actions

    def _event(self, event_type: str, day: int, **values) -> ItemEvent:
        self._event_sequence += 1
        return ItemEvent(f"{self._namespace}:{self._event_sequence}", event_type, day,
                         owner_id=self.owner_id, **values)

    @property
    def bloodstained_body_ids(self) -> tuple[str, ...]:
        return tuple(self._bloodstains)

    @property
    def spite_effects(self) -> tuple[ItemEvent, ...]:
        return tuple(self._spite.values())

    def activation_item_id(self, activation_id: str | None) -> str | None:
        if not isinstance(activation_id, str):
            return None
        receipt = self._activation_receipts.get(activation_id)
        if receipt is None:
            return None
        return next((event.item_id for event in receipt[1] if event.event_type == "item_used"), None)

    def use_item(
        self,
        instance_id: str,
        context: ItemUseContext,
        target_body_id: str | None = None,
        *,
        room_id: str | None = None,
        secondary_body_id: str | None = None,
        message: str | None = None,
        drafts: DraftState | None = None,
        activation_id: str | None = None,
        target_instance_id: str | None = None,
        compiled_photograph: CompiledPhotograph | None = None,
    ) -> tuple[ItemEvent, ...]:
        if activation_id is not None and (not isinstance(activation_id, str) or not activation_id):
            raise ItemRuleError("An activation identifier must be a nonempty string")
        identity = (instance_id, context.day, context.phase, context.owner_id,
                    context.actor_body_id, target_body_id, secondary_body_id, room_id, message,
                    context.minute, context.body_rooms, tuple(context.known_target_body_ids), context.bank_slot_available, target_instance_id, compiled_photograph)
        if activation_id is not None and activation_id in self._activation_receipts:
            original, _events = self._activation_receipts[activation_id]
            if original != identity:
                raise ItemRuleError("This activation identifier already describes another use")
            return _replay_item_events(_events)
        if (context.phase not in {"conversation", "action"} or context.ai_busy or context.day < 1
                or context.owner_id != self.owner_id or self._active_vote_id is not None):
            raise ItemRuleError("Items can only be used at a conversation decision point")
        bodies = _body_map(context.bodies)
        actor = bodies.get(context.actor_body_id)
        if actor is None or not actor.alive or actor.body_id in self._known_dead:
            raise ItemRuleError("A living player is required to use an item")
        try:
            entry = self.inventory.get(instance_id)
        except InventoryError as error:
            raise ItemRuleError(str(error)) from None
        definition = ITEM_CATALOGUE[entry.item_id]
        if context.phase not in definition.phases:
            raise ItemRuleError("This item cannot be used in the current phase")
        banked_entry = None
        if entry.item_id == "pocket_dimension":
            if not context.bank_slot_available:
                raise ItemRuleError("Your bank slot is already occupied")
            try:
                banked_entry = self.inventory.get(target_instance_id)
            except InventoryError as error:
                raise ItemRuleError(str(error)) from None
            if banked_entry.item_id == "pocket_dimension":
                raise ItemRuleError("Choose another unused item to bank")
        elif target_instance_id is not None:
            raise ItemRuleError("This item does not take an inventory target")
        if entry.item_id == "borrowed_time" and self._borrowed_time_actor is not None:
            raise ItemRuleError("Borrowed Time is already armed")
        target = bodies.get(target_body_id) if target_body_id is not None else None
        if definition.target_kind in {"living_npc", "living_body", "living_npc_room", "living_npc_pair", "living_pair"}:
            known_guest = (entry.item_id == "dowsing_rod" and target is not None
                           and target.body_id in context.known_target_body_ids)
            if target is None or (not known_guest and (not target.alive or target.body_id in self._known_dead)):
                raise ItemRuleError("Choose a living body")
            if definition.target_kind in {"living_npc", "living_npc_room", "living_npc_pair"} and (not target.is_npc or target.body_id == actor.body_id):
                raise ItemRuleError("Choose a living suspect other than yourself")
        elif definition.target_kind == "dead_body":
            if target is None or (target.alive and target.body_id not in self._known_dead):
                raise ItemRuleError("Choose a dead body")
        elif target_body_id is not None:
            raise ItemRuleError("This item does not take a target")
        secondary = bodies.get(secondary_body_id) if secondary_body_id is not None else None
        if definition.target_kind in {"living_npc_pair", "living_pair"}:
            if (secondary is None or not secondary.alive or secondary.body_id in self._known_dead
                    or secondary.body_id == target.body_id):
                raise ItemRuleError("Choose a different living person as the second target")
            if entry.item_id == "letter_of_introduction" and (not secondary.is_npc or secondary.body_id == actor.body_id):
                raise ItemRuleError("Introduce two other living suspects")
        elif secondary_body_id is not None:
            raise ItemRuleError("This item does not take a second target")
        rooms = dict(context.body_rooms)
        if context.phase == "action" and definition.requires_copresence:
            participants = (actor, target, secondary)
            actor_room = rooms.get(actor.body_id)
            if actor_room is None or any(person is not None and rooms.get(person.body_id) != actor_room
                                         for person in participants):
                raise ItemRuleError("Everyone involved must be present in your current room")
        if entry.item_id == "dowsing_rod" and actor.body_id in rooms:
            raise ItemRuleError("Dowsing Rod requires you to be outside")
        if entry.item_id == "hot_potato" and not context.required_player_reply:
            raise ItemRuleError("Hot Potato requires a question you must answer")
        if entry.item_id == "false_moustache" and target.body_id == actor.body_id:
            raise ItemRuleError("Choose somebody else's appearance")
        if entry.item_id == "shortlist_stamp" and self._shortlist is not None:
            raise ItemRuleError("The next vote already has a shortlist")
        if entry.item_id == "show_of_hands" and self._reveal_first:
            raise ItemRuleError("The next vote already reveals ballots first")
        if entry.item_id == "long_stick" and actor.body_id in self._trap_probes:
            raise ItemRuleError("This body already has a prepared trap probe")
        due_night = context.day + (context.phase == "conversation")
        if entry.item_id == "thunder_bottle" and self._sound_covers.get(actor.body_id) == due_night:
            raise ItemRuleError("A sound cover is already prepared for this body and night")
        if entry.item_id in {"tin_can_chime", "banana_peel"}:
            effects = self._entry_chimes if entry.item_id == "tin_can_chime" else self._peels
            placement_room = rooms.get(actor.body_id)
            if placement_room is None:
                raise ItemRuleError("Place this item in your current room at night")
            if placement_room in effects:
                raise ItemRuleError("This room already has that preparation")
        loan_choices = ()
        if entry.item_id in {"loan_shark", "golden_handshake"}:
            if drafts is None or drafts.owner_id != self.owner_id:
                raise ItemRuleError("A loan requires your current run's item offers")
            if entry.item_id == "loan_shark" and drafts.pending_offer is not None:
                raise ItemRuleError("Choose or skip the current item offer first")
            owned = self.inventory.snapshot().item_ids
            loan_choices = tuple(item_id for item_id in drafts.eligible_item_ids
                                 if ITEM_CATALOGUE[item_id].rarity == "gold"
                                 and not ITEM_CATALOGUE[item_id].retired and item_id not in owned)
            if not loan_choices:
                raise ItemRuleError("There is no eligible unheld Legendary item to borrow")
        if entry.item_id == "backwards_crown" and self._backwards_crown:
            raise ItemRuleError("The next vote already has a Backwards Crown")
        if entry.item_id == "compulsory_attendance" and (self._compulsory_attendance or len([body for body in bodies.values() if body.alive and body.body_id not in self._known_dead]) < 2):
            raise ItemRuleError("Compulsory Attendance requires another living voter and an unmodified next vote")
        if entry.item_id == "blood_capsule" and target.body_id in self._bloodstains:
            raise ItemRuleError("This body is already bloodstained")
        if entry.item_id == "spite_powder" and target.mind_identity in self._spite:
            raise ItemRuleError("This suspect already has an active imposed resentment")
        if entry.item_id == "cold_feet" and target.body_id in self._blocked_voters:
            raise ItemRuleError("This suspect is already unable to vote")
        if entry.item_id == "majority_charter" and self._majority_required:
            raise ItemRuleError("A majority requirement is already armed")
        if entry.item_id == "coalition_contract" and self._coalition_subject_id is not None:
            raise ItemRuleError("Your ballot already follows another voter")
        if definition.target_kind in {"room", "living_npc_room"}:
            if room_id is None or room_id not in context.available_rooms:
                raise ItemRuleError("Choose a currently available room")
        elif room_id is not None:
            raise ItemRuleError("This item does not take a room")
        if definition.requires_message:
            if not isinstance(message, str) or not message.strip() or len(message) > 2000:
                raise ItemRuleError("Write a message between one and 2000 characters")
        elif message is not None:
            raise ItemRuleError("This item does not take a message")
        if entry.item_id == "room_reservation":
            occupied = sum(reservation.room_id == room_id and reservation.due_day == context.day + 1
                           and mind_id != target.mind_identity
                           and any(body.alive and body.body_id not in self._known_dead
                                   and body.mind_identity == mind_id for body in bodies.values())
                           for mind_id, reservation in self._reservations.items())
            if occupied >= 2:
                raise ItemRuleError("This room already has two reservations for next night")
        if entry.item_id == "muffle" and target.body_id in self._muffles:
            raise ItemRuleError("This suspect is already muffled")
        if entry.item_id == "guardian_angel" and self.guardian_protects(actor.body_id, self.owner_id):
            raise ItemRuleError("Guardian Angel protection is already armed")
        if entry.item_id == "stay_of_execution" and target.body_id in self._execution_stays:
            raise ItemRuleError("This body already has a stay of execution")
        if entry.item_id == "mail_in_ballot" and target.body_id in self._proxy_voters:
            raise ItemRuleError("This body's ballot is already reserved")
        if entry.item_id == "presidential_decree" and self._skip_next_vote:
            raise ItemRuleError("The next vote is already scheduled to be skipped")
        if entry.item_id == "pocket_gavel" and (context.required_player_reply or self._early_vote_day == context.day):
            raise ItemRuleError("Answer the required question before calling an early vote")
        if entry.item_id == "forged_note" and self._prepared_note is not None:
            raise ItemRuleError("A note is already prepared for your next victim")
        if entry.item_id == "watch_this_drive" and self._marked_target is not None:
            raise ItemRuleError("A target is already marked for next night")
        if entry.item_id == "booby_trap" and room_id in self._traps:
            raise ItemRuleError("This room already has a prepared trap")
        if entry.item_id == "occult_ritual" and any(
                curse.target_body_id == target.body_id and curse.due_day == context.day + 2
                for curse in self._curses.values()):
            raise ItemRuleError("This body is already cursed for that night")
        memory = None
        if entry.item_id == "listening_glass":
            views = {view.body_id: view for view in context.memory_views}
            if len(views) != len(context.memory_views):
                raise ItemRuleError("A body cannot have competing memory snapshots")
            records = views.get(target.body_id)
            experiences = records.experiences if records is not None and records.night == context.day else ()
            if not experiences:
                raise ItemRuleError("This suspect has no supplied experience from the latest night")
            memory = experiences[-1]
        if entry.item_id in {"lucky_match", "deep_pockets"}:
            if drafts is None or drafts.owner_id != self.owner_id:
                raise ItemRuleError("This item requires your current run's item offers")
            if entry.item_id == "lucky_match" and len(drafts.eligible_item_ids) <= 3:
                raise ItemRuleError("The run's pool has no alternative for a reroll")
            if entry.item_id == "deep_pockets" and (drafts.extra_pick_armed or len(drafts.eligible_item_ids) < 2):
                raise ItemRuleError("An extra nightly choice cannot be armed now")
        if definition.reusable and activation_id is None:
            raise ItemRuleError("A reusable activation requires a stable identifier")

        if entry.item_id == "deepfake_photo":
            if not isinstance(compiled_photograph, CompiledPhotograph):
                raise ItemRuleError("Compile the photograph scene before using this item")
            if compiled_photograph.source_digest != scene_digest(message):
                raise ItemRuleError("The compiled photograph describes a different scene")
            names = {body.label for body in context.bodies} | {body.perceived_name for body in context.bodies}
            if (not set(compiled_photograph.people) <= names
                    or not set(compiled_photograph.rooms) <= set(context.available_rooms)):
                raise ItemRuleError("The compiled photograph uses unknown public references")
        elif compiled_photograph is not None:
            raise ItemRuleError("This item does not take a compiled photograph")
        if not definition.reusable:
            self.inventory.consume(instance_id)
        values = {"item_id": entry.item_id, "actor_body_id": actor.body_id,
                  "target_body_id": target.body_id if target is not None else None,
                  "target_name": target.perceived_name if target is not None else None,
                  "phase": context.phase, "minute": context.minute,
                  "actor_room": rooms.get(actor.body_id)}
        consequences = ()
        if entry.item_id == "deepfake_photo":
            effect = self._event("photo_prepared", context.day, **values, message=compiled_photograph.description, due_day=context.day + 1)
        elif entry.item_id == "borrowed_time":
            self._borrowed_time_actor = (actor.body_id, actor.mind_identity)
            effect = self._event("borrowed_time_armed", context.day, **values)
        elif entry.item_id == "pocket_dimension":
            self.inventory.consume(banked_entry.instance_id)
            effect = self._event("pocket_item_banked", context.day, **values,
                                 message=banked_entry.item_id, target_instance_id=banked_entry.instance_id)
        elif entry.item_id == "cold_shower":
            self._spite.pop(target.mind_identity, None)
            effect = self._event("emotion_cleared", context.day, **values, recipient_mind_id=target.mind_identity)
        elif entry.item_id == "proposal_ring":
            effect = self._event("public_proposal", context.day, **values,
                                 subject_body_id=secondary.body_id, subject_name=secondary.perceived_name,
                                 recipient_mind_id=target.mind_identity, subject_mind_id=secondary.mind_identity)
        elif entry.item_id == "shortlist_stamp":
            self._shortlist = (target.body_id, secondary.body_id)
            effect = self._event("shortlist_armed", context.day, **values, target_body_ids=self._shortlist)
        elif entry.item_id == "show_of_hands":
            self._reveal_first = True
            effect = self._event("show_of_hands_armed", context.day, **values)
        elif entry.item_id == "dowsing_rod":
            effect = self._event("guest_located", context.day, **values, room_id=rooms.get(target.body_id) if target.alive and target.body_id not in self._known_dead else None)
        elif entry.item_id in {"tin_can_chime", "banana_peel"}:
            effects = self._entry_chimes if entry.item_id == "tin_can_chime" else self._peels
            placement_room = rooms[actor.body_id]
            effects[placement_room] = RoomPreparation(context.day, actor.mind_identity, actor.body_id)
            kind = "entry_chime_prepared" if entry.item_id == "tin_can_chime" else "peel_prepared"
            effect = self._event(kind, context.day, **values, room_id=placement_room, due_day=context.day)
        elif entry.item_id == "thunder_bottle":
            self._sound_covers[actor.body_id] = due_night
            effect = self._event("sound_cover_armed", context.day, **values, due_day=due_night)
        elif entry.item_id == "tea_service":
            effect = self._event("tea_started", context.day, **values, recipient_mind_id=target.mind_identity)
        elif entry.item_id == "long_stick":
            self._trap_probes.add(actor.body_id)
            effect = self._event("trap_probe_armed", context.day, **values)
        elif entry.item_id == "loan_shark":
            offer = drafts.offer_legendary_loan(self.inventory.snapshot())
            effect = self._event("legendary_loan_offered", context.day, **values, offer_id=offer.offer_id)
        elif entry.item_id == "golden_handshake":
            granted = self.inventory.grant(self._rng.choice(loan_choices))
            effect = self._event("legendary_gift_granted", context.day, **values,
                                 message=granted.item_id, granted_instance_id=granted.instance_id)
        elif entry.item_id == "backwards_crown":
            self._backwards_crown = True
            effect = self._event("backwards_crown_armed", context.day, **values,
                                 public_text="At the next actual vote, the living nominee with the fewest weighted votes, including zero, is executed. Ties execute nobody.")
        elif entry.item_id == "compulsory_attendance":
            self._compulsory_attendance = True
            effect = self._event("compulsory_attendance_armed", context.day, **values,
                                 public_text="At the next actual vote, every eligible voter must choose another living body. Nobody may abstain.")
        elif entry.item_id == "straw_poll":
            effect = self._event("poll_requested", context.day, **values)
        elif entry.item_id == "can_of_laughter":
            effect = self._event("laughter_requested", context.day, **values, recipient_mind_id=target.mind_identity)
        elif entry.item_id == "hot_potato":
            effect = self._event("question_delegated", context.day, **values, recipient_mind_id=target.mind_identity)
        elif entry.item_id == "round_robin_bell":
            effect = self._event("round_robin_armed", context.day, **values)
        elif entry.item_id == "false_moustache":
            effect = self._event("appearance_copy_requested", context.day, **values)
        elif entry.item_id == "blood_capsule":
            self._bloodstains[target.body_id] = context.day + 1
            effect = self._event("body_bloodstained", context.day, **values,
                                 public_text=f"{target.perceived_name}'s clothes are visibly bloodstained.",
                                 due_day=context.day + 1)
        elif entry.item_id in {"spite_powder", "red_glove", "cupids_dare", "letter_of_introduction"}:
            event_type = {"spite_powder": "spite_applied", "red_glove": "public_punch",
                          "cupids_dare": "public_kiss", "letter_of_introduction": "people_introduced"}[entry.item_id]
            public_text = None
            if entry.item_id == "red_glove":
                public_text = f"{target.perceived_name} punches {secondary.perceived_name}. Nobody is killed or incapacitated."
            elif entry.item_id == "cupids_dare":
                public_text = f"{target.perceived_name} abruptly kisses {secondary.perceived_name}."
            elif entry.item_id == "letter_of_introduction":
                public_text = f"{actor.perceived_name} introduces {target.perceived_name} and {secondary.perceived_name}."
            effect = self._event(event_type, context.day, **values,
                                 subject_body_id=secondary.body_id, subject_name=secondary.perceived_name,
                                 recipient_mind_id=target.mind_identity, subject_mind_id=secondary.mind_identity,
                                 public_text=public_text, due_day=context.day + 1 if entry.item_id == "spite_powder" else None)
            if entry.item_id == "spite_powder":
                self._spite[target.mind_identity] = effect
        elif entry.item_id == "cold_feet":
            self._blocked_voters.add(target.body_id)
            effect = self._event("ballot_blocked", context.day, **values,
                                 public_text=f"{target.perceived_name} cannot cast a ballot at the next vote.")
        elif entry.item_id == "majority_charter":
            self._majority_required = True
            effect = self._event("majority_charter_armed", context.day, **values,
                                 public_text="The next execution requires more than half of eligible voting weight.")
        elif entry.item_id == "coalition_contract":
            self._coalition_subject_id = target.body_id
            effect = self._event("coalition_armed", context.day, **values,
                                 public_text=f"{actor.perceived_name}'s next ballot will follow {target.perceived_name}'s ballot.")
        elif entry.item_id == "banana":
            disposition = BANANA_DISPOSITION.format(giver=actor.perceived_name, day=context.day)
            self._affinities.append(AffinityEffect(context.day, target.body_id, actor.body_id, disposition))
            effect = self._event("banana_given", context.day, **values,
                                 subject_body_id=actor.body_id,
                                 public_text=BANANA_PUBLIC.format(giver=actor.perceived_name, recipient=target.perceived_name),
                                 disposition_text=disposition, recipient_mind_id=target.mind_identity)
        elif entry.item_id == "muffle":
            self._muffles[target.body_id] = MuffleEffect(target.body_id, context.day, context.day + 1)
            effect = self._event("muffle_applied", context.day, **values, private_text=MUFFLE_PRIVATE,
                                 recipient_mind_id=target.mind_identity)
        elif entry.item_id == "soul":
            effect = self._event("soul_exchange_requested", context.day, **values,
                                 recipient_mind_id=target.mind_identity, due_day=context.day + 1)
        elif entry.item_id == "mass_discombobulator":
            effect = self._event("npc_recollections_cleared", context.day, **values)
        elif entry.item_id == "love_potion":
            self._spite.pop(target.mind_identity, None)
            effect = self._event("love_potion_applied", context.day, **values,
                                 subject_body_id=actor.body_id, giver_label=actor.perceived_name,
                                 recipient_mind_id=target.mind_identity)
        elif entry.item_id == "spare_paper":
            self._pending_ballot_bonus += 2
            effect = self._event("extra_ballots_added", context.day, **values)
        elif entry.item_id == "guardian_angel":
            if self._guardian_scope == "body":
                self._body_protections.add(actor.body_id)
            else:
                self._protection_armed = True
            effect = self._event("guardian_armed", context.day, **values)
        elif entry.item_id == "room_reservation":
            self._reservations[target.mind_identity] = RoomReservation(target.mind_identity, room_id, context.day + 1)
            effect = self._event("room_reserved", context.day, **values, room_id=room_id, due_day=context.day + 1)
        elif entry.item_id == "lucky_match":
            drafts.add_rerolls(3)
            effect = self._event("reroll_added", context.day, **values, amount=3)
        elif entry.item_id == "deep_pockets":
            drafts.arm_extra_pick()
            effect = self._event("extra_pick_armed", context.day, **values, amount=2)
        elif entry.item_id == "pocket_gavel":
            self._early_vote_day = context.day
            effect = self._event("early_vote_requested", context.day, **values)
        elif entry.item_id == "stay_of_execution":
            self._execution_stays.add(target.body_id)
            effect = self._event("execution_stay_armed", context.day, **values)
        elif entry.item_id == "mail_in_ballot":
            self._proxy_voters[target.body_id] = context.day
            effect = self._event("proxy_ballot_reserved", context.day, **values)
        elif entry.item_id == "presidential_decree":
            self._skip_next_vote = True
            effect = self._event("vote_skip_armed", context.day, **values)
        elif entry.item_id == "forged_note":
            self._prepared_note = PreparedNote(message, actor.body_id, context.day)
            effect = self._event("note_prepared", context.day, **values, message=message)
        elif entry.item_id == "watch_this_drive":
            self._marked_target = MarkedTarget(target.body_id, context.day + 1)
            effect = self._event("target_marked", context.day, **values, due_day=context.day + 1)
        elif entry.item_id == "booby_trap":
            effect_id = uuid4().hex
            self._traps[room_id] = RoomTrap(effect_id, room_id, self.owner_id, actor.body_id, context.day + 1, actor.mind_identity)
            effect = self._event("room_trap_prepared", context.day, **values,
                                 room_id=room_id, due_day=context.day + 1)
        elif entry.item_id == "occult_ritual":
            effect_id = uuid4().hex
            self._curses[effect_id] = BodyCurse(effect_id, target.body_id, self.owner_id,
                                              actor.body_id, context.day + 2)
            effect = self._event("body_cursed", context.day, **values, due_day=context.day + 2)
        elif entry.item_id in {"throw_voice", "dark_whisper", "divine_revelation"}:
            kind, origin = {
                "throw_voice": ("apparent_speech", "projected_voice"),
                "dark_whisper": ("apparent_speech", "paranormal_voice"),
                "divine_revelation": ("private_revelation", "apparent_divine_voice"),
            }[entry.item_id]
            observation = {}
            if entry.item_id == "throw_voice":
                observation["private_text"] = THROW_VOICE_PRIVATE.format(message=message)
                observation["recipient_mind_id"] = target.mind_identity
            elif entry.item_id == "divine_revelation":
                observation["private_text"] = DIVINE_REVELATION_PRIVATE.format(message=message)
                observation["recipient_mind_id"] = target.mind_identity
            else:
                observation["public_text"] = DARK_WHISPER_PUBLIC.format(
                    apparent_speaker=target.perceived_name, subject_pronoun=target.subject_pronoun,
                    speak_verb="speak" if target.subject_pronoun == "they" else "speaks", message=message)
            effect = self._event(kind, context.day, **values, message=message, origin=origin, **observation)
        elif entry.item_id == "listening_glass":
            effect = self._event("private_memory_revealed", context.day, **values,
                                 message=memory.text, observed_day=memory.round_number,
                                 observed_source=memory.source, origin="recorded_perception")
        elif entry.item_id in {"revolver", "lucky_coin", "spin_the_dagger"}:
            if entry.item_id == "lucky_coin":
                loser = self._rng.choice((actor, target))
            elif entry.item_id == "spin_the_dagger":
                loser = self._rng.choice(tuple(body for body in bodies.values()
                                               if body.alive and body.body_id not in self._known_dead))
            else:
                loser = target
            cause = DeathCause.GAMBLE if entry.item_id != "revolver" else DeathCause.ATTACK
            decision = self.attempt_death(
                "item:" + (activation_id or uuid4().hex), loser, context.day,
                self.owner_id if loser.body_id == actor.body_id else None, cause=cause,
                caused_by_owner_id=self.owner_id, phase=context.phase)
            public_text = None
            if entry.item_id == "revolver":
                public_text = f"{actor.perceived_name} fires a revolver at {target.perceived_name}."
            elif entry.item_id == "spin_the_dagger":
                public_text = (
                    f"{actor.perceived_name} takes a dagger from their pocket, lays it flat on the ground and spins it.\n\n"
                    f"The blade slows until its point settles on {loser.perceived_name}.\n\n"
                    f"Without a word, {loser.perceived_name} reaches for the dagger. They turn the blade towards themselves "
                    "and drive it into their body.")
            effect = self._event("immediate_death_resolved", context.day, **values,
                                 subject_body_id=loser.body_id, death_decision=decision,
                                 public_text=public_text)
            consequences = decision.events
            if entry.item_id == "spin_the_dagger" and decision.protection_item_id == "guardian_angel":
                observation_values = {**values, "target_body_id": loser.body_id,
                                      "target_name": loser.perceived_name}
                consequences += (self._event("item_observation", context.day, **observation_values,
                                             public_text="The dagger is gone. There is no stab wound."),)
        else:
            raise AssertionError("A registered item has no effect implementation")
        events = (effect, *consequences, self._event("item_used", context.day, **values))
        if activation_id is not None:
            self._activation_receipts[activation_id] = identity, events
        return events

    def can_open_vote(self, context: ItemUseContext, conversation_entries: int = 0, minimum: int = 0,
                      *, discussion_ready: bool | None = None) -> bool:
        if discussion_ready is not None and type(discussion_ready) is not bool:
            raise ValueError("Discussion readiness must be boolean")
        ready = conversation_entries >= minimum if discussion_ready is None else discussion_ready
        actor = next((body for body in context.bodies if body.body_id == context.actor_body_id), None)
        return (context.phase == "conversation" and not context.ai_busy and not context.required_player_reply
                and context.owner_id == self.owner_id and context.day >= 1
                and actor is not None and actor.alive and actor.body_id not in self._known_dead
                and self._active_vote_id is None
                and (ready or self._early_vote_day == context.day))

    def consume_bonus_action(self, action_id: str, day: int) -> bool:
        if not isinstance(action_id, str) or not action_id:
            raise ItemRuleError("An extra action requires a stable identifier")
        if action_id in self._bonus_receipts:
            if self._bonus_receipts[action_id] != day:
                raise ItemRuleError("This extra action belongs to another night")
            return False
        if self._bonus_actions < 1 or self._bonus_action_day != day:
            raise ItemRuleError("There is no extra action available for this night")
        self._bonus_actions -= 1
        self._bonus_receipts[action_id] = day
        return True

    def _on_kill(self, decision: DeathDecision, corpse: BodyState, phase: str | None, room_id: str | None) -> tuple[ItemEvent, ...]:
        events = []
        if not corpse.is_npc or decision.cause == DeathCause.EXECUTION:
            return ()
        reservation = next((value for value in self._reserved_assignments.values()
                            if value.mind_id == corpse.mind_identity), None)
        if (reservation is not None and phase == "action" and reservation.due_day == decision.day
                and reservation.room_id == room_id):
            events.append(self._event("reserved_room_kill", decision.day, item_id="room_reservation",
                                      target_body_id=corpse.body_id, room_id=room_id))
        if self._prepared_note is not None:
            note = self._prepared_note
            self._prepared_note = None
            events.append(self._event("prepared_note_bound", decision.day, item_id="forged_note",
                                      actor_body_id=note.actor_body_id, target_body_id=corpse.body_id,
                                      message=note.message, target_name=corpse.perceived_name))
        if (self._marked_target is not None and phase == "action"
                and self._marked_target.due_day == decision.day
                and self._marked_target.target_body_id == corpse.body_id):
            self._marked_target = None
            self._bonus_actions += 1
            self._bonus_action_day = decision.day
            events.append(self._event("extra_action_earned", decision.day, item_id="watch_this_drive",
                                      target_body_id=corpse.body_id, amount=1, due_day=decision.day))
        return tuple(events)

    @staticmethod
    def _owners(owners: Mapping[str, str] | None, bodies: Mapping[str, BodyState]) -> dict[str, str]:
        values = {} if owners is None else dict(owners)
        if any(body_id not in bodies or not isinstance(owner, str) or not owner
               for body_id, owner in values.items()):
            raise ItemRuleError("Ownership must identify supplied bodies and nonempty owners")
        return values

    def resolve_entry(
        self, entry_id: str, room_id: str, entrants: Iterable[BodyState], day: int,
        *, owners: Mapping[str, str] | None = None, minute: int | None = None,
    ) -> EffectResolution:
        bodies = _body_map(entrants)
        ownership = self._owners(owners, bodies)
        if not isinstance(entry_id, str) or not entry_id or not room_id or day < 1 or not bodies:
            raise ItemRuleError("A room entry requires an identifier, a room, a day and entrants")
        if minute is not None and (type(minute) is not int or minute < 0):
            raise ItemRuleError("An entry timestamp requires a nonnegative minute")
        identity = (room_id, day, tuple(sorted((body.body_id, body.label, body.is_npc, body.mind_identity,
                                               body.perceived_name) for body in bodies.values())),
                    tuple(sorted(ownership.items())), minute)
        if entry_id in self._entry_receipts:
            previous, original = self._entry_receipts[entry_id]
            if previous != identity:
                raise ItemRuleError("This entry identifier already describes another group")
            return original.as_replay()
        if any(not body.alive or body.body_id in self._known_dead for body in bodies.values()):
            raise ItemRuleError("Only living bodies can enter a room")
        trap = self._traps.get(room_id)
        events = []
        if room_id in self._entry_chimes and self._entry_chimes[room_id].armed_day <= day:
            preparation = self._entry_chimes[room_id]
            del self._entry_chimes[room_id]
            entrant = next(iter(bodies.values()))
            events.append(self._event("entry_chime_triggered", day, item_id="tin_can_chime",
                                      room_id=room_id, target_body_id=entrant.body_id,
                                      target_name=entrant.perceived_name, recipient_mind_id=entrant.mind_identity,
                                      phase="action", minute=minute, origin=preparation.owner_mind_id))
        probe = next((body for body in bodies.values() if body.body_id in self._trap_probes), None)
        if trap is not None and trap.armed_day <= day and probe is not None:
            del self._traps[room_id]
            self._trap_probes.remove(probe.body_id)
            events.append(self._event("room_trap_disarmed", day, item_id="long_stick", room_id=room_id,
                                      actor_body_id=probe.body_id, target_body_id=probe.body_id,
                                      target_name=probe.perceived_name, recipient_mind_id=probe.mind_identity,
                                      phase="action", minute=minute))
            trap = None
        if trap is None or trap.armed_day > day:
            decisions = ()
        else:
            del self._traps[room_id]
            decisions = tuple(self.attempt_death(
                f"trap:{trap.effect_id}:{body.body_id}", body, day, ownership.get(body.body_id),
                cause=DeathCause.TRAP, source_id=entry_id,
                caused_by_owner_id=trap.owner_id, phase="action", room_id=room_id)
                for body in sorted(bodies.values(), key=lambda value: value.body_id))
            for entrant in bodies.values():
                events.append(self._event("room_trap_triggered", day, item_id="booby_trap",
                                          actor_body_id=trap.actor_body_id, room_id=room_id,
                                          target_body_id=entrant.body_id, target_name=entrant.perceived_name,
                                          recipient_mind_id=entrant.mind_identity, origin=trap.owner_mind_id,
                                          phase="action", minute=minute))
            events.extend(event for decision in decisions for event in decision.events)
        if room_id in self._peels and self._peels[room_id].armed_day <= day:
            preparation = self._peels[room_id]
            survivor = next((body for body in bodies.values() if body.body_id not in self._known_dead), None)
            if survivor is not None:
                del self._peels[room_id]
                events.append(self._event("entrant_slipped", day, item_id="banana_peel", room_id=room_id,
                                          target_body_id=survivor.body_id, target_name=survivor.perceived_name,
                                          recipient_mind_id=survivor.mind_identity, phase="action", minute=minute, origin=preparation.owner_mind_id))
        result = EffectResolution(decisions, tuple(events))
        self._entry_receipts[entry_id] = identity, result
        return result

    def resolve_due_curses(
        self, phase_id: str, day: int, bodies: Iterable[BodyState],
        *, owners: Mapping[str, str] | None = None,
    ) -> EffectResolution:
        body_map = _body_map(bodies)
        ownership = self._owners(owners, body_map)
        if not isinstance(phase_id, str) or not phase_id or day < 1:
            raise ItemRuleError("A curse boundary requires a stable identifier and day")
        identity = (day, tuple(sorted((body.body_id, body.label, body.is_npc) for body in body_map.values())),
                    tuple(sorted(ownership.items())))
        if phase_id in self._curse_receipts:
            previous, original = self._curse_receipts[phase_id]
            if previous != identity:
                raise ItemRuleError("This boundary identifier already describes another state")
            return original.as_replay()
        due = sorted((curse for curse in self._curses.values() if curse.due_day <= day),
                     key=lambda curse: curse.due_day)
        if any(curse.target_body_id not in body_map for curse in due):
            raise ItemRuleError("Every due curse requires its target body snapshot")
        decisions, events = [], []
        for curse in due:
            body = body_map[curse.target_body_id]
            decision = self.attempt_death(
                "curse:" + curse.effect_id, body, day, ownership.get(body.body_id),
                cause=DeathCause.CURSE, source_id=phase_id,
                caused_by_owner_id=curse.owner_id, phase="action")
            del self._curses[curse.effect_id]
            decisions.append(decision)
            events.append(self._event("body_curse_resolved", day, item_id="occult_ritual",
                                      actor_body_id=curse.actor_body_id, target_body_id=body.body_id,
                                      death_decision=decision))
            events.extend(decision.events)
        result = EffectResolution(tuple(decisions), tuple(events))
        self._curse_receipts[phase_id] = identity, result
        return result

    def is_muffled(self, body_id: str) -> bool:
        return body_id in self._muffles

    def consume_sound_cover(self, attack_id: str, body_id: str, day: int) -> bool:
        """Return the original masking decision on retries without spending another charge."""
        if not isinstance(attack_id, str) or not attack_id or not body_id or type(day) is not int or day < 1:
            raise ItemRuleError("Sound cover requires a stable attack, body and night")
        if attack_id in self._sound_receipts:
            previous_body, previous_day, covered = self._sound_receipts[attack_id]
            if (previous_body, previous_day) != (body_id, day):
                raise ItemRuleError("This sound receipt describes another attack")
            return covered
        covered = self._sound_covers.get(body_id) == day
        if covered:
            del self._sound_covers[body_id]
        self._sound_receipts[attack_id] = (body_id, day, covered)
        return covered

    def current_nominee_ids(self, bodies: Iterable[BodyState]) -> tuple[str, ...]:
        living = tuple(body.body_id for body in _body_map(bodies).values()
                       if body.alive and body.body_id not in self._known_dead)
        chosen = tuple(body_id for body_id in (self._shortlist or ()) if body_id in living)
        return chosen or living

    def speech_override(self, body_id: str) -> SpeechProposal | None:
        if body_id in self._muffles:
            return SpeechProposal(None, MUFFLED_SPEECH)
        return None

    def begin_night(self, day: int, bodies: Iterable[BodyState]) -> tuple[ItemEvent, ...]:
        if day < 1 or self._active_vote_id is not None:
            raise ItemRuleError("The next night cannot begin before voting is resolved")
        snapshots = _body_map(bodies)
        living = {body_id for body_id, body in snapshots.items() if body.alive and body_id not in self._known_dead}
        living_minds = {body.mind_identity for body in snapshots.values() if body.body_id in living}
        self._sound_covers = {body: due for body, due in self._sound_covers.items() if due >= day and body in living}
        self._trap_probes.intersection_update(living)
        self._reservations = {mind: reservation for mind, reservation in self._reservations.items()
                              if mind in living_minds and reservation.due_day >= day}
        self._reserved_assignments = {body_id: reservation for body_id, reservation in self._reserved_assignments.items()
                                      if body_id in living and reservation.due_day >= day}
        self._proxy_voters = {body_id: round_number for body_id, round_number in self._proxy_voters.items()
                              if round_number >= day}
        if self._early_vote_day is not None and self._early_vote_day < day:
            self._early_vote_day = None
        if self._marked_target is not None and self._marked_target.due_day < day:
            self._marked_target = None
        if self._bonus_action_day is not None and self._bonus_action_day < day:
            self._bonus_actions = 0
            self._bonus_action_day = None
        events = []
        for body_id, expires_day in tuple(self._bloodstains.items()):
            if expires_day <= day:
                del self._bloodstains[body_id]
                if body_id in living:
                    events.append(self._event("bloodstain_cleared", day, item_id="blood_capsule",
                                              target_body_id=body_id, target_name=snapshots[body_id].perceived_name))
        for mind_id, effect in tuple(self._spite.items()):
            if effect.due_day <= day:
                del self._spite[mind_id]
                if mind_id in living_minds:
                    events.append(self._event("spite_expired", day, item_id="spite_powder",
                                              recipient_mind_id=mind_id, subject_name=effect.subject_name))
        for body_id, effect in tuple(self._muffles.items()):
            if effect.expires_day <= day:
                del self._muffles[body_id]
                if body_id in living:
                    events.append(self._event("muffle_expired", day, item_id="muffle",
                                              target_body_id=body_id, private_text=MUFFLE_EXPIRED,
                                              recipient_mind_id=snapshots[body_id].mind_identity,
                                              target_name=snapshots[body_id].perceived_name))
        return tuple(events)

    def guardian_protects(self, body_id: str, target_owner_id: str | None = None) -> bool:
        return (body_id in self._body_protections if self._guardian_scope == "body"
                else self._protection_armed and target_owner_id == self.owner_id)

    def intercept_guardian(self, attempt_id: str, target: BodyState, day: int,
                           target_owner_id: str | None = None) -> DeathDecision | None:
        """Resolve protection alone; an unprotected target never enters the death path."""
        if not attempt_id or day < 1:
            raise ItemRuleError("A protection attempt requires an identifier and a day")
        previous = self._death_decisions.get(attempt_id)
        if previous is not None:
            if previous[1].protection_item_id != "guardian_angel":
                raise ItemRuleError("This attempt already describes another death resolution")
            return self.attempt_death(attempt_id, target, day, target_owner_id)
        if (not target.alive or target.body_id in self._known_dead
                or not self.guardian_protects(target.body_id, target_owner_id)):
            return None
        return self.attempt_death(attempt_id, target, day, target_owner_id)

    def attempt_death(
        self,
        attempt_id: str,
        target: BodyState,
        day: int,
        target_owner_id: str | None = None,
        *,
        cause: DeathCause = DeathCause.ATTACK,
        source_id: str | None = None,
        caused_by_owner_id: str | None = None,
        phase: str | None = None,
        room_id: str | None = None,
    ) -> DeathDecision:
        """Resolve once and preserve stable events for idempotent world application."""
        if not attempt_id or day < 1:
            raise ItemRuleError("A death attempt requires an identifier and a day")
        try:
            cause = DeathCause(cause)
        except (TypeError, ValueError):
            raise ItemRuleError("A death attempt requires a known cause") from None
        if source_id is not None and (not isinstance(source_id, str) or not source_id):
            raise ItemRuleError("A death source identifier must be a nonempty string")
        if caused_by_owner_id is not None and (not isinstance(caused_by_owner_id, str) or not caused_by_owner_id
                                               or phase not in {"action", "conversation", "voting"}):
            raise ItemRuleError("A caused death requires its owner and phase")
        identity = (target.body_id, target.label, day, target_owner_id, cause, source_id, caused_by_owner_id, phase, room_id)
        if attempt_id in self._death_decisions:
            original_identity, original = self._death_decisions[attempt_id]
            if identity != original_identity:
                raise ItemRuleError("This death attempt has already been resolved for another target")
            return replace(original, is_new=False)
        if cause == DeathCause.EXECUTION:
            resolved = self._resolved_votes.get(source_id)
            if (resolved is None or resolved[1].outcome != "execution"
                    or resolved[1].executed_body_id != target.body_id
                    or self._votes[source_id].day != day):
                raise ItemRuleError("An execution must identify its resolved vote and selected body")
            if source_id in self._execution_attempts:
                original = self._execution_attempts[source_id]
                if self._death_decisions[original.attempt_id][0] != identity:
                    raise ItemRuleError("This execution has already resolved with another identity")
                self._death_decisions[attempt_id] = identity, original
                return replace(original, is_new=False)
        events = ()
        protection = None
        if not target.alive or target.body_id in self._known_dead:
            outcome = "already_dead"
        elif cause == DeathCause.EXECUTION and target.body_id in self._votes[source_id].execution_stays:
            outcome = "prevented"
            protection = "stay_of_execution"
            events = (self._event("execution_stayed", day, item_id=protection, target_body_id=target.body_id,
                                  target_name=target.perceived_name),)
        elif self.guardian_protects(target.body_id, target_owner_id):
            if self._guardian_scope == "body":
                self._body_protections.remove(target.body_id)
            else:
                self._protection_armed = False
            outcome = "prevented"
            protection = "guardian_angel"
            events = (self._event("guardian_intervened", day, item_id="guardian_angel",
                                  target_body_id=target.body_id, target_name=target.perceived_name,
                                  recipient_mind_id=target.mind_identity,
                                  phase=phase, room_id=room_id,
                                  public_text=GUARDIAN_PUBLIC.format(target=target.perceived_name)),)
        elif (self._borrowed_time_actor is not None and cause == DeathCause.ATTACK
              and caused_by_owner_id == self.owner_id and phase == "action"
              and target_owner_id != self.owner_id and target.mind_identity != self._borrowed_time_actor[1]
              and target.body_id not in self._deferred_deaths):
            actor_body, actor_mind = self._borrowed_time_actor
            self._borrowed_time_actor = None
            pending = DeferredDeath(attempt_id, target.body_id, day + 1, actor_body, actor_mind, source_id)
            self._deferred_deaths[target.body_id] = pending
            outcome = "deferred"
            events = (self._event("borrowed_time_deferred", day, item_id="borrowed_time",
                                  target_body_id=target.body_id, target_name=target.perceived_name,
                                  recipient_mind_id=target.mind_identity, actor_body_id=actor_body,
                                  subject_mind_id=actor_mind, room_id=room_id, due_day=day + 1,
                                  phase="action", origin=source_id),)
        else:
            outcome = "killed"
            self._known_dead.add(target.body_id)
        decision = DeathDecision(attempt_id, target.body_id, outcome, True, events,
                                 cause, source_id, protection, day)
        if decision.killed and caused_by_owner_id == self.owner_id:
            decision = replace(decision, events=(*decision.events, *self._on_kill(decision, target, phase, room_id)))
        if decision.killed:
            self._deferred_deaths.pop(target.body_id, None)
            self._reservations.pop(target.mind_identity, None)
            self._reserved_assignments.pop(target.body_id, None)
        self._death_decisions[attempt_id] = identity, decision
        if cause == DeathCause.EXECUTION:
            self._execution_attempts[source_id] = decision
        return decision

    @property
    def deferred_deaths(self) -> tuple[DeferredDeath, ...]:
        return tuple(self._deferred_deaths.values())

    def resolve_borrowed_time_at_night_end(self, boundary_id: str, day: int,
                                         bodies: Iterable[BodyState], *,
                                         owners: Mapping[str, str] | None = None) -> EffectResolution:
        body_map = _body_map(bodies)
        ownership = self._owners(owners, body_map)
        if not isinstance(boundary_id, str) or not boundary_id or type(day) is not int or day < 1:
            raise ItemRuleError("A night end requires a stable identifier and day")
        identity = (day, tuple(sorted((body.body_id, body.label, body.mind_identity) for body in body_map.values())),
                    tuple(sorted(ownership.items())))
        if boundary_id in self._deadline_receipts:
            previous, result = self._deadline_receipts[boundary_id]
            if previous != identity:
                raise ItemRuleError("This night-end identifier describes another state")
            return result.as_replay()
        due = tuple(pending for pending in self._deferred_deaths.values() if pending.due_day <= day)
        if any(pending.target_body_id not in body_map for pending in due):
            raise ItemRuleError("Every deferred deadline requires its target body snapshot")
        decisions, events = [], []
        for pending in due:
            body = body_map[pending.target_body_id]
            decision = self.attempt_death("borrowed:" + pending.effect_id, body, day,
                                          ownership.get(body.body_id), cause=pending.original_cause,
                                          source_id=pending.original_source_id, caused_by_owner_id=self.owner_id,
                                          phase="action")
            self._deferred_deaths.pop(body.body_id, None)
            decisions.append(decision)
            events.append(self._event("borrowed_time_resolved", day, item_id="borrowed_time",
                                      target_body_id=body.body_id, actor_body_id=pending.actor_body_id,
                                      subject_mind_id=pending.actor_mind_id, origin=pending.original_source_id,
                                      death_decision=decision))
            events.extend(decision.events)
        result = EffectResolution(tuple(decisions), tuple(events))
        self._deadline_receipts[boundary_id] = (identity, result)
        return result

    def open_vote(
        self,
        vote_id: str,
        voter_bodies: Iterable[BodyState],
        owner_body_id: str,
        *,
        day: int,
        proxy_ballots: Mapping[str, str] | None = None,
    ) -> VoteSnapshot:
        bodies = tuple(sorted(_body_map(voter_bodies).values(), key=lambda body: body.body_id))
        if not vote_id or day < 1 or not bodies or any(not body.alive or body.body_id in self._known_dead for body in bodies):
            raise ItemRuleError("Voting requires a valid identifier and living voters")
        if owner_body_id not in {body.body_id for body in bodies}:
            raise ItemRuleError("The player's current body must be among the voters")
        if vote_id in self._votes:
            snapshot = self._votes[vote_id]
            if (snapshot.voter_bodies, snapshot.owner_body_id, snapshot.day) != (bodies, owner_body_id, day):
                raise ItemRuleError("This vote has already opened with different voters")
            if proxy_ballots is not None and dict(proxy_ballots) != dict(snapshot.proxy_votes):
                raise ItemRuleError("This vote has already opened with different proxy ballots")
            return snapshot
        if self._active_vote_id is not None:
            raise ItemRuleError("Resolve the current vote before opening another")
        voters = {body.body_id for body in bodies}
        nominees = self.current_nominee_ids(bodies)
        proxies = {} if proxy_ballots is None else dict(proxy_ballots)
        expected_proxies = {body_id for body_id, round_number in self._proxy_voters.items()
                            if round_number == day and body_id in voters and body_id not in self._blocked_voters}
        if self._skip_next_vote:
            if proxies:
                raise ItemRuleError("A skipped vote does not take proxy ballots")
        elif (set(proxies) != expected_proxies
              or any(not isinstance(target, str) or target == voter
                     or (self._compulsory_attendance and target == "NONE" and any(nominee != voter for nominee in nominees))
                     or (target != "NONE" and target not in nominees) for voter, target in proxies.items())):
            raise ItemRuleError("Choose one legal proxy ballot for each reserved living voter")
        snapshot = VoteSnapshot(
            vote_id, bodies, owner_body_id, day,
            0 if self._skip_next_vote else self._pending_ballot_bonus,
            tuple(sorted(proxies.items())),
            () if self._skip_next_vote else tuple(sorted(self._execution_stays & voters)),
            self._skip_next_vote,
            tuple(sorted(self._blocked_voters & voters)), self._majority_required,
            self._coalition_subject_id if self._coalition_subject_id in voters else None,
            nominees, self._reveal_first,
            self._shortlist is not None and not any(body_id in voters for body_id in self._shortlist),
            self._backwards_crown, self._compulsory_attendance and len(bodies) > 1)
        self._votes[vote_id] = snapshot
        self._active_vote_id = vote_id
        return snapshot

    def resolve_vote(self, vote_id: str, ballots: Mapping[str, str]) -> VoteResult:
        snapshot = self._votes.get(vote_id)
        if snapshot is None:
            raise ItemRuleError("This vote has not opened")
        labels = {body.body_id: body.perceived_name for body in snapshot.voter_bodies}
        ballots = dict(ballots)
        if snapshot.skipped:
            if ballots:
                raise ItemRuleError("A skipped vote cannot contain ballots")
            if vote_id in self._resolved_votes:
                return replace(self._resolved_votes[vote_id][1], is_new=False)
            event = self._event("vote_skipped", snapshot.day, item_id="presidential_decree")
            result = VoteResult(vote_id, {}, "skipped", None, (), True, (event,))
            self._skip_next_vote = False
            self._proxy_voters = {body_id: day for body_id, day in self._proxy_voters.items() if day > snapshot.day}
            self._early_vote_day = None
            self._active_vote_id = None
            self._resolved_votes[vote_id] = (), result
            return result
        ballots = dict(snapshot.effective_ballots(ballots))
        if set(ballots) != set(labels):
            raise ItemRuleError("Every living voter must submit one ballot")
        nominees = labels if snapshot.nominee_ids is None else snapshot.nominee_ids
        if any(not isinstance(target, str) or target == voter or (target != "NONE" and target not in nominees)
               for voter, target in ballots.items()):
            raise ItemRuleError("A ballot must name another living suspect or NONE")
        if snapshot.compulsory_attendance and any(target == "NONE" and snapshot.weights[voter] > 0
                                                 and any(nominee != voter for nominee in nominees)
                                                 for voter, target in ballots.items()):
            raise ItemRuleError("Compulsory Attendance does not permit abstention")
        identity = tuple(sorted(ballots.items()))
        if vote_id in self._resolved_votes:
            original_identity, original = self._resolved_votes[vote_id]
            if identity != original_identity:
                raise ItemRuleError("This vote has already resolved with different ballots")
            return replace(original, is_new=False)
        counts = {}
        events = []
        weights = snapshot.weights
        for voter, target in identity:
            weight = weights[voter]
            if weight == 0:
                events.append(self._event("ballot_withheld", snapshot.day, item_id="cold_feet",
                                          target_body_id=voter, public_text=f"{labels[voter]} cannot cast a ballot."))
                continue
            counts[target] = counts.get(target, 0) + weight
            if voter in snapshot.proxy_ballots:
                events.append(self._event("proxy_ballot_counted", snapshot.day, item_id="mail_in_ballot",
                                          target_body_id=voter, subject_body_id=target if target != "NONE" else None,
                                          amount=weight))
            if weight > 1:
                events.append(self._event("weighted_vote", snapshot.day, item_id="spare_paper", target_body_id=voter,
                                          public_text=WEIGHTED_BALLOT_PUBLIC.format(
                                              voter=labels[voter], target=labels.get(target, "NONE"), weight=weight)))
        if snapshot.backwards_crown:
            for nominee in nominees:
                counts.setdefault(nominee, 0)
        candidates = {target: count for target, count in counts.items() if target != "NONE"} if snapshot.backwards_crown else counts
        winning_count = (min(candidates.values()) if snapshot.backwards_crown else max(candidates.values())) if candidates else None
        leaders = tuple(sorted(target for target, count in candidates.items()
                               if count == winning_count)) if candidates else ()
        outcome = ("no_ballots" if not leaders else "tie" if len(leaders) > 1
                   else "skip" if leaders[0] == "NONE" else "execution")
        if outcome == "execution" and snapshot.majority_required and counts[leaders[0]] * 2 <= sum(weights.values()):
            outcome = "no_majority"
        executed = leaders[0] if outcome == "execution" else None
        result = VoteResult(vote_id, counts, outcome, executed, leaders if outcome == "tie" else (), True, tuple(events))
        self._pending_ballot_bonus -= snapshot.bonus
        self._execution_stays.clear()
        self._blocked_voters.clear()
        self._majority_required = False
        self._coalition_subject_id = None
        self._shortlist = None
        self._reveal_first = False
        self._backwards_crown = False
        self._compulsory_attendance = False
        self._proxy_voters = {body_id: day for body_id, day in self._proxy_voters.items() if day > snapshot.day}
        self._early_vote_day = None
        self._active_vote_id = None
        self._resolved_votes[vote_id] = identity, result
        return result
