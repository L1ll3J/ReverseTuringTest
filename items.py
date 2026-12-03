"""Player inventory and nightly item offers, independent of the UI."""

from dataclasses import dataclass, replace
import random
from types import MappingProxyType
from typing import Iterable
from uuid import uuid4


class InventoryError(ValueError):
    pass


RARITY_WEIGHTS = MappingProxyType({"green": 40, "blue": 30, "purple": 20, "gold": 10})
RARITY_COLORS = MappingProxyType({"green": "#8dbb8d", "blue": "#82a6ce", "purple": "#b795ce", "gold": "#d2b56d"})
RARITY_NAMES = MappingProxyType(dict(zip(RARITY_WEIGHTS, ("Common", "Uncommon", "Epic", "Legendary"))))


@dataclass(frozen=True)
class ItemDefinition:
    item_id: str
    name: str
    description: str
    target_kind: str
    default: bool
    requires_message: bool = False
    reusable: bool = False
    flavour: str = ""
    rarity: str = "green"
    retired: bool = False
    phases: tuple[str, ...] = ("conversation",)
    requires_copresence: bool = False
    target_scope: str = "living"

    def __post_init__(self):
        if self.rarity not in RARITY_WEIGHTS:
            raise ValueError("An item requires a known rarity tier")
        object.__setattr__(self, "phases", tuple(self.phases))
        if not self.phases or any(phase not in {"conversation", "action"} for phase in self.phases):
            raise ValueError("An item requires supported use phases")


