"""Bounded player action clock; world events and consequences belong to the caller.

Call ``perform`` once for each action, then resolve world events in its interval.
``can_perform`` checks the same rules without consuming time. Room actions use
current location when room is omitted. Receipt IDs are scoped to this night;
replaying an identical request returns its original result, even after closure.
Finishing spends the remaining beats so pending world events can still resolve.
"""

from dataclasses import dataclass
from night_time import EVENING_START, format_night_time, validate_night_minute


@dataclass(frozen=True)
class NightAction:
    receipt_id: str
    kind: str
    room: str | None
    started_minute: int
    ended_minute: int
    cost: int


@dataclass(frozen=True)
class WaitInterruption:
    wait_receipt_id: str
    minute: int


class TacticalNight:
    """Six default action beats shared by movement, preparation and attacks."""

    _ATTACK_COST = {"bare": 1, "pen": 2, "stopwatch": 2, "voodoo": 3,
                    "knife": 0, "blackmagic": 2}

    def __init__(self, night: int, start_minute=EVENING_START, beats=6,
                 minutes_per_beat=5, deadline_minute=None):
        for name, value, minimum in (("night", night, 1), ("start_minute", start_minute, 0),
                                     ("beats", beats, 1), ("minutes_per_beat", minutes_per_beat, 1)):
            if type(value) is not int or value < minimum:
                raise ValueError(f"{name} must be an integer of at least {minimum}")
        if start_minute >= 24 * 60:
            raise ValueError("The starting minute must fall within one day")
        if deadline_minute is not None:
            validate_night_minute(deadline_minute)
            if deadline_minute <= start_minute:
                raise ValueError("The night deadline must follow its start")
        self.deadline_minute = deadline_minute
        self.night = night
        self.minutes_per_beat = minutes_per_beat
        self._minute = start_minute
        self._remaining = beats
        self._closed = False
        self._location = None
        self._attacks = 0
        self._cleaned = False
        self._bonus_attacks = 0
        self._bonus_attacks_used = 0
        self._planted_room = None
        self._plant_ended = None
        self._detonated = False
        self._socialized = False
        self._receipts = {}
        self._wait_interruptions = {}

    @property
    def minute(self):
        return self._minute

    @property
    def time(self):
        return format_night_time(self.minute)

    @property
    def remaining(self):
        return self._remaining

    @property
    def actions(self):
        """Committed action receipts in order, excluding non-action bonus grants."""
        return tuple(result for _, result in self._receipts.values()
                     if isinstance(result, NightAction))

    def advance_to(self, minute):
        """Synchronize to settled world time without spending or restoring steps."""
        validate_night_minute(minute)
        if self.closed or minute < self.minute:
            raise ValueError("World time cannot rewind or reopen a closed night")
        if self.deadline_minute is not None and minute > self.deadline_minute:
            raise ValueError("World time cannot pass the night deadline")
        self._minute = minute
        return self.minute

    def interrupt_wait(self, wait_receipt_id, minute):
        """Settle an unfinished passive reservation without rewriting its receipt."""
        validate_night_minute(minute)
        previous = self._wait_interruptions.get(wait_receipt_id)
        if previous is not None:
            if previous.minute != minute:
                raise ValueError("This wait interruption already has another boundary")
            return previous
        latest = self.actions[-1] if self.actions else None
        if (self.closed or latest is None or latest.receipt_id != wait_receipt_id
                or latest.kind != "wait" or self.minute != latest.ended_minute
                or not latest.started_minute <= minute < latest.ended_minute):
            raise ValueError("Only the unfinished current wait may be interrupted")
        interruption = WaitInterruption(wait_receipt_id, minute)
        self._minute = minute
        self._wait_interruptions[wait_receipt_id] = interruption
        return interruption

    @property
    def closed(self):
        return self._closed

    @property
    def location(self):
        return self._location

    @property
    def attacks(self):
        return self._attacks

    @property
    def cleaned(self):
        return self._cleaned

    @property
    def bonus_attacks(self):
        return self._bonus_attacks

    @property
    def bonus_attacks_used(self):
        return self._bonus_attacks_used

    @property
    def planted_room(self):
        return self._planted_room

    @property
    def detonated(self):
        return self._detonated

    def _plan(self, action, room, weapon_id):
        if self.closed or (self.deadline_minute is not None and self.minute >= self.deadline_minute):
            raise ValueError("No player actions remain this night")
        if not isinstance(action, str) or not isinstance(weapon_id, str):
            raise ValueError("Actions and weapons require string identifiers")
        if room is not None and (not isinstance(room, str) or not room.strip()):
            raise ValueError("A room requires a nonempty name")
        explicit_room = room is not None
        room = None if room == "Outside" else room
        if action == "move":
            if not explicit_room or room == self.location:
                raise ValueError("Moving requires a different room")
            cost, destination = 1, room
        elif action in {"wait", "item", "room_speech"}:
            if explicit_room and room != self.location:
                raise ValueError("This action cannot change location")
            cost, destination = (0 if action in {"wait", "room_speech"} else 1), self.location
        elif action == "detonate":
            if (weapon_id != "c4" or self.planted_room is None or self.detonated
                    or self.minute <= self._plant_ended):
                raise ValueError("Detonation requires a planted charge and an intervening action")
            if explicit_room and room != self.planted_room:
                raise ValueError("Only the planted room can be detonated")
            cost, destination = 1, self.planted_room
        else:
            destination = room if explicit_room else self.location
            outdoor_attack = (action == "bonus_attack" or (action == "attack"
                              and weapon_id in {"bare", "knife", "pen", "stopwatch", "voodoo"}))
            if destination != self.location or (destination is None and not outdoor_attack):
                raise ValueError("This action requires the player's current room")
            if action == "bonus_attack":
                if self.bonus_attacks == 0:
                    raise ValueError("An earned bonus attack is required")
                cost = 0
            elif action == "attack":
                if weapon_id not in self._ATTACK_COST:
                    raise ValueError("This weapon has no ordinary attack")
                limit = 2 if weapon_id == "knife" else 1
                if self.attacks >= limit:
                    raise ValueError("This weapon's attack allowance is exhausted")
                cost = self._ATTACK_COST[weapon_id]
            elif action == "plant":
                if weapon_id != "c4" or self.planted_room is not None:
                    raise ValueError("Only one C4 charge may be planted")
                cost = 2
            elif action == "socialize":
                if weapon_id != "love" or self._socialized:
                    raise ValueError("Love permits one social action per night")
                cost = 2
            elif action == "cleanup":
                if weapon_id != "knife" or self.attacks == 0 or self.cleaned:
                    raise ValueError("Cleanup requires an uncleaned Knife attack")
                cost = 2
            elif action == "search":
                cost = 1
            else:
                raise ValueError("Unknown night action")
        if cost > self.remaining:
            raise ValueError("Not enough time remains for that action")
        return destination, cost

    def can_perform(self, action, *, room=None, weapon_id="bare", until=None):
        try:
            _, cost = self._plan(action, room, weapon_id)
            self._action_end(action, cost, until)
        except ValueError:
            return False
        return True

    def _action_end(self, action, cost, until):
        duration = (1 if action in {"move", "item", "room_speech", "search", "detonate"} else
                    max(1, cost) + 1 if action in {"attack", "bonus_attack"} else
                    cost if action in {"plant", "cleanup", "socialize"} else
                    self.minutes_per_beat)
        end = self.minute + duration
        if until is not None:
            validate_night_minute(until)
            if action != "wait" or until <= self.minute:
                raise ValueError("Only waiting can select a later time")
            end = until
        if self.deadline_minute is not None and end > self.deadline_minute:
            raise ValueError("The action would pass the end of this night")
        return end

    @staticmethod
    def _validate_receipt(receipt_id):
        if not isinstance(receipt_id, str) or not receipt_id.strip():
            raise ValueError("A night action requires a nonempty receipt ID")

    def _replay(self, receipt_id, request):
        self._validate_receipt(receipt_id)
        existing = self._receipts.get(receipt_id)
        if existing is None:
            return None
        previous_request, result = existing
        if previous_request != request:
            raise ValueError("That receipt already identifies a different action")
        return result

    def perform(self, receipt_id, action, *, room=None, weapon_id="bare", until=None):
        request = action, room, weapon_id, until
        previous = self._replay(receipt_id, request)
        if previous is not None:
            return previous
        destination, cost = self._plan(action, room, weapon_id)
        result = NightAction(receipt_id, action, destination, self.minute,
                             self._action_end(action, cost, until), cost)
        if action == "move":
            self._location = destination
        elif action == "attack":
            self._attacks += 1
            self._cleaned = False
        elif action == "bonus_attack":
            self._bonus_attacks -= 1
            self._bonus_attacks_used += 1
        elif action == "cleanup":
            self._cleaned = True
        elif action == "plant":
            self._planted_room = destination
            self._plant_ended = result.ended_minute
        elif action == "detonate":
            self._detonated = True
        elif action == "socialize":
            self._socialized = True
        self._minute = result.ended_minute
        self._remaining -= cost
        self._receipts[receipt_id] = request, result
        return result

    def retreat_outside(self, receipt_id):
        """Apply a forced entry retreat without charging a second movement step."""
        request = "retreat_outside", None, None
        previous = self._replay(receipt_id, request)
        if previous is not None:
            return previous
        if self.closed or self.location is None:
            raise ValueError("A forced retreat requires a current room and an open night")
        result = NightAction(receipt_id, "retreat_outside", None, self.minute, self.minute, 0)
        self._location = None
        self._receipts[receipt_id] = request, result
        return result

    def grant_bonus_attack(self, receipt_id):
        """Credit one externally earned basic attack without replenishing time."""
        request = "grant_bonus_attack", None, None
        previous = self._replay(receipt_id, request)
        if previous is not None:
            return previous
        if self.closed:
            raise ValueError("This night has already ended")
        self._bonus_attacks += 1
        self._receipts[receipt_id] = request, self.bonus_attacks
        return self.bonus_attacks

    def finish(self, receipt_id):
        request = "end", None, None
        previous = self._replay(receipt_id, request)
        if previous is not None:
            return previous
        if self.closed:
            raise ValueError("This night has already ended")
        end = (self.deadline_minute if self.deadline_minute is not None
               else self.minute + self.remaining * self.minutes_per_beat)
        result = NightAction(receipt_id, "end", self.location, self.minute,
                             end,
                             self.remaining)
        self._minute = result.ended_minute
        self._remaining = 0
        self._closed = True
        self._receipts[receipt_id] = request, result
        return result
