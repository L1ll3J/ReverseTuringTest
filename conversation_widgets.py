"""Small QTextEdit-compatible input affordances for the conversation."""

from dataclasses import dataclass
from pathlib import Path

from PyQt5.QtCore import Qt, QRectF, QSize, QPoint, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPainter, QPixmap, QRegion, QBitmap, QRadialGradient, QPolygon
from PyQt5.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QTextEdit, QVBoxLayout, QWidget


class DialogueView(QTextEdit):
    speaker_chosen = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        cursor = Qt.PointingHandCursor if self.anchorAt(event.pos()).startswith("npc:") else Qt.IBeamCursor
        self.viewport().setCursor(cursor)

    def mouseReleaseEvent(self, event):
        anchor = self.anchorAt(event.pos())
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton and anchor.startswith("npc:") and not self.textCursor().hasSelection():
            self.speaker_chosen.emit(anchor[4:])


@dataclass(frozen=True)
class StageParticipant:
    """A visible body and its presentation, independent of the occupying mind."""

    body_id: str
    name: str
    photo: str | QPixmap | None = None

    def __post_init__(self):
        if not isinstance(self.body_id, str) or not self.body_id.strip():
            raise ValueError("A stage participant requires a body ID")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("A stage participant requires a name")
        if self.photo is not None and not isinstance(self.photo, (str, QPixmap)):
            raise TypeError("Stage artwork must be a file path or QPixmap")


def character_art_path(name):
    """Return provisional cast artwork for a known original character, if present."""
    if name not in {"Dave", "Hank", "Jerry", "Owen", "Debra"}:
        return None
    directory = Path(__file__).resolve().parent / "icons" / "characters"
    for version in ("v2", "v1"):
        path = directory / f"{name.lower()}-candidate-{version}.png"
        if path.is_file():
            return str(path)
    return None


def _unknown_body_art():
    """An anonymous physical silhouette, with no inferred identity or personality."""
    image = QPixmap(48, 104)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#242424"))
    painter.drawPolygon(QPolygon([QPoint(17, 5), QPoint(31, 5), QPoint(35, 12),
                                 QPoint(33, 27), QPoint(29, 31), QPoint(19, 31),
                                 QPoint(15, 24), QPoint(14, 13)]))
    painter.setBrush(QColor("#3d3d3d"))
    painter.drawPolygon(QPolygon([QPoint(17, 30), QPoint(31, 30), QPoint(40, 39),
                                 QPoint(44, 72), QPoint(38, 76), QPoint(34, 53),
                                 QPoint(33, 77), QPoint(30, 99), QPoint(23, 99),
                                 QPoint(22, 78), QPoint(19, 99), QPoint(12, 99),
                                 QPoint(13, 75), QPoint(13, 53), QPoint(9, 76),
                                 QPoint(3, 73), QPoint(8, 40)]))
    painter.setBrush(QColor("#65615c"))
    painter.drawRect(18, 12, 3, 12)
    painter.drawRect(18, 31, 3, 28)
    painter.drawRect(12, 42, 3, 17)
    painter.setBrush(QColor("#1a1a1a"))
    painter.drawRect(23, 37, 3, 39)
    painter.drawRect(10, 98, 11, 5)
    painter.drawRect(23, 98, 11, 5)
    painter.end()
    return image