ITEM_CATALOGUE = MappingProxyType({
    "banana": ItemDefinition(
        "banana", "Banana of Friendship",
        "Give a living suspect a banana. They will remember your friendly gesture.",
        "living_npc", True,
        flavour="A modest contribution to a deeply suspicious friendship.",
    ),
    "muffle": ItemDefinition(
        "muffle", "Muffle",
        "A living suspect can only make muffled sounds until the next night. They can still vote.",
        "living_npc", True,
        flavour="They may object. It will be difficult to tell.",
    ),
    "spare_paper": ItemDefinition(
        "spare_paper", "Spare Paper",
        "Add two extra copies of your next ballot. Extra copies stack.",
        "self", True,
        flavour="One person, one vote. A little more paper helps.", rarity="blue",
    ),
    "guardian_angel": ItemDefinition(
        "guardian_angel", "Guardian Angel",
        "Protect your current body from its next death. Protection stays with that body if you swap.",
        "self", True,
        flavour="Death can wait. Once.", rarity="gold",
    ),
    "throw_voice": ItemDefinition(
        "throw_voice", "Throw Voice", "Send one apparent message in a living suspect's voice.",
        "living_npc", True, requires_message=True,
        flavour="Let someone else put your foot in their mouth.", rarity="blue",
    ),
    "dark_whisper": ItemDefinition(
        "dark_whisper", "Dark Whisper", "Send one apparent message from a dead character's voice.",
        "dead_body", True, requires_message=True,
        flavour="Death needn't have the last word.", rarity="blue",
    ),
    "love_potion": ItemDefinition(
        "love_potion", "Love Potion",
        "Make a living suspect adore you for this discussion. Their devotion becomes bitterness next discussion.",
        "living_npc", True, flavour="Sweet on the tongue. Bitter by morning.", rarity="purple",
    ),
    "forged_note": ItemDefinition(
        "forged_note", "Forged Note", "Prepare a signed note for the body of your next victim.",
        "self", True, requires_message=True,
        flavour="Your victim has one last thing to say. You wrote it.",
    ),
    "divine_revelation": ItemDefinition(
        "divine_revelation", "Divine Revelation", "Send a private message that seems to come from a higher power.",
        "living_npc", True, requires_message=True, flavour="Funny how the heavens agree with you.",
    ),
    "mail_in_ballot": ItemDefinition(
        "mail_in_ballot", "Mail-in Ballot", "Choose a suspect whose ballot you will cast this round.",
        "living_npc", True,
        flavour="Their civic duty is in your capable hands.", rarity="blue",
    ),
    "watch_this_drive": ItemDefinition(
        "watch_this_drive", "Hold My Beer", "Mark a suspect. Kill them next night to earn one extra basic room attack.",
        "living_npc", True, flavour="One good murder deserves another.",
    ),
    "room_reservation": ItemDefinition(
        "room_reservation", "Room Reservation",
        "Send a living suspect to a chosen available room next night. Each room holds up to two suspects.",
        "living_npc_room", True,
    ),
    "lucky_match": ItemDefinition(
        "lucky_match", "Lucky Match", "Gain three extra single-slot rerolls for this run.", "self", True,
        flavour="Perhaps the next disappointment will suit you better.",
    ),
    "deep_pockets": ItemDefinition(
        "deep_pockets", "Deep Pockets", "Take up to three different items from your next nightly offer.", "self", True,
        flavour="Greed is easier with room for everything.",
    ),
    "pocket_gavel": ItemDefinition(
        "pocket_gavel", "Pocket Gavel", "Call the normal vote early after answering any required question.",
        "self", True,
        flavour="Enough discussion. Time for regrettable decisions.",
    ),
    "listening_glass": ItemDefinition(
        "listening_glass", "Listening Glass", "Privately inspect one suspect's recorded experience from the latest night.",
        "living_npc", True,
        flavour="Some nights bear listening to twice.",
    ),
    "stay_of_execution": ItemDefinition(
        "stay_of_execution", "Stay of Execution", "Protect one body from execution in the next actual vote only.",
        "living_body", True,
        flavour="A postponement can feel remarkably like a pardon.", rarity="purple",
    ),
    "booby_trap": ItemDefinition(
        "booby_trap", "Booby Trap", "Prepare a room trap for next night. The next person to enter triggers it once.",
        "room", True,
        flavour="Do come in. Mind the step.", rarity="purple",
    ),
    "lucky_coin": ItemDefinition(
        "lucky_coin", "(Un)Lucky Coin", "Flip between your death and a chosen living body's death. Reusable.",
        "living_body", True, reusable=True,
        flavour="A little weight in the hand. A great deal hanging in the balance.",
    ),
    "spin_the_dagger": ItemDefinition(
        "spin_the_dagger", "Spin the Dagger", "Strike a random living person, possibly yourself.", "self", False,
        flavour="At last, a fair chance to make this your own problem.", rarity="purple",
    ),
    "presidential_decree": ItemDefinition(
        "presidential_decree", "Presidential Decree", "Skip the next vote without spending pending extra ballots.",
        "self", False,
        flavour="The people have spoken quite enough.", rarity="purple",
    ),
    "occult_ritual": ItemDefinition(
        "occult_ritual", "Occult Ritual", "Curse a body to die at the action phase after next.", "living_body", False,
        flavour="Some appointments are best forgotten. This one isn't.", rarity="purple",
    ),
    "mass_discombobulator": ItemDefinition(
        "mass_discombobulator", "Mass Discombobulator",
        "Erase every suspect's memories of this run. Personalities, physical state and active item effects remain.",
        "self", True,
        flavour="A fresh start for everyone who knew too much.", rarity="gold",
    ),
    "revolver": ItemDefinition(
        "revolver", "Revolver", "Shoot one living body immediately in public.", "living_body", True,
        flavour="A rather loud way to end a discussion.", rarity="purple",
    ),
    "blood_capsule": ItemDefinition(
        "blood_capsule", "Blood Capsule", "Make a living body visibly bloodstained for this discussion.",
        "living_body", True, flavour="A little theatre. A lot to explain.", rarity="purple",
    ),
    "spite_powder": ItemDefinition(
        "spite_powder", "Spite Powder", "Make one suspect intensely resent another person for this discussion.",
        "living_npc_pair", True, flavour="A pinch is quite enough.", rarity="purple",
    ),
    "red_glove": ItemDefinition(
        "red_glove", "Red Glove", "Make one suspect punch another person in public. The punch is nonlethal.",
        "living_npc_pair", False, flavour="An argument with a remarkably short opening statement.", rarity="blue",
    ),
    "cupids_dare": ItemDefinition(
        "cupids_dare", "Cupid's Dare", "Make one suspect kiss another person in public. Affection is not guaranteed.",
        "living_npc_pair", False, flavour="A memorable first impression. Or a disastrous second.", rarity="blue",
    ),
    "letter_of_introduction": ItemDefinition(
        "letter_of_introduction", "Letter of Introduction", "Introduce two suspects, leaving mild lasting warmth between them.",
        "living_npc_pair", False, flavour="Mutual acquaintances. Mutual complications.",
    ),
    "cold_feet": ItemDefinition(
        "cold_feet", "Cold Feet", "One suspect cannot cast a ballot at the next actual vote.",
        "living_npc", False, flavour="Democracy can be terribly intimidating.", rarity="blue",
    ),
    "majority_charter": ItemDefinition(
        "majority_charter", "Majority Charter", "The next actual vote requires more than half of eligible voting weight to execute.",
        "self", True, flavour="A larger hurdle for a final decision.", rarity="purple",
    ),
    "coalition_contract": ItemDefinition(
        "coalition_contract", "Coalition Contract", "Your next ballot and extra copies follow one suspect's final ballot. A vote for you becomes abstention.",
        "living_npc", False, flavour="Your principles are in excellent company.", rarity="blue",
    ),
    "soul": ItemDefinition(
        "soul", "Soul Transfusion", "Permanently exchange bodies with a living suspect. Memories and inventory follow the mind.",
        "living_npc", True, flavour="A change of heart. And everything else.", rarity="gold",
    ),
})


