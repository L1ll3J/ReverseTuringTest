"""Phase-aware item adapters with event-time perception and stable identities."""
from night_time import clock_time_in_night
from dataclasses import dataclass, replace

from ai_context import MemoryRecord
from ai_runtime import AIRequestError
from dev_trace import call_with_trace
from forged_photo import CompiledPhotograph, scene_digest
from game_rules import ItemRuleError
from catalogue_gameplay import finish_open_stages
from house_view import ROOM_LABELS
from house_routes import room_observation_name
from love_potion import LovePotionHistory
from private_experiences import PrivateExperienceStore
from night_perceptions import SoundKind


TEA_GUEST_MEMORY = (
    "From {begin} until {end}, you shared tea with {host} in the {room}. "
    "{host} had offered you a hot cup and a little respite from the chaos and uncertainty in the house. "
    "You remember the warmth between your hands, the soothing tea and a thoroughly enjoyable moment of peaceful company."
)
TEA_HOST_MEMORY = (
    "From {begin} until {end}, you shared tea with {guest} in the {room}. "
    "You had offered them a hot cup and a little respite from the chaos and uncertainty in the house. "
    "You remember the soothing tea and a thoroughly enjoyable moment of peaceful company."
)


@dataclass(frozen=True)
class TeaParticipant:
    body_id: str
    mind_id: str
    name: str


@dataclass(frozen=True)
class TeaInterval:
    event_id: str
    start_minute: int
    room: str
    host: TeaParticipant
    guest: TeaParticipant


