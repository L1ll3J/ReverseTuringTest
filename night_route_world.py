"""Physical opening journeys and event phases on the authoritative night clock."""
from night_activity import NightTransit
from night_route_perceptions import NightRoutePerceptions


class NightRouteWorld(NightRoutePerceptions):
    def initialize_outdoor_world(self):
        self._night_outside = {body.body_id for body in self.body_states() if body.alive and body.is_npc}
        self._night_planned_status = {event.event_id: ("historical" if index < self.night_arrivals.initial_count
                                      else "pending")
                                      for index, event in enumerate(self.night_arrivals.events)}
        self._night_planned_travelling = {}
        self._night_planned_minds = {}
        self._camera_due = {}
        people = self.night_people(None)
        time = self.format_night_time(self._night_world_minute)
        for body, mind, _ in people:
            others = [name for other, _, name in people if other != body]
            suffix = " with " + ", ".join(others) if others else ""
            self.remember_night_record(mind, f'night:{self.round_number}:outside-start:{body}',
                f'At {time}, you were outside the house{suffix}.', 'self', body_id=body)
            self._night_known_names.setdefault(mind, {}).update(
                {other: name for other, _, name in people if other != body})

    def visible_guest_departures_after(self, minute):
        living = {body.body_id for body in self.body_states() if body.alive}
        planned = [event.minute - 1 for event in self.night_arrivals.events
                   if self._night_planned_status[event.event_id] == "pending"
                   and event.body_id in self._night_outside and event.body_id in living and event.minute - 1 > minute]
        reactive = [transit.depart_minute for transit in self.night_activity.departures
                    if transit.source_room is None and transit.body_id in self._night_outside
                    and transit.body_id in living and transit.depart_minute > minute]
        return (*planned, *reactive)

    def notice_outdoor_encounters(self, event_id, entrant, minute):
        people = self.night_people(None)
        for observer, mind, _ in people:
            for other, _, appearance in people:
                if other != observer and (observer == entrant or other == entrant):
                    origins = self.encounter_reaction_origins(mind, (appearance,),
                        tuple(person_mind for _, person_mind, _ in people))
                    self.notice_night_event(observer, event_id + ':outside:' + other, minute,
                        f'At {self.format_night_time(minute)}, you saw {appearance} outside the house.',
                        react=bool(origins), origins=origins, reconsider=True)
            self.discover_night_corpses(observer, None, minute, event_id, entering=False)

    def settle_planned_arrival(self, event_id, status):
        if event_id not in self._night_planned_status:
            return
        self._night_planned_status[event_id] = status
        self._night_planned_travelling.pop(event_id, None)
        self._night_planned_minds.pop(event_id, None)
        state = self.night_arrivals
        while (state.cursor < len(state.events)
               and self._night_planned_status[state.events[state.cursor].event_id] in {"completed", "cancelled"}):
            state.cursor += 1

    def cancel_planned_arrival(self, body):
        for event in self.night_arrivals.events:
            if event.body_id == body and self._night_planned_status[event.event_id] in {"pending", "historical"}:
                self.settle_planned_arrival(event.event_id, "cancelled")

    def depart_planned_guest(self, event):
        if self._night_planned_status[event.event_id] != "pending":
            return
        guest = self.label_for_body(event.body_id)
        mind = self.identity_state.mind_for_body(event.body_id)
        if not self.characters.get(guest, {}).get('alive') or event.body_id not in self._night_outside or mind is None:
            self.settle_planned_arrival(event.event_id, "cancelled")
            return
        self._night_planned_status[event.event_id] = "departed"
        self._night_planned_travelling[event.event_id] = event
        self._night_planned_minds[event.event_id] = mind
        self._night_outside.remove(event.body_id)
        self.close_tea_interval(event.minute - 1, leaving_body=event.body_id)
        self.register_route_journey(event.event_id, event.body_id, None, event.room,
                                    event.minute - 1, event.minute)
        self.trace_action('night_planned_guest_departed', arrival=event)

    def arrive_planned_guest(self, event):
        status = self._night_planned_status[event.event_id]
        guest = self.label_for_body(event.body_id)
        if (status not in {"departed", "historical"}
                or not self.characters.get(guest, {}).get('alive')
                or (status == "departed" and self.identity_state.mind_for_body(event.body_id)
                    != self._night_planned_minds[event.event_id])):
            self.settle_planned_arrival(event.event_id, "cancelled")
            return
        self.settle_planned_arrival(event.event_id, "completed")
        self.resolve_guest_entry(event, observed=self.player_observes_night_room(event.room, event.minute))

    def pending_night_world_events(self):
        events = []
        for event in self.night_arrivals.events:
            status = self._night_planned_status[event.event_id]
            if status == "pending":
                events.append((event.minute - 1, 1, event.event_id, event))
            elif status in {"departed", "historical"}:
                events.append((event.minute, 3, event.event_id, event))
        events.extend((transit.depart_minute, 1, transit.event_id, transit)
                      for transit in self.night_activity.departures)
        events.extend((transit.arrival_minute, 4, transit.event_id, transit)
                      for transit in self.night_activity.travelling)
        events.extend((minute, 5, body, body) for body, minute in self._camera_due.items()
                      if body not in self._camera_checked)
        events.extend((minute, priority, receipt, callback)
                      for receipt, (minute, priority, callback) in self._night_impacts.items())
        return sorted(events, key=lambda item: (item[0], item[1], item[2]))

    def apply_night_world_event(self, item):
        minute, kind, receipt, event = item
        if kind in (0, 2):
            self._night_impacts.pop(receipt, None)
            event()
        elif kind == 1:
            if isinstance(event, NightTransit):
                self.depart_night_guest(event)
            else:
                self.depart_planned_guest(event)
        elif kind == 3:
            self.arrive_planned_guest(event)
        elif kind == 4:
            self.arrive_night_guest(event)
        else:
            self.capture_reactive_photo(event, minute)

    def _process_night_events(self):
        if self.game_over or self.phase != 'action' or self._night_until is None:
            return
        while not self.game_over:
            if self.settle_observed_night_wait():
                return
            if not self.drain_night_speeches():
                return
            should_react = self._night_world_minute < self._night_until or self._night_finalizing
            if should_react:
                if self.process_night_reactions():
                    return
            events = self.pending_night_world_events()
            crossing = self.next_wait_route_boundary(self._night_until)
            if not events and crossing is None:
                break
            minute = events[0][0] if events else crossing
            if crossing is not None:
                minute = min(minute, crossing)
            if minute > self._night_until:
                if not self._night_finalizing:
                    break
                self._night_until = minute
            self.publish_route_observations(minute, inclusive=False)
            self._night_world_minute = minute
            self.night_arrivals.set_clock(minute)
            # Impacts and actual departures settle before doorway contacts at this instant.
            while not self.game_over:
                current = self.pending_night_world_events()
                if not current or current[0][0] != minute or current[0][1] > 1:
                    break
                self.apply_night_world_event(current[0])
            if self.game_over:
                return
            self.publish_route_observations(minute, inclusive=True)
            # Entry effects and camera snapshots use physical occupancy after crossing.
            while not self.game_over:
                current = self.pending_night_world_events()
                if not current or current[0][0] != minute:
                    break
                self.apply_night_world_event(current[0])
            if self.settle_observed_night_wait():
                return
        if not self.game_over:
            self.publish_route_observations(self._night_until, inclusive=True)
            self._night_world_minute = self._night_until
            self.night_arrivals.set_clock(self._night_until)
            if self.settle_observed_night_wait():
                return
            continuation, self._night_resume = self._night_resume, None
            self._night_until = None
            self._night_finalizing = False
            self.seal_route_decision_boundary()
            self._night_work_busy = False
            self._tactical_busy = False
            if continuation is not None:
                continuation()
            if self.pause_for_night_reply(active_settled=True):
                return
            self.drain_night_movement_intent()
