"""Compact end-of-run presentation with a real, accessible five-star score."""

from PyQt5.QtCore import Qt, QSize
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


class ScoreStars(QWidget):
    _PIXELS = (
        "    #    ",
        "   ###   ",
        "   ###   ",
        "#########",
        " ####### ",
        "  #####  ",
        " ####### ",
        " ### ### ",
        " ##   ## ",
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.score = 0
        self.setFixedHeight(64)

    def sizeHint(self):
        return QSize(340, 64)

    def set_score(self, score):
        self.score = max(0, min(5, score))
        self.setAccessibleName(f"Final score: {self.score} out of 5 stars")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        pixel = max(1, min(5, self.width() // 68))
        step = pixel * 13
        start = (self.width() - (step * 4 + pixel * 9)) // 2
        top = (self.height() - pixel * 9) // 2
        for star in range(5):
            painter.setBrush(QColor("#e1c071" if star < self.score else "#303030"))
            painter.setPen(Qt.NoPen)
            for y, row in enumerate(self._PIXELS):
                for x, filled in enumerate(row):
                    if filled == "#":
                        painter.drawRect(start + star * step + x * pixel, top + y * pixel, pixel, pixel)


class RunResultPanel(QWidget):
    def __init__(self, title_font, body_font, parent=None):
        super().__init__(parent)
        self.setObjectName("runResult")
        self.setMaximumWidth(800)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 48, 30, 32)
        layout.setSpacing(20)
        layout.addStretch(2)
        self.heading = QLabel()
        self.heading.setAlignment(Qt.AlignCenter)
        font = QFont(title_font)
        font.setPixelSize(24)
        self.heading.setFont(font)
        self.heading.setStyleSheet(f'color: white; font-family:"{title_font.family()}"; font-size:24px;')
        layout.addWidget(self.heading)
        self.narrative = QLabel()
        self.narrative.setTextFormat(Qt.PlainText)
        self.narrative.setWordWrap(True)
        self.narrative.setAlignment(Qt.AlignCenter)
        self.narrative.setFont(body_font)
        self.narrative.setStyleSheet(
            f'color: #bfbfbf; font-family:"{body_font.family()}"; font-size:{body_font.pixelSize()}px;')
        layout.addWidget(self.narrative)
        layout.addSpacing(8)
        self.stars = ScoreStars()
        layout.addWidget(self.stars)
        self.score_label = QLabel()
        self.score_label.setAlignment(Qt.AlignCenter)
        score_font = QFont(title_font)
        score_font.setPixelSize(16)
        self.score_label.setFont(score_font)
        self.score_label.setStyleSheet(f'color: #e1c071; font-family:"{title_font.family()}"; font-size:16px;')
        layout.addWidget(self.score_label)
        layout.addStretch(1)
        self.play_again = QPushButton("Play Again")
        self.play_again.setObjectName("resultPlayAgain")
        self.play_again.setFont(title_font)
        self.play_again.setMinimumHeight(56)
        self.play_again.setCursor(Qt.PointingHandCursor)
        self.play_again.setStyleSheet(
            f'QPushButton {{ font-family:"{title_font.family()}"; font-size:12px; '
            'color: #ddd; background: transparent; border: none; padding: 16px 24px; } '
            'QPushButton:hover, QPushButton:focus { color: white; }')
        layout.addWidget(self.play_again, alignment=Qt.AlignCenter)
        layout.addStretch(1)

    def set_result(self, score, won, narrative):
        self.heading.setText("Flawless victory" if won and score == 5 else "Victory" if won else "Game over")
        self.narrative.setText(narrative.strip())
        self.stars.set_score(score)
        self.score_label.setText(f"{self.stars.score} / 5")
        self.setAccessibleName(f"{self.heading.text()}. Final score: {self.stars.score} out of 5")
