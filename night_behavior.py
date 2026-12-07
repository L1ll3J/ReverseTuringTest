"""Character-controlled plans and bounded reactions on the authoritative night clock."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from ai_context import DialogueLine, MemoryRecord, PublicState
from ai_runtime import AIRequestError
from game_rules import DeathCause
from dev_trace import call_with_trace
from night_activity import NightActivity, NightFact, NightTrigger
from night_planning import booking_text, make_batch, make_plan_context, project_next_night
from night_decisions import NightPlan, NightReaction, NightSituation
from night_perceptions import SoundEvent, SoundKind, SoundObserver, project_sound
from night_time import EVENING_START, format_night_time, clock_time_in_night
from night_route_world import NightRouteWorld
from house_routes import room_observation_name
from night_reaction_origins import NightReactionOrigins


class NightBehavior(NightRouteWorld):
    def submit_night_decision(self, operation, on_success, status, *, guard=None, trace_task="night_decision"):
        self.start_ai_request(operation, on_success, status, trace_task=trace_task,
                              context_guard=guard, allow_required_reply=True)

    def capture_night_knowledge(self):
        self.ensure_identity_state()
        self._night_public_roster = {
            body.body_id: (self.perceived_name(body.body_id), body.alive) for body in self.body_states()}
        self._night_public_events = self.recalled_public_events()
        self._night_public_dialogue = self.recalled_dialogue()

    def build_night_context(self, character):
        mind = self.mind_id(character)
        dead = self._night_personal_dead.get(mind, set())
        names = self._night_known_names.get(mind, {})
        alive_names, dead_names = [], []
        for body, (name, was_alive) in self._night_public_roster.items():
            (alive_names if was_alive and body not in dead else dead_names).append(names.get(body, name))
        state = PublicState(self.round_number, tuple(alive_names), tuple(dead_names), self.night_rooms)
        body = next(body for body in self.body_states() if body.label == character)
        context = make_plan_context(body, self.mind_data[mind], self.identity_state, state,
                                    self._night_public_events, self._night_public_dialogue,
                                    vote_reversed=self.item_rules.backwards_crown_armed,
                                    abstention_allowed=not self.item_rules.compulsory_attendance_armed)
        return replace(context,
            dialogue=(*context.dialogue, *getattr(self, '_night_local_dialogue', {}).get(mind, ())),
            experiences=tuple(record for record in context.experiences
                if not (record.round_number == self.round_number and record.source == 'room_speech')))

    def night_runtime_key(self):
        runtime = self.ai_runtime
        return id(runtime), runtime.config, str(runtime.prompt_root)

    def night_planning_batch(self, bodies, rooms, reservations):
        requests = tuple((body.body_id, self.build_night_context(body.label),
                          reservations.get(body.body_id)) for body in bodies)
        return make_batch(self.run_id, self.round_number, self.night_runtime_key(), self.identity_state,
                          self.body_states(), rooms, reservations, requests, self.item_rules)

    @staticmethod
    def request_night_plans(runtime, batch, scope=None):
        if not batch.requests:
            return {}
        with ThreadPoolExecutor(max_workers=len(batch.requests)) as executor:
            futures = {body: executor.submit(call_with_trace, runtime.plan_night, context,
                       batch.rooms, booking, trace_scope=scope) for body, context, booking in batch.requests}
            plans = {body: future.result() for body, future in futures.items()}
        if any(not isinstance(plan, NightPlan) or any(room not in batch.rooms for room in plan.room_order)
               for plan in plans.values()):
            raise AIRequestError('A guest could not choose a valid room. Please retry.')
        return plans

    def prepare_next_night_plans(self):
        # One physical batch at a time, even across resets and cancellation.
        previous = getattr(self, '_night_plan_prefetch', None)
        if previous is not None:
            if not previous['running'] and (previous['batch'].run_id != self.run_id
                    or previous['batch'].runtime_key != self.night_runtime_key()):
                self._night_plan_prefetch = None
            else:
                return
        if self.game_over or self.phase != 'voting' or not self.voting_resolved:
            return
        batch = project_next_night(run_id=self.run_id, day=self.round_number,
            runtime_key=self.night_runtime_key(), identity=self.identity_state,
            originals=getattr(self, '_temporary_appearances', {}), bodies=self.body_states(),
            minds=self.mind_data, rooms=self.rooms, closed_rooms=self.old_crime_scenes,
            rules=self.item_rules, public_events=self.recalled_public_events(), dialogue=self.recalled_dialogue())
        if batch is None:
            return
        entry = {'batch': batch, 'done': False, 'plans': None, 'error': None,
                 'consumer': None, 'after_drain': None, 'running': True}
        self._night_plan_prefetch = entry
        runtime = self.ai_runtime
        scope = self.trace.new_job('night_plan', metadata={'round': batch.day, 'speculative': True})

        def ready(plans):
            entry.update(done=True, plans=plans)
            if entry['consumer'] is not None:
                entry['consumer'](plans, None)

        def failed(message):
            entry.update(done=True, error=message)
            if entry['consumer'] is not None:
                entry['consumer'](None, message)

        def finished():
            entry['running'] = False
            after = entry['after_drain']
            if after is not None:
                if getattr(self, '_night_plan_prefetch', None) is entry:
                    self._night_plan_prefetch = None
                after()
            elif batch.run_id != self.run_id or batch.runtime_key != self.night_runtime_key() or self.game_over:
                if getattr(self, '_night_plan_prefetch', None) is entry:
                    self._night_plan_prefetch = None

        self.start_night_planning_worker(lambda: self.request_night_plans(runtime, batch, scope),
                                         ready, failed, finished)

    def prepare_night_choices(self, bodies, available_rooms, reservations):
        self.phase = "night_planning"
        self._night_work_busy = True
        self._night_observation_receipts = set()
        self._night_local_dialogue = {}
        self._night_reacted_at = {}
        self._night_personal_dead = {mind: set() for mind in self.mind_data}
        self._night_known_names = {mind: {} for mind in self.mind_data}
        self._night_bad_rooms = {mind: set() for mind in self.mind_data}
        self._night_experience_starts = {mind: len(data['experiences']) for mind, data in self.mind_data.items()}
        self._night_experience_round = self.round_number
        self._night_outside = set()
        self._night_world_minute = EVENING_START
        self._night_until = None
        self._night_finalizing = False
        self._night_resume = None
        self.room_assignments = {room: [] for room in self.rooms}
        self.room_buttons_widget.show()
        self.weapon_action_panel.hide()
        for button in self.room_buttons.values():
            button.setEnabled(False)
        self.house_view.reset_observations(tuple(replace(record, known_names=(), unknown_remainder=True,
            available=False, observed_at=None) for record in self.house_view.observations.values()))
        for body in bodies:
            booking = reservations.get(body.body_id)
            if booking:
                self.remember_night_record(self.mind_id(body.label), f'booking:{self.round_number}:{body.body_id}',
                                          booking_text(booking), 'booking')
        runtime = self.ai_runtime
        batch = self.night_planning_batch(bodies, available_rooms, reservations)

        def operation(scope=None):
            return self.request_night_plans(runtime, batch, scope)

        def current():
            return (self.run_id == batch.run_id and self.round_number == batch.day
                    and self.phase == 'night_planning' and not self.game_over
                    and self.identity_state == batch.identity and self.night_runtime_key() == batch.runtime_key
                    and self.night_planning_batch(bodies, available_rooms, reservations) == batch)

        def ready(plans):
            self._night_plans = dict(plans or {})
            # The established allocator remains the single reservation/capacity boundary.
            assignments = self.assign_night_plans(tuple(body.body_id for body in bodies),
                                                  available_rooms, reservations, plans)
            self.trace_action('night_plans_committed', plans=plans, assignments=assignments)
            self.install_night_schedule(assignments)

        def foreground():
            if current():
                pending = getattr(self, '_night_plan_prefetch', None)
                if pending is not None and pending['running']:
                    pending['consumer'] = None
                    pending['after_drain'] = foreground
                    self.ai_busy = True
                    return
                self.ai_busy = False
                self.submit_night_decision(operation, ready, 'The house is settling for the night.',
                                           guard=current, trace_task='night_plan')

        # Fresh NPCs have no history to interpret. Preserve the existing first-night
        # allocator's single-pair rule, reservations and capacity boundary.
        if self.round_number == 1:
            ready(None)
            return
        entry = getattr(self, '_night_plan_prefetch', None)
        if entry is None:
            foreground()
            return
        if entry['batch'] != batch:
            entry['consumer'] = None
            if entry['running']:
                self.ai_busy = True
                entry['after_drain'] = foreground
            else:
                self._night_plan_prefetch = None
                foreground()
            return

        def consume(plans, error):
            if not current():
                entry['consumer'] = None
                entry['after_drain'] = lambda: None
                if (self.phase == 'night_planning' and self.run_id == batch.run_id
                        and self.round_number == batch.day):
                    self.ai_busy = False
                return
            self.ai_busy = False
            self.secondary_output_area.clear()
            if entry['running']:
                entry['after_drain'] = lambda: None
            elif getattr(self, '_night_plan_prefetch', None) is entry:
                self._night_plan_prefetch = None
            if error is None:
                ready(plans)
            else:
                self.secondary_output_area.setText(error)
                self.secondary_output_area.show()
                self.retry_action = foreground
                self.retry_button.show()
            self.update_inventory_button()

        entry['consumer'] = consume
        if entry['done']:
            consume(entry['plans'], entry['error'])
        else:
            self.ai_busy = True
            self.secondary_output_area.setText('...')
            self.secondary_output_area.show()

    def assign_night_plans(self, body_ids, rooms, reservations, plans):
        return self.resolve_night_placements(body_ids, rooms, reservations, plans)

    def begin_night_activity(self):
        if getattr(self, '_night_origins_run', None) != self.run_id:
            self.night_reaction_origins = NightReactionOrigins()
            self._night_origins_run = self.run_id
        else:
            self.night_reaction_origins.begin_night()
        self._night_speech_origins = {}
        self.night_activity = NightActivity(self.round_number, travel_minutes=1, departure_minutes=1)
        self._night_player_in_transit = False
        self._night_impacts = {}
        self._night_work_busy = True
        self._night_world_minute = self.night_arrivals.start_minute
        self.night_arrivals.cursor = 0
        self.night_arrivals.set_clock(self._night_world_minute)
        self.initialize_outdoor_world()
        self.initialize_route_journal()

    def remember_night_record(self, mind, event_id, text, source, *, body_id=None, display_detail=False,
                              minute=None, observation_context=None):
        receipt = event_id, mind, source
        if receipt in self._night_observation_receipts:
            return False
        self._night_observation_receipts.add(receipt)
        if mind == self.player_owner_id:
            self.notice_wait_activity(minute)
            self.record_history(text, display=True,
                group_id=getattr(self, '_night_display_group', None) if display_detail else None)
        elif mind in self.mind_data:
            self.mind_data[mind]['experiences'].append(MemoryRecord(
                self.round_number, 'experience', text, source, observation_context=observation_context))
            self.invalidate_prepared_turn('night_memory_added', changed=True)
        self.trace.record('night_memory_added', {'round': self.round_number, 'event_id': event_id,
            'recipient_mind_id': mind, 'recipient_body_id': body_id, 'source': source, 'text': text,
            'observation_context': observation_context})
        return True

    def notice_night_event(self, body, event_id, minute, text, *, account=None, must_leave=False,
                           mind=None, persist=True, source='eyewitness', dead_body=None, react=True,
                           origins=None, cause=None, reconsider=False):
        activity = getattr(self, 'night_activity', None)
        if activity is None or activity.night != self.round_number:
            return
        mind = mind or self.identity_state.mind_for_body(body)
        if mind is None:
            return
        if persist:
            self.remember_night_record(mind, event_id, text, source, body_id=body, minute=minute)
        if dead_body is not None:
            self._night_personal_dead.setdefault(mind, set()).add(dead_body)
        if mind == self.player_owner_id or not react:
            return
        novelty = getattr(self, 'night_reaction_origins', None)
        if novelty is None:
            self.night_reaction_origins = novelty = NightReactionOrigins()
        if not novelty.observe(mind, event_id, origins=origins, cause=cause, reconsider=reconsider,
                               payload=(body, minute, text, account, must_leave, source, dead_body)):
            return
        current_body = self.identity_state.body_for_mind(mind)
        fact = NightFact(event_id, minute, account) if account else None
        activity.observe(current_body, mind, NightTrigger(event_id, minute, text, must_leave), fact=fact)

    def night_location(self, body):
        if body == self.body_id(self.player_name):
            return self.night_arrivals.committed_room if self.night_arrivals is not None else None
        label = self.label_for_body(body)
        return next((room for room, names in self.room_assignments.items() if label in names), None)

    def night_people(self, room):
        if room == 'Outside':
            room = None
        if room is None:
            result = [(body.body_id, self.identity_state.mind_for_body(body.body_id), self.perceived_name(body.body_id))
                      for body in self.body_states() if body.alive and body.body_id in self._night_outside]
            if (self.player_alive and self.night_arrivals.committed_room is None
                    and not getattr(self, "_night_player_in_transit", False)
                    and self._night_world_minute >= self.night_arrivals.player_start_minute):
                result.append((self.body_id(self.player_name), self.player_owner_id, self.perceived_actor(self.player_name)))
            return tuple(result)
        result = [(self.body_id(name), self.mind_id(name), self.perceived_actor(name))
                  for name in self.room_assignments.get(room, ()) if self.characters.get(name, {}).get('alive')]
        if self.player_alive and self.night_location(self.body_id(self.player_name)) == room:
            result.append((self.body_id(self.player_name), self.player_owner_id, self.perceived_actor(self.player_name)))
        return tuple(result)

    def night_local_references(self, room):
        """Freeze one local alias projection, including every actual participant."""
        people = self.night_people(room)
        handles = tuple(self.label_for_body(body) for body, _, _ in people)
        labels = self.room_actor_labels(room, handles)
        return tuple((body, label) for (body, _, _), label in zip(people, labels))

    def night_corpses(self, room):
        room = 'Outside' if room is None else room
        corpses = {}
        for record in self.item_deaths.values():
            if record.day == self.round_number and record.room_id == room:
                corpses[record.body_id] = record.observed_name or self.perceived_name(record.body_id)
        for attack in self.night_attacks:
            if attack['killed'] and attack['room'] == room:
                corpses[attack['corpse_body_id']] = attack['corpse_name']
        return corpses

    def encounter_reaction_origins(self, mind, encountered, audience):
        novelty = getattr(self, 'night_reaction_origins', None)
        return novelty.encounter(mind, encountered, audience) if novelty is not None else frozenset()

    def notice_room_encounters(self, event_id, entrant, room, minute):
        people = self.night_people(room)
        self.observe_room_blood(room, minute)
        entrant_mind = self.identity_state.mind_for_body(entrant)
        entrant_name = self.perceived_name(entrant)
        for body, mind, name in people:
            if body == entrant:
                others = [person_name for other, _, person_name in people if other != entrant]
                if not others:
                    continue
                text = f'At {self.format_night_time(minute)}, you entered the {room} and found {", ".join(others)} there.'
            else:
                text = f'At {self.format_night_time(minute)}, {entrant_name} entered the {room}.'
                self._night_known_names.setdefault(mind, {})[entrant] = entrant_name
            encountered = ([person_name for other, _, person_name in people if other != entrant]
                           if body == entrant else [entrant_name])
            origins = self.encounter_reaction_origins(mind, encountered,
                tuple(person_mind for _, person_mind, _ in people))
            self.notice_night_event(body, event_id + ':meeting', minute, text, persist=False,
                                    react=bool(origins), origins=origins, reconsider=True)
            if body != entrant:
                self._night_known_names.setdefault(entrant_mind, {})[body] = name

    @staticmethod
    def format_night_time(minute):
        return format_night_time(minute)

    def player_observes_night_room(self, room, minute):
        return (minute >= self.night_arrivals.player_start_minute and self.player_alive and not getattr(self, "_night_player_in_transit", False)
                and room is not None and self.night_arrivals.committed_room == room)

    def resolve_guest_entry(self, event, *, observed=False, outside=False):
        if event.event_id in self._arrival_entry_events:
            return self.game_over
        self._arrival_entry_events.add(event.event_id)
        self.settle_planned_arrival(event.event_id, "completed")
        guest = self.label_for_body(event.body_id)
        if not self.characters.get(guest, {}).get('alive'):
            return self.game_over
        room, minute = event.room, event.minute
        for names in self.room_assignments.values():
            if guest in names:
                names.remove(guest)
        self._night_outside.discard(event.body_id)
        if guest not in self.room_assignments[room]:
            self.room_assignments[room].append(guest)
        self.remember_arrival(event.event_id + ':entry', event.body_id,
            f'At {event.time}, you entered the {room}.', source='eyewitness')
        self.remember_room_entry(event.event_id, event.body_id, room, event.time)
        if observed:
            self.project_arrival(event)
            self.notice_wait_activity(minute)
            self.record_history(f'At {event.time}, {self.perceived_name(event.body_id)} entered the {room}.', display=True)
        terminal = self.resolve_room_entry_items(f'{self.run_id}:{event.event_id}:entry:{room}', room,
                                                {event.body_id}, disclose=observed)
        if not terminal:
            for witness, _, _ in self.night_people(room):
                if witness != event.body_id:
                    self.discover_night_corpses(witness, room, minute, event.event_id + ':aftermath', entering=False)
        if terminal or not self.characters.get(guest, {}).get('alive'):
            self.night_activity.cancel(self.identity_state.mind_for_body(event.body_id))
            return terminal
        self.notice_room_encounters(event.event_id, event.body_id, room, minute)
        self.discover_night_corpses(event.body_id, room, minute, event.event_id)
        self.night_arrival_resolved.emit({'arrival': event, 'room': room,
                                         'corpse_body_ids': tuple(self.night_corpses(room))})
        self.trace_action('night_arrival_resolved', arrival=event, room=room, observed=observed)
        if event.body_id not in self._camera_checked:
            self._camera_due[event.body_id] = max(self.night_arrivals.player_start_minute, minute + 5)
        self.update_room_button_states()
        return False

    def discover_night_corpses(self, body, room, minute, event_id, *, entering=True):
        location = room
        room = room_observation_name(room)
        for corpse, name in self.night_corpses(location).items():
            if corpse == body:
                continue
            time = self.format_night_time(minute)
            torn_apart = any(record.body_id == corpse and record.day == self.round_number
                             and record.cause == DeathCause.TRAP for record in self.item_deaths.values())
            if torn_apart and entering:
                text = (f'At {time}, you stepped into the {room}. Blood and scattered remains lay across the floor. '
                        f'Among them, you recognised {name}; their body had been torn apart.')
                account = f"At {time}, I found {name}'s body torn apart in the {room}, with blood and scattered remains across the floor."
            else:
                text = f"At {time}, you found {name}'s body lying dead in the {room}."
                account = f"At {time}, I found {name}'s body in the {room}."
            if location not in (None, 'Outside'):
                self._night_bad_rooms.setdefault(self.identity_state.mind_for_body(body), set()).add(location)
            self.notice_night_event(body, f'{event_id}:corpse:{corpse}', minute, text,
                account=account, must_leave=location not in (None, 'Outside'), dead_body=corpse,
                cause=f'corpse:{corpse}', reconsider=entering)

    def forget_night_recollections(self):
        """Remove learned knowledge, then perceive only the current physical scene."""
        self.mark_route_recall_boundary()
        if getattr(self, 'night_reaction_origins', None) is not None:
            self.night_reaction_origins.forget(mind for mind in self.mind_data if mind != self.player_owner_id)
        if getattr(self, 'night_evidence', None) is not None:
            self.night_evidence.forget(mind for mind in self.mind_data if mind != self.player_owner_id)
        for field in ('_night_personal_dead', '_night_known_names', '_night_bad_rooms'):
            previous = getattr(self, field, {})
            setattr(self, field, {mind: value for mind, value in previous.items()
                                 if mind == self.player_owner_id})
        if self.phase != 'action' or getattr(self, 'night_activity', None) is None:
            return
        minute = self._night_world_minute
        event_id = f'{self.run_id}:wipe:{self.public_history_order}:{minute}'
        travelling = {transit.mind_id for transit in self.night_activity.travelling}
        for body in self.body_states():
            mind = self.identity_state.mind_for_body(body.body_id)
            if not body.alive or mind == self.player_owner_id or mind in travelling:
                continue
            room = self.night_location(body.body_id)
            people = self.night_people(room)
            if not any(other == body.body_id for other, _, _ in people):
                continue
            self._night_known_names[mind] = {other: name for other, _, name in people}
            for other, _, name in people:
                self.observe_night_blood(body.body_id, other, minute, observer_mind=mind, subject_name=name)
            self.discover_night_corpses(body.body_id, room, minute, event_id, entering=False)

    def commit_room_speech(self, body, utterance, event_id, minute, *, addressee_body=None):
        """Commit one person's spoken claim only to the minds actually within earshot."""
        if not isinstance(utterance, str) or not utterance.strip() or len(utterance) > 1200:
            raise ValueError('A room utterance requires spoken words')
        mind = self.identity_state.mind_for_body(body)
        if self.item_rules.is_muffled(body):
            return False
        room = self.night_location(body)
        people = self.night_people(room)
        if mind is None or not any(person == body for person, _, _ in people):
            return False
        receipt = (event_id, mind, 'room_speech')
        if receipt in self._night_observation_receipts:
            return False
        utterance = utterance.strip()
        name = self.perceived_name(body)
        time = self.format_night_time(minute)
        place = f'in the {room}' if room is not None else 'outside the house'
        self.public_history_order += 1
        present_bodies = {person for person, _, _ in people}
        if addressee_body not in present_bodies or addressee_body == body:
            addressee_body = None
        addressee = dict(self.night_local_references(room)).get(addressee_body)
        line = DialogueLine(self.round_number, name, utterance, addressee=addressee, speaker_mind_id=mind,
                            public_order=self.public_history_order, minute=minute, room=room or "Outside")
        local = getattr(self, '_night_local_dialogue', None)
        if local is None:
            self._night_local_dialogue = local = {}
        heard_by_player = False
        inherited = (getattr(self, '_night_speech_origins', {}).get(event_id)
                     if mind != self.player_owner_id else None)
        speech_origins = inherited if inherited is not None else ((mind, event_id),)
        novelty = getattr(self, 'night_reaction_origins', None)
        if novelty is not None:
            novelty.observe(mind, event_id + ':own-speech', origins=speech_origins)
        for listener_body, listener_mind, _ in people:
            text = (f'At {time}, you said {place}: "{utterance}"' if listener_mind == mind
                    else f'At {time}, {name} said {place}: "{utterance}"')
            # Player history is speech, not a duplicate prose memory plus speech.
            if listener_mind == self.player_owner_id:
                self._night_observation_receipts.add((event_id, listener_mind, 'room_speech'))
                heard_by_player = True
            else:
                self.remember_night_record(listener_mind, event_id, text, 'room_speech', body_id=listener_body)
            local.setdefault(listener_mind, []).append(line)
            if listener_mind != mind:
                self.notice_night_event(listener_body, event_id + ':heard', minute, text, persist=False,
                    origins=speech_origins)
        if heard_by_player:
            self.notice_wait_activity(minute)
            self.record_history(utterance, kind='speech', speaker=name, speaker_id=body, display=True)
        self.trace_action('night_speech_committed', event_id=event_id, speaker_body_id=body,
                          speaker_mind_id=mind, minute=minute, room=room,
                          audience_mind_ids=tuple(listener_mind for _, listener_mind, _ in people),
                          addressee_body_id=addressee_body)
        player_body = self.body_id(self.player_name)
        if addressee_body == player_body and mind != self.player_owner_id and heard_by_player:
            self.offer_night_reply(event_id, body, mind, player_body, room, minute)
        return True

    def reaction_destinations(self, ticket):
        current = self.night_location(ticket.body_id)
        if not self.night_activity.can_depart(ticket.mind_id, must_leave=ticket.must_leave):
            return ()
        if self.night_activity.moves_used(ticket.mind_id) >= self.night_activity.max_moves:
            return ('Outside',) if current is not None else ()
        bad = self._night_bad_rooms.get(ticket.mind_id, set())
        rooms = tuple(room for room in self.night_rooms if room != current and room not in bad)
        return (*rooms, 'Outside') if current is not None else rooms

    def unoccupied_night_destinations(self, ticket):
        # Commit capacity separately so private bookings never enter another guest's request.
        living = {body.body_id for body in self.body_states() if body.alive and body.is_npc}
        bookings = self.night_arrivals.destinations
        return tuple(room for room in self.reaction_destinations(ticket)
                     if room == 'Outside' or sum(body in living and body != ticket.body_id and destination == room
                         for body, destination in bookings.items()) < 2)

    def process_night_reactions(self):
        pending = []
        travelling = ({transit.mind_id for transit in self.night_activity.transits}
                      | set(self._night_planned_minds.values()))
        for ticket in self.night_activity.pending_tickets():
            handle = self.label_for_body(ticket.body_id)
            if (ticket.mind_id == self.player_owner_id or not self.characters.get(handle, {}).get('alive')
                    or self.identity_state.mind_for_body(ticket.body_id) != ticket.mind_id):
                self.night_activity.cancel(ticket.mind_id)
                continue
            if (ticket.mind_id not in travelling
                    and getattr(self, "_night_reacted_at", {}).get(ticket.mind_id) != self._night_world_minute):
                pending.append(ticket)
        if not pending:
            return False
        contexts = {}
        for ticket in pending:
            room = self.night_location(ticket.body_id)
            local_references = self.night_local_references(room)
            recipients = {reference: body for body, reference in local_references if body != ticket.body_id}
            situation = NightSituation(self._night_world_minute, room, self.unoccupied_night_destinations(ticket),
                tuple(recipients),
                '\n'.join(trigger.text for trigger in ticket.triggers),
                ticket.must_leave and room is not None)
            contexts[ticket.ticket_id] = (self.build_night_context(self.label_for_body(ticket.body_id)), situation, recipients)
        runtime, activity, identity = self.ai_runtime, self.night_activity, self.identity_state
        run, day, minute = self.run_id, self.round_number, self._night_world_minute
        def operation(scope=None):
            with ThreadPoolExecutor(max_workers=min(4, len(contexts))) as executor:
                futures = {key: executor.submit(call_with_trace, runtime.react_night, context, situation,
                    trace_scope=scope) for key, (context, situation, _) in contexts.items()}
                reactions = {key: future.result() for key, future in futures.items()}
            for key, result in reactions.items():
                situation = contexts[key][1]
                if (not isinstance(result, NightReaction) or any(room not in situation.destinations for room in result.room_order)
                        or result.action == 'stay' and situation.must_leave
                        or result.addressee is not None and result.addressee not in situation.people_here):
                    raise AIRequestError('A guest could not complete their response. Please retry.')
            return reactions
        def current():
            return (self.run_id == run and self.round_number == day and self.phase == 'action'
                    and not self.game_over and self.night_activity is activity and self.identity_state == identity
                    and self._night_world_minute == minute)
        def ready(reactions):
            committed = []
            for ticket in pending:
                reaction = reactions[ticket.ticket_id]
                if reaction.action == 'leave':
                    destinations = self.unoccupied_night_destinations(ticket)
                    desired = next((room for room in reaction.room_order if room in destinations), None)
                    if desired is None:
                        # Another simultaneous decision reserved the remaining space.
                        # Keep this decision pending and ask against refreshed legal choices.
                        continue
                    source = self.night_location(ticket.body_id)
                    activity.queue_move(ticket, source, desired, minute)
                    self.cancel_planned_arrival(ticket.body_id)
                    self.night_arrivals.destinations[ticket.body_id] = desired
                committed.append(ticket)
                activity.acknowledge(ticket)
                self._night_reacted_at[ticket.mind_id] = minute
            # New speech belongs after the committed frozen tickets are acknowledged.
            for ticket in committed:
                reaction = reactions[ticket.ticket_id]
                if reaction.utterance is not None and not self.item_rules.is_muffled(ticket.body_id):
                    self._night_speech_origins[ticket.ticket_id + ':speech'] = self.night_reaction_origins.for_events(
                        ticket.mind_id, (trigger.event_id for trigger in ticket.triggers))
                    self.queue_night_speech(ticket.body_id, ticket.mind_id, reaction.utterance,
                        ticket.ticket_id + ':speech', minute, self.night_location(ticket.body_id),
                        contexts[ticket.ticket_id][2].get(reaction.addressee))
            self._process_night_events()
        self.submit_night_decision(operation, ready, 'Movement in the house.', guard=current, trace_task='night_reaction')
        return True

    def depart_night_guest(self, transit):
        if self.night_activity.depart(transit.event_id) is None:
            return
        label = self.label_for_body(transit.body_id)
        if (not self.characters.get(label, {}).get("alive")
                or self.identity_state.mind_for_body(transit.body_id) != transit.mind_id):
            self.night_activity.cancel(transit.mind_id)
            return
        self.cancel_planned_arrival(transit.body_id)
        self.register_route_journey(transit.event_id, transit.body_id, transit.source_room,
                                    transit.destination, transit.depart_minute, transit.arrival_minute)
        self.close_tea_interval(transit.depart_minute, leaving_body=transit.body_id)
        name = self.label_for_body(transit.body_id)
        appearance = self.perceived_name(transit.body_id)
        room, minute = transit.source_room, transit.depart_minute
        time = self.format_night_time(minute)
        for observer, mind, _ in self.night_people(room):
            if observer != transit.body_id and room is not None:
                self.remember_night_record(mind, transit.event_id + ':departure',
                    (f'At {time}, you saw {appearance} leave the {room}.' if room is not None
                     else f'At {time}, you saw {appearance} head into the house.'), 'eyewitness', body_id=observer)
        if room is not None and name in self.room_assignments[room]:
            self.room_assignments[room].remove(name)
        self._night_outside.discard(transit.body_id)
        self.night_arrivals.destinations[transit.body_id] = transit.destination
        self._camera_due.pop(transit.body_id, None)
        self.remember_night_record(transit.mind_id, transit.event_id + ':own',
            f'At {time}, you left the {room or "outside of the house"} and headed towards {transit.destination}.', 'self',
            body_id=transit.body_id)
        if self.player_observes_night_room(room, minute):
            if transit.body_id in self._arrival_observed_bodies.get(room, ()):
                self._arrival_observed_bodies[room].remove(transit.body_id)
                self.project_arrival_departure(room, time)
        self.trace_action('night_guest_departed', transit=transit)

    def arrive_night_guest(self, transit):
        self.night_activity.arrive(transit.event_id)
        label = self.label_for_body(transit.body_id)
        if (not self.characters.get(label, {}).get('alive')
                or self.identity_state.mind_for_body(transit.body_id) != transit.mind_id):
            self.night_activity.cancel(transit.mind_id)
            return
        minute, destination = transit.arrival_minute, transit.destination
        time = self.format_night_time(minute)
        if destination == 'Outside':
            self._night_outside.add(transit.body_id)
            self.remember_night_record(transit.mind_id, transit.event_id + ':outside',
                f'At {time}, you reached the outside of the house and stayed there.', 'self', body_id=transit.body_id)
            if (minute >= self.night_arrivals.player_start_minute
                    and self.night_arrivals.committed_room is None and not self._night_player_in_transit):
                self.notice_wait_activity(minute)
                self.record_history(f'At {time}, {self.perceived_name(transit.body_id)} came outside.', display=True)
            self.notice_outdoor_encounters(transit.event_id, transit.body_id, minute)
            return
        from night_arrivals import Arrival, ARRIVAL_ROUTES
        event = Arrival(transit.event_id + ':entry', transit.body_id, destination, minute, ARRIVAL_ROUTES[destination])
        self.resolve_guest_entry(event, observed=self.player_observes_night_room(destination, minute))
        if transit.body_id not in self._camera_checked:
            self._camera_due[transit.body_id] = max(self.night_arrivals.player_start_minute, minute + 5)
        self.trace_action('night_guest_relocated', transit=transit)

    def advance_reactive_world(self, until, continuation=None, *, final=False):
        self._night_work_busy = True
        self._night_finalizing = final
        self._night_until = max(until, self.night_arrivals.deadline_minute) if final else until
        self._night_resume = continuation
        self.refresh_night_actions()
        self._process_night_events()



    def capture_reactive_photo(self, body, minute):
        self._camera_checked.add(body)
        owner = self.label_for_body(body)
        if owner == self.player_name or not self.characters.get(owner, {}).get('alive'):
            return
        rooms = {room: list(names) for room, names in self.room_assignments.items()}
        if self.player_alive and self.night_arrivals.committed_room is not None:
            rooms[self.night_arrivals.committed_room].append(self.player_name)
        if not any(owner in names for names in rooms.values()):
            return
        photo = self.npc_items.capture_moment(self.round_number, owner, rooms, self.living_actor_handles(),
            time=self.format_night_time(minute), appearance_names={name: self.perceived_actor(name) for name in self.body_ids},
            body_ids=self.body_ids, player_body_id=self.body_id(self.player_name), corpses={room: [self.label_for_body(body) for body in self.night_corpses(room)] for room in rooms})
        if photo is None:
            return
        for observer, name in zip(photo.occupant_body_ids, photo.occupants):
            text = (f'At {photo.captured_at}, you took a photograph in the {photo.room}. '
                    f'The photograph shows {", ".join(photo.occupants)} there at that moment.'
                    + (f' Visible dead bodies: {", ".join(photo.corpses)}.' if photo.corpses else '')
                    if observer == photo.owner_body_id else
                    f'At {photo.captured_at}, you saw {photo.owner} take a photograph in the {photo.room}.')
            self.remember_night_record(self.identity_state.mind_for_body(observer),
                f'photo:{self.round_number}:{body}', text, 'eyewitness', body_id=observer)
        self.trace_action('photograph_taken', photograph=photo)

    def emit_night_sound(self, event_id, room, minute, kind, *, local_only=False, exclude_bodies=()):
        event = SoundEvent(event_id, self.round_number, room, minute, kind)
        receipts = getattr(self, '_night_sound_receipts', None)
        if receipts is None:
            self._night_sound_receipts = receipts = {}
            self._night_sound_applied = set()
        saved = receipts.get(event_id)
        if saved is not None and saved[0] != event:
            raise ValueError('That sound receipt already identifies another event')
        if saved is None:
            observers = tuple(SoundObserver(body, mind, location, True)
                for location in self.rooms if not local_only or location == room
                for body, mind, _ in self.night_people(location) if body not in exclude_bodies)
            if kind == SoundKind.CRY and not local_only:
                present = {observer.body_id for observer in observers}
                observers += self.travelling_sound_observers(minute, set(exclude_bodies) | present)
            origins = {'nearby': 'nearby', 'above': 'from above me', 'below': 'from below me', 'same_floor': 'on the same floor'}
            sounds = {'explosion': 'an explosion', 'struggle': 'a struggle', 'cry': 'a cry', 'chime': 'a tin-can chime', 'thunder': 'thunder outside'}
            deliveries = []
            for observation in project_sound(event, observers):
                account = (f'At {event.time}, I heard thunder outside.' if kind == SoundKind.THUNDER else
                           f'At {event.time}, I heard {sounds[kind.value]} {origins[observation.direction.value]}.')
                deliveries.append((observation.recipient_body_id, observation.recipient_mind_id,
                                   observation.memory.text, account))
            if kind in (SoundKind.EXPLOSION, SoundKind.THUNDER):
                in_transit = ({transit.body_id for transit in self.night_activity.travelling}
                              | {entry.body_id for entry in self._night_planned_travelling.values()})
                for body in self.body_states():
                    if (not body.alive or body.body_id in exclude_bodies
                            or body.body_id not in (in_transit | self._night_outside)):
                        continue
                    where = 'while moving through the house' if body.body_id in in_transit else 'from inside the house'
                    text = (f'At {event.time}, you heard thunder outside.' if kind == SoundKind.THUNDER else
                            f'At {event.time}, you heard an explosion {where}.')
                    account = (f'At {event.time}, I heard thunder outside.' if kind == SoundKind.THUNDER else
                               f'At {event.time}, I heard an explosion {where}.')
                    deliveries.append((body.body_id, self.identity_state.mind_for_body(body.body_id), text, account))
                if (self.player_alive and self.night_arrivals.committed_room is None
                        and self.body_id(self.player_name) not in exclude_bodies):
                    text = (f'At {event.time}, you heard thunder outside.' if kind == SoundKind.THUNDER else
                            f'At {event.time}, you heard an explosion from inside the house.')
                    deliveries.append((self.body_id(self.player_name), self.player_owner_id, text, None))
            saved = event, tuple(deliveries), frozenset(body for body, _, _, _ in deliveries)
            receipts[event_id] = saved
        if event_id not in self._night_sound_applied:
            for body, mind, text, account in saved[1]:
                self.notice_night_event(body, event_id, minute, text,
                    account=account, mind=mind, source='hearing')
            self._night_sound_applied.add(event_id)
        return saved[2]

    def notice_attack_reaction(self, attack, mind, text, *, observer_body):
        body = self.identity_state.body_for_mind(mind)
        time = attack['time']
        minute = attack.get('minute')
        if minute is None:
            minute = clock_time_in_night(time)
        location = attack['room']
        room, killer, target = room_observation_name(location), attack['attacker_name'], attack['target_name']
        if attack.get('deferred') and body == attack['target_body_id']:
            self.notice_night_event(body, attack['attack_id'], minute, text,
                account=f'At {time}, I shared a pleasant encounter with {killer} in the {room}.',
                mind=mind, persist=False)
            return
        compelled = self.compelled_attack_records(attack, observer_body)
        if compelled is not None:
            account = compelled[1]
        elif attack['weapon_id'] == 'stopwatch' and observer_body != attack['target_body_id']:
            account = f'At {time}, I remember a struggle involving {killer} and {target} in the {room}, but its details are blurred.'
        elif attack['weapon_id'] == 'c4':
            outcome = 'died in' if attack['killed'] else 'survived'
            account = f'At {time}, an explosion struck the {room}. {target} {outcome} the blast.'
        elif attack['weapon_id'] == 'voodoo':
            account = f'At {time}, I saw {killer} stab {target} in the {room}.'
            if attack.get('voodoo_outcome') == 'mirrored':
                account += f' {target} survived. Afterwards, {killer} also looked exactly like {target}.'
            elif attack['killed']:
                account += f" Afterwards, {attack['corpse_name']}'s body was lying dead there, and {target} was alive."
        else:
            verb = 'kill' if attack['killed'] else 'attack'
            account = f'At {time}, I saw {killer} {verb} {target} in the {room}.'
        if getattr(self, 'night_reaction_origins', None) is not None:
            if compelled is not None:
                self.night_reaction_origins.mark_threat(mind, attack['player_name'], attack['attack_id'])
            elif (attack['weapon_id'] != 'c4'
                    and (attack['weapon_id'] != 'stopwatch' or observer_body == attack['target_body_id'])):
                self.night_reaction_origins.mark_threat(mind, killer, attack['attack_id'])
        self.notice_night_event(body, attack['attack_id'], minute, text, account=account,
            must_leave=location != 'Outside' and bool(self.night_corpses(location)), mind=mind, persist=False,
            dead_body=attack['corpse_body_id'] if attack['killed'] else None)
        if attack['killed'] and location != 'Outside':
            self._night_bad_rooms.setdefault(mind, set()).add(location)

    def finish_night_stays(self):
        minute = self._night_world_minute
        for body in self.body_states():
            if not body.alive or not body.is_npc:
                continue
            mind = self.identity_state.mind_for_body(body.body_id)
            room = self.night_location(body.body_id)
            location = f'in the {room}' if room is not None else 'outside the house'
            self.remember_night_record(mind, f'night:{self.round_number}:last:{body.body_id}',
                f'At {self.format_night_time(minute)}, you were {location}.', 'self', body_id=body.body_id)