class ItemPlaystylesGameplay:
    def prepare_deepfake_photo(self, instance_id, scene, activation_id, *, target_instance_id=None):
        if not isinstance(scene, str) or not scene.strip() or len(scene) > 2000:
            raise ItemRuleError('Describe a photograph scene in one to 2000 characters.')
        cache = getattr(self, '_compiled_photographs', None)
        if cache is None:
            cache = self._compiled_photographs = {}
        run, day, phase = self.run_id, self.round_number, self.phase
        actor, owner = self.body_id(self.player_name), self.player_owner_id
        identity = run, day, phase, instance_id, actor, owner, scene
        entry = cache.get(activation_id)
        if entry is not None and entry['identity'] != identity:
            raise ItemRuleError('This photograph activation already describes another scene or state.')
        if entry is None:
            entry = cache[activation_id] = {'identity': identity, 'compiled': None}
        context = self.item_use_context()
        cast = tuple(dict.fromkeys(body.perceived_name for body in context.bodies))
        rooms, runtime = context.available_rooms, self.ai_runtime
        captured_identity = self.identity_state

        def current():
            if (self.game_over or not self.player_alive or self.run_id != run
                    or self.round_number != day or self.phase != phase
                    or self.player_owner_id != owner or self.body_id(self.player_name) != actor
                    or self.identity_state != captured_identity):
                return False
            return (any(value.instance_id == instance_id and value.item_id == 'deepfake_photo'
                        for value in self.inventory.entries)
                    or self.item_rules.activation_item_id(activation_id) == 'deepfake_photo')

        def operation(scope=None):
            if entry['compiled'] is None:
                compiled = call_with_trace(runtime.compile_photograph, scene, cast, rooms, trace_scope=scope)
                if not isinstance(compiled, CompiledPhotograph) or compiled.source_digest != scene_digest(scene):
                    raise AIRequestError('The photograph could not be prepared. Please retry.')
                entry['compiled'] = compiled
            return entry['compiled']

        def ready(compiled):
            if current():
                self.use_inventory_item(instance_id, message=scene, activation_id=activation_id,
                    compiled_photograph=compiled, target_instance_id=target_instance_id)

        if entry['compiled'] is not None:
            ready(entry['compiled'])
        else:
            self.start_ai_request(operation, ready, 'Preparing photograph...',
                trace_task='compile_photograph', context_guard=current, allow_required_reply=True)
        return True

    def publish_prepared_photographs(self):
        prepared = getattr(self, '_prepared_photographs', {})
        for event_id, (run, due_day, description) in tuple(prepared.items()):
            if run != self.run_id:
                del prepared[event_id]
            elif due_day <= self.round_number:
                self.add_public_event(
                    'The Detective presents a photograph found this morning. '
                    f'Visible contents: {description} '
                    'This is a single still image; it shows no movements before or after.',
                    source='Photograph', display=False)
                del prepared[event_id]

    def record_camera_kill(self, target_body_id):
        if self.phase != 'action':
            return
        target = next((body for body in self.body_states() if body.body_id == target_body_id), None)
        if target is None or not target.is_npc or target.alive:
            return
        minute = getattr(self, '_night_world_minute', None)
        for photo in self.npc_items.photos_for_night(self.round_number):
            if (photo.player_body_id is None or photo.player_body_id == target_body_id
                    or photo.player_body_id not in photo.occupant_body_ids
                    or target_body_id not in photo.occupant_body_ids):
                continue
            if photo.captured_at is not None:
                if minute is None or clock_time_in_night(photo.captured_at) > minute:
                    continue
            self.catalogue_progress.record_camera_victim(self.round_number)
            self.trace_action('camera_victim_killed', photograph=photo, target_body_id=target_body_id)
            return

    def item_unavailable_reasons(self):
        from items import ITEM_CATALOGUE
        reasons = {}
        for item_id, definition in ITEM_CATALOGUE.items():
            if self.phase not in definition.phases:
                reasons[item_id] = ('Use during the discussion.' if 'conversation' in definition.phases
                                    else 'Use during the night.')
            elif self.phase == 'action':
                if item_id == 'dowsing_rod' and self.tactical_night.location is not None:
                    reasons[item_id] = 'Step outside before using the rod.'
                elif (definition.requires_copresence or item_id in {'tin_can_chime', 'banana_peel'}) and self.tactical_night.location is None:
                    reasons[item_id] = 'Enter a room with the people involved first.'
        return reasons

    def item_known_night_targets(self):
        roster = getattr(self, '_night_public_roster', {})
        known_dead = getattr(self, '_night_personal_dead', {}).get(self.player_owner_id, set())
        known_alive = getattr(self, '_night_known_alive_bodies', None)
        return tuple((body, name) for body, (name, was_alive) in roster.items()
                     if was_alive and body not in known_dead and body != self.body_id(self.player_name)
                     and (known_alive is None or body in known_alive))

    def item_night_snapshot(self):
        return tuple((body, room) for room in self.night_rooms
                     for body, _, _ in self.night_people(room))

    def item_event_minute(self, event):
        if event.minute is not None:
            return event.minute
        activity = getattr(self, 'night_activity', None)
        if activity is not None and activity.night == self.round_number:
            minute = getattr(self, '_night_world_minute', None)
            if minute is not None:
                return minute
        clock = getattr(self, 'tactical_night', None)
        if clock is not None and clock.night == self.round_number:
            return clock.minute
        arrivals = getattr(self, 'night_arrivals', None)
        if arrivals is not None and arrivals.night == self.round_number:
            return arrivals.minute
        return None

    def project_item_public_event(self, event):
        """Night public text means visible locally, never globally broadcast."""
        if event.phase != 'action' and self.phase != 'action':
            self.add_public_event(event.public_text, source='Observed event')
            return
        activity = getattr(self, 'night_activity', None)
        active_night = activity is not None and activity.night == self.round_number
        room = event.actor_room or event.room_id
        if room is None and active_night and event.target_body_id is not None:
            room = self.night_location(event.target_body_id)
        audience_current = active_night or (activity is None and room is not None)
        audience = tuple(self.night_people(room)) if audience_current else ()
        target = event.target_body_id
        participant_mind = (event.recipient_mind_id or self.identity_state.mind_for_body(target)
                            if target is not None else None)
        if room is None:
            # Only known shared outdoor presence establishes a wider audience.
            if not any(body == target for body, _, _ in audience):
                if participant_mind == self.player_owner_id:
                    self.record_history(event.public_text, display=True)
                elif participant_mind in self.mind_data:
                    self.remember_private(self.mind_data[participant_mind], self.label_for_mind(participant_mind),
                                          'experience', event.public_text, source='eyewitness')
                return
        elif target is not None and not any(body == target for body, _, _ in audience):
            # Entry effects resolve at the threshold before the entrant is installed in the room.
            if participant_mind == self.player_owner_id or participant_mind in self.mind_data:
                audience += ((target, participant_mind, event.target_name),)
        minute = self.item_event_minute(event)
        location = f'in the {room}' if room is not None else 'outside'
        prefix = (f'At {self.format_night_time(minute)}, {location}, ' if minute is not None
                  else f'In the {room}, ' if room is not None else 'Outside, ')
        text = prefix + event.public_text
        reactive = active_night and minute is not None
        for body, mind, _ in audience:
            if reactive:
                self.notice_night_event(body, event.event_id + ':visible', minute,
                                        text, mind=mind, source='eyewitness')
            elif mind == self.player_owner_id:
                self.record_history(text, display=True)
            elif mind in self.mind_data:
                self.remember_private(self.mind_data[mind], self.label_for_mind(mind),
                                      'experience', text, source='eyewitness')

    def apply_playstyles_event(self, event, personal_data, personal_handle):
        kind = event.event_type
        if kind == 'photo_prepared':
            prepared = getattr(self, '_prepared_photographs', None)
            if prepared is None:
                prepared = self._prepared_photographs = {}
            prepared[event.event_id] = (self.run_id, event.due_day, event.message)
            self.trace_action('forged_photograph_prepared', source='player_made', event=event)
        elif kind == 'emotion_cleared' and personal_data is not None:
            self.project_item_public_event(replace(event, public_text=
                f'{self.perceived_name(event.actor_body_id)} empties a bucket of cold water over {event.target_name}.'))
            love = personal_data.get('love_history', LovePotionHistory())
            personal_data['love_history'] = replace(love,
                experiences=finish_open_stages(love.experiences, event.day), pending=None)
            personal_data['spite_history'] = finish_open_stages(
                personal_data.get('spite_history', PrivateExperienceStore()), event.day)
            self.invalidate_prepared_turn('current_feelings_changed', changed=True)
        elif kind == 'public_proposal':
            self.project_item_public_event(replace(event,
                public_text=f'{event.target_name} abruptly proposes to {event.subject_name}.'))
            self.remember_physical_pair(event, personal_data, personal_handle, 'proposed to')
        elif kind == 'question_delegated':
            self.required_reply_anchor = None
            self.pending_direct_reply = None
            self.project_item_public_event(replace(event, public_text=
                f'{self.perceived_name(event.actor_body_id)} asks {event.target_name} to answer the current question.'))
        elif kind == 'appearance_copy_requested':
            self.ensure_identity_state()
            originals = getattr(self, '_temporary_appearances', None)
            if originals is None:
                originals = self._temporary_appearances = {}
            originals.setdefault(event.actor_body_id, self.identity_state.appearance_name(event.actor_body_id))
            self.project_item_public_event(replace(event, public_text=
                f'{self.perceived_name(event.actor_body_id)} now looks exactly like {event.target_name}.'))
            self.identity_state = self.identity_state.clone_appearance(event.actor_body_id, event.target_body_id)
            self.invalidate_prepared_turn('appearance_changed', changed=True)
            self.refresh_recipient_choices()
            self.refresh_conversation_stage()
        elif kind == 'round_robin_armed':
            self._round_robin_day = event.day
            self._round_robin_spoken = set()
        elif kind == 'guest_located':
            room, time = event.room_id, self.format_night_time(event.minute)
            if room in self.night_rooms:
                key = next(key for key, label in ROOM_LABELS.items() if label == room)
                self.house_view.set_observations(tuple(
                    replace(value, known_names=tuple(dict.fromkeys((*value.known_names, event.target_name))),
                            occupied_unknown=False, unknown_remainder=True, observed_at=time)
                    if key == room_id else value
                    for room_id, value in self.house_view.observations.items()))
                self.record_history(f'At {time}, the rod located {event.target_name} in the {room}.', display=True)
            else:
                self.record_history(f'At {time}, the rod could not locate {event.target_name}.', display=True)
        elif kind == 'laughter_requested':
            suffix = (f' in the {event.actor_room} at {self.format_night_time(event.minute)}'
                      if event.phase == 'action' else ' in front of the group')
            self.project_item_public_event(replace(event,
                public_text=f'{event.target_name} abruptly bursts into laughter.'))
            text = f'You felt an overwhelming impulse and burst into laughter{suffix}.'
            if personal_data is not None:
                self.remember_private(personal_data, personal_handle, 'experience', text)
            if event.phase == 'action':
                self.notice_night_event(event.target_body_id, event.event_id + ':reaction', event.minute,
                                        text, mind=event.recipient_mind_id, persist=False)
        elif kind == 'entry_chime_triggered':
            self.emit_night_sound(event.event_id + ':sound', event.room_id, event.minute, SoundKind.CHIME)
            text = (f'At {self.format_night_time(event.minute)}, as you entered the {event.room_id}, '
                    'you heard a clatter and saw a rig of tin cans at the entrance.')
            self.notice_night_event(event.target_body_id, event.event_id + ':rig', event.minute,
                                    text, mind=event.recipient_mind_id, source='eyewitness')
        elif kind == 'entrant_slipped':
            self.apply_slip_retreat(event)
        elif kind == 'room_trap_disarmed':
            room, minute = event.room_id, event.minute
            text = f'At {self.format_night_time(minute)}, {event.target_name} used a long stick to disarm a trap at the entrance to the {room}.'
            for body, mind, _ in tuple(self.night_people(room)):
                self.notice_night_event(body, event.event_id, minute, text, mind=mind, source='eyewitness')
        elif kind == 'tea_started':
            invited = {event.actor_body_id, event.target_body_id}
            participants = {body: TeaParticipant(body, mind, name)
                            for body, mind, name in self.night_people(event.actor_room) if body in invited}
            if (len(invited) == 2 and invited <= participants.keys() and event.minute is not None):
                self._tea_interval = TeaInterval(event.event_id, event.minute, event.actor_room,
                                                participants[event.actor_body_id], participants[event.target_body_id])

    def remember_physical_pair(self, event, actor_data, actor_handle, verb):
        subject_data = self.mind_data.get(event.subject_mind_id)
        subject_handle = self.label_for_mind(event.subject_mind_id)
        suffix = (f' in the {event.actor_room} at {self.format_night_time(event.minute)}'
                  if event.phase == 'action' else ' in front of the group')
        if actor_data is not None:
            self.remember_private(actor_data, actor_handle, 'experience',
                f'You felt an overwhelming impulse and {verb} {event.subject_name}{suffix}.')
        if subject_data is not None:
            self.remember_private(subject_data, subject_handle, 'experience',
                f'{event.target_name} abruptly {verb} you{suffix}.')

    def expire_temporary_appearances(self):
        originals = getattr(self, '_temporary_appearances', {})
        if originals:
            self.identity_state = self.identity_state.restore_appearances(originals)
            self._temporary_appearances = {}
            self.refresh_recipient_choices()
            self.refresh_conversation_stage()

    def round_robin_candidates(self, handles):
        handles = tuple(handles)
        if getattr(self, '_round_robin_day', None) != self.round_number:
            return handles
        spoken = getattr(self, '_round_robin_spoken', set())
        remaining = tuple(handle for handle in handles if self.mind_id(handle) not in spoken)
        if not remaining:
            # Reset only at a real commit, so preparing a turn cannot change policy.
            return handles
        return remaining

    def commit_open_floor_speaker(self, speaker):
        if getattr(self, '_round_robin_day', None) != self.round_number:
            return
        eligible = tuple(name for name, data in self.characters.items() if data['alive'] and name != self.player_name
                         and not self.item_rules.is_muffled(self.body_id(name)))
        if not self.round_robin_candidates(eligible):
            return
        spoken = self._round_robin_spoken
        if not any(self.mind_id(name) not in spoken for name in eligible):
            spoken.clear()
        spoken.add(self.mind_id(speaker))

    def close_tea_interval(self, minute, *, leaving_body=None):
        interval = getattr(self, '_tea_interval', None)
        if interval is None:
            return
        if leaving_body is not None and leaving_body not in {interval.host.body_id, interval.guest.body_id}:
            return
        self._tea_interval = None
        if minute <= interval.start_minute:
            return
        begin, end = self.format_night_time(interval.start_minute), self.format_night_time(minute)
        for person, template in ((interval.host, TEA_HOST_MEMORY), (interval.guest, TEA_GUEST_MEMORY)):
            text = template.format(begin=begin, end=end, room=interval.room,
                                   host=interval.host.name, guest=interval.guest.name)
            self.remember_night_record(person.mind_id, interval.event_id + ':tea', text,
                                       'self', body_id=person.body_id)

    def apply_slip_retreat(self, event):
        body, room, minute = event.target_body_id, event.room_id, event.minute
        self._slip_bruises.add(body)
        time = self.format_night_time(minute)
        text = f'At {time}, you slipped on a banana peel as you entered the {room}, bruising yourself.'
        for observer, mind, _ in tuple(self.night_people(room)):
            if observer != body:
                self.notice_night_event(observer, event.event_id + ':slip', minute,
                    f'At {time}, you saw {event.target_name} slip on a banana peel at the entrance to the {room}, bruising themselves.',
                    mind=mind)
        if body == self.body_id(self.player_name):
            self.record_history(text, display=True)
            self.close_tea_interval(minute, leaving_body=body)
            for observer, mind, _ in tuple(self.night_people(room)):
                if observer != body:
                    self.notice_night_event(observer, event.event_id + ':departure', minute,
                        f'At {time}, you saw {event.target_name} leave the {room} and head outside.',
                        mind=mind)
            self.night_arrivals.committed_room = None
            self.tactical_night.retreat_outside(event.event_id)
            self.record_history(f'At {time}, you left the {room} and retreated outside.', display=True)
        else:
            self.notice_night_event(body, event.event_id, minute, text, must_leave=True,
                                    mind=event.recipient_mind_id)

    def visible_playstyle_conditions(self):
        alive = {body.body_id for body in self.body_states() if body.alive}
        return tuple(MemoryRecord(self.round_number, 'public_event',
                     f'{self.perceived_name(body)} has a visible bruise.', 'Visible condition')
                     for body in sorted(self._slip_bruises & alive))

    def finish_night_item(self, action):
        self.close_tea_interval(action.ended_minute)
        self.finish_tactical_action()
        self.update_inventory_button()

    def night_attack_sound(self, attack_id, room, minute, kind, *, attacker_body=None, target_body=None):
        if kind is None:
            return frozenset()
        attacker_body = attacker_body or self.body_id(self.player_name)
        specs = getattr(self, '_night_attack_sound_specs', None)
        if specs is None:
            self._night_attack_sound_specs = specs = {}
        specification = (room, minute, kind, attacker_body, target_body)
        saved = specs.get(attack_id)
        if saved is not None and saved[0] != specification:
            raise ValueError('That attack sound receipt already identifies another attack')
        if saved is None:
            people = tuple(self.night_people(room))
            covered = (room is not None and self.item_rules.consume_sound_cover(
                attack_id, attacker_body, self.round_number))
            attacker = self.perceived_name(attacker_body)
            target = self.perceived_name(target_body) if target_body is not None else None
            saved = specification, people, covered, attacker, target
            specs[attack_id] = saved
        _, people, covered, attacker, target = saved
        if covered:
            self.emit_night_sound(attack_id + ':thunder', room, minute, SoundKind.THUNDER)
        # People present have the attack's direct account, not a distant sound.
        heard = (set(self.emit_night_sound(attack_id + ':sound', room, minute, kind,
            local_only=covered, exclude_bodies={body for body, _, _ in people}))
                 if room is not None else set())
        if kind == SoundKind.CRY and target_body is not None:
            time = self.format_night_time(minute)
            for body, mind, _ in people:
                if body == target_body:
                    continue
                if mind == self.player_owner_id and body == attacker_body:
                    text = f'At {time}, {target} screamed as you stabbed them in the {room_observation_name(room)}.'
                elif body != attacker_body:
                    text = f'At {time}, {target} screamed as {attacker} stabbed them in the {room_observation_name(room)}.'
                else:
                    continue
                self.remember_night_record(mind, attack_id + ':scream', text, 'hearing', body_id=body)
        # Co-present witnesses also heard the real attack, even under thunder.
        heard.update(body for body, _, _ in people if body not in {attacker_body, target_body})
        return frozenset(heard)
