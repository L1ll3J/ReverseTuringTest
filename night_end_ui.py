"""A small, game-themed confirmation for leaving usable night actions."""
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton


class EndNightConfirmationPage(QWidget):
    confirmed = pyqtSignal()
    cancelled = pyqtSignal()

    def __init__(self, steps, *, body_font, title_font):
        super().__init__()
        self.setObjectName('endNightConfirmation')
        self.setStyleSheet('QWidget#endNightConfirmation { background:#090909; color:#eee; } '
            'QPushButton { background:transparent; color:#ddd; border:1px solid #333; padding:12px; } '
            'QPushButton:hover { color:white; background:#1a1a1a; border-color:#666; } '
            'QPushButton#confirmEndNight { color:#d5bd86; border-color:#65563a; } '
            'QPushButton#confirmEndNight:hover { background:#241e13; border-color:#b69a60; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(20)
        text = (f'{steps} step remains.' if steps == 1 else f'{steps} steps remain.') if steps else 'An attack is still available.'
        self.remaining_label = QLabel(text)
        self.remaining_label.setTextFormat(Qt.PlainText)
        self.remaining_label.setWordWrap(True)
        self.remaining_label.setFont(body_font)
        family = body_font.family().replace('"', '')
        self.remaining_label.setStyleSheet(f'font-family:"{family}"; font-size:18px; color:#eee;')
        layout.addWidget(self.remaining_label)
        self.question_label = QLabel('End the night now?')
        self.question_label.setFont(body_font)
        self.question_label.setStyleSheet(f'font-family:"{family}"; font-size:16px; color:#aaa;')
        layout.addWidget(self.question_label)
        buttons = QHBoxLayout()
        self.cancel_button = QPushButton('Keep playing')
        self.confirm_button = QPushButton('End night')
        self.confirm_button.setObjectName('confirmEndNight')
        title_family = title_font.family().replace('"', '')
        for button in (self.cancel_button, self.confirm_button):
            button.setFont(title_font)
            button.setStyleSheet(f'font-family:"{title_family}"; font-size:12px;')
            button.setAutoDefault(False)
            button.setDefault(False)
            button.setMinimumHeight(44)
            button.setCursor(Qt.PointingHandCursor)
        buttons.addWidget(self.cancel_button, 1)
        buttons.addWidget(self.confirm_button, 1)
        layout.addLayout(buttons)
        self.cancel_button.clicked.connect(self.cancelled)
        self.confirm_button.clicked.connect(self.confirmed)
        self.setFocusProxy(self.cancel_button)
