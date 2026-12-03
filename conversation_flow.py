"""Conversation limits and bounded preparation state, independent of Qt and APIs."""

from dataclasses import dataclass, field, replace
from threading import Event

from ai_context import CharacterContext, DialogueLine, MemoryRecord, PublicState, SpeechProposal


class DirectReplyPolicy:
    limit = 3

    def __init__(self):
        self.discussion_id = None
        self.body_id = None
        self.count = 0

    def begin_discussion(self, identifier):
        if identifier != self.discussion_id:
            self.discussion_id = identifier
            self.body_id = None
            self.count = 0

    def count_for(self, body_id):
        return self.count if body_id == self.body_id else 0

    def can_direct(self, body_id):
        return self.count_for(body_id) < self.limit

    def committed(self, body_id, *, direct=False, ordinary=True):
        if not ordinary:
            return
        if direct and not self.can_direct(body_id):
            raise ValueError("This suspect has reached the direct-reply limit")
        if body_id != self.body_id:
            self.body_id = None
            self.count = 0
        if direct:
            self.body_id = body_id
            self.count += 1


@dataclass(frozen=True)
class GroupTurnSnapshot:
    revision: int
    round_number: int
    player_name: str
    contexts: tuple[CharacterContext, ...]
    state: PublicState
    public_events: tuple[MemoryRecord, ...]
    dialogue: tuple[DialogueLine, ...]
    overrides: tuple[tuple[str, SpeechProposal], ...]
    identities: tuple[tuple[str, str], ...]
    effects: tuple
    runtime_signature: tuple
    all_contexts: tuple[CharacterContext, ...] = ()
    perceived_names: tuple[tuple[str, str], ...] = ()
    public_order: int = 0
    round_robin: tuple = ()
    weapon_turn: int = 0

    def after_selected(self, speaker, proposal):
        """Project only ordinary speech; commit-time side effects must still validate."""
        contexts = self.all_contexts or self.contexts
        author_context = next(context for context in contexts if context.character == speaker)
        readiness = dict(author_context.vote_readiness)
        if ((proposal.ready_to_vote and not readiness.get(author_context.reference, False))
                or proposal.addressee == self.player_name):
            return None
        names = dict(self.perceived_names)
        contexts = self.all_contexts or self.contexts
        author = next(context.mind_id for context in contexts if context.character == speaker)
        line = DialogueLine(self.round_number, names.get(speaker, speaker), proposal.speech,
                            names.get(proposal.addressee, proposal.addressee), author,
                            self.public_order + 1)
        contexts = tuple(replace(context, dialogue=(*context.dialogue, line)) for context in contexts)
        floor = self.round_robin
        eligible = contexts
        if floor:
            spoken = set(floor[0])
            if not any(context.mind_id not in spoken for context in contexts):
                spoken.clear()
            spoken.add(author)
            floor = (frozenset(spoken),)
            remaining = tuple(context for context in contexts if context.mind_id not in spoken)
            eligible = remaining or contexts
        return replace(self, revision=self.revision + 1, contexts=eligible,
                       all_contexts=contexts, dialogue=(*self.dialogue, line),
                       public_order=self.public_order + 1, round_robin=floor,
                       weapon_turn=self.weapon_turn + 1)

    @property
    def selector_args(self):
        return self.state, self.public_events, self.dialogue


@dataclass
class PreparationTicket:
    identifier: int
    snapshot: GroupTurnSnapshot
    cancelled: Event = field(default_factory=Event)
    workers: int = 0


@dataclass(frozen=True)
class PreparedReply:
    ticket_id: int
    snapshot: GroupTurnSnapshot
    speaker: str
    proposal: SpeechProposal
    following_snapshot: GroupTurnSnapshot | None = None


@dataclass(frozen=True)
class PreparationFailure:
    ticket_id: int
    snapshot: GroupTurnSnapshot
    message: str


class TurnPreparation:
    """Two dependent replies, with one pipeline and cancelled workers draining first."""

    def __init__(self):
        self.active = None
        self._ready = []
        self.failure = None
        self._sequence = 0
        self.anchor = None

    @property
    def ready(self):
        return self._ready[0] if self._ready else None

    @property
    def tail(self):
        return self._ready[-1] if self._ready else None

    @property
    def depth(self):
        active_unpublished = self.active is not None and not any(
            reply.ticket_id == self.active.identifier for reply in self._ready)
        return len(self._ready) + int(active_unpublished)

    def matches(self, snapshot):
        return self.anchor is None or self.anchor == snapshot

    def reserve(self, snapshot):
        if self.active is not None or len(self._ready) >= 2 or self.failure is not None:
            return None
        if self.tail is not None and self.tail.following_snapshot != snapshot:
            return None
        if self.anchor is None:
            self.anchor = snapshot
        self._sequence += 1
        self.active = PreparationTicket(self._sequence, snapshot)
        return self.active

    def invalidate(self):
        if self.active is not None:
            self.active.cancelled.set()
        self._ready.clear()
        self.failure = None
        self.anchor = None

    def current(self, ticket, snapshot):
        return (self.active is ticket and not ticket.cancelled.is_set()
                and ticket.snapshot == snapshot)

    def worker_started(self, ticket):
        if self.active is not ticket:
            raise ValueError("A preparation worker requires the active ticket")
        ticket.workers += 1

    def worker_finished(self, ticket):
        if self.active is not ticket or ticket.workers < 1:
            raise ValueError("A preparation worker may finish only once")
        ticket.workers -= 1
        if ticket.workers == 0:
            self.active = None
            return True
        return False

    def publish(self, ticket, snapshot, speaker, proposal, following_snapshot=None):
        if not self.current(ticket, snapshot):
            return False
        if any(reply.ticket_id == ticket.identifier for reply in self._ready):
            return False
        self._ready.append(PreparedReply(ticket.identifier, snapshot, speaker, proposal, following_snapshot))
        return True

    def fail(self, ticket, snapshot, message):
        if not self.current(ticket, snapshot):
            return False
        self.failure = PreparationFailure(ticket.identifier, snapshot, message)
        return True

    def take(self, snapshot):
        if self.ready is None or self.ready.snapshot != snapshot:
            return None
        ready = self._ready.pop(0)
        self.anchor = ready.following_snapshot
        return ready
