"""Body-bound blood evidence and memories of actual visual encounters."""
from dataclasses import dataclass
from hashlib import sha256
from night_time import format_night_time


@dataclass(frozen=True)
class BloodMark:
    event_id: str
    body_id: str


class BloodEvidence:
    def __init__(self, night):
        self.night = night
        self._blood = {}
        self._attacks = {}
        self._cleanups = {}
        self._seen = set()
        self._recall = {}

    @property
    def body_ids(self):
        return frozenset(self._blood)

    def stain(self, event_id, body_id):
        if not event_id or not body_id:
            raise ValueError('Blood evidence requires an event and a body')
        if event_id in self._attacks:
            if self._attacks[event_id].body_id != body_id:
                raise ValueError('This attack already identifies another body')
            return self._attacks[event_id]
        mark = self._blood.setdefault(body_id, BloodMark(event_id, body_id))
        self._attacks[event_id] = mark
        return mark

    def clean(self, event_id, body_id):
        if event_id in self._cleanups:
            if self._cleanups[event_id] != body_id:
                raise ValueError('This cleanup already identifies another body')
            return
        self._cleanups[event_id] = body_id
        self._blood.pop(body_id, None)

    def observe(self, mind_id, body_id, appearance=None):
        mark = self._blood.get(body_id)
        if mark is None:
            return None
        key = mind_id, mark.event_id, self._recall.get(mind_id, 0), appearance
        if key in self._seen:
            return None
        self._seen.add(key)
        name_key = sha256((appearance or body_id).encode()).hexdigest()[:12]
        return f'{mark.event_id}:blood:{mind_id}:{key[2]}:{name_key}'

    def forget(self, minds):
        for mind in minds:
            self._recall[mind] = self._recall.get(mind, 0) + 1


class NightEvidence:
    def reset_night_evidence(self):
        self.night_evidence = BloodEvidence(self.round_number)
        self._night_sound_receipts = {}
        self._night_sound_applied = set()
        self._heard_kill_receipts = set()
        self._night_attack_sound_specs = {}

    def body_has_night_blood(self, body):
        state = getattr(self, 'night_evidence', None)
        return state is not None and state.night == self.round_number and body in state.body_ids

    def mark_night_blood(self, attack):
        state = getattr(self, 'night_evidence', None)
        if state is None or state.night != self.round_number:
            self.night_evidence = state = BloodEvidence(self.round_number)
        state.stain(attack['attack_id'], attack['attacker_body_id'])
        self.knife_used_bloodlust = self.body_has_night_blood(self.body_id(self.player_name))
        if attack.get('minute') is not None:
            self.observe_room_blood(attack['room'], attack['minute'])

    def clean_night_blood(self, event_id, body):
        state = getattr(self, 'night_evidence', None)
        if state is not None and state.night == self.round_number:
            state.clean(event_id, body)
        self.knife_used_bloodlust = self.body_has_night_blood(self.body_id(self.player_name))

    def observe_night_blood(self, observer, subject, minute, *, observer_mind=None, subject_name=None):
        if observer == subject or not self.body_has_night_blood(subject):
            return
        mind = observer_mind or self.identity_state.mind_for_body(observer)
        if mind is None:
            return
        name = subject_name or self.perceived_name(subject)
        receipt = self.night_evidence.observe(mind, subject, name)
        if receipt is None:
            return
        text = f"At {format_night_time(int(minute))}, you saw blood on {name}'s clothes."
        self.remember_night_record(mind, receipt, text, 'eyewitness', body_id=observer)
        if self.identity_state.body_for_mind(mind) == observer:
            self.notice_night_event(observer, receipt, int(minute), text, persist=False)

    def observe_room_blood(self, room, minute):
        people = self.night_people(room)
        for observer, mind, _ in people:
            for subject, _, name in people:
                self.observe_night_blood(observer, subject, minute,
                    observer_mind=mind, subject_name=name)

    def record_heard_player_kill(self, event_id, hearers):
        if event_id in getattr(self, '_heard_kill_receipts', set()):
            return
        player_body = self.body_id(self.player_name)
        living = {body.body_id for body in self.body_states() if body.alive}
        if (set(hearers) & living) - {player_body}:
            self.queue_progress('heard_player_kill')
        if not hasattr(self, '_heard_kill_receipts'):
            self._heard_kill_receipts = set()
        self._heard_kill_receipts.add(event_id)
