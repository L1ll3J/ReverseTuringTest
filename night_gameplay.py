"""Clock-driven night adapter. Rules own costs; this adapter projects actual perceptions."""
from uuid import uuid4

from PyQt5.QtCore import Qt, QTimer, QSize
from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea, QFrame, QPushButton, QLabel, QSizePolicy

from ai_context import MemoryRecord
from game_rules import NightMemoryView
from item_ui import GameComboBox
from night_hud_ui import NightPeoplePicker, NightStepMeter, InventoryBadgeButton, NightWeaponDisclosure, WEAPON_WHISPERS, night_hud_pixel_size
from night_wait_ui import NightWaitCapPicker
from room_speech_ui import MAX_ROOM_SPEECH, RoomSpeechPage
from tactical_night import TacticalNight
from night_intents import MovementIntentSlot
from night_reply_gameplay import NightReplyGameplay
from night_perceptions import SoundKind, weapon_sound_kind
from night_time import format_night_time
from house_routes import node_id, room_observation_name


class NightHudColumn(QWidget):
    """Prefer a readable column without locking the previous display's width."""
    def __init__(self, minimum_width):
        super().__init__()
        self.preferred_width = minimum_width
        self.setMinimumWidth(minimum_width)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)

    def minimumSizeHint(self):
        return QSize(0, 0)

    def sizeHint(self):
        return QSize(self.preferred_width, super().sizeHint().height())

    def set_preferred_width(self, width):
        if self.preferred_width == width:
            return
        self.preferred_width = width
        self.setMaximumWidth(width)
        self.updateGeometry()


