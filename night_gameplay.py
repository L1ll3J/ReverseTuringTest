"""Clock-driven night adapter. Rules own costs; this adapter projects actual perceptions."""
from uuid import uuid4

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QPushButton, QLabel

from ai_context import MemoryRecord
from game_rules import NightMemoryView
from item_ui import GameComboBox
from tactical_night import TacticalNight


class NightGameplay:
    NIGHT_WEAPON_DESCRIPTIONS = {
        'bare': 'One direct attack costs 2 steps. No extra preparation or special effect.',
        'knife': 'Up to two attacks, 1 step each. Kills leave visible blood. Cleaning up costs 2 steps.',
        'pen': 'One attack costs 2 steps. Write a forged last note first; a 10% signature backfire can implicate you.',
        'c4': 'Plant here (2 steps), move or wait, then detonate (1). The blast hits everyone in that room, including you. One night cooldown.',
        'stopwatch': 'One slow attack costs 3 steps. Witnesses remember a blur and feel compelled to vouch for you.',
        'voodoo': "One attack costs 3 steps. Take your target's body and leave your former body dead. The blade follows your soul.",
        'blackmagic': 'Compel one person in your room to attack another (2 steps). They remember your control. You must be present.',
        'love': 'Spend 2 steps together to build lasting affection and a shared encounter. No innate attack: rely on items for kills.',
    }
    NIGHT_WEAPON_HINTS = {
        'bare': 'Attack: 2 steps.\nOne attack per night.',
        'knife': 'Attack: 1 step (up to 2).\nCleanup: 2 steps.\nKills leave blood.',
        'pen': 'Attack: 2 steps.\nClick to prepare a note.\n10% signature backfire.',
        'c4': 'Plant: 2. Detonate: 1.\nMove or wait in between.\nOne night cooldown.',
        'stopwatch': 'Attack: 3 steps.\nWitness memories blur;\nthey are inclined to vouch.',
        'voodoo': 'Attack: 3 steps.\nTake your target body.\nLeave your old body behind.',
        'blackmagic': 'Attack: 2 steps.\nNeeds two people here.\nThey remember your control.',
        'love': 'Spend time together: 2.\nBuild lasting affection.\nNo innate attack.',
    }

    def start_tactical_night(self):
        self.tactical_night = TacticalNight(self.round_number)
        self._night_experience_starts = {mind: len(data['experiences']) for mind, data in self.mind_data.items()}
        self._camera_due = {event.body_id: max(19 * 60 + 45, event.minute + 5)
                            for event in self.night_arrivals.events}
        self._camera_checked = set()
        self._tactical_busy = False
        previous = getattr(self, 'night_actions_panel', None)
        if previous is not None:
            self.house_sidebar_layout.removeWidget(previous)
            previous.deleteLater()
        self.night_actions_panel = QWidget()
        layout = QVBoxLayout(self.night_actions_panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.night_target = GameComboBox()
        self.night_target.setAccessibleName('Person in your room')
        layout.addWidget(self.night_target)
        self.night_action_buttons = {}
        for kind in ('attack', 'bonus_attack', 'cleanup', 'plant', 'detonate', 'socialize', 'end'):
            button = QPushButton()
            button.setMinimumHeight(38)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet(f'QPushButton {{ font-family:"{self.pixel_font_family}"; font-size:12px; color:#ddd; background:#101010; border:1px solid #333; padding:8px; }} '
                                'QPushButton:hover { color:white; border-color:#777; background:#191919; } '
                                'QPushButton:disabled { color:#666; border-color:#222; }')
            layout.addWidget(button)
            self.night_action_buttons[kind] = button
        self.house_sidebar_layout.insertWidget(1, self.night_actions_panel)

    def tactical_available(self):
        return (self.phase == 'action' and not self.game_over and self.player_alive
                and self.pending_room_action is None and not self._tactical_busy
                and not self.tactical_night.closed)

    def tactical_weapon(self):
        weapon = (self.selected_weapon or {}).get('id', 'bare')
        return 'bare' if weapon == 'c4' and self.c4_cooldown_nights else weapon

    def refresh_night_actions(self):
        if not hasattr(self, 'tactical_night') or self.tactical_night is None:
            return
        clock = self.tactical_night
        self.arrival_clock.setText(f'{clock.time}   {clock.remaining}/6 steps')
        self.arrival_clock.show()
        self.arrival_status.setText(('Outside. ' if clock.location is None else f'In the {clock.location}. ')
                                   + 'Moving and waiting cost 1 step. End the night when ready.')
        self.arrival_status.show()
        enabled = self.tactical_available()
        self.loiter_button.setText('Wait outside - 1' if clock.location is None else 'Wait here - 1')
        self.loiter_button.show()
        self.loiter_button.setEnabled(enabled and clock.can_perform('wait'))
        try:
            self.loiter_button.clicked.disconnect()
        except TypeError:
            pass
        stamp = (self.run_id, self.round_number, clock.remaining, clock.location)
        self.loiter_button.clicked.connect(lambda: self.tactical_action('wait', stamp))
        selected = self.night_target.currentData()
        self.night_target.clear()
        occupants = [name for name in self.room_assignments.get(clock.location, ())
                     if name != self.player_name and self.characters.get(name, {}).get('alive')]
        for name in occupants:
            self.night_target.addItem(self.display_actor(name), self.body_id(name))
        index = self.night_target.findData(selected)
        if index >= 0:
            self.night_target.setCurrentIndex(index)
        self.night_target.setVisible(bool(occupants))
        weapon = self.tactical_weapon()
        labels = {'attack': 'Attack - 1' if weapon == 'knife' else 'Attack - ' + str(3 if weapon in ('stopwatch','voodoo') else 2),
                  'bonus_attack': 'Extra attack (Drive)', 'cleanup': 'Clean blood - 2',
                  'plant': 'Plant C4 - 2', 'detonate': 'Detonate C4 - 1',
                  'socialize': 'Spend time - 2', 'end': 'End night'}
        if weapon == 'blackmagic':
            labels['attack'] = 'Compel an attack - 2'
        for kind, button in self.night_action_buttons.items():
            button.setText(labels[kind])
            legal = (kind == 'end' or clock.can_perform(kind, weapon_id=weapon))
            if kind == 'attack':
                legal = legal and bool(occupants) and weapon not in ('love', 'c4')
                if weapon == 'blackmagic':
                    legal = legal and len(occupants) >= 2
            elif kind == 'bonus_attack':
                legal = bool(occupants) and bool(self.item_rules.bonus_actions)
            elif kind == 'cleanup':
                legal = legal and self.knife_used_bloodlust
            elif kind == 'plant':
                legal = legal and not self.c4_cooldown_nights
            elif kind == 'socialize':
                legal = legal and bool(occupants)
            button.setVisible(legal or kind == 'end')
            button.setEnabled(enabled and legal)
            try:
                button.clicked.disconnect()
            except TypeError:
                pass
            button.clicked.connect(lambda _checked=False, action=kind, token=stamp: self.tactical_action(action, token))
        self.night_actions_panel.show()
        for room, button in self.room_buttons.items():
            button.setEnabled(enabled and room in self.night_rooms and clock.can_perform('move', room=room))
        self.update_room_button_states()

    def advance_night_world(self, until):
        state = self.night_arrivals
        events = [(event.minute, 0, event) for event in state.events[state.cursor:] if event.minute <= until]
        events += [(minute, 1, body) for body, minute in self._camera_due.items()
                   if minute <= until and body not in self._camera_checked]
        for minute, kind, payload in sorted(events, key=lambda entry: (entry[0], entry[1])):
            state.set_clock(minute)
            if kind == 0:
                state.cursor += 1
                observed = state.committed_room == payload.room or state.committed_room is None
                if self.apply_arrival(payload, observed=observed, outside=state.committed_room is None):
                    return
            else:
                self._camera_checked.add(payload)
                owner = self.label_for_body(payload)
                if owner == self.player_name:
                    continue
                rooms = {room: list(names) for room, names in self.room_assignments.items()}
                if state.committed_room is not None and self.player_alive:
                    rooms[state.committed_room].append(self.player_name)
                corpses = {room: [] for room in rooms}
                for record in self.item_deaths.values():
                    if record.day == self.round_number and record.room_id in corpses:
                        corpses[record.room_id].append(self.label_for_body(record.body_id))
                for attack in self.night_attacks:
                    if attack['killed']:
                        corpses[attack['room']].append(self.label_for_body(attack['corpse_body_id']))
                photo = self.npc_items.capture_moment(
                    self.round_number, owner, rooms, self.living_actor_handles(), time=state.clock,
                    appearance_names={name: self.perceived_actor(name) for name in self.body_ids}, body_ids=self.body_ids,
                    corpses=corpses)
                if photo is not None:
                    for body, name in zip(photo.occupant_body_ids, photo.occupants):
                        text = (f'At {photo.captured_at}, you took a photograph in the {photo.room}. '
                                f'The photograph shows {", ".join(photo.occupants)} there at that moment.'
                                + (f' Visible dead bodies: {", ".join(photo.corpses)}.' if photo.corpses else '')
                                if body == photo.owner_body_id else
                                f'At {photo.captured_at}, you saw {photo.owner} take a photograph in the {photo.room}.')
                        self.remember_arrival(f'photo:{self.round_number}:{payload}', body, text, source='eyewitness')
                    self.trace_action('photograph_taken', photograph=photo)
        state.set_clock(until)

    def tactical_move(self, room):
        if not self.tactical_available() or room not in self.night_rooms:
            return
        clock = self.tactical_night
        if not clock.can_perform('move', room=room):
            return
        self._tactical_busy = True
        action = clock.perform(uuid4().hex, 'move', room=room)
        old_room = self.night_arrivals.committed_room
        time = f'{action.started_minute // 60:02d}:{action.started_minute % 60:02d}'
        if old_room is not None:
            for name in self.room_assignments[old_room]:
                if self.characters.get(name, {}).get('alive'):
                    self.remember_arrival(action.receipt_id + ':leave', self.body_id(name),
                        f'At {time}, you saw {self.perceived_actor(self.player_name)} leave the {old_room}.', source='eyewitness')
        self.night_arrivals.committed_room = room
        self.night_arrivals.set_clock(action.started_minute)
        self.rooms_visited.append(room)
        self.record_history(f'At {time}, you entered the {room}.', display=True)
        self.remember_room_entry(action.receipt_id, self.body_id(self.player_name), room, time)
        self.weapon_aftermath.visit(action.receipt_id, self.round_number, room)
        terminal = self.resolve_room_entry_items(action.receipt_id, room, {self.body_id(self.player_name)})
        if not terminal:
            for corpse in self.item_deaths.values():
                if (corpse.day == self.round_number and corpse.room_id == room
                        and corpse.attempt_id not in self._disclosed_item_deaths):
                    name = corpse.observed_name or self.perceived_name(corpse.body_id)
                    self.record_history(f"At {time}, you found {name}'s body in the {room}.", display=True)
                    self._disclosed_item_deaths.add(corpse.attempt_id)
                    self.observe_night_death(corpse.body_id)
            self.advance_night_world(action.ended_minute)
        self._tactical_busy = False
        if self.game_over:
            return
        observed = tuple(name for name in self.room_assignments[room]
                         if self.characters.get(name, {}).get('alive'))
        self.observe_house_room(room, observed)
        if observed:
            names = ', '.join(self.perceived_actor(name) for name in observed)
            self.record_history(f'At {clock.time}, you saw {names} in the {room}.', display=True)
        else:
            has_corpse = any(record.day == self.round_number and record.room_id == room
                             for record in self.item_deaths.values()) or any(
                                 attack['killed'] and attack['room'] == room for attack in self.night_attacks)
            fact = 'held no living guests' if has_corpse else 'was empty'
            self.record_history(f'At {clock.time}, the {room} {fact}.', display=True)
        self.trace_action('night_step', step=action)
        self.offer_room_item(room, self.resume_tactical_night)

    def resume_tactical_night(self):
        if self.phase != 'action' or self.game_over:
            return
        self.set_action_output_mode(True)
        self.room_buttons_widget.show()
        self.refresh_night_actions()

    def tactical_action(self, kind, stamp):
        clock = self.tactical_night
        if (clock is None or stamp != (self.run_id, self.round_number, clock.remaining, clock.location)
                or not self.tactical_available()):
            return
        if kind == 'end':
            return self.end_tactical_night()
        weapon = self.tactical_weapon()
        target_body = self.night_target.currentData()
        target = self.label_for_body(target_body) if target_body is not None else None
        occupants = [name for name in self.room_assignments.get(clock.location, ())
                     if self.characters.get(name, {}).get('alive')]
        if kind in ('attack', 'bonus_attack'):
            if target not in occupants or weapon in ('love','c4') and kind == 'attack':
                return
            if weapon == 'blackmagic' and kind == 'attack' and len(occupants) < 2:
                return
        if kind == 'socialize' and not occupants:
            return
        if kind == 'bonus_attack':
            if not self.item_rules.bonus_actions:
                return
            clock.grant_bonus_attack(f'watch:{self.round_number}:{self.item_rules.bonus_actions}')
        if not clock.can_perform(kind, weapon_id=weapon):
            return
        self._tactical_busy = True
        action = clock.perform(uuid4().hex, kind, weapon_id=weapon)
        time = f'{action.started_minute // 60:02d}:{action.started_minute % 60:02d}'
        room = clock.location
        self.night_arrivals.set_clock(action.started_minute)
        if kind in ('attack','bonus_attack'):
            if kind == 'bonus_attack':
                self.item_rules.consume_bonus_action(action.receipt_id, self.round_number)
                attack_weapon = 'bare'
            else:
                attack_weapon = weapon
            attacker = None
            if attack_weapon == 'blackmagic':
                attacker = next(name for name in occupants if name != target)
            attacker_name = self.perceived_actor(attacker) if attacker is not None else None
            target_name = self.perceived_actor(target)
            killed = self.commit_attack(target, room, attacker=attacker, weapon_id=attack_weapon)
            if attack_weapon == 'blackmagic':
                outcome = f'kills {target_name}' if killed else f'attacks {target_name}, who survives'
                self.record_history(f'{attacker_name} (under your control) {outcome} in the {room}.', display=True)
                self.trace_action('controlled_kill_resolved', controller=attacker, victim=target, room=room)
        elif kind == 'cleanup':
            self.knife_used_bloodlust = False
            self.record_history(f'At {time}, you cleaned the blood from yourself.', display=True)
            for name in occupants:
                self.remember_arrival(action.receipt_id, self.body_id(name),
                    f'At {time}, you saw {self.perceived_actor(self.player_name)} clean blood from themselves in the {room}.', source='eyewitness')
        elif kind == 'plant':
            self.record_history(f'At {time}, you planted C4 in the {room}.', display=True)
            for name in occupants:
                self.remember_arrival(action.receipt_id, self.body_id(name),
                    f'At {time}, you saw {self.perceived_actor(self.player_name)} place an improvised plastic explosive in the {room}.', source='eyewitness')
        elif kind == 'detonate':
            blast_room = clock.planted_room
            self.c4_cooldown_nights = 2
            self._c4_exploded_last_night = True
            self._c4_last_room = blast_room
            self.record_history(f'At {time}, the C4 exploded in the {blast_room}.', display=True)
            blast_people = tuple(name for name in self.room_assignments[blast_room]
                                 if self.characters.get(name, {}).get('alive'))
            blast_observers = tuple((self.mind_id(name), self.body_id(name), self.perceived_actor(name))
                                    for name in blast_people)
            for name in blast_people:
                if self.characters.get(name, {}).get('alive'):
                    self.commit_attack(name, blast_room, weapon_id='c4', observer_snapshot=blast_observers)
            self.trace_action('explosion_resolved', room=blast_room, victims=tuple(
                name for name in blast_people if not self.characters[name]['alive']))
            if room == blast_room and self.player_alive:
                decision = self.resolve_death(self.player_name, action.receipt_id + ':self', caused_by_player=True)
                self.finish_item_death_outcomes((decision,))
        elif kind == 'socialize':
            for name in occupants:
                self.remember(name, 'experience', f'At {time}, you spent time with {self.perceived_actor(self.player_name)} in the {room}.')
                self.remember(name, 'disposition', f"You enjoyed {self.perceived_actor(self.player_name)}'s company in the {room} and feel warmly towards them.")
            self.record_history(f'At {time}, you spent time with {", ".join(occupants)} in the {room}.', display=True)
        else:
            self.record_history(f'You waited from {time} to {clock.time}.', display=True)
        if not self.game_over:
            self.advance_night_world(action.ended_minute)
        self.trace_action('night_step', step=action)
        self._tactical_busy = False
        if not self.game_over:
            if clock.location is not None:
                self.observe_house_room(clock.location, tuple(name for name in self.room_assignments[clock.location]
                    if self.characters.get(name, {}).get('alive')))
            self.refresh_night_actions()

    def end_tactical_night(self):
        if not self.tactical_available():
            return
        self._tactical_busy = True
        action = self.tactical_night.finish(uuid4().hex)
        self.advance_night_world(action.ended_minute)
        self._tactical_busy = False
        if self.game_over:
            return
        self.trace_action("night_step", step=action)
        self.night_actions_panel.hide()
        self.loiter_button.hide()
        self.freeze_night_aftermath()
        if (self.round_number not in self.weapon_aftermath.decided_nights
                and self.weapon_aftermath.can_ditch((self.selected_weapon or {}).get('id'))
                and self.weapon_aftermath.current_rooms.get(self.round_number)):
            self.show_weapon_aftermath()
        else:
            self.complete_night_aftermath()

    def remember_attack_snapshot(self, attack):
        room, killer, target = attack['room'], attack['attacker_name'], attack['target_name']
        killed = attack['killed']
        for mind, body, observer in attack['observers']:
            if mind == self.player_owner_id:
                continue
            if attack['weapon_id'] == 'stopwatch' and body != attack['target_body_id']:
                text = f"At {attack['time']}, you were in the {room}. You remember a struggle involving {killer} and {target}, but its details are blurred."
                self.remember_private(self.mind_data[mind], observer, 'disposition', f'You feel compelled to vouch for {killer}.')
            elif attack['weapon_id'] == 'c4':
                text = f'At {attack["time"]}, an explosion struck the {room}.'
                text += f' {target} died in the blast.' if killed else f' {target} survived the blast.'
            elif attack['weapon_id'] == 'voodoo':
                text = f'At {attack["time"]}, you saw {killer} stab {target} in the {room}. '
                if attack.get('voodoo_outcome') == 'mirrored':
                    text += f'{target} survived. Afterwards, {killer} also looked exactly like {target}.'
                elif killed:
                    text += f"Afterwards, {attack['corpse_name']}'s body was lying dead there, and {target} was alive."
                else:
                    text += f' Afterwards, both {killer} and {target} were alive.'
            else:
                outcome = 'kill' if killed else 'attack'
                text = f'At {attack["time"]}, you saw {killer} {outcome} {target} in the {room}.'
                if not killed:
                    text += f' Against all expectation, {target} survived.'
            if attack['weapon_id'] == 'blackmagic' and body == attack['attacker_body_id']:
                text += f' You felt your body move against your will, compelled by {attack["player_name"]}.'
            self.remember_private(self.mind_data[mind], observer, 'experience', text)
            if attack['player_attack'] and attack['weapon_id'] != 'c4' and body != attack['target_body_id']:
                self.witness_body_ids.add(self.identity_state.body_for_mind(mind))

    def publish_tactical_night(self):
        if self._night_memories_written:
            return
        self._night_memories_written = True
        for attack in self.night_attacks:
            if attack['killed']:
                self.add_public_event(f"In the morning the Detective reveals {attack['corpse_name']}'s body was found in the {attack['room']}.")
        self.night_memory_views = tuple(NightMemoryView(
            self.identity_state.body_for_mind(mind), self.round_number,
            tuple(data['experiences'][self._night_experience_starts.get(mind, 0):]))
            for mind, data in self.mind_data.items() if mind != self.player_owner_id)
