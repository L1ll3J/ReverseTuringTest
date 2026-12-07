"""A local speech composer with an explicit audience and no default submission."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton
from item_ui import GameComboBox

MAX_ROOM_SPEECH = 400


class RoomSpeechPage(QWidget):
    submitted = pyqtSignal(str)

    def __init__(self, room, listeners, *, body_font, title_font, reply=False, recipients=()):
        super().__init__()
        self.setObjectName('roomSpeechPage')
        self.setStyleSheet('QWidget#roomSpeechPage { background:#090909; color:#eee; } '
            'QPlainTextEdit { background:#10100f; color:#eee; border:1px solid #42423c; padding:16px; selection-background-color:#485348; } '
            'QPlainTextEdit:focus { border-color:#a9b89d; } '
            'QPushButton { background:transparent; color:#ddd; border:none; padding:12px; } '
            'QPushButton:hover { color:white; background:#191919; } '
            'QPushButton:disabled { color:#666; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(18)
        family = body_font.family().replace('"', '')
        size = f'{body_font.pixelSize()}px' if body_font.pixelSize() > 0 else f'{body_font.pointSizeF():g}pt'
        body_style = f'font-family:"{family}"; font-size:{size};'
        audience = QLabel('Within earshot: ' + ', '.join(listeners))
        audience.setStyleSheet(body_style + "color:#bbb;")
        audience.setTextFormat(Qt.PlainText)
        audience.setWordWrap(True)
        audience.setFont(body_font)
        layout.addWidget(audience)
        recipient_row = QHBoxLayout()
        recipient_label = QLabel('To')
        recipient_label.setStyleSheet(body_style + 'color:#bbb;')
        self.recipient = GameComboBox()
        self.recipient.setAccessibleName('Address your words to')
        self.recipient.addItem('Everyone here', None)
        for body_id, label in recipients:
            self.recipient.addItem(label, body_id)
        self.recipient.setFont(body_font)
        self.recipient.setMinimumHeight(40)
        self.recipient.setStyleSheet(body_style +
            'color:#eee; background:#171914; border:1px solid #484e41; padding:6px 26px 6px 12px;')
        recipient_row.addWidget(recipient_label)
        recipient_row.addWidget(self.recipient, 1)
        recipient_row.addStretch()
        layout.addLayout(recipient_row)
        recipient_label.setVisible(len(recipients) > 1)
        self.recipient.setVisible(len(recipients) > 1)
        self.editor = QPlainTextEdit()
        self.editor.setFont(body_font)
        self.editor.setStyleSheet(body_style)
        self.editor.setPlaceholderText('What will you say?')
        self.editor.setAccessibleName('Words spoken to this room')
        self.editor.setMinimumHeight(120)
        layout.addWidget(self.editor, 1)
        self.counter = QLabel()
        self.counter.setFont(body_font)
        self._body_style = body_style
        layout.addWidget(self.counter)
        buttons = QHBoxLayout()
        self.send_button = QPushButton('Say')
        self.send_button.setFont(body_font)
        self.send_button.setMinimumHeight(48)
        self.send_button.setCursor(Qt.PointingHandCursor)
        self.send_button.setAutoDefault(False)
        buttons.addStretch()
        buttons.addWidget(self.send_button)
        self.send_button.setMinimumWidth(140)
        self.send_button.setStyleSheet('QPushButton { ' + body_style +
            'color:#dcebd2; background:#202b20; border:1px solid #52624b; padding:12px 24px; } '
            'QPushButton:hover { background:#2f3e2b; border-color:#a9b89d; } '
            'QPushButton:disabled { color:#697264; background:#141813; border-color:#30372d; }')
        layout.addLayout(buttons)
        self.editor.textChanged.connect(self._changed)
        self.send_button.clicked.connect(self._submit)
        self.setFocusProxy(self.editor)
        self._changed()

    def _changed(self):
        text = self.editor.toPlainText()
        count = len(text)
        self.counter.setText(f'{count}/{MAX_ROOM_SPEECH} characters')
        self.counter.setStyleSheet(self._body_style + ('color:#dd8c80;' if count > MAX_ROOM_SPEECH else 'color:#999;'))
        self.send_button.setEnabled(bool(text.strip()) and count <= MAX_ROOM_SPEECH)

    def _submit(self):
        text = self.editor.toPlainText()
        if text.strip() and len(text) <= MAX_ROOM_SPEECH:
            self.submitted.emit(text.strip())