_new_items = (
    ItemDefinition("deepfake_photo", "Deepfake", "Prepare a photograph of a supplied scene for the next morning. Its description depicts only what the picture shows.", "self", False, requires_message=True, rarity="purple", flavour="A picture is worth a thousand carefully chosen lies."),
    ItemDefinition("borrowed_time", "Borrowed Time", "Your next lethal night attack leaves its victim alive through morning. They die at the end of the following night.", "self", False, rarity="gold", phases=("conversation", "action"), flavour="Such a pleasant evening. Such a short extension."),
    ItemDefinition("pocket_dimension", "Pocket Dimension", "Bank one unused item. Win this run to receive it in your next eligible enabled run; losing forfeits it.", "inventory_item", False, rarity="gold", flavour="Keep something for a brighter tomorrow."),
    ItemDefinition("backwards_crown", "Backwards Crown", "At the next actual vote, the living nominee with the fewest weighted votes, including zero, is executed. A tie executes nobody.", "self", False, rarity="gold", flavour="An unpopular way to be popular."),
    ItemDefinition("compulsory_attendance", "Compulsory Attendance", "At the next actual vote, every eligible voter must choose another living body. Abstention is unavailable.", "self", True, rarity="purple", flavour="Your presence and your opinion are required."),
    ItemDefinition("straw_poll", "Straw Poll", "Publicly poll everyone without execution or spending pending vote effects, then resume discussion.", "self", True, rarity="purple", flavour="Just asking. For now."),
    ItemDefinition("can_of_laughter", "Can of Laughter", "Make one suspect burst out laughing. Their feelings about it are their own.", "living_npc", False, phases=("conversation", "action"), requires_copresence=True, flavour="An infectious sense of timing."),
    ItemDefinition("golden_handshake", "Golden Handshake", "Receive one random enabled, unlocked Legendary item you do not hold. No debt.", "self", False, rarity="purple", phases=("conversation", "action"), flavour="A generous offer with surprisingly little paperwork."),
    ItemDefinition("cold_shower", "Cold Shower", "End a suspect's current imposed affection or resentment. Their memories remain.", "living_npc", True, flavour="A moment of clarity. A very damp moment.", phases=("conversation", "action"), requires_copresence=True),
    ItemDefinition("proposal_ring", "Proposal Ring", "Make a suspect propose to another living person. Acceptance is not included.", "living_npc_pair", True, rarity="blue", flavour="Till death do them part. Probably sooner than expected.", phases=("conversation", "action"), requires_copresence=True),
    ItemDefinition("shortlist_stamp", "Shortlist Stamp", "Choose two living people. Only surviving nominees, or abstention, are legal at the next actual vote.", "living_pair", True, rarity="purple", flavour="Democracy, with a little less choice."),
    ItemDefinition("show_of_hands", "Show of Hands", "At the next actual vote, see everyone else's locked ballots before casting yours.", "self", True, rarity="blue", flavour="After you. All of you."),
    ItemDefinition("dowsing_rod", "Dowsing Rod", "While outside at night, locate one chosen guest at the current moment.", "living_npc", True, phases=("action",), target_scope="night_roster", flavour="Excellent at finding company. Less good at introductions."),
    ItemDefinition("tin_can_chime", "Tin-can Chime", "Place a chime in your current room at night. It persists until a subsequent entrant makes it clatter.", "self", True, phases=("action",), flavour="A discreet security system, apart from the noise."),
    ItemDefinition("banana_peel", "Banana Peel", "Place a peel in your current room at night. It persists until a subsequent surviving entrant slips and retreats.", "self", True, rarity="blue", phases=("action",), flavour="The sequel nobody asked for."),
    ItemDefinition("thunder_bottle", "Bottled Thunder", "Mask the remote sounds of one ordinary attack this night, or next night if used during discussion.", "self", False, rarity="blue", phases=("conversation", "action"), flavour="An entirely natural explanation for that dreadful noise."),
    ItemDefinition("tea_service", "Tea Service", "Spend a night step sharing soothing tea with someone in your room. Both of you remember the peaceful company.", "living_npc", True, phases=("action",), requires_copresence=True, flavour="Finally, something you can honestly say you were doing."),
    ItemDefinition("long_stick", "Long Stick", "Ready your current body to disarm the next real trap at a doorway before entering. Harmless doorways do not spend it.", "self", False, rarity="blue", phases=("conversation", "action"), flavour="Keep your enemies close. Suspicious floorboards rather further away."),
    ItemDefinition("loan_shark", "Loan Shark", "Choose from up to three eligible Legendary items. Accepting forfeits your next two nightly item offers; skipping creates no debt.", "self", True, rarity="purple", phases=("conversation", "action"), flavour="Nothing to pay today. That's how they get you."),
    ItemDefinition("hot_potato", "Hot Potato", "When required to reply, hand the question to another living suspect instead.", "living_npc", False, rarity="blue", flavour="A very interesting question. For somebody else."),
    ItemDefinition("round_robin_bell", "Round-robin Bell", "Give each eligible suspect an open-floor turn before anyone takes a second.", "self", True, rarity="blue", flavour="Some of you have been enjoying the sound of your own voice."),
    ItemDefinition("false_moustache", "False Moustache", "Copy another living person's appearance for this discussion. Past events keep their original identities.", "living_body", False, rarity="purple", flavour="A thoroughly convincing new suspect."),
)
_retired = {"majority_charter", "letter_of_introduction", "cold_feet", "coalition_contract", "cold_shower", "round_robin_bell", "shortlist_stamp", "hot_potato"}
_physical = {"banana", "muffle", "love_potion", "spite_powder", "blood_capsule", "divine_revelation", "red_glove", "cupids_dare"}
ITEM_CATALOGUE = MappingProxyType({
    **{key: replace(value, retired=key in _retired,
                    default=True if key == "cupids_dare" else value.default,
                    phases=("conversation", "action") if key in _physical else value.phases,
                    requires_copresence=key in _physical or value.requires_copresence)
       for key, value in ITEM_CATALOGUE.items()},
    **{value.item_id: replace(value, retired=value.item_id in _retired) for value in _new_items},
})


