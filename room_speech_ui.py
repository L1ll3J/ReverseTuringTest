"""A local-room speech composer with explicit cost and no default submission."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton

MAX_ROOM_SPEECH = 400


class RoomSpeechPage(QWidget):
    submitted = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(self, room, listeners, *, body_font, title_font, reply=False):
        super().__init__()
        self.setObjectName('roomSpeechPage')
        self.setStyleSheet('QWidget#roomSpeechPage { background:#090909; color:#eee; } '
            'QPlainTextEdit { background:#111; color:#eee; border:1px solid #555; padding:12px; } '
            'QPushButton { background:transparent; color:#ddd; border:none; padding:12px; } '
            'QPushButton:hover { color:white; background:#191919; } '
            'QPushButton:disabled { color:#666; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)
        family = body_font.family().replace('"', '')
        size = f'{body_font.pixelSize()}px' if body_font.pixelSize() > 0 else f'{body_font.pointSizeF():g}pt'
        body_style = f'font-family:"{family}"; font-size:{size};'
        title_family = title_font.family().replace('"', '')
        title_size = f'{title_font.pixelSize()}px' if title_font.pixelSize() > 0 else f'{title_font.pointSizeF():g}pt'
        audience = QLabel('Within earshot: ' + ', '.join(listeners))
        audience.setStyleSheet(body_style + "color:#bbb;")
        audience.setTextFormat(Qt.PlainText)
        audience.setWordWrap(True)
        audience.setFont(body_font)
        layout.addWidget(audience)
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
        self.cancel_button = QPushButton('Cancel')
        self.send_button = QPushButton('Reply - 1 minute' if reply else 'Say this - 1 step / 1 minute')
        for button in (self.cancel_button, self.send_button):
            button.setFont(title_font)
            button.setStyleSheet(f'font-family:"{title_family}"; font-size:{title_size};')
            button.setMinimumHeight(48)
            button.setCursor(Qt.PointingHandCursor)
            button.setAutoDefault(False)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch()
        buttons.addWidget(self.send_button)
        layout.addLayout(buttons)
        self.editor.textChanged.connect(self._changed)
        self.cancel_button.clicked.connect(self.cancelled)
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
