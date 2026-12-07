"""People and held objects share a compact, keyboard-accessible night HUD."""
from PyQt5.QtCore import Qt, QSize, pyqtSignal
from PyQt5.QtGui import QFont, QPixmap, QPainter, QColor, QFontMetrics
from PyQt5.QtWidgets import QWidget, QPushButton, QLabel, QVBoxLayout, QHBoxLayout, QGridLayout, QSizePolicy


WEAPON_WHISPERS = {
    'bare': 'Close. Personal.',
    'knife': 'Loud. Leaves blood.',
    'pen': 'A few final words.',
    'c4': 'Keep your distance.',
    'stopwatch': 'A moment out of mind.',
    'voodoo': 'A change of flesh.',
    'blackmagic': "Someone else's hands.",
    'love': 'Kill them with kindness.',
}


def night_hud_pixel_size(height):
    if height <= 600:
        return 12
    if height <= 800:
        return 14
    return max(16, min(28, round(height / 72)))


class NightStepMeter(QWidget):
    """Six quiet segments show the remaining nightly action budget."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.remaining = 6
        self.setMinimumSize(72, 12)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(12)

    def set_remaining(self, remaining):
        self.remaining = max(0, min(6, remaining))
        self.setAccessibleName(f'{self.remaining} of 6 steps remaining')
        self.setToolTip(self.accessibleName())
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        gap = 5
        segment = (self.width() - 5 * gap) / 6
        for index in range(6):
            painter.fillRect(round(index * (segment + gap)), 3, max(1, round(segment)), 6,
                             QColor('#dedbce' if index < self.remaining else '#30302c'))


class InventoryBadgeButton(QPushButton):
    """The carried-item count is a badge rather than part of the action label."""
    def __init__(self, parent=None):
        super().__init__('Inventory', parent)
        self.count = 0

    def set_count(self, count):
        self.count = max(0, int(count))
        self.setAccessibleName(f'Inventory, {self.count} items')
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.count:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(max(11, round(font.pixelSize() * 0.7)))
        painter.setFont(font)
        metrics = QFontMetrics(font)
        diameter = max(metrics.height() + 4, metrics.horizontalAdvance(str(self.count)) + 9)
        label_width = self.fontMetrics().horizontalAdvance(self.text())
        x = min(self.width() - diameter - 2, (self.width() + label_width) // 2 + 4)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#d8d1bc'))
        painter.drawEllipse(x, 1, diameter, diameter)
        painter.setPen(QColor('#171711'))
        painter.drawText(x, 1, diameter, diameter, Qt.AlignCenter, str(self.count))


class PersonButton(QPushButton):
    def __init__(self, text, owner):
        super().__init__(text.replace('&', '&&'), owner)
        self.owner = owner
        self.label = text

    def resizeEvent(self, event):
        super().resizeEvent(event)
        label = self.fontMetrics().elidedText(self.label, Qt.ElideMiddle, max(1, self.width() - 42))
        self.setText(label.replace('&', '&&'))

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#393a31' if self.isChecked() else '#aaa79a' if self.isEnabled() else '#55554f'))
        painter.drawEllipse(self.width() - 20, (self.height() - 5) // 2, 5, 5)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Left, Qt.Key_Down, Qt.Key_Right):
            self.owner.step_selection(-1 if event.key() in (Qt.Key_Up, Qt.Key_Left) else 1)
            event.accept()
        else:
            super().keyPressEvent(event)


class NightPeoplePicker(QWidget):
    """One actor selection model, rendered as people rather than a dropdown."""
    currentIndexChanged = pyqtSignal(int)

    def __init__(self, title_font, parent=None):
        super().__init__(parent)
        self._entries = []
        self._index = -1
        self._generation = 0
        self._selection_enabled = True
        self.buttons = []
        self._font = QFont(title_font)
        self._font.setPixelSize(16)
        self._columns = 1
        self._row_height = 40
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(5)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def count(self):
        return len(self._entries)

    def currentIndex(self):
        return self._index

    def currentData(self):
        return self.itemData(self._index)

    def currentText(self):
        return self.itemText(self._index)

    def itemData(self, index):
        return self._entries[index][1] if 0 <= index < len(self._entries) else None

    def itemText(self, index):
        return self._entries[index][0] if 0 <= index < len(self._entries) else ''

    def findData(self, value):
        return next((i for i, (_, data) in enumerate(self._entries) if data == value), -1)

    def setCurrentIndex(self, index):
        if index < -1 or index >= len(self._entries) or index == self._index:
            return
        self._index = index
        for i, button in enumerate(self.buttons):
            button.setChecked(i == index and self.itemData(i) is not None)
        self.currentIndexChanged.emit(index)

    def clear(self):
        self._generation += 1
        self._entries.clear()
        self._index = -1
        for button in self.buttons:
            self.grid.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons.clear()

    def addItem(self, text, data=None):
        index = len(self._entries)
        self._entries.append((text, data))
        button = PersonButton(text, self)
        button.setFont(self._font)
        button.setCheckable(True)
        button.setFixedHeight(self._row_height)
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        button.setCursor(Qt.PointingHandCursor)
        button.setAccessibleName(text)
        button.setToolTip(text)
        family = self._font.family().replace('"', '')
        button.setStyleSheet(
            f'QPushButton {{ font-family:"{family}"; font-size:{self._font.pixelSize()}px; color:#e5e3dc; '
            'background:transparent; border:none; border-bottom:1px solid #30302c; padding:7px 32px 7px 12px; text-align:left; } '
            'QPushButton:enabled:hover { background:#1b1b18; color:white; } '
            'QPushButton:checked { color:#11110e; background:#dddacf; border-left:3px solid #f3f1e7; } '
            'QPushButton:focus { border-bottom:2px solid #bab7aa; } '
            'QPushButton:disabled { color:#a5a39a; background:transparent; border-color:#252521; }')
        generation = self._generation
        button.clicked.connect(lambda _checked=False, i=index, token=generation:
                               self._choose(i, token))
        self.buttons.append(button)
        button.setEnabled(self._selection_enabled and data is not None)
        if self._index == -1:
            self.setCurrentIndex(0)
        self._layout_buttons()

    def set_people(self, entries):
        entries = list(entries)
        if entries == self._entries:
            return
        selected = self.currentData()
        focused = next((self.itemData(i) for i, button in enumerate(self.buttons) if button.hasFocus()), None)
        self.clear()
        for text, data in entries:
            self.addItem(text, data)
        index = self.findData(selected)
        if index >= 0:
            self.setCurrentIndex(index)
        if focused is not None:
            focus_index = self.findData(focused)
            if focus_index >= 0:
                self.buttons[focus_index].setFocus(Qt.OtherFocusReason)

    def _choose(self, index, generation):
        if (generation != self._generation or not self._selection_enabled or not self.isEnabled()
                or self.itemData(index) is None):
            return
        self.setCurrentIndex(index)
        # Clicking an already-selected button must not uncheck it.
        self.buttons[index].setChecked(True)

    def set_selection_enabled(self, enabled):
        self._selection_enabled = bool(enabled)
        for index, button in enumerate(self.buttons):
            button.setEnabled(enabled and self.itemData(index) is not None)

    def step_selection(self, direction):
        if not self._selection_enabled:
            return
        candidates = [i for i, button in enumerate(self.buttons) if button.isEnabled()]
        if not candidates:
            return
        old = candidates.index(self._index) if self._index in candidates else -1
        new = candidates[(old + direction) % len(candidates)]
        self.setCurrentIndex(new)
        self.buttons[new].setFocus(Qt.OtherFocusReason)

    def setFocus(self, reason=Qt.OtherFocusReason):
        candidates = [button for button in self.buttons if button.isEnabled()]
        if candidates:
            selected = self.buttons[self._index] if self._index >= 0 else None
            (selected if selected is not None and selected.isEnabled() else candidates[0]).setFocus(reason)
        else:
            super().setFocus(reason)

    def set_columns(self, columns):
        columns = 2 if columns == 2 else 1
        if columns != self._columns:
            self._columns = columns
            self._layout_buttons()

    def set_pixel_size(self, pixels):
        if self._font.pixelSize() == pixels:
            return
        self._font.setPixelSize(pixels)
        self._row_height = pixels + (14 if pixels < 16 else 24)
        for button in self.buttons:
            button.setFont(self._font)
            old_pixels = getattr(self, '_last_pixels', 16)
            old_padding = 3 if old_pixels < 16 else 7
            padding = 3 if pixels < 16 else 7
            button.setStyleSheet(button.styleSheet().replace(f'font-size:{old_pixels}px', f'font-size:{pixels}px').replace(f'padding:{old_padding}px 32px', f'padding:{padding}px 32px'))
            button.setFixedHeight(self._row_height)
        self._last_pixels = pixels
        self._layout_buttons()

    def _layout_buttons(self):
        visible = [(index, button) for index, button in enumerate(self.buttons)
                   if self.itemData(index) is not None]
        columns = self._columns
        for index, button in enumerate(self.buttons):
            if self.itemData(index) is None:
                button.hide()
        for position, (_index, button) in enumerate(visible):
            self.grid.addWidget(button, position // columns, position % columns)
            button.show()
        rows = (len(visible) + columns - 1) // columns
        self.grid.invalidate()
        self.grid.activate()
        self.setFixedHeight(rows * self._row_height + max(0, rows - 1) * self.grid.spacing())
        self.updateGeometry()
        parent = self.parentWidget()
        while parent is not None:
            if QWidget.layout(parent) is not None:
                QWidget.layout(parent).invalidate()
            parent = parent.parentWidget()


class NightWeaponDisclosure(QWidget):
    def __init__(self, weapon, description, rules, *, title_font, body_font, image_path,
                 prepare=None, expanded=False):
        super().__init__()
        self.setMinimumWidth(0)
        wrapped_policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        wrapped_policy.setHeightForWidth(True)
        self.setSizePolicy(wrapped_policy)
        self.setAccessibleName(weapon['name'])
        self.setAccessibleDescription(rules)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(12)
        icon = self.icon = QLabel()
        pix = self._pixmap = QPixmap(image_path)
        icon.setPixmap(pix.scaled(48, 48, Qt.KeepAspectRatio, Qt.FastTransformation))
        icon.setFixedSize(48, 48)
        icon.setAccessibleName(weapon['name'])
        row.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(4)
        self.toggle = QPushButton(weapon['name'] + ' +')
        self.toggle.setObjectName('actionWeaponName')
        self.toggle.setCheckable(True)
        font = QFont(title_font)
        font.setPixelSize(12)
        self.toggle.setFont(font)
        self.toggle.setMinimumWidth(0)
        self.toggle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.toggle.setAccessibleName('Weapon details: ' + weapon['name'])
        self.toggle.setToolTip('Show or hide weapon details')
        family = title_font.family().replace('"', '')
        self.toggle.setStyleSheet(f'QPushButton {{ font-family:"{family}"; font-size:12px; '
            'color:#eee; border:none; background:transparent; padding:3px 0; text-align:left; } '
            'QPushButton:hover, QPushButton:focus { color:white; background:#1a1a17; }')
        text.addWidget(self.toggle)
        self.description = QLabel(description)
        self.description.setObjectName('actionWeaponDescription')
        self.description.setTextFormat(Qt.PlainText)
        self.description.setWordWrap(True)
        self.description.setMinimumWidth(0)
        self.description.setSizePolicy(wrapped_policy)
        family = body_font.family().replace('"', '')
        self.description.setStyleSheet(f'font-family:"{family}"; font-size:16px; color:#aaa79f; background:transparent; border:none;')
        text.addWidget(self.description)
        row.addLayout(text, 1)
        layout.addLayout(row)
        self.details = QWidget()
        details_layout = QVBoxLayout(self.details)
        details_layout.setContentsMargins(10, 4, 0, 0)
        details_layout.setSpacing(8)
        self.rules = QLabel(rules)
        self.rules.setTextFormat(Qt.PlainText)
        self.rules.setWordWrap(True)
        self.rules.setMinimumWidth(0)
        self.rules.setSizePolicy(wrapped_policy)
        self.rules.setStyleSheet(f'font-family:"{family}"; font-size:15px; color:#bbb8ad; border:none; background:transparent;')
        details_layout.addWidget(self.rules)
        if prepare is not None:
            self.prepare_button = QPushButton('Write note')
            self.prepare_button.clicked.connect(prepare)
            self.prepare_button.setStyleSheet('QPushButton { color:#e2ded2; background:#191916; border:none; padding:9px; } QPushButton:hover { color:white; background:#292924; }')
            details_layout.addWidget(self.prepare_button)
        layout.addWidget(self.details)
        self.toggle.toggled.connect(self._show_details)
        self.toggle.setChecked(expanded)
        self._show_details(expanded)

    def set_pixel_size(self, pixels):
        previous = getattr(self, '_body_pixels', 16)
        if previous == pixels:
            return
        title = max(9, round(pixels * 0.7))
        old_title = getattr(self, '_title_pixels', 12)
        self._title_pixels = title
        self.toggle.setStyleSheet(self.toggle.styleSheet().replace(f'font-size:{old_title}px', f'font-size:{title}px'))
        font = QFont(self.toggle.font())
        font.setPixelSize(title)
        self.toggle.setFont(font)
        self.description.setStyleSheet(self.description.styleSheet().replace(f'font-size:{previous}px', f'font-size:{pixels}px'))
        self.rules.setStyleSheet(self.rules.styleSheet().replace(f'font-size:{previous - 1}px', f'font-size:{pixels - 1}px'))
        icon_size = round(pixels * 3)
        self.icon.setFixedSize(icon_size, icon_size)
        self.icon.setPixmap(self._pixmap.scaled(icon_size, icon_size, Qt.KeepAspectRatio, Qt.FastTransformation))
        self.layout().setContentsMargins(0, 4 if pixels < 16 else 8, 0, 4 if pixels < 16 else 8)
        self._body_pixels = pixels
        self.updateGeometry()

    def _show_details(self, expanded):
        self.details.setVisible(expanded)
        self.toggle.setText(self.accessibleName() + (' -' if expanded else ' +'))
        self.toggle.setAccessibleDescription('Expanded' if expanded else 'Collapsed')
        self.updateGeometry()
