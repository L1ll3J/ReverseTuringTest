"""Read-only unlock presentation built from the game's canonical content metadata."""

from dataclasses import dataclass
from pathlib import Path
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QPixmap, QRadialGradient
from PyQt5.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from rarity import rarity_name
from content import UNLOCK_GOALS
from item_ui import RARITY_COLORS, ITEM_SCROLLBAR_STYLE


@dataclass(frozen=True)
class UnlockPresentation:
    content_id: str
    category: str
    name: str
    description: str
    image: str
    rarity: str | None = None
    unlock_goal: str = ""


def unlock_presentation(content_id, weapons, items):
    """Resolve only newly unlocked IDs supplied by the profile update."""
    if content_id in items:
        item = items[content_id]
        return UnlockPresentation(content_id, "Item", item.name, item.description,
                                  f"icons/items/{content_id}.png", item.rarity, UNLOCK_GOALS.get(content_id, ""))
    weapon = next(weapon for weapon in weapons if weapon["id"] == content_id)
    return UnlockPresentation(content_id, "Weapon", weapon["name"], weapon["desc"], weapon["image"],
                              unlock_goal=UNLOCK_GOALS.get(content_id, ""))


class _UnlockSprite(QWidget):
    def __init__(self, presentation, parent=None):
        super().__init__(parent)
        self.setObjectName("unlockSprite")
        self.setAccessibleName(presentation.name + " sprite")
        self.setFixedSize(200, 124)
        self.accent = QColor(RARITY_COLORS.get(presentation.rarity, "#e8e8e8"))
        root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        self.pixmap = QPixmap(str(root / presentation.image))
        if not self.pixmap.isNull():
            self.pixmap = self.pixmap.scaled(112, 112, Qt.KeepAspectRatio, Qt.FastTransformation)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)
        glow = QRadialGradient(self.width() / 2, self.height() / 2, 62)
        centre = QColor(self.accent)
        centre.setAlpha(65)
        glow.setColorAt(0, centre)
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        painter.fillRect(self.rect(), glow)
        painter.setPen(QPen(self.accent, 3))
        # Keep the sprite crisp while its celebration uses the catalogue's rarity colour.
        for x, y, arm in ((22, 32, 6), (174, 20, 5), (180, self.height() - 24, 7), (20, self.height() - 12, 4)):
            painter.drawLine(x - arm, y, x + arm, y)
            painter.drawLine(x, y - arm, x, y + arm)
        if not self.pixmap.isNull():
            painter.drawPixmap((self.width() - self.pixmap.width()) // 2,
                               (self.height() - self.pixmap.height()) // 2, self.pixmap)
        painter.end()


class UnlockPage(QWidget):
    """A host-owned celebration page, with no dialog, timer, or progression writes."""

    def __init__(self, presentation, on_continue, *, body_font=None, title_font=None, parent=None):
        super().__init__(parent)
        self.presentation = presentation
        self.setObjectName("unlockPage")
        self.setAccessibleName("New unlock: " + presentation.name)
        self.setAttribute(Qt.WA_StyledBackground, True)
        body = QFont(body_font or QFontDatabase.systemFont(QFontDatabase.GeneralFont))
        if body_font is None:
            body.setPixelSize(18)
        title = QFont(title_font or body)
        title.setPixelSize(16)
        self.setStyleSheet('''
            QWidget#unlockPage { background: #171717; color: white; }
            QWidget#unlockPage QLabel { color: #eeeeee; background: transparent; border: none; }
            QWidget#unlockPage QScrollArea { background: transparent; border: none; }
            QWidget#unlockContents { background: transparent; }
            QWidget#unlockPage QPushButton {
                color: white; background: #242424; border: 2px solid #bbbbbb;
                padding: 12px 20px; min-height: 24px;
            }
            QWidget#unlockPage QPushButton:hover { background: #383838; border-color: white; }
            QWidget#unlockPage QPushButton:focus { border: 3px solid white; background: #383838; }
            QWidget#unlockPage QPushButton:pressed { background: #505050; }
        ''')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 8, 20, 16)
        layout.setSpacing(16)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet(ITEM_SCROLLBAR_STYLE)
        self.scroll.setAccessibleName("Unlock details")
        contents = QWidget()
        contents.setObjectName("unlockContents")
        details = QVBoxLayout(contents)
        details.setContentsMargins(8, 8, 8, 8)
        details.setSpacing(6)

        def label(text, name, font, parent_layout=details):
            result = QLabel(text)
            result.setObjectName(name)
            result.setTextFormat(Qt.PlainText)
            result.setWordWrap(True)
            result.setAlignment(Qt.AlignCenter)
            result.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            # Explicit per-label rules preserve font roles under the game's global pixel rule.
            family = font.family().replace('\\', '\\\\').replace('"', '\\"')
            size = f"{font.pixelSize()}px" if font.pixelSize() > 0 else f"{font.pointSizeF():g}pt"
            result.setFont(font)
            result.setStyleSheet(f'font-family: "{family}"; font-size: {size};')
            result.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            parent_layout.addWidget(result)
            return result

        category = (rarity_name(presentation.rarity) + " " + presentation.category
                    if presentation.rarity is not None else presentation.category)
        label(category, "unlockCategory", body)
        self.sprite = _UnlockSprite(presentation)
        details.addWidget(self.sprite, 0, Qt.AlignHCenter)
        self.name_label = label(presentation.name, "unlockName", title)
        accent = RARITY_COLORS.get(presentation.rarity, "#eeeeee")
        self.setStyleSheet(self.styleSheet() +
            f'QWidget#unlockPage QLabel#unlockName {{ color: {accent}; }}')
        self.effect_label = label(presentation.description, "unlockEffect", body)
        self.challenge_label = None
        if presentation.unlock_goal:
            challenge = QFrame()
            challenge.setObjectName("unlockChallengePanel")
            challenge_layout = QVBoxLayout(challenge)
            challenge_layout.setContentsMargins(12, 6, 12, 6)
            challenge_layout.setSpacing(4)
            heading_font = QFont(body)
            heading_font.setPixelSize(14)
            heading_font.setBold(True)
            label("Challenge completed", "unlockChallengeHeading", heading_font, challenge_layout)
            self.challenge_label = label(presentation.unlock_goal, "unlockChallenge", body, challenge_layout)
            details.addWidget(challenge)
            self.setStyleSheet(self.styleSheet() +
                'QFrame#unlockChallengePanel { background:#222222; border:0; '
                f'border-left:3px solid {accent}; }}')
        availability = "Added to the item pool." if presentation.category == "Item" else "Available next run."
        confirmation = QFrame()
        confirmation.setObjectName("unlockAvailabilityPanel")
        confirmation_layout = QHBoxLayout(confirmation)
        confirmation_layout.setContentsMargins(8, 6, 8, 6)
        confirmation_layout.setSpacing(8)
        confirmation_layout.addStretch(1)
        check = QLabel("\u2713")
        check.setObjectName("unlockAvailabilityCheck")
        check.setFont(body)
        check.setTextFormat(Qt.PlainText)
        check.setFixedWidth(20)
        confirmation_layout.addWidget(check)
        status = label(availability, "unlockAvailability", body, confirmation_layout)
        status.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        status.setWordWrap(False)
        confirmation_layout.addStretch(1)
        details.addWidget(confirmation)
        self.setStyleSheet(self.styleSheet() +
            'QFrame#unlockAvailabilityPanel { background:#101010; border:0; border-top:1px solid #444444; }'
            'QWidget#unlockPage QLabel#unlockAvailabilityCheck { color:#91bc91; }')
        details.addStretch(1)
        self.scroll.setWidget(contents)
        layout.addWidget(self.scroll, 1)
        self.continue_button = QPushButton("Continue")
        self.continue_button.setObjectName("unlockContinue")
        self.continue_button.setAccessibleName("Continue after unlock")
        controls = QFont(title_font if title_font is not None else body)
        self.continue_button.setFont(controls)
        family = controls.family().replace('\\', '\\\\').replace('"', '\\"')
        size = f"{controls.pixelSize()}px" if controls.pixelSize() > 0 else f"{controls.pointSizeF():g}pt"
        self.continue_button.setStyleSheet(f'font-family: "{family}"; font-size: {size};')
        self.continue_button.setFocusPolicy(Qt.StrongFocus)
        self.continue_button.setDefault(True)
        self.continue_button.clicked.connect(on_continue)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFocusProxy(self.continue_button)
        layout.addWidget(self.continue_button)
