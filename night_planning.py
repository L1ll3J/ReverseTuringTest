"""Pure night input projection and immutable room-planning request batches."""
from collections.abc import Mapping
from copy import copy
from dataclasses import dataclass, fields, is_dataclass, replace

from ai_context import CharacterContext, MemoryRecord, PublicState, SelfIdentity
from catalogue_gameplay import finish_open_stages
from love_potion import LovePotionHistory
from night_arrivals import room_capacity
from private_experiences import PrivateExperienceStore


def booking_text(room):
    return f'Your room for tonight has been reserved in the {room}.'


def freeze(value):
    """Detach mechanical versions, including read-only mappings in vote receipts."""
    if is_dataclass(value):
        return (type(value).__name__, tuple((field.name, freeze(getattr(value, field.name)))
                                            for field in fields(value)))
    if isinstance(value, Mapping):
        return tuple(sorted((freeze(key), freeze(item)) for key, item in value.items()))
    if isinstance(value, (set, frozenset)):
        return tuple(sorted(freeze(item) for item in value))
    if isinstance(value, (tuple, list)):
        return tuple(freeze(item) for item in value)
    return value


def rules_version(rules):
    return freeze({key: value for key, value in vars(rules).items()
                   if key not in {'_inventory', '_rng'}})


def make_plan_context(body, data, identity, state, public_events, dialogue, *,
                      vote_reversed=False, abstention_allowed=True):
    """The same private projection is used by real and anticipated nights."""
    love = data.get('love_history', LovePotionHistory()).experiences.project()
    spite = data.get('spite_history', PrivateExperienceStore()).project()
    experiences = tuple(data['experiences'][data.get('recall_experience_start', 0):])
    dispositions = tuple(data['dispositions'][data.get('recall_disposition_start', 0):])
    name = identity.appearance_name(body.body_id) or body.label
    return CharacterContext(body.label, tuple(data['profile']), state,
        (*experiences, *love.experiences, *spite.experiences), dispositions,
        tuple(public_events), tuple(dialogue), (*love.current_feelings, *spite.current_feelings),
        SelfIdentity(identity.mind_name(body.mind_identity), name, name), mind_id=body.mind_identity,
        vote_reversed=vote_reversed, abstention_allowed=abstention_allowed)


@dataclass(frozen=True)
class PlanningBatch:
    run_id: str
    day: int
    runtime_key: tuple
    identity: object
    bodies: tuple
    rooms: tuple
    reservations: tuple
    requests: tuple
    effects: tuple


def make_batch(run_id, day, runtime_key, identity, bodies, rooms, reservations, requests, rules):
    return PlanningBatch(run_id, day, runtime_key, identity, tuple(bodies), tuple(rooms),
                         tuple(sorted(reservations.items())), tuple(requests), rules_version(rules))


def project_next_night(*, run_id, day, runtime_key, identity, originals, bodies, minds,
                       rooms, closed_rooms, rules, public_events, dialogue):
    """Evaluate the real boundary rules on isolated containers, without a world/UI.

    Rules records and histories are immutable. Boundary operations only replace
    scalar records or mutate top-level rules containers; inventory and RNG are
    never consulted by these operations.
    """
    if originals:
        identity = identity.restore_appearances(originals)
    bodies = tuple(replace(body, appearance_name=identity.appearance_name(body.body_id)) for body in bodies)
    # Knowledge is frozen before curse deaths, as in capture_night_knowledge.
    state_bodies = bodies
    projected = copy(rules)
    projected.__dict__ = {key: copy(value) if isinstance(value, (dict, list, set)) else value
                          for key, value in vars(rules).items()}
    private = {mind: {**data, 'experiences': list(data['experiences']),
                      'dispositions': list(data['dispositions'])} for mind, data in minds.items()}
    day += 1
    for data in private.values():
        if 'love_history' in data:
            data['love_history'] = data['love_history'].begin_night(day)
    applied = set()

    def apply_events(events):
        for event in events:
            if event.event_id in applied:
                continue
            applied.add(event.event_id)
            mind = event.recipient_mind_id
            if event.event_type == 'spite_expired' and mind in private:
                data = private[mind]
                data['spite_history'] = finish_open_stages(
                    data.get('spite_history', PrivateExperienceStore()), day)
            if event.private_text and mind in private:
                private[mind]['experiences'].append(MemoryRecord(day, 'experience', event.private_text, 'self'))
            # Boundary guardian intervention is witnessed only by its participant.
            if event.public_text:
                mind = mind or identity.mind_for_body(event.target_body_id)
                if mind in private:
                    private[mind]['experiences'].append(
                        MemoryRecord(day, 'experience', event.public_text, 'eyewitness'))

    apply_events(projected.begin_night(day, bodies))
    resolution = projected.resolve_due_curses(f'{run_id}:action:{day}', day, bodies,
                                             owners={identity.player_body_id: identity.player_mind_id})
    for decision in resolution.decisions:
        apply_events(decision.events)
    apply_events(resolution.events)
    killed = {decision.target_body_id for decision in resolution.decisions if decision.killed}
    bodies = tuple(replace(body, alive=False) if body.body_id in killed else body for body in bodies)
    if not any(body.alive and not body.is_npc for body in bodies) or not any(
            body.alive and body.is_npc for body in bodies):
        return None
    living = tuple(body for body in bodies if body.alive and body.is_npc)
    available, _ = room_capacity(rooms, closed_rooms, len(living))
    reservations = projected.reserved_room_assignments(day, bodies, available)
    state = PublicState(day, tuple(body.perceived_name for body in state_bodies if body.alive),
                        tuple(body.perceived_name for body in state_bodies if not body.alive), available)
    requests = []
    for body in living:
        booking = reservations.get(body.body_id)
        if booking:
            private[body.mind_identity]['experiences'].append(
                MemoryRecord(day, 'experience', booking_text(booking), 'booking'))
        requests.append((body.body_id, make_plan_context(body, private[body.mind_identity], identity,
                         state, public_events, dialogue, vote_reversed=projected.backwards_crown_armed,
                         abstention_allowed=not projected.compulsory_attendance_armed), booking))
    return make_batch(run_id, day, runtime_key, identity, bodies, available,
                      reservations, requests, projected)