def eligible_item_pool(
    unlocked_ids: Iterable[str] = (),
    enabled_unlocked_ids: Iterable[str] | None = None,
) -> tuple[str, ...]:
    unlocked = set(unlocked_ids)
    enabled = unlocked if enabled_unlocked_ids is None else set(enabled_unlocked_ids) & unlocked
    return tuple(item_id for item_id, item in ITEM_CATALOGUE.items()
                 if not item.retired and (item.default or item_id in enabled))


@dataclass(frozen=True)
class InventoryEntry:
    instance_id: str
    item_id: str


@dataclass(frozen=True)
class InventorySnapshot:
    """Immutable current holdings supplied explicitly to room-offer operations."""

    owner_id: str
    item_ids: frozenset[str]

    def __post_init__(self):
        if not isinstance(self.owner_id, str) or not self.owner_id.strip():
            raise InventoryError("An inventory snapshot requires an owner")
        if not isinstance(self.item_ids, (tuple, list, set, frozenset)):
            raise InventoryError("Inventory item types must be a collection")
        if any(not isinstance(item_id, str) or item_id not in ITEM_CATALOGUE for item_id in self.item_ids):
            raise InventoryError("Inventory snapshots require known item types")
        object.__setattr__(self, "item_ids", frozenset(self.item_ids))