class NightDecisionScroll(QScrollArea):
    """Prefer the current controls' height while permitting a smaller window."""
    def __init__(self):
        super().__init__()
        self.preferred_height = 0
        self.setMinimumHeight(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def sizeHint(self):
        return QSize(super().sizeHint().width(), self.preferred_height)

    def minimumSizeHint(self):
        return QSize(0, 0)

    def set_preferred_height(self, height):
        if height == self.preferred_height:
            return
        self.preferred_height = height
        self.setMaximumHeight(height)
        self.updateGeometry()


class NightGameplay(NightReplyGameplay):
    NIGHT_WEAPON_DESCRIPTIONS = {
        'bare': 'One direct attack costs 1 step. A struggle can be heard in adjoining rooms.',
        'knife': 'Up to two attacks without spending steps. Screams carry through the house; kills leave blood. Cleaning up costs 2 steps.',
        'pen': 'One attack costs 2 steps. Write a forged last note first. A struggle can be heard in adjoining rooms.',
        'c4': 'Plant here (2 steps), move or wait, then detonate (1). The blast hits everyone in that room, including you. One night cooldown.',
        'stopwatch': 'One silent attack costs 2 steps. Witnesses remember a blur and feel compelled to vouch for you.',
        'voodoo': "One silent attack costs 3 steps. Take your target's body and leave your former body dead. The blade follows your soul.",
        'blackmagic': 'Compel one person in your room to attack another (2 steps). They remember your control. You must be present.',
        'love': 'Spend 2 steps together to build lasting affection and a shared encounter. No innate attack: rely on items for kills.',
    }
    NIGHT_WEAPON_HINTS = {
        'bare': 'Attack: 1 step.\nOne attack per night.\nNearby struggle.',
        'knife': 'Attack: 0 steps (up to 2).\nCleanup: 2 steps.\nLoud; kills leave blood.',
        'pen': 'Attack: 2 steps.\nClick to prepare a note.\nNearby struggle.',
        'c4': 'Plant: 2. Detonate: 1.\nMove or wait in between.\nOne night cooldown.',
        'stopwatch': 'Attack: 2 steps. Silent.\nWitness memories blur;\nthey are inclined to vouch.',
        'voodoo': 'Attack: 3 steps. Silent.\nTake your target body.\nLeave your old body behind.',
        'blackmagic': 'Attack: 2 steps.\nNeeds two people here.\nThey remember your control.',
        'love': 'Spend time together: 2.\nBuild lasting affection.\nNo innate attack.',
    }

    def ensure_night_decision_area(self):
        if not hasattr(self, 'night_decision_scroll'):
            self.night_decision_scroll = NightDecisionScroll()
            self.night_decision_scroll.setObjectName('nightDecisionArea')
            self.night_decision_scroll.setWidgetResizable(True)
            self.night_decision_scroll.setFrameShape(QFrame.NoFrame)
            self.night_decision_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            from item_ui import ITEM_SCROLLBAR_STYLE
            self.night_decision_scroll.setStyleSheet(ITEM_SCROLLBAR_STYLE)
            contents = QWidget()
            self.night_decision_layout = QVBoxLayout(contents)
            self.night_decision_layout.setContentsMargins(0, 0, 0, 0)
            self.night_decision_layout.setSpacing(8)
            self.night_decision_layout.setAlignment(Qt.AlignTop)
            self.night_decision_scroll.setWidget(contents)
            self.house_hud_layout.setStretch(self.house_hud_layout.indexOf(self.house_sidebar), 0)
            self.house_sidebar.setMaximumHeight(140)
            self.house_sidebar.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.house_sidebar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            self.night_status_panel = QWidget()
            status_layout = QVBoxLayout(self.night_status_panel)
            status_layout.setContentsMargins(0, 0, 0, 10)
            status_layout.setSpacing(12)
            clock_row = QHBoxLayout()
            clock_row.setSpacing(20)
            self.arrival_controls.layout().removeWidget(self.arrival_clock)
            clock_row.addWidget(self.arrival_clock)
            self.night_step_meter = NightStepMeter()
            clock_row.addWidget(self.night_step_meter, 1)
            status_layout.addLayout(clock_row)
            self.arrival_controls.layout().removeWidget(self.arrival_status)
            status_layout.addWidget(self.arrival_status)
            self.house_sidebar_layout.removeWidget(self.arrival_controls)
            self.house_hud_layout.insertWidget(0, self.night_status_panel)
            self.house_hud_layout.addWidget(self.night_decision_scroll, 1)
            self._night_decision_resize_timer = QTimer(self)
            self._night_decision_resize_timer.setSingleShot(True)
            self._night_decision_resize_timer.timeout.connect(self.resize_night_decisions)
            self.arrival_controls.layout().setSpacing(6)
            self.night_inventory_button = InventoryBadgeButton()
            self.night_inventory_button.clicked.connect(self.open_inventory)
        self.resize_night_decisions()
        self.night_decision_scroll.show()
        self.inventory_button.hide()

    def schedule_night_decision_layout(self):
        if (self.phase == 'action' and hasattr(self, '_night_decision_resize_timer')
                and not self._night_decision_resize_timer.isActive()):
            self._night_decision_resize_timer.start(0)

    def resize_night_decisions(self):
        if self.phase != 'action' or not hasattr(self, 'night_decision_scroll'):
            return
        height = self.house_hud.height()
        self._night_control_pixels = night_hud_pixel_size(self.height())
        self.layout_night_action_buttons()
        self.night_decision_layout.activate()
        body_font = QFont(self.interject_input.font())
        body_font.setPixelSize(self._night_control_pixels)
        clock_font = QFont(body_font)
        clock_font.setPixelSize(max(24, round(self._night_control_pixels * 1.65)))
        self.arrival_clock.setFont(clock_font)
        self.arrival_clock.setStyleSheet(
            f'font-family:"{clock_font.family()}"; font-size:{clock_font.pixelSize()}px; '
            'color:#f3f1e9; background:transparent; border:none;')
        self.arrival_status.setFont(body_font)
        status_height = max(QFontMetrics(body_font).height(),
                            self.arrival_status.heightForWidth(max(1, self.house_hud.width())))
        self.night_status_panel.setFixedHeight(QFontMetrics(clock_font).height() + status_height + 22)
        if hasattr(self, 'night_target'):
            self.night_target.set_pixel_size(self._night_control_pixels)
            self.night_target.set_columns(1)
        if hasattr(self, 'night_wait_picker'):
            self.night_wait_picker.set_pixel_size(self._night_control_pixels)
        if hasattr(self, 'night_actions_panel'):
            self.night_actions_panel.layout().setContentsMargins(0, 0, 0, 0)
            self.night_actions_panel.layout().setSpacing(10)
        if hasattr(self, 'weapon_action_panel'):
            disclosure = self.weapon_action_panel.findChild(NightWeaponDisclosure)
            if disclosure is not None:
                disclosure.set_pixel_size(self._night_control_pixels)
        self.measure_night_action_layout()
        footer = getattr(self, 'night_time_group', None)
        footer_height = footer.sizeHint().height() if footer is not None else 0
        available = max(60, height - self.night_status_panel.sizeHint().height() - footer_height - 24)
        desired = self.night_actions_panel.layout().sizeHint().height() + 2 if hasattr(self, 'night_actions_panel') else 0
        if hasattr(self, 'night_target') and desired > available:
            self.night_target.set_columns(2)
            self.measure_night_action_layout()
            desired = self.night_actions_panel.layout().sizeHint().height() + 2 if hasattr(self, 'night_actions_panel') else 0
        inspection_height = max(self.house_sidebar_content.minimumSizeHint().height(),
            self.house_sidebar_layout.heightForWidth(max(1, self.house_hud.width())))
        inspection_height += 2 * self.house_sidebar.frameWidth()
        compact_inspection = desired + inspection_height + 16 > available
        self.house_sidebar.setFixedHeight(0 if compact_inspection else inspection_height)
        self.house_view.set_compact_information(compact_inspection)
        available -= self.house_sidebar.height()
        if hasattr(self, 'night_actions_panel'):
            spare = max(0, available - desired)
            top_gap = min(spare // 3, max(0, round(height * 0.13) - self.house_sidebar.height()))
            self.night_actions_panel.layout().setContentsMargins(0, top_gap, 0, 0)
            self.night_actions_panel.layout().setSpacing(max(10, min(80, spare // 3)))
        self.night_decision_scroll.set_preferred_height(max(60, available))
        self.night_decision_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.message_log.set_height_hint(None)
        self.house_timeline_layout.setStretch(self.house_timeline_layout.indexOf(self.message_log), 1)
        self.house_hud_layout.activate()

    def measure_night_action_layout(self):
        for name in ('night_attack_row', 'night_actions_group', 'night_actions_panel'):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.layout().invalidate()
                widget.layout().activate()
                widget.updateGeometry()
        self.night_decision_layout.invalidate()
        self.night_decision_layout.activate()

    def start_tactical_night(self):
        self._night_speech_draft = ''
        self.tactical_night = TacticalNight(self.round_number,
            start_minute=self.night_arrivals.player_start_minute,
            deadline_minute=self.night_arrivals.deadline_minute)
        if getattr(self, '_night_experience_round', None) != self.round_number:
            self._night_experience_starts = {mind: len(data['experiences']) for mind, data in self.mind_data.items()}
        self._camera_due = {event.body_id: max(self.night_arrivals.player_start_minute, event.minute + 5)
                            for event in self.night_arrivals.events}
        self._camera_checked = set()
        self._tactical_busy = False
        self.night_movement_intents = MovementIntentSlot()
        self._night_wait_action = None
        self._night_wait_stop = None
        self._night_display_group = f'night:{self.round_number}:opening'
        self.ensure_night_decision_area()
        self.transcript_button.show()
        previous = getattr(self, 'night_actions_panel', None)
        if previous is not None:
            self.night_decision_layout.removeWidget(previous)
            self.arrival_controls.setParent(None)
            self.house_hud_layout.removeWidget(self.night_time_group)
            self.night_time_group.hide()
            self.night_time_group.deleteLater()
            self.night_inventory_button.setParent(None)
            self.loiter_button.setParent(None)
            self.weapon_action_panel.setParent(None)
            previous.hide()
            previous.deleteLater()
        self.night_actions_panel = QWidget()
        layout = QVBoxLayout(self.night_actions_panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignTop)
        self.night_movement_label = QLabel()
        self.night_movement_label.setWordWrap(True)
        layout.addWidget(self.night_movement_label)
        self.night_movement_cancel = QPushButton('Cancel queued move')
        self.night_movement_cancel.clicked.connect(self.cancel_night_movement_intent)
        layout.addWidget(self.night_movement_cancel)
        self.night_speech_group, self.night_speech_layout = self.make_night_action_area('Speech')
        self.night_actions_group, action_layout = self.make_night_action_area('Actions')
        self.night_time_group, time_layout = self.make_night_action_area('Time')
        self.night_utility_row = QWidget()
        utility_layout = QHBoxLayout(self.night_utility_row)
        utility_layout.setContentsMargins(0, 0, 0, 0)
        utility_layout.setSpacing(6)
        self.night_speech_layout.addWidget(self.night_utility_row)
        for group in (self.night_actions_group, self.night_speech_group):
            layout.addWidget(group)
        self.night_controlled_label = QLabel('Control')
        choices = self.night_choices_layout = QGridLayout()
        choices.setContentsMargins(0, 0, 0, 0)
        choices.setSpacing(6)
        action_layout.addLayout(choices)
        choices.addWidget(self.night_controlled_label, 0, 0)
        self.night_controlled = GameComboBox()
        self.night_controlled.setAccessibleName('Person to control')
        choices.addWidget(self.night_controlled, 0, 1)
        self.night_target_label = QLabel('Victim')
        choices.addWidget(self.night_target_label, 1, 0, 1, 2)
        self.night_target = NightPeoplePicker(self.interject_input.font())
        self.night_target.setAccessibleName('Person in your room')
        self.night_attack_row = QWidget()
        self.night_attack_layout = QVBoxLayout(self.night_attack_row)
        self.night_attack_layout.setContentsMargins(0, 0, 0, 0)
        self.night_attack_layout.setSpacing(6)
        self.night_attack_layout.addWidget(self.night_target, 1)
        action_layout.addWidget(self.night_attack_row)
        action_layout.addWidget(self.weapon_action_panel)
        old_picker = getattr(self, 'night_wait_picker', None)
        if old_picker is not None:
            self.arrival_controls.layout().removeWidget(old_picker)
            old_picker.deleteLater()
        self.night_wait_picker = NightWaitCapPicker(self.speaker_font, self.interject_input.font())
        self.night_wait_picker.cap_changed.connect(self.update_night_wait_control)
        self.night_wait_picker.cap_changed.connect(self.schedule_night_decision_layout)
        self.arrival_controls.layout().insertWidget(0, self.night_wait_picker)
        self.arrival_controls.layout().removeWidget(self.loiter_button)
        time_layout.addWidget(self.loiter_button)
        time_layout.addWidget(self.arrival_controls)
        self.house_hud_layout.addWidget(self.night_time_group)
        body_family = self.interject_input.font().family().replace('"', '')
        self.night_movement_label.setStyleSheet(
            f'font-family:"{body_family}"; font-size:16px; color:#bbb; background:transparent;')
        self.style_night_action_button(self.night_movement_cancel)
        for caption in (self.night_controlled_label, self.night_target_label):
            caption.setWordWrap(True)
            caption.setStyleSheet(f'font-family:"{body_family}"; font-size:14px; color:#aaa; background:transparent;')
        for choice in (self.night_controlled,):
            choice.setMinimumHeight(36)
            choice.setMinimumWidth(0)
            choice.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            choice.setStyleSheet(
                f'QComboBox {{ font-family:"{body_family}"; font-size:16px; color:#eee; '
                'background:#111; border:1px solid #393939; padding:5px 26px 5px 8px; } '
                'QComboBox:focus, QComboBox:hover { border-color:#999; } '
                'QComboBox::drop-down { width:24px; border:none; } '
                f'QAbstractItemView {{ font-family:"{body_family}"; font-size:16px; color:#eee; '
                'background:#141414; selection-background-color:#333; padding:6px; }')
        self.night_action_buttons = {}
        buttons = self.night_buttons_layout = QGridLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        action_layout.addLayout(buttons)
        for kind in ('room_speech', 'attack', 'bonus_attack', 'cleanup', 'plant', 'detonate', 'socialize', 'go_outside', 'end'):
            button = QPushButton()
            accent = '#d58e87' if kind in ('attack', 'bonus_attack', 'detonate') else '#c6b38a' if kind == 'end' else '#e2ddd1'
            self.style_night_action_button(button, accent, primary=kind in ('attack', 'bonus_attack', 'detonate'))
            self.night_action_buttons[kind] = button
            if kind == 'room_speech':
                utility_layout.addWidget(button, 1)
            elif kind == 'end':
                time_layout.addSpacing(16)
                time_layout.addWidget(button)
            elif kind == 'attack':
                self.night_attack_layout.addWidget(button)
            elif kind != 'go_outside':
                buttons.addWidget(button, buttons.count(), 0, 1, 2)
        self.style_night_action_button(self.night_inventory_button)
        utility_layout.addWidget(self.night_inventory_button, 1)
        self.style_night_action_button(self.loiter_button, '#eee', primary=True, tone='time')
        self.loiter_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.style_night_action_button(self.night_action_buttons['end'], '#eee', primary=True, tone='end')
        self.night_controlled.currentIndexChanged.connect(self.update_controlled_attack_choice)
        self.night_target.currentIndexChanged.connect(self.update_target_action_label)
        self.night_decision_layout.addWidget(self.night_actions_panel)
        self.initialize_night_replies()
        self.night_reply_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.resize_night_decisions()

    def make_night_action_area(self, name):
        area = QWidget()
        area.setObjectName('night' + name + 'Area')
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignTop)
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        return area, layout

    def style_night_action_button(self, button, color='#d8d8d8', *, primary=False, tone='danger'):
        family = self.interject_input.font().family().replace('"', '')
        font = QFont(self.interject_input.font())
        font.setPixelSize(16)
        button.setFont(font)
        button.setMinimumHeight(44 if primary else 36)
        button.setCursor(Qt.PointingHandCursor)
        surface = 'background:#20100f; border:1px solid #603c39;' if primary else 'background:transparent; border:none;'
        if primary and tone == 'time':
            surface = 'background:#171717; border:1px solid #444;'
        elif primary and tone == 'end':
            surface = 'background:#242424; border:1px solid #888;'
        button.setStyleSheet(
            f'QPushButton {{ font-family:"{family}"; color:{color}; '
            f'{surface} padding:3px 8px; }} '
            f'QPushButton:enabled:hover, QPushButton:focus {{ color:white; background:#20201c; }} '
            'QPushButton:pressed { background:#292929; } '
            'QPushButton:disabled { color:#626262; background:#0a0a0a; border-color:#202020; }')

    def tactical_available(self):
        return (self.phase == 'action' and not self.game_over and self.player_alive
                and self.pending_room_action is None and not self._tactical_busy
                and not getattr(self, '_night_work_busy', False) and not self.ai_busy
                and not self.tactical_night.closed
                and self.night_movement_intents.pending is None)

    def night_movement_stamp(self):
        clock = self.tactical_night
        return (self.run_id, self.round_number, clock, self.body_id(self.player_name),
                clock.minute, clock.remaining, clock.location)

    def night_movement_legal(self, room):
        clock = self.tactical_night
        return (clock is not None and not clock.closed and room in (*self.night_rooms, 'Outside')
                and room not in self.old_crime_scenes and clock.can_perform('move', room=room))

    def can_queue_night_movement(self, room):
        return (self.phase == 'action' and not self.game_over and self.player_alive
                and self.pending_room_action is None and self._tactical_busy
                and getattr(self, '_night_work_busy', False)
                and not getattr(self, '_night_finalizing', False)
                and self.night_movement_intents.pending is None
                and self.night_movement_legal(room))

    def cancel_night_movement_intent(self):
        self.night_movement_intents.cancel()
        if self.phase == 'action' and self.tactical_night is not None:
            self.refresh_night_actions()

    def drain_night_movement_intent(self):
        slot = self.night_movement_intents
        if slot.pending is None:
            return
        if (self.game_over or self.phase != 'action' or not self.player_alive
                or self.tactical_night is None or self.tactical_night.closed
                or slot.pending.stamp != self.night_movement_stamp()
                or not self.night_movement_legal(slot.pending.destination)):
            self.cancel_night_movement_intent()
            return
        if (self.ai_busy or self._tactical_busy or getattr(self, '_night_work_busy', False)
                or self.retry_action is not None or self.pending_room_action is not None
                or self.overlay_host.current_page is not None or self.separate_surface_open()):
            return
        intent = slot.take(self.night_movement_stamp())
        if intent is not None:
            self._commit_tactical_move(intent.destination)

    def tactical_weapon(self):
        weapon = (self.selected_weapon or {}).get('id', 'bare')
        return 'bare' if weapon == 'c4' and self.c4_cooldown_nights else weapon

    def refresh_night_actions(self):
        if not hasattr(self, 'tactical_night') or self.tactical_night is None:
            return
        clock = self.tactical_night
        self.house_view.set_current_location(
            None if getattr(self, "_night_player_in_transit", False) else node_id(clock.location))
        self.arrival_clock.setText(self.night_arrivals.clock)
        self.night_step_meter.set_remaining(clock.remaining)
        self.night_heading.setText(f'Night {self.round_number}')
        self.arrival_clock.show()
        self.arrival_status.setText('Outside.' if clock.location is None else f'In the {clock.location}.')
        if clock.location is None and not getattr(self, '_night_player_in_transit', False):
            entering = [self.perceived_name(event.body_id) for event in
                        getattr(self, '_night_planned_travelling', {}).values()]
            if entering:
                self.arrival_status.setText(self.arrival_status.text() + '\nEntering the house: ' + ', '.join(entering) + '.')
        self.arrival_status.show()
        enabled = self.tactical_available()
        pending = self.night_movement_intents.pending
        self.night_movement_label.setText(f'Next: {pending.destination}' if pending else '')
        self.night_movement_label.setVisible(pending is not None)
        self.night_movement_cancel.setVisible(pending is not None)
        self.night_wait_picker.set_bounds(clock.minute, self.night_arrivals.deadline_minute)
        self.night_wait_picker.set_editing_enabled(enabled and clock.minute < self.night_arrivals.deadline_minute)
        self.loiter_button.show()
        self.loiter_button.setEnabled(enabled and clock.can_perform('wait'))
        try:
            self.loiter_button.clicked.disconnect()
        except TypeError:
            pass
        stamp = (self.run_id, self.round_number, clock.remaining, clock.location)
        self.loiter_button.clicked.connect(lambda: self.tactical_action('wait', stamp))
        selected = self.night_target.currentData()
        controlled = self.night_controlled.currentData()
        weapon = self.tactical_weapon()
        self.night_target.blockSignals(True)
        self.night_controlled.blockSignals(True)
        self.night_controlled.clear()
        target_entries = [('Choose a victim...', None)] if weapon == 'blackmagic' else []
        if weapon == 'blackmagic':
            self.night_controlled.addItem('Choose...', None)
        occupants = [self.label_for_body(body) for body, _, _ in self.night_people(clock.location)
                     if body != self.body_id(self.player_name)]
        for name in occupants:
            target_entries.append((self.display_actor(name), self.body_id(name)))
            if weapon == 'blackmagic':
                self.night_controlled.addItem(self.display_actor(name), self.body_id(name))
        self.night_target.set_people(target_entries)
        index = self.night_target.findData(selected)
        if index >= 0:
            self.night_target.setCurrentIndex(index)
        control_index = self.night_controlled.findData(controlled)
        if control_index >= 0:
            self.night_controlled.setCurrentIndex(control_index)
        self.night_target.blockSignals(False)
        self.night_controlled.blockSignals(False)
        self.night_target.setVisible(bool(occupants))
        self.night_target_label.setVisible(bool(occupants) and weapon == 'blackmagic')
        self.night_controlled.setVisible(weapon == 'blackmagic' and bool(occupants))
        self.night_controlled_label.setVisible(weapon == 'blackmagic' and bool(occupants))
        labels = {'room_speech': 'Speak', 'attack': 'Attack' if weapon == 'knife' else 'Attack - ' + str(3 if weapon == 'voodoo' else 1 if weapon == 'bare' else 2),
                  'bonus_attack': 'Extra attack', 'cleanup': 'Clean blood - 2',
                  'plant': 'Plant C4 - 2', 'detonate': 'Detonate C4 - 1',
                  'socialize': 'Spend time - 2', 'go_outside': 'Go outside - 1', 'end': 'End night'}
        if weapon == 'blackmagic':
            labels['attack'] = 'Compel - 2'
        for kind, button in self.night_action_buttons.items():
            button.setText(labels[kind])
            legal = (kind == 'end' or clock.can_perform(kind, weapon_id=weapon))
            if kind == 'go_outside':
                legal = self.night_movement_legal('Outside')
            elif kind == 'room_speech':
                legal = legal and bool(self.room_speech_audience()) and not self.player_is_muffled()
            elif kind == 'attack':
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
            button.setVisible(kind != 'go_outside' and (legal or kind == 'end'))
            button.setEnabled((enabled or self.can_queue_night_movement('Outside')) and legal
                              if kind == 'go_outside' else enabled and legal)
            try:
                button.clicked.disconnect()
            except TypeError:
                pass
            button.clicked.connect(lambda _checked=False, action=kind, token=stamp:
                self.tactical_move('Outside') if action == 'go_outside' else
                self.request_end_night(token) if action == 'end' else self.tactical_action(action, token))
        self.layout_night_action_buttons()
        needs_target = any(not self.night_action_buttons[kind].isHidden()
                           for kind in ('attack', 'bonus_attack'))
        self.night_target.setVisible(bool(occupants))
        self.night_target.set_selection_enabled(enabled and needs_target)
        self.night_attack_row.setVisible(bool(occupants))
        controls = weapon == 'blackmagic' and not self.night_action_buttons['attack'].isHidden()
        self.night_controlled.setVisible(controls)
        self.night_controlled_label.setVisible(controls)
        self.night_target_label.hide()
        self.update_target_action_label()

        self.update_night_wait_control()
        self.night_actions_panel.show()
        for room, button in self.room_buttons.items():
            button.setEnabled(self.night_movement_legal(room)
                              and (enabled or self.can_queue_night_movement(room)))
        self.update_room_button_states()
        self.update_inventory_button()
        self.night_inventory_button.set_count(len(self.inventory.entries))
        self.night_inventory_button.setEnabled(self.can_inspect_inventory())
        self.refresh_night_reply_controls()
        self.night_speech_group.show()
        self.resize_night_decisions()

    def layout_night_action_buttons(self):
        if not hasattr(self, 'night_buttons_layout'):
            return
        buttons = [button for kind, button in self.night_action_buttons.items()
                   if kind not in ('room_speech', 'attack', 'end', 'go_outside') and not button.isHidden()]
        half_width = max(1, (self.house_hud.width() - 6) // 2)
        for button in (*buttons, self.night_action_buttons['attack'], self.loiter_button,
                       self.night_action_buttons['end'], self.night_action_buttons['room_speech'],
                       self.night_movement_cancel, self.night_inventory_button):
            available = self.house_hud.width() - 18 if button in (
                self.night_action_buttons['attack'],
                self.night_action_buttons['end'], self.loiter_button, self.night_movement_cancel) else half_width
            font = QFont(self.interject_input.font())
            pixels = getattr(self, '_night_control_pixels', 16)
            font.setPixelSize(pixels)
            button.setMinimumHeight(pixels + ((18 if pixels < 16 else 30) if button in (self.loiter_button, self.night_action_buttons['end']) else (14 if pixels < 16 else 24)))
            full_text = button.property('fullActionLabel') or button.text()
            while font.pixelSize() > 14 and QFontMetrics(font).horizontalAdvance(full_text) + 16 > available:
                font.setPixelSize(font.pixelSize() - 1)
            button.setFont(font)
            if button.property('fullActionLabel'):
                visible = QFontMetrics(font).elidedText(full_text, Qt.ElideMiddle, max(1, available - 16))
                button.setText(visible.replace('&', '&&'))
        row, column = 0, 0
        for button in buttons:
            span = 2 if button.fontMetrics().horizontalAdvance(button.text()) + 18 > half_width else 1
            if span == 2 and column:
                row, column = row + 1, 0
            self.night_buttons_layout.removeWidget(button)
            self.night_buttons_layout.addWidget(button, row, column, 1, span)
            column += span
            if column == 2:
                row, column = row + 1, 0

    def update_target_action_label(self, *_):
        if not hasattr(self, 'night_action_buttons'):
            return
        button = self.night_action_buttons['attack']
        weapon = self.tactical_weapon()
        target = self.night_target.currentText() if self.night_target.currentData() is not None else ''
        verb = 'Compel attack on' if weapon == 'blackmagic' else 'Attack'
        cost = '' if weapon == 'knife' else ' - ' + str(3 if weapon == 'voodoo' else 1 if weapon == 'bare' else 2)
        label = verb + (' ' + target if target else '') + cost
        button.setProperty('fullActionLabel', label)
        button.setText(label.replace('&', '&&'))
        button.setToolTip(label)
        button.setAccessibleName(label)
        self.update_controlled_attack_choice()
        self.layout_night_action_buttons()

    def room_speech_audience(self):
        clock = self.tactical_night
        if (clock is None or self.night_arrivals.committed_room != clock.location
                or getattr(self, '_night_player_in_transit', False)):
            return ()
        return tuple(sorted(body for body, mind, _ in self.night_people(clock.location)
                            if body != self.body_id(self.player_name)))

    def open_room_speech(self):
        clock = self.tactical_night
        audience = self.room_speech_audience()
        if (not self.tactical_available() or not audience or self.player_is_muffled()
                or not clock.can_perform('room_speech')):
            return
        room = clock.location
        stamp = (self.run_id, self.round_number, clock, clock.remaining, clock.minute,
                 room, self.body_id(self.player_name),
                 tuple((body, self.identity_state.mind_for_body(body)) for body in audience))
        body_font = QFont(self.message_log.body_font)
        body_font.setPixelSize(night_hud_pixel_size(self.height()))
        labels = dict(self.night_local_references(room))
        page = RoomSpeechPage(room or "Outside", tuple(labels[body] for body in audience),
                              body_font=body_font, title_font=self.speaker_font,
                              recipients=tuple((body, labels[body]) for body in audience))
        page.editor.setPlainText(self._night_speech_draft)
        def save_draft():
            if (self.overlay_host.current_page is page
                    and (self.run_id, self.round_number, self.tactical_night) == stamp[:3]):
                self._night_speech_draft = page.editor.toPlainText()
        page.editor.textChanged.connect(save_draft)
        page.submitted.connect(lambda words: self.submit_room_speech(page, stamp, words))
        page.editor.setAccessibleName('Words spoken outside the house' if room is None else 'Words spoken to this room')
        title = 'Speak outside the house' if room is None else f'Speak in the {room}'
        if self.open_overlay_page(page, title, preferred_size=(760, 520)):
            self.room_speech_page = page

    def submit_room_speech(self, page, stamp, words):
        if self.overlay_host.current_page is not page:
            return
        clock = self.tactical_night
        if clock is None:
            self.overlay_host.close_page()
            return
        if not isinstance(words, str) or not words.strip() or len(words) > MAX_ROOM_SPEECH:
            return
        current = (self.run_id, self.round_number, clock, clock.remaining, clock.minute,
                   clock.location, self.body_id(self.player_name),
                   tuple((body, self.identity_state.mind_for_body(body)) for body in self.room_speech_audience()))
        if (stamp != current or not self.tactical_available() or not current[-1] or self.player_is_muffled()
                or not clock.can_perform('room_speech')):
            self.overlay_host.close_page()
            self.refresh_night_actions()
            return
        recipient = page.recipient.currentData()
        if recipient is not None and recipient not in {body for body, _ in current[-1]}:
            return
        self._tactical_busy = True
        action = clock.perform(uuid4().hex, 'room_speech')
        self._night_speech_draft = ''
        self.dismiss_night_reply()
        self._night_display_group = action.receipt_id
        self.overlay_host.close_page()
        self._night_world_minute = action.started_minute
        self.night_arrivals.set_clock(action.started_minute)
        self.commit_room_speech(self.body_id(self.player_name), words.strip(),
                                action.receipt_id, action.started_minute, addressee_body=recipient)
        self.trace_action('night_step', step=action)
        run, day, activity = self.run_id, self.round_number, self.night_activity
        def finished():
            if (self.run_id == run and self.round_number == day and self.tactical_night is clock
                    and self.night_activity is activity):
                self.finish_tactical_action()
        if not self.game_over and self.phase == 'action':
            self.advance_night_world(action.ended_minute, finished)

    def update_controlled_attack_choice(self, *_):
        clock = getattr(self, 'tactical_night', None)
        if clock is None or self.tactical_weapon() != 'blackmagic':
            return
        occupants = {self.body_id(name) for name in self.room_assignments.get(clock.location, ())
                     if self.characters.get(name, {}).get('alive')}
        actor, target = self.night_controlled.currentData(), self.night_target.currentData()
        valid = actor in occupants and target in occupants and actor != target
        button = self.night_action_buttons['attack']
        button.setVisible(len(occupants) >= 2 and clock.can_perform('attack', weapon_id='blackmagic'))
        button.setEnabled(self.tactical_available() and valid and clock.can_perform('attack', weapon_id='blackmagic'))
        button.setToolTip('Choose two different people in your room.' if not valid else '')

    def update_night_wait_control(self, *_):
        clock = getattr(self, 'tactical_night', None)
        if clock is None or not hasattr(self, 'loiter_button'):
            return
        self.loiter_button.setText('Wait')
        until = self.selected_wait_minute()
        valid = until is not None
        self.loiter_button.setEnabled(self.tactical_available() and valid
                                      and clock.can_perform('wait', until=until))
        reason = '' if valid else 'Choose a later time within this night.'
        self.loiter_button.setToolTip(reason)

    def selected_wait_minute(self):
        clock = self.tactical_night
        deadline = self.night_arrivals.deadline_minute
        target = self.night_wait_picker.requested_minute()
        if target is None:
            return None
        return target if clock.minute < target <= deadline else None

    def advance_night_world(self, until, continuation=None):
        self.advance_reactive_world(until, continuation)

    def tactical_move(self, room):
        if self.can_queue_night_movement(room):
            self.night_movement_intents.offer(room, self.night_movement_stamp())
            self.refresh_night_actions()
            return
        if self.overlay_host.current_page is None and not self.separate_surface_open():
            self._commit_tactical_move(room)

    def _commit_tactical_move(self, room):
        if not self.tactical_available() or room not in (*self.night_rooms, 'Outside'):
            return
        clock = self.tactical_night
        if not clock.can_perform('move', room=room):
            return
        self.retire_weapon_editors()
        self._tactical_busy = True
        action = clock.perform(uuid4().hex, 'move', room=room)
        self.dismiss_night_reply()
        self._night_display_group = action.receipt_id
        old_room = self.night_arrivals.committed_room
        time = format_night_time(action.started_minute)
        self.close_tea_interval(action.started_minute, leaving_body=self.body_id(self.player_name))
        if old_room is not None:
            for name in self.room_assignments[old_room]:
                if self.characters.get(name, {}).get('alive'):
                    self.remember_arrival(action.receipt_id + ':leave', self.body_id(name),
                        f'At {time}, you saw {self.perceived_actor(self.player_name)} leave the {old_room}.', source='eyewitness')
        self.night_arrivals.committed_room = None
        self._night_player_in_transit = True
        self.register_route_journey(action.receipt_id, self.body_id(self.player_name), old_room,
                                    room, action.started_minute, action.ended_minute)
        self._night_impacts[action.receipt_id] = action.ended_minute, 2, lambda: self.arrive_tactical_player(room, action)
        self.advance_night_world(action.ended_minute, lambda: self.finish_tactical_move(room, action))

    def arrive_tactical_player(self, room, action):
        if self.game_over or self.phase != 'action':
            return
        self._night_player_in_transit = False
        time = format_night_time(action.ended_minute)
        self.night_arrivals.committed_room = None if room == "Outside" else room
        self.night_arrivals.set_clock(action.ended_minute)
        if room == "Outside":
            self.record_history(f'At {time}, you reached the outside of the house and stayed there.', display=True)
            self.notice_outdoor_encounters(action.receipt_id, self.body_id(self.player_name), action.ended_minute)
            return
        self.rooms_visited.append(room)
        self.record_history(f'At {time}, you entered the {room}.', display=True)
        self.remember_room_entry(action.receipt_id, self.body_id(self.player_name), room, time)
        self.notice_room_encounters(action.receipt_id, self.body_id(self.player_name), room, action.ended_minute)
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
        return

    def finish_tactical_move(self, room, action):
        if self.game_over or self.phase != 'action':
            return
        clock = self.tactical_night
        if clock.location != (None if room == "Outside" else room):
            self.resume_tactical_night()
            return
        if room == "Outside":
            self.trace_action('night_step', step=action)
            self.resume_tactical_night()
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
        self.resume_tactical_night()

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
        if kind == 'room_speech':
            return self.open_room_speech()
        weapon = self.tactical_weapon()
        target_body = self.night_target.currentData()
        target = self.label_for_body(target_body) if target_body is not None else None
        occupants = [self.label_for_body(body) for body, _, _ in self.night_people(clock.location)
                     if body != self.body_id(self.player_name)]
        if kind in ('attack', 'bonus_attack'):
            if target not in occupants or weapon in ('love','c4') and kind == 'attack':
                return
            if weapon == 'blackmagic' and kind == 'attack':
                controlled_body = self.night_controlled.currentData()
                controlled = self.label_for_body(controlled_body) if controlled_body is not None else None
                if controlled not in occupants or controlled == target:
                    return
        if kind == 'socialize' and not occupants:
            return
        if kind == 'bonus_attack':
            if not self.item_rules.bonus_actions:
                return
            clock.grant_bonus_attack(f'watch:{self.round_number}:{self.item_rules.bonus_actions}')
        until = self.selected_wait_minute() if kind == 'wait' else None
        if kind == 'wait' and until is None:
            return
        if not clock.can_perform(kind, weapon_id=weapon, until=until):
            return
        self._tactical_busy = True
        if kind == 'wait':
            self.night_wait_picker.finish_editing()
        action = clock.perform(uuid4().hex, kind, weapon_id=weapon, until=until)
        self.dismiss_night_reply()
        self._night_display_group = action.receipt_id
        time = format_night_time(action.started_minute)
        room = clock.location
        self.night_arrivals.set_clock(action.started_minute)
        self._night_world_minute = action.started_minute
        if kind in ('attack','bonus_attack'):
            if kind == 'bonus_attack':
                self.item_rules.consume_bonus_action(action.receipt_id, self.round_number)
                attack_weapon = 'bare'
            else:
                attack_weapon = weapon
            attacker = controlled if attack_weapon == 'blackmagic' else None
            attacker_body = self.body_id(attacker or self.player_name)
            impact_minute = action.ended_minute - 1
            def impact():
                target_now = self.label_for_body(target_body)
                attacker_now = self.label_for_body(attacker_body)
                present = {body for body, _, _ in self.night_people(room)}
                if (target_body not in present or attacker_body not in present
                        or not self.player_alive or self.night_arrivals.committed_room != room
                        or not self.characters.get(target_now, {}).get('alive')
                        or self.night_location(target_body) != room
                        or (attacker_now != self.player_name and not self.characters.get(attacker_now, {}).get('alive'))
                        or self.night_location(attacker_body) != room):
                    return
                attacker_name = self.perceived_actor(attacker_now)
                target_name = self.perceived_actor(target_now)
                sound = weapon_sound_kind(attack_weapon, muffled=self.item_rules.is_muffled(target_body))
                hearers = self.night_attack_sound(action.receipt_id, room, impact_minute, sound,
                    attacker_body=attacker_body, target_body=target_body)
                killed = self.commit_attack(target_now, room if room is not None else 'Outside',
                    attacker=attacker_now if attacker is not None else None, weapon_id=attack_weapon)
                if killed:
                    self.record_heard_player_kill(action.receipt_id, hearers)
                if attack_weapon == 'blackmagic':
                    outcome = f'kills {target_name}' if killed else f'attacks {target_name}, who survives'
                    self.record_history(f'{attacker_name} (under your control) {outcome} in the {room}.', display=True)
                    self.trace_action('controlled_kill_resolved', controller=attacker_now, victim=target_now, room=room)
            self._night_impacts[action.receipt_id] = impact_minute, 0, impact
        elif kind == 'cleanup':
            self.clean_night_blood(action.receipt_id, self.body_id(self.player_name))
            self.record_history(f'At {time}, you cleaned the blood from yourself.', display=True)
            for name in occupants:
                self.remember_arrival(action.receipt_id, self.body_id(name),
                    f'At {time}, you saw {self.perceived_actor(self.player_name)} clean blood from themselves in the {room}.', source='eyewitness')
                self.notice_night_event(self.body_id(name), action.receipt_id + ':cleanup', action.started_minute,
                    f'You saw {self.perceived_actor(self.player_name)} clean blood from themselves in the {room}.',
                    account=f'At {time}, I saw {self.perceived_actor(self.player_name)} clean blood from themselves in the {room}.', persist=False)
        elif kind == 'plant':
            self.record_history(f'At {time}, you planted C4 in the {room}.', display=True)
            for name in occupants:
                self.remember_arrival(action.receipt_id, self.body_id(name),
                    f'At {time}, you saw {self.perceived_actor(self.player_name)} place an improvised plastic explosive in the {room}.', source='eyewitness')
                self.notice_night_event(self.body_id(name), action.receipt_id + ':plant', action.started_minute,
                    f'You saw {self.perceived_actor(self.player_name)} place an improvised plastic explosive in the {room}.',
                    account=f'At {time}, I saw {self.perceived_actor(self.player_name)} place an improvised plastic explosive in the {room}.', persist=False)
        elif kind == 'detonate':
            blast_room = clock.planted_room
            self.c4_cooldown_nights = 2
            self._c4_exploded_last_night = True
            self._c4_last_room = blast_room
            self.record_history(f'At {time}, the C4 exploded in the {blast_room}.', display=True)
            hearers = self.emit_night_sound(action.receipt_id + ':sound', blast_room, action.started_minute, SoundKind.EXPLOSION)
            killed_any = False
            blast_people = tuple(name for name in self.room_assignments[blast_room]
                                 if self.characters.get(name, {}).get('alive'))
            blast_observers = tuple((self.mind_id(name), self.body_id(name), self.perceived_actor(name))
                                    for name in blast_people)
            for name in blast_people:
                if self.characters.get(name, {}).get('alive'):
                    killed_any = self.commit_attack(name, blast_room, weapon_id='c4', observer_snapshot=blast_observers) or killed_any
            if killed_any:
                self.record_heard_player_kill(action.receipt_id, hearers)
            self.trace_action('explosion_resolved', room=blast_room, victims=tuple(
                name for name in blast_people if not self.characters[name]['alive']))
            if room == blast_room and self.player_alive:
                decision = self.resolve_death(self.player_name, action.receipt_id + ':self', caused_by_player=True,
                                              minute=action.started_minute, room_id=blast_room)
                self.finish_item_death_outcomes((decision,))
        elif kind == 'socialize':
            for name in occupants:
                experience = f'At {time}, you spent time with {self.perceived_actor(self.player_name)} in the {room}.'
                self.remember(name, 'experience', experience)
                self.remember(name, 'disposition', f"You enjoyed {self.perceived_actor(self.player_name)}'s company in the {room} and feel warmly towards them.")
                self.notice_night_event(self.body_id(name), action.receipt_id + ':company',
                    action.started_minute, experience, persist=False)
            self.record_history(f'At {time}, you spent time with {", ".join(occupants)} in the {room}.', display=True)
        else:
            self.begin_night_wait(action)
        self.trace_action('night_step', step=action)
        if not self.game_over:
            self.advance_night_world(action.ended_minute, self.finish_tactical_action)

    def record_completed_night_wait(self, minute):
        action = getattr(self, '_night_wait_action', None)
        if action is None:
            return
        self._night_wait_action = None
        if minute > action.started_minute:
            self.record_history(f'You waited from {format_night_time(action.started_minute)} '
                                f'to {format_night_time(minute)}.', display=True)
        elif minute == action.started_minute:
            self.record_history('You waited.', display=True)

    def finish_tactical_action(self):
        self.record_completed_night_wait(self._night_world_minute)
        if self.game_over or self.phase != 'action':
            return
        clock = self.tactical_night
        if clock.location is not None:
            self.observe_house_room(clock.location, tuple(name for name in self.room_assignments[clock.location]
                if self.characters.get(name, {}).get('alive')))
        self.refresh_night_actions()

    def end_tactical_night(self):
        if not self.tactical_available():
            return
        self._tactical_busy = True
        clock = self.tactical_night
        run, day, activity = self.run_id, self.round_number, self.night_activity
        receipt = uuid4().hex
        self.dismiss_night_reply()
        self._night_display_group = receipt
        until = (clock.deadline_minute if clock.deadline_minute is not None
                 else clock.minute + clock.remaining * clock.minutes_per_beat)
        def finished():
            if (self.run_id != run or self.round_number != day or self.tactical_night is not clock
                    or self.night_activity is not activity or self.game_over or self.phase != 'action'):
                return
            # Ending is committed only after the physical night, including local replies.
            action = clock.finish(receipt)
            self.finish_tactical_night(action)
        self.advance_reactive_world(until, finished, final=True)

    def finish_tactical_night(self, action):
        if self.game_over or self.phase != 'action':
            return
        self.resolve_borrowed_night_deadlines()
        if self.game_over:
            return
        self.finish_night_stays()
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

    @staticmethod
    def compelled_attack_records(attack, observer_body):
        """Render the compelled participant's experience and shareable account together."""
        if attack['weapon_id'] != 'blackmagic' or observer_body != attack['attacker_body_id']:
            return None
        time, room = attack['time'], attack['room']
        controller, target = attack['player_name'], attack['target_name']
        experience = (f'At {time}, you felt your body move against your will, compelled by {controller}. '
                      f'You attacked {target} in the {room}.')
        account = f'At {time}, {controller} compelled me to attack {target} in the {room}.'
        if attack['killed']:
            outcome = f' {target} died.'
            experience += outcome
            account += outcome
        return experience, account

    def remember_attack_snapshot(self, attack):
        room, killer, target = room_observation_name(attack['room']), attack['attacker_name'], attack['target_name']
        killed = attack['killed']
        for mind, body, observer in attack['observers']:
            if mind == self.player_owner_id:
                continue
            compelled = self.compelled_attack_records(attack, body)
            if compelled is not None:
                text = compelled[0]
            elif attack.get('deferred') and body == attack['target_body_id']:
                text = (f"At {attack['time']}, you shared a pleasant encounter with {killer} in the {room}. "
                        f'You remember feeling mildly warmer towards {killer} afterwards.')
            elif attack['weapon_id'] == 'stopwatch' and body != attack['target_body_id']:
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
            self.remember_private(self.mind_data[mind], observer, 'experience', text)
            self.notice_attack_reaction(attack, mind, text, observer_body=body)
            if attack['player_attack'] and attack['weapon_id'] != 'c4' and body != attack['target_body_id']:
                self.witness_body_ids.add(self.identity_state.body_for_mind(mind))

    def publish_tactical_night(self):
        if self._night_memories_written:
            return
        self._night_memories_written = True
        for attack in self.night_attacks:
            if attack['killed']:
                self.add_public_event(f"In the morning the Detective reveals {attack['corpse_name']}'s body was found in the {room_observation_name(attack['room'])}.")
        self.night_memory_views = tuple(NightMemoryView(
            self.identity_state.body_for_mind(mind), self.round_number,
            tuple(data['experiences'][self._night_experience_starts.get(mind, 0):]))
            for mind, data in self.mind_data.items() if mind != self.player_owner_id)
