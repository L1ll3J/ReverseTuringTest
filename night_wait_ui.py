"""A maximum waiting time chosen through stable hour and minute buttons."""
from PyQt5.QtCore import Qt, QEvent, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QWidget, QPushButton, QLabel, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy, QStackedWidget,
)

from night_time import EVENING_START, NIGHT_DEADLINE, format_night_time, validate_night_minute


HOURS = (19, 20, 21, 22, 23, 0, 1)
TENS = (0, 10, 20, 30, 40, 50)


def _hour_start(hour):
    return (hour + (24 if hour < 12 else 0)) * 60


class TimeChoiceButton(QPushButton):
    def __init__(self, text, picker, stage, value):
        super().__init__(text, picker)
        self.picker = picker
        self.stage = stage
        self.value = value

    def keyPressEvent(self, event):
        if self.picker.handle_editor_key(event):
            return
        if event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            self.picker.move_choice_focus(self, event.key())
            event.accept()
            return
        super().keyPressEvent(event)


class NightWaitCapPicker(QWidget):
    """One maximum-time model, with a partial selection usable by Wait."""
    cap_changed = pyqtSignal()

    def __init__(self, title_font, body_font, parent=None):
        super().__init__(parent)
        self._current = EVENING_START
        self._deadline = NIGHT_DEADLINE
        self._committed = None
        self._draft_hour = None
        self._draft_tens = None
        self._draft_minute = None
        self._stage = None
        self._editing_enabled = True
        self._hour_keys = ''
        self.setObjectName('nightWaitCapPicker')
        self.setAccessibleName('Maximum waiting time')
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._font = QFont(body_font)
        self._font.setPixelSize(16)
        family = self._font.family().replace('"', '')
        self.setStyleSheet(
            'QWidget#nightWaitCapPicker { background:transparent; border:none; } '
            f'QPushButton {{ font-family:"{family}"; font-size:16px; color:#ddd9ce; '
            'background:#141411; border:1px solid #37372f; padding:7px 4px; } '
            'QPushButton:enabled:hover { background:#282820; color:white; } '
            'QPushButton:focus { border-color:#c4beac; } '
            'QPushButton:checked { color:#11110e; background:#dddacf; border-color:#dddacf; } '
            'QPushButton:disabled { color:#65655e; background:#0e0e0c; border-color:#24241f; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.cap_button = QPushButton()
        self.cap_button.setFont(self._font)
        self.cap_button.setCheckable(True)
        self.cap_button.setMinimumHeight(36)
        self.cap_button.setMinimumWidth(0)
        self.cap_button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.cap_button.setCursor(Qt.PointingHandCursor)
        self.cap_button.clicked.connect(self._toggle_editor)
        self.cap_button.installEventFilter(self)
        cap_row = QHBoxLayout()
        self.cap_label = QLabel("No later than")
        self.cap_label.setFont(self._font)
        cap_row.addWidget(self.cap_label)
        cap_row.addStretch(1)
        cap_row.addWidget(self.cap_button)
        layout.addLayout(cap_row)
        self.editor = QWidget()
        editor_layout = QVBoxLayout(self.editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(4)
        self.back_button = QPushButton('<')
        self.back_button.setFont(self._font)
        self.back_button.setAccessibleName('Previous time selection stage')
        self.back_button.setToolTip('Previous time selection stage')
        self.back_button.clicked.connect(self.previous_stage)
        back_policy = QSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        back_policy.setRetainSizeWhenHidden(True)
        self.back_button.setSizePolicy(back_policy)
        cap_row.addWidget(self.back_button)
        self.stage_stack = QStackedWidget()
        self.stage_stack.setObjectName("nightTimeChoiceStack")
        self.stage_stack.setStyleSheet("QStackedWidget#nightTimeChoiceStack { background:transparent; border:none; }")
        editor_layout.addWidget(self.stage_stack)
        self._panels = {}
        self._columns = {'hour': 4, 'tens': 3, 'minute': 5}
        self.hour_buttons = self._make_choices('hour', HOURS)
        self.tens_buttons = self._make_choices('tens', TENS)
        self.minute_buttons = self._make_choices('minute', range(10))
        layout.addWidget(self.editor)
        policy = self.editor.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.editor.setSizePolicy(policy)
        self.set_pixel_size(16)
        self._refresh()

    def set_pixel_size(self, pixels):
        self._font.setPixelSize(pixels)
        self.cap_label.setFont(self._font)
        family = self._font.family().replace('"', '')
        self.cap_label.setStyleSheet(f'font-family:"{family}"; font-size:{pixels}px; color:#aaa79a; background:transparent; border:none;')
        self.cap_label.setMinimumWidth(0)
        self.cap_button.setFont(self._font)
        self.cap_button.setFixedWidth(round(pixels * 5))
        self.cap_button.setFixedHeight(pixels + (14 if pixels < 16 else 22))
        self.back_button.setFixedSize(pixels + 12, pixels + (14 if pixels < 16 else 22))
        for buttons in (self.hour_buttons, self.tens_buttons, self.minute_buttons):
            for button in buttons.values():
                button.setFont(self._font)
                button.setFixedHeight(pixels + (12 if pixels < 16 else 20))
        self.setStyleSheet(self.styleSheet().replace(f"font-size:{getattr(self, '_pixels', 16)}px", f"font-size:{pixels}px"))
        old_padding = 3 if getattr(self, '_pixels', 16) < 16 else 7
        padding = 3 if pixels < 16 else 7
        self.setStyleSheet(self.styleSheet().replace(f'padding:{old_padding}px 4px', f'padding:{padding}px 4px'))
        self._pixels = pixels
        self.editor.setFixedHeight(2 * (pixels + (12 if pixels < 16 else 20)) + 4)

    @property
    def stage(self):
        return self._stage

    def _make_choices(self, stage, values):
        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        buttons = {}
        for index, value in enumerate(values):
            text = str(value) if stage == 'minute' else f'{value:02d}'
            button = TimeChoiceButton(text, self, stage, value)
            button.setFont(self._font)
            button.setCheckable(True)
            button.setMinimumHeight(36)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            button.setCursor(Qt.PointingHandCursor)
            label = (f'Hour {value:02d}' if stage == 'hour' else
                     f'{value:02d} minutes, tens' if stage == 'tens' else f'Minute digit {value}')
            button.setAccessibleName(label)
            button.clicked.connect(lambda _checked=False, s=stage, v=value: self._choose(s, v))
            grid.addWidget(button, index // self._columns[stage], index % self._columns[stage])
            buttons[value] = button
        self._panels[stage] = panel
        self.stage_stack.addWidget(panel)
        return buttons

    def set_bounds(self, current_minute, deadline_minute):
        validate_night_minute(current_minute)
        validate_night_minute(deadline_minute)
        if not EVENING_START <= current_minute <= deadline_minute <= NIGHT_DEADLINE:
            raise ValueError('Waiting bounds must fall between 19:00 and 01:00')
        if (current_minute, deadline_minute) == (self._current, self._deadline):
            return
        self._current, self._deadline = current_minute, deadline_minute
        if current_minute == deadline_minute:
            self._stage = None
            self._hour_keys = ''
        self._refresh()

    def requested_minute(self):
        if self._current >= self._deadline:
            return None
        if self._stage is not None and self._draft_hour is not None:
            value = _hour_start(self._draft_hour) + (self._draft_tens or 0) + (self._draft_minute or 0)
        else:
            value = self._deadline if self._committed is None else self._committed
        return min(self._deadline, max(self._current + 1, value))

    def set_editing_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self._editing_enabled:
            return
        self._editing_enabled = enabled
        self._refresh()

    def _toggle_editor(self, checked):
        if not self._editing_enabled or self._current >= self._deadline:
            self._refresh()
            return
        if checked:
            self._draft_hour = self._draft_tens = self._draft_minute = None
            self._stage = 'hour'
            self._hour_keys = ''
            self._refresh()
            self._focus_stage()
            self.cap_changed.emit()
        else:
            self.finish_editing()

    def finish_editing(self):
        if self._stage is None:
            return
        self._committed = self.requested_minute()
        self._stage = None
        self._hour_keys = ''
        self._refresh()
        self.cap_changed.emit()

    def cancel_editing(self):
        if self._stage is None:
            return
        self._stage = None
        self._hour_keys = ''
        self._refresh()
        self.cap_button.setFocus(Qt.OtherFocusReason)
        self.cap_changed.emit()

    def previous_stage(self):
        if not self._editing_enabled or self._stage is None:
            return
        if self._stage == 'hour':
            self.cancel_editing()
            return
        if self._stage == 'minute':
            self._draft_minute = None
            self._stage = 'tens'
        else:
            self._draft_tens = self._draft_minute = None
            self._stage = 'hour'
        self._hour_keys = ''
        self._refresh()
        self._focus_stage()
        self.cap_changed.emit()

    def _bucket(self, stage, value):
        if stage == 'hour':
            begin = _hour_start(value)
            return begin, begin + 59
        if self._draft_hour is None:
            return None
        begin = _hour_start(self._draft_hour) + value if stage == 'tens' else (
            _hour_start(self._draft_hour) + (self._draft_tens or 0) + value)
        return (begin, begin + 9) if stage == 'tens' else (begin, begin)

    def _possible(self, stage, value):
        bucket = self._bucket(stage, value)
        return bucket is not None and max(bucket[0], self._current + 1) <= min(bucket[1], self._deadline)

    def _choose(self, stage, value):
        if (not self._editing_enabled or not self.isEnabled() or stage != self._stage
                or not self._possible(stage, value)):
            self._refresh()
            return
        if stage == 'hour':
            self._draft_hour = value
            self._draft_tens = self._draft_minute = None
            self._stage = 'tens'
        elif stage == 'tens':
            self._draft_tens = value
            self._draft_minute = None
            self._stage = 'minute'
        else:
            self._draft_minute = value
            self.finish_editing()
            self.cap_button.setFocus(Qt.OtherFocusReason)
            return
        self._hour_keys = ''
        self._refresh()
        self._focus_stage()
        self.cap_changed.emit()

    def _refresh(self):
        value = self.requested_minute()
        clock = format_night_time(self._deadline if value is None else value)
        self.cap_button.setText(clock)
        self.cap_button.setChecked(self._stage is not None)
        self.cap_button.setEnabled(self._editing_enabled and value is not None)
        self.cap_button.setAccessibleName('No later than ' + clock)
        self.cap_button.setAccessibleDescription('Maximum waiting time. Perceived activity interrupts the wait. '
            + ('Expanded.' if self._stage is not None else 'Collapsed.'))
        self.cap_button.setToolTip('Choose the maximum time to wait. Activity can interrupt it sooner.')
        self.editor.setVisible(self._stage is not None)
        self.back_button.setVisible(self._stage is not None)
        self.cap_button.setToolTip({'hour': 'Choose an hour', 'tens': 'Choose the tens of minutes', 'minute': 'Choose the last minute digit'}.get(self._stage, 'Choose the maximum time to wait. Activity can interrupt it sooner.'))
        self.back_button.setEnabled(self._editing_enabled)
        selected = {'hour': self._draft_hour, 'tens': self._draft_tens, 'minute': self._draft_minute}
        for stage, buttons in (('hour', self.hour_buttons), ('tens', self.tens_buttons), ('minute', self.minute_buttons)):
            if stage == self._stage:
                self.stage_stack.setCurrentWidget(self._panels[stage])
            for number, button in buttons.items():
                button.setEnabled(self._editing_enabled and self._possible(stage, number))
                button.setChecked(number == selected[stage])
        self.updateGeometry()

    def _focus_stage(self):
        buttons = {'hour': self.hour_buttons, 'tens': self.tens_buttons, 'minute': self.minute_buttons}.get(self._stage, {})
        for button in buttons.values():
            if button.isEnabled():
                button.setFocus(Qt.OtherFocusReason)
                break

    def handle_editor_key(self, event):
        if self._stage is None or not self._editing_enabled:
            return False
        if event.key() == Qt.Key_Escape:
            self.cancel_editing()
        elif event.key() == Qt.Key_Backspace:
            self.previous_stage()
        elif event.text().isdigit() and len(event.text()) == 1 and event.text().isascii():
            digit = int(event.text())
            if self._stage == 'hour':
                self._hour_keys += event.text()
                if len(self._hour_keys) == 2:
                    hour = int(self._hour_keys)
                    self._hour_keys = ''
                    if hour in self.hour_buttons:
                        self._choose('hour', hour)
            else:
                self._choose(self._stage, digit * 10 if self._stage == 'tens' else digit)
        else:
            return False
        event.accept()
        return True

    def move_choice_focus(self, button, key):
        buttons = list({'hour': self.hour_buttons, 'tens': self.tens_buttons,
                        'minute': self.minute_buttons}[button.stage].values())
        step = (-1 if key == Qt.Key_Left else 1 if key == Qt.Key_Right else
                -self._columns[button.stage] if key == Qt.Key_Up else self._columns[button.stage])
        index = buttons.index(button)
        for _ in buttons:
            index = (index + step) % len(buttons)
            if buttons[index].isEnabled():
                buttons[index].setFocus(Qt.OtherFocusReason)
                break

    def eventFilter(self, watched, event):
        if watched is self.cap_button and event.type() == QEvent.KeyPress and self.handle_editor_key(event):
            return True
        return super().eventFilter(watched, event)