class _StageBody(QAbstractButton):
    def __init__(self, participant, name_font, parent=None, *, status_font=None):
        super().__init__(parent)
        self.participant = participant
        self.active = False
        self.addressed = False
        self.ready_to_vote = False
        self.status_font = QFont(status_font or QFontDatabase.systemFont(QFontDatabase.GeneralFont))
        self.status_font.setPixelSize(12)
        self.setFont(name_font)
        self.setText(participant.name)
        self.setAccessibleName(f"Address {participant.name}")
        self.setToolTip(f"Address {participant.name}")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.photo = QPixmap(participant.photo) if participant.photo is not None else QPixmap()
        self.uses_fallback_art = self.photo.isNull()
        if self.uses_fallback_art:
            self.photo = _unknown_body_art()
        if not self.photo.isNull():
            # Trim transparent padding once, preserving the original source asset.
            mask = QBitmap.fromImage(self.photo.toImage().createAlphaMask())
            bounds = QRegion(mask).boundingRect()
            if not bounds.isEmpty():
                self.photo = self.photo.copy(bounds)

    def sizeHint(self):
        return QSize(110, 192)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
        status_height = self.fontMetrics().height() + 8
        name_height = self.fontMetrics().height() + 12
        art = QRectF(8, 6, max(0, self.width() - 16), max(0, self.height() - name_height - status_height - 12))
        if not self.photo.isNull() and art.width() > 0 and art.height() > 0:
            size = self.photo.size().scaled(art.size().toSize(), Qt.KeepAspectRatio)
            target = QRectF(art.center().x() - size.width() / 2, art.bottom() - size.height(), size.width(), size.height())
            painter.setOpacity(1.0 if self.active else .30)
            painter.drawPixmap(target.toRect(), self.photo)
            painter.setOpacity(1.0)
        painter.setFont(self.font())
        painter.setPen(QColor("#f0eee8") if self.active else QColor("#96938e"))
        name_rect = self.rect().adjusted(4, self.height() - name_height - status_height, -4, -status_height - 4)
        text = self.fontMetrics().elidedText(self.participant.name, Qt.ElideRight, name_rect.width())
        painter.drawText(name_rect, Qt.AlignHCenter | Qt.AlignVCenter, text)
        status_rect = self.rect().adjusted(4, self.height() - status_height, -4, -4)
        status = "Ready to vote" if self.ready_to_vote else ""
        painter.setFont(self.status_font)
        painter.setPen(QColor("#9ac5a0"))
        painter.drawText(status_rect, Qt.AlignHCenter | Qt.AlignVCenter, status)
        if self.active or self.addressed:
            painter.fillRect(self.width() // 2 - 12, name_rect.bottom(), 24, 2,
                             QColor("#d5d2c9") if self.active else QColor("#a6a6a6"))
        if self.addressed:
            painter.setPen(QColor("#b5b5b5"))
            painter.drawLine(self.width() // 2 - 4, name_rect.top() - 6,
                             self.width() // 2, name_rect.top() - 2)
            painter.drawLine(self.width() // 2, name_rect.top() - 2,
                             self.width() // 2 + 4, name_rect.top() - 6)
        if self.hasFocus():
            painter.fillRect(self.width() // 2 - 20, self.height() - 3, 40, 2, QColor("#f0eee8"))


class ConversationStage(QWidget):
    """Compact native Qt cast stage. The caller owns phase and speaker state.

    Supply artwork by body ID through StageParticipant. No character appearance
    or speaker identity is inferred from dialogue text or model responses.
    """

    speaker_chosen = pyqtSignal(str)

    def __init__(self, parent=None, *, name_font=None, body_font=None):
        super().__init__(parent)
        self.setObjectName("conversationStage")
        self.setAccessibleName("Conversation participants")
        self.setMinimumHeight(100)
        self.setMaximumHeight(240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.name_font = QFont(name_font or self.font())
        self.body_font = QFont(body_font or QFontDatabase.systemFont(QFontDatabase.GeneralFont))
        if name_font is None:
            self.name_font.setPixelSize(12)
        self._participants = ()
        self._buttons = {}
        self._active_speaker = None
        self._addressed_participant = None
        self._ready_body_ids = frozenset()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 0, 16, 0)
        outer.setSpacing(4)
        self._layout = QHBoxLayout()
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        outer.addLayout(self._layout, 1)
        self.exchange_notice = QLabel(self)
        self.exchange_notice.setAlignment(Qt.AlignCenter)
        self.exchange_notice.setTextFormat(Qt.PlainText)
        notice_font = QFont(body_font or QFontDatabase.systemFont(QFontDatabase.GeneralFont))
        notice_font.setPixelSize(14)
        self.exchange_notice.setFont(notice_font)
        self.exchange_notice.setStyleSheet(
            f'font-family:"{notice_font.family()}"; font-size:14px; color:#bbb; '
            'background:transparent; border:none; padding:2px;')
        self.exchange_notice.setWordWrap(True)
        self.exchange_notice.setFixedHeight(24)
        outer.addWidget(self.exchange_notice)

    @property
    def participants(self):
        return self._participants

    @property
    def active_speaker(self):
        return self._active_speaker

    def sizeHint(self):
        return QSize(1280, 192)

    def set_participants(self, participants):
        participants = tuple(participants)
        if any(not isinstance(p, StageParticipant) for p in participants):
            raise TypeError("ConversationStage requires StageParticipant values")
        if len({p.body_id for p in participants}) != len(participants):
            raise ValueError("Stage body IDs must be unique")
        # Validate the whole snapshot before replacing visible widgets.
        for button in self._buttons.values():
            self._layout.removeWidget(button)
            button.hide()
            button.deleteLater()
        self._buttons.clear()
        self._participants = participants
        for participant in participants:
            button = _StageBody(participant, self.name_font, self, status_font=self.body_font)
            button.clicked.connect(lambda checked=False, body_id=participant.body_id: self.speaker_chosen.emit(body_id))
            self._buttons[participant.body_id] = button
            self._layout.addWidget(button, 1)
        self.set_active_speaker(self._active_speaker)
        self.set_addressed_participant(self._addressed_participant)
        self.set_vote_readiness(self._ready_body_ids)

    def set_active_speaker(self, body_id):
        self._active_speaker = body_id if body_id in self._buttons else None
        for participant_id, button in self._buttons.items():
            button.active = participant_id == self._active_speaker
            button.update()
        self._refresh_exchange_notice()
        self.update()

    @property
    def addressed_participant(self):
        return self._addressed_participant

    def set_addressed_participant(self, body_id):
        self._addressed_participant = body_id if body_id in self._buttons else None
        for participant_id, button in self._buttons.items():
            button.addressed = participant_id == self._addressed_participant
            button.update()
        self._refresh_exchange_notice()

    def set_vote_readiness(self, body_ids):
        self._ready_body_ids = frozenset(body_ids)
        for participant_id, button in self._buttons.items():
            button.ready_to_vote = participant_id in self._ready_body_ids
            states = []
            if button.addressed:
                states.append("being addressed")
            if button.ready_to_vote:
                states.append("ready to vote")
            button.setAccessibleDescription(", ".join(states))
            button.update()

    def _refresh_exchange_notice(self):
        speaker = self._buttons.get(self._active_speaker)
        recipient = self._buttons.get(self._addressed_participant)
        text = (f"{speaker.participant.name} to {recipient.participant.name}"
                if speaker is not None and recipient is not None else "")
        self.exchange_notice.setText(text)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        active = self._buttons.get(self._active_speaker)
        if active is not None:
            centre = active.geometry().center()
            glow = QRadialGradient(centre.x(), self.height() * .37, self.height() * 1.05)
            glow.setColorAt(0, QColor(221, 216, 205, 25))
            glow.setColorAt(.65, QColor(221, 216, 205, 8))
            glow.setColorAt(1, QColor(221, 216, 205, 0))
            painter.fillRect(self.rect(), glow)


class RequiredReplyNotice(QLabel):
    """Player reply obligation, placed beside the composer's controls."""

    def __init__(self, parent=None, *, body_font=None):
        super().__init__(parent)
        font = QFont(body_font or QFontDatabase.systemFont(QFontDatabase.GeneralFont))
        font.setPixelSize(15)
        self.setFont(font)
        self.setTextFormat(Qt.PlainText)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setStyleSheet(
            f'font-family:"{font.family()}"; font-size:15px; color:#f0eee8; '
            'background:transparent; border:none; padding:4px;')
        self.hide()

    def set_required_reply(self, name):
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise ValueError("A required reply needs a current display name")
        self.setText(f"{name}, you have been addressed. Reply to continue." if name else "")
        self.setVisible(name is not None)