class Inventory:
    def __init__(self, owner_id: str):
        if not owner_id:
            raise InventoryError("An inventory requires an owner")
        self._owner_id = owner_id
        self._namespace = uuid4().hex
        self._next_entry = 1
        self._entries: dict[str, InventoryEntry] = {}
        self._grant_receipts: dict[str, tuple[str, InventoryEntry]] = {}

    @property
    def owner_id(self) -> str:
        return self._owner_id

    @property
    def entries(self) -> tuple[InventoryEntry, ...]:
        return tuple(self._entries.values())

    def snapshot(self) -> InventorySnapshot:
        return InventorySnapshot(self.owner_id, frozenset(entry.item_id for entry in self.entries))

    def grant(self, item_id: str) -> InventoryEntry:
        if item_id not in ITEM_CATALOGUE:
            raise InventoryError("Unknown item")
        entry = InventoryEntry(f"{self._namespace}:{self._next_entry}", item_id)
        self._next_entry += 1
        self._entries[entry.instance_id] = entry
        return entry

    def grant_once(self, receipt_id: str, item_id: str) -> InventoryEntry:
        if not isinstance(receipt_id, str) or not receipt_id:
            raise InventoryError("A grant requires a stable receipt identifier")
        if receipt_id in self._grant_receipts:
            previous_item, entry = self._grant_receipts[receipt_id]
            if previous_item != item_id:
                raise InventoryError("This receipt already describes another item")
            return entry
        entry = self.grant(item_id)
        self._grant_receipts[receipt_id] = (item_id, entry)
        return entry

    def get(self, instance_id: str) -> InventoryEntry:
        try:
            return self._entries[instance_id]
        except KeyError:
            raise InventoryError("This item is no longer in your inventory") from None

    def consume(self, instance_id: str) -> InventoryEntry:
        entry = self.get(instance_id)
        del self._entries[instance_id]
        return entry


@dataclass(frozen=True)
class DraftOffer:
    offer_id: str
    room_id: str
    options: tuple[str, ...]
    picks_remaining: int = 1
    picked_item_ids: tuple[str, ...] = ()
    source_kind: str = "night"
    night_number: int | None = None


class DraftState:
    def __init__(self, owner_id: str, eligible_item_ids: Iterable[str], rng=None):
        pool = tuple(dict.fromkeys(eligible_item_ids))
        if not owner_id or not pool or any(item_id not in ITEM_CATALOGUE for item_id in pool):
            raise InventoryError("An item offer requires an owner and a valid item pool")
        self._owner_id = owner_id
        self._eligible_item_ids = pool
        self._rng = rng if rng is not None else random.Random()
        self._pending_offer: DraftOffer | None = None
        self._seen_nights: set[int] = set()
        self._rerolls_remaining = 1
        self._extra_pick_armed = False
        self._reward_debt = 0

    @property
    def reward_debt(self) -> int:
        return self._reward_debt

    def add_reward_debt(self, count: int) -> None:
        if type(count) is not int or count < 1:
            raise InventoryError("Reward debt requires a positive number of nightly offers")
        self._reward_debt += count

    @property
    def owner_id(self) -> str:
        return self._owner_id

    @property
    def eligible_item_ids(self) -> tuple[str, ...]:
        return self._eligible_item_ids

    def add_eligible_items(self, item_ids: Iterable[str]) -> tuple[str, ...]:
        """Extend future draws without changing the current offer or its receipt."""
        try:
            additions = tuple(dict.fromkeys(item_ids))
        except TypeError:
            raise InventoryError("Added items require a valid item collection") from None
        if any(item_id not in ITEM_CATALOGUE or ITEM_CATALOGUE[item_id].retired
               for item_id in additions):
            raise InventoryError("Only known active items can join the offer pool")
        added = tuple(item_id for item_id in additions if item_id not in self._eligible_item_ids)
        self._eligible_item_ids = (*self._eligible_item_ids, *added)
        return added

    @property
    def pending_offer(self) -> DraftOffer | None:
        return self._pending_offer

    @property
    def seen_nights(self) -> frozenset[int]:
        return frozenset(self._seen_nights)

    @property
    def rerolls_remaining(self) -> int:
        return self._rerolls_remaining

    @property
    def extra_pick_armed(self) -> bool:
        return self._extra_pick_armed

    def add_rerolls(self, count: int = 1) -> None:
        if type(count) is not int or count < 1:
            raise InventoryError("Added rerolls must be a positive integer")
        self._rerolls_remaining += count

    def arm_extra_pick(self) -> None:
        if self._extra_pick_armed:
            raise InventoryError("An extra nightly choice is already armed")
        if len(self.eligible_item_ids) < 2:
            raise InventoryError("The item pool has no second distinct choice")
        self._extra_pick_armed = True

    def _owned_types(self, inventory: InventorySnapshot) -> frozenset[str]:
        if not isinstance(inventory, InventorySnapshot):
            raise InventoryError("A current inventory snapshot is required")
        if inventory.owner_id != self.owner_id:
            raise InventoryError("This item offer belongs to another player")
        return inventory.item_ids

    def begin_night(self, night_number: int, inventory: InventorySnapshot) -> DraftOffer | None:
        owned = self._owned_types(inventory)
        if type(night_number) is not int or night_number < 1:
            raise InventoryError("A positive night number is required")
        if self._pending_offer is not None:
            if self._pending_offer.source_kind == "night" and self._pending_offer.night_number == night_number:
                offer = self._pending_offer
                options = tuple(item_id for item_id in offer.options if item_id not in owned)
                if options != offer.options:
                    self._pending_offer = (
                        DraftOffer(uuid4().hex, "", options, min(offer.picks_remaining, len(options)),
                                   offer.picked_item_ids, "night", night_number) if options else None
                    )
                return self._pending_offer
            raise InventoryError("Choose or skip the current item offer first")
        if night_number in self._seen_nights:
            return None
        if self._reward_debt:
            self._seen_nights.add(night_number)
            self._reward_debt -= 1
            return None
        eligible = tuple(item_id for item_id in self.eligible_item_ids if item_id not in owned)
        self._seen_nights.add(night_number)
        if not eligible:
            return None
        remaining = list(eligible)
        selected = []
        for _slot in range(min(3, len(remaining))):
            tiers = {tier: [item_id for item_id in remaining if ITEM_CATALOGUE[item_id].rarity == tier]
                     for tier in RARITY_WEIGHTS}
            total = sum(weight for tier, weight in RARITY_WEIGHTS.items() if tiers[tier])
            roll = self._rng.random() * total
            cumulative = 0
            for tier, weight in RARITY_WEIGHTS.items():
                if not tiers[tier]:
                    continue
                cumulative += weight
                if roll < cumulative:
                    item_id = self._rng.choice(tiers[tier])
                    selected.append(item_id)
                    remaining.remove(item_id)
                    break
        options = tuple(selected)
        picks = min(3 if self._extra_pick_armed else 1, len(options))
        offer = DraftOffer(uuid4().hex, "", options, picks, night_number=night_number)
        self._pending_offer = offer
        self._extra_pick_armed = False
        return offer

    def offer_legendary_loan(self, inventory: InventorySnapshot) -> DraftOffer:
        owned = self._owned_types(inventory)
        if self._pending_offer is not None:
            raise InventoryError("Choose or skip the current item offer first")
        choices = [item_id for item_id in self.eligible_item_ids
                   if ITEM_CATALOGUE[item_id].rarity == "gold"
                   and not ITEM_CATALOGUE[item_id].retired and item_id not in owned]
        if not choices:
            raise InventoryError("There is no eligible unheld Legendary item to borrow")
        options = tuple(self._rng.sample(choices, min(3, len(choices))))
        self._pending_offer = DraftOffer(uuid4().hex, "", options, source_kind="loan")
        return self._pending_offer

    def _require_offer(self, offer_id: str) -> DraftOffer:
        offer = self._pending_offer
        if offer is None or offer.offer_id != offer_id:
            raise InventoryError("This item offer is no longer available")
        return offer

    @staticmethod
    def _require_slot(offer: DraftOffer, slot_index: int) -> None:
        if type(slot_index) is not int or not 0 <= slot_index < len(offer.options):
            raise InventoryError("Choose a valid item slot")

    def reroll_alternatives(self, offer_id: str, inventory: InventorySnapshot, *, slot_index=None) -> tuple[str, ...]:
        offer = self._require_offer(offer_id)
        owned = self._owned_types(inventory)
        if slot_index is not None:
            self._require_slot(offer, slot_index)
            tiers = {ITEM_CATALOGUE[offer.options[slot_index]].rarity}
        else:
            tiers = {ITEM_CATALOGUE[item_id].rarity for item_id in offer.options}
        return tuple(item_id for item_id in self.eligible_item_ids
                     if item_id not in offer.options and item_id not in offer.picked_item_ids
                     and item_id not in owned and ITEM_CATALOGUE[item_id].rarity in tiers)

    def reroll(self, offer_id: str, slot_index: int, inventory: InventorySnapshot) -> DraftOffer:
        offer = self._require_offer(offer_id)
        self._require_slot(offer, slot_index)
        alternatives = self.reroll_alternatives(offer_id, inventory, slot_index=slot_index)
        if not self._rerolls_remaining:
            raise InventoryError("The run's reroll has already been used")
        if not alternatives:
            raise InventoryError("No alternative items are available for this offer")
        options = list(offer.options)
        options[slot_index] = self._rng.choice(alternatives)
        options = tuple(item_id for item_id in options if item_id not in inventory.item_ids)
        updated = DraftOffer(uuid4().hex, offer.room_id, options,
                             min(offer.picks_remaining, len(options)), offer.picked_item_ids, offer.source_kind, offer.night_number)
        self._pending_offer = updated
        self._rerolls_remaining -= 1
        return updated

    def choose(self, offer_id: str, slot_index: int, inventory: Inventory) -> InventoryEntry:
        offer = self._require_offer(offer_id)
        self._require_slot(offer, slot_index)
        if inventory.owner_id != self.owner_id:
            raise InventoryError("This item offer belongs to another player")
        if offer.options[slot_index] in inventory.snapshot().item_ids:
            raise InventoryError("This item type is already in your inventory")
        entry = inventory.grant(offer.options[slot_index])
        if offer.source_kind == "loan":
            self.add_reward_debt(2)
        owned = inventory.snapshot().item_ids
        remaining = tuple(item_id for item_id in offer.options if item_id not in owned)
        self._pending_offer = (
            DraftOffer(uuid4().hex, offer.room_id, remaining, min(offer.picks_remaining - 1, len(remaining)),
                       (*offer.picked_item_ids, entry.item_id), offer.source_kind, offer.night_number)
            if offer.picks_remaining > 1 and remaining else None
        )
        return entry

    def skip(self, offer_id: str) -> None:
        self._require_offer(offer_id)
        self._pending_offer = None
