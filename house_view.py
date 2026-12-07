"""Proportional cutaway presentation driven only by public room observations."""

from dataclasses import dataclass
from typing import Iterable

from house_routes import NODE_LABELS, canonical_route, route_edges

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion, QTransform
from PyQt5.QtWidgets import QAbstractButton, QLabel, QVBoxLayout, QWidget


ARTWORK_SIZE = (1122, 1402)
# Artwork coordinates trace the front entrance, central stair and exterior steps.
# These polylines illustrate the canonical tree; they do not define connectivity.
ROUTE_EDGE_POINTS = {
    ("outside", "entrance_hall"): ((520, 1220), (520, 1090)),
    ("outside", "cellar"): ((520, 1220), (720, 1220), (1050, 1195),
                            (1050, 1130), (1015, 1060), (930, 1095), (820, 1095)),
    ("entrance_hall", "basement"): ((520, 1090), (350, 1090)),
    ("entrance_hall", "upstairs_landing"): ((520, 1090), (520, 870)),
    ("upstairs_landing", "kitchen"): ((520, 870), (350, 870)),
    ("upstairs_landing", "library"): ((520, 870), (700, 870)),
    ("upstairs_landing", "attic_stairs"): ((520, 870), (465, 835), (465, 800), (575, 690)),
    ("attic_stairs", "attic"): ((575, 690), (575, 580)),
}
ROOM_LABELS = {
    "attic": "Attic", "kitchen": "Kitchen", "library": "Library",
    "basement": "Basement", "cellar": "Cellar",
}


@dataclass(frozen=True)
class RoomObservation:
    """A caller-supplied public projection, never an actual occupancy record.

    A known name does not imply that every occupant has been observed. A light
    is an independently observed fact and is never derived from name counts.
    """

    room_id: str
    available: bool = True
    known_names: tuple[str, ...] = ()
    unknown_remainder: bool = True
    observed_at: str | None = None
    light_on: bool | None = None
    occupied_unknown: bool = False
    crime_scene: bool = False

    def __post_init__(self):
        if type(self.crime_scene) is not bool:
            raise TypeError("Crime-scene status must be a boolean")
        if type(self.occupied_unknown) is not bool:
            raise TypeError("Anonymous occupancy must be a boolean")
        if self.room_id not in ROOM_LABELS:
            raise ValueError("Unknown cutaway room")
        if type(self.available) is not bool or type(self.unknown_remainder) is not bool:
            raise TypeError("Availability and unknown remainder must be booleans")
        if not isinstance(self.known_names, (tuple, list)):
            raise TypeError("Known names must be a sequence of observed names")
        names = tuple(self.known_names)
        if any(not isinstance(name, str) or not name.strip() for name in names):
            raise ValueError("Observed names must be nonempty text")
        if len(set(names)) != len(names):
            raise ValueError("Observed names must be distinct")
        if self.observed_at is not None and (not isinstance(self.observed_at, str) or not self.observed_at.strip()):
            raise ValueError("Observation time must be nonempty text when supplied")
        if self.light_on is not None and type(self.light_on) is not bool:
            raise TypeError("An observed light must be on, off, or unknown")
        object.__setattr__(self, "known_names", names)


def unknown_observations() -> tuple[RoomObservation, ...]:
    return tuple(RoomObservation(room_id) for room_id in ROOM_LABELS)


def room_paths() -> dict[str, QPainterPath]:
    """Map the actual 1122x1402 artwork interiors, leaving the hall untouched."""
    outlines = {
        "attic": ((112, 603), (116, 549), (267, 365), (398, 365), (530, 185),
                  (654, 365), (790, 365), (919, 548), (920, 603)),
        "kitchen": ((88, 645), (405, 645), (416, 665), (416, 904), (104, 904), (84, 883)),
        "library": ((626, 642), (895, 642), (916, 630), (1033, 648),
                    (1044, 685), (1039, 823), (1029, 887), (956, 914), (628, 907)),
        "basement": ((94, 951), (170, 938), (394, 938), (411, 958),
                     (411, 1139), (105, 1139), (92, 1121)),
    }
    result = {}
    for room_id, points in outlines.items():
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        path.closeSubpath()
        result[room_id] = path
    cellar = QPainterPath()
    cellar.moveTo(623, 1139)
    cellar.lineTo(623, 1010)
    cellar.cubicTo(635, 959, 690, 935, 771, 936)
    cellar.cubicTo(855, 937, 903, 955, 927, 1003)
    cellar.lineTo(927, 1139)
    cellar.closeSubpath()
    # The separate exterior door/stair is the same semantic Cellar control.
    cellar.addPolygon(QPolygonF([QPointF(x, y) for x, y in (
        (969, 958), (1040, 981), (1098, 1060), (1098, 1168), (977, 1168), (963, 1134)
    )]))
    cellar.closeSubpath()
    cellar.setFillRule(Qt.WindingFill)
    result["cellar"] = cellar
    lawn = QPainterPath()
    lawn.addPolygon(QPolygonF([QPointF(x, y) for x, y in (
        (115, 1215), (425, 1190), (610, 1215), (850, 1205), (1040, 1235),
        (1040, 1385), (110, 1385)
    )]))
    lawn.closeSubpath()
    result["outside"] = lawn
    return result


def observation_text(observation: RoomObservation, *, current=False) -> str:
    lines = []
    if observation.observed_at is not None:
        lines.append("Seen at " + observation.observed_at)
    if observation.occupied_unknown:
        lines.append("Someone was here; identity unknown.")
    elif observation.known_names:
        lines.append(", ".join(observation.known_names))
    elif observation.unknown_remainder:
        lines.append("Occupants unknown.")
    else:
        lines.append("No one was observed.")
    if observation.unknown_remainder and observation.known_names:
        lines.append("Others may be present.")
    if observation is not None and observation.light_on is not None:
        lines.append("Light observed " + ("on." if observation.light_on else "off."))
    if observation.crime_scene:
        lines.append("Crime scene: closed tonight.")
    elif current:
        lines.append("You are here.")
    elif not observation.available:
        lines.append("Unavailable.")
    return "\n".join(lines)


def _font_style(font: QFont) -> str:
    family = font.family().replace("\\", "\\\\").replace('"', '\\"')
    size = f"{font.pixelSize()}px" if font.pixelSize() > 0 else f"{font.pointSizeF():g}pt"
    return f'font-family:"{family}"; font-size:{size};'


class RoomButton(QAbstractButton):
    """A real accessible button whose native hit area follows the room shape."""

    def __init__(self, room_id: str, owner):
        super().__init__(owner)
        self.room_id = room_id
        self.owner = owner
        self.local_path = QPainterPath()
        self.hovered = False
        self.setText(NODE_LABELS[room_id])
        self.setAccessibleName(NODE_LABELS[room_id])
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAutoRepeat(False)
        self.clicked.connect(lambda _checked=False: owner._selected(room_id))

    def set_path(self, path: QPainterPath):
        bounds = path.boundingRect().toAlignedRect()
        self.setGeometry(bounds)
        self.local_path = QTransform.fromTranslate(-bounds.x(), -bounds.y()).map(path)
        region = QRegion()
        for polygon in self.local_path.toSubpathPolygons():
            region = region.united(QRegion(polygon.toPolygon(), Qt.WindingFill))
        self.setMask(region)
        self.update()

    def hitButton(self, point):
        return self.local_path.contains(QPointF(point))

    def enterEvent(self, event):
        self.hovered = True
        self.owner._show_observation(self.room_id)
        self.owner._refresh_route_preview()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        self.owner._refresh_route_preview()
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self.owner._show_observation(self.room_id)
        self.owner._refresh_route_preview()
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.owner._refresh_route_preview()
        self.update()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.modifiers() in (Qt.NoModifier, Qt.KeypadModifier):
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                if self.hasFocus() and self.isEnabled() and not event.isAutoRepeat():
                    self.click()
                event.accept()
                return
            if event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
                self.owner._move_focus(self.room_id, event.key())
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() in (Qt.NoModifier, Qt.KeypadModifier):
            event.accept()
            return
        super().keyReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        observation = self.owner.observations.get(self.room_id)
        if observation is not None and observation.light_on is not None:
            p.fillPath(self.local_path, QColor(255, 255, 255, 15) if observation.light_on else QColor(0, 0, 0, 28))
        active = self.isEnabled() and (self.hovered or self.hasFocus() or self.owner.selected_room == self.room_id)
        if active:
            p.fillPath(self.local_path, QColor(255, 255, 255, 32 if self.hasFocus() else 22))
        elif not self.isEnabled():
            p.fillPath(self.local_path, QColor(0, 0, 0, 45))
        if observation is not None and observation.crime_scene:
            for angle in (-12, 14):
                p.save()
                p.setClipPath(self.local_path)
                bounds = self.local_path.boundingRect()
                p.translate(bounds.center())
                p.rotate(angle)
                width = bounds.width() * 1.3
                height = max(10., min(22., bounds.height() * .12))
                p.fillRect(QRectF(-width / 2, -height / 2, width, height), QColor('#bba96e'))
                for offset in range(-int(width), int(width), 20):
                    stripe = QPolygonF([QPointF(offset, -height / 2), QPointF(offset + 7, -height / 2),
                                        QPointF(offset + height + 7, height / 2), QPointF(offset + height, height / 2)])
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor('#242219'))
                    p.drawPolygon(stripe)
                p.restore()
            # Draw one upright, measured legend after both bands, so their words never overlap.
            bounds = self.local_path.toSubpathPolygons()[0].boundingRect()
            font = QFont(self.owner.info_body.font())
            font.setPixelSize(max(9, min(18, int(bounds.width() / 15))))
            font.setBold(True)
            metrics = QFontMetricsF(font)
            while metrics.horizontalAdvance('CRIME SCENE') + 16 > bounds.width() - 8 and font.pixelSize() > 7:
                font.setPixelSize(font.pixelSize() - 1)
                metrics = QFontMetricsF(font)
            width = metrics.horizontalAdvance('CRIME SCENE') + 16
            height = metrics.height() + 6
            label = QRectF(bounds.center().x() - width / 2, bounds.center().y() - height / 2, width, height)
            p.save()
            p.setClipPath(self.local_path)
            p.fillRect(label, QColor('#bba96e'))
            p.setFont(font)
            p.setPen(QColor('#161510'))
            p.drawText(label, Qt.AlignCenter, 'CRIME SCENE')
            p.restore()


class HouseView(QWidget):
    """Pure presentation. Room selection emits an ID and applies no game action."""

    room_selected = pyqtSignal(str)

    def __init__(self, artwork, *, body_font=None, heading_font=None, parent=None, external_info=False):
        super().__init__(parent)
        self.external_info = external_info
        self.artwork = QPixmap(artwork) if isinstance(artwork, QPixmap) else QPixmap(str(artwork))
        if self.artwork.isNull() or (self.artwork.width(), self.artwork.height()) != ARTWORK_SIZE:
            raise ValueError("House artwork must be the readable 1122x1402 cutaway used by this hit map")
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 300)
        self.setAccessibleName("House rooms")
        self.paths = room_paths()
        self.observations = {record.room_id: record for record in unknown_observations()}
        self.selected_room = None
        self.info_room = None
        self.current_location = None
        self.route_preview = ()
        self.compact_information = False
        self.image_rect = QRectF()
        self.image_transform = QTransform()
        self.buttons = {room_id: RoomButton(room_id, self) for room_id in ROOM_LABELS}
        self.outside_button = RoomButton("outside", self)
        self.navigation_buttons = {**self.buttons, "outside": self.outside_button}
        ordered = tuple(self.navigation_buttons.values())
        for first, second in zip(ordered, ordered[1:]):
            QWidget.setTabOrder(first, second)
        self.info_panel = QWidget(self)
        self.info_panel.setObjectName("roomObservation")
        self.info_panel.setStyleSheet("#roomObservation { background:#000; border-left:1px solid #777; }")
        layout = QVBoxLayout(self.info_panel)
        layout.setContentsMargins(10, 6, 6, 6)
        layout.setSpacing(8)
        self.info_title = QLabel("ROOMS")
        self.info_title.setTextFormat(Qt.PlainText)
        self.info_body = QLabel("Point at a room\nor use Tab and the arrows.")
        self.info_body.setTextFormat(Qt.PlainText)
        self.info_body.setWordWrap(True)
        body_font = QFont(body_font if body_font is not None else self.font())
        heading_font = QFont(heading_font if heading_font is not None else body_font)
        self.info_title.setFont(heading_font)
        self.info_body.setFont(body_font)
        self.info_title.setStyleSheet(_font_style(heading_font) + "color:#eee; background:#000;")
        self.info_body.setStyleSheet(_font_style(body_font) + "color:#bcbcbc; background:#000;")
        layout.addWidget(self.info_title)
        layout.addWidget(self.info_body)
        self.route_caption = QLabel()
        self.route_caption.setTextFormat(Qt.PlainText)
        self.route_caption.setWordWrap(True)
        self.route_caption.setFont(body_font)
        self.route_caption.setStyleSheet(_font_style(body_font) + "color:#ddd; background:#000;")
        self.route_caption.hide()
        layout.addWidget(self.route_caption)
        self.set_observations(unknown_observations())

    def set_observations(self, records: Iterable[RoomObservation]):
        records = tuple(records)
        if any(not isinstance(record, RoomObservation) for record in records):
            raise TypeError("HouseView accepts public RoomObservation records only")
        if len(records) != len(ROOM_LABELS) or {record.room_id for record in records} != set(ROOM_LABELS):
            raise ValueError("Supply one public observation for each of the five rooms")
        self.observations = {record.room_id: record for record in records}
        for room_id, button in self.buttons.items():
            record = self.observations[room_id]
            button.setEnabled(record.available)
            button.setCursor(Qt.PointingHandCursor if record.available else Qt.ArrowCursor)
            button.setAccessibleDescription(observation_text(record, current=room_id == self.current_location))
            button.update()
        if self.info_room is not None:
            self._show_observation(self.info_room)
        self._refresh_route_preview()
        self._layout_scene()

    def reset_observations(self, records):
        """Discard the previous night's selection and detail before projecting."""
        self.selected_room = None
        self.info_room = None
        for button in self.navigation_buttons.values():
            button.hovered = False
            button.clearFocus()
        self.route_preview = ()
        self.route_caption.clear()
        self.route_caption.hide()
        self.info_title.setText("ROOMS")
        self.info_body.setText("Point at a room\nor use Tab and the arrows.")
        self.set_observations(records)

    def set_current_location(self, node_id: str | None):
        """Accept only a caller-supplied public location, without applying a move."""
        if node_id is not None and node_id not in NODE_LABELS:
            raise ValueError("Unknown house location")
        self.current_location = node_id
        if self.info_room is not None:
            self._show_observation(self.info_room)
        for room_id, button in self.buttons.items():
            button.setAccessibleDescription(observation_text(self.observations[room_id], current=room_id == node_id))
        self._refresh_route_preview()

    def _refresh_route_preview(self):
        # Inspection stays available while movement activation is gated.
        hovered = next((room for room, button in self.navigation_buttons.items()
                        if button.hovered), None)
        focused = next((room for room, button in self.navigation_buttons.items()
                        if button.hasFocus() and button.isEnabled()), None)
        target = hovered or focused
        if target is not None and target != self.info_room:
            self._show_observation(target)
        self.route_preview = (canonical_route(self.current_location, target)
                              if target and self.current_location is not None else ())
        if self.route_preview:
            caption = "You are here." if len(self.route_preview) == 1 else (
                "Route: " + " > ".join(NODE_LABELS[node] for node in self.route_preview))
            self.route_caption.setText(caption)
            self.route_caption.show()
        else:
            self.route_caption.clear()
            self.route_caption.hide()
        self._update_navigation_descriptions()
        self._place_info()
        self.update()

    def set_compact_information(self, compact):
        """Keep inspection readable when its external panel cannot fit."""
        self.compact_information = bool(compact)
        self._update_navigation_descriptions()

    def _update_navigation_descriptions(self):
        for room_id, button in self.navigation_buttons.items():
            text = ("The lawn outside the house." if room_id == 'outside' else
                    observation_text(self.observations[room_id], current=room_id == self.current_location))
            route = canonical_route(self.current_location, room_id) if self.current_location is not None else ()
            if route:
                caption = ("You are here." if len(route) == 1 else
                           "Route: " + " > ".join(NODE_LABELS[node] for node in route))
                if caption not in text:
                    text += '\n' + caption
            button.setAccessibleDescription(text)
            button.setToolTip(text if self.compact_information else '')

    def hideEvent(self, event):
        for button in self.navigation_buttons.values():
            button.hovered = False
            button.clearFocus()
        self._refresh_route_preview()
        super().hideEvent(event)

    def _show_observation(self, room_id):
        self.info_room = room_id
        self.info_title.setText(NODE_LABELS[room_id].upper())
        self.info_body.setText("The lawn outside the house." if room_id == "outside"
                               else observation_text(self.observations[room_id], current=room_id == self.current_location))
        self._place_info()

    def _place_info(self):
        if self.external_info:
            return
        side_width = int(self.image_rect.left()) - 24
        width = min(238, max(146, side_width))
        self.info_panel.setFixedWidth(width)
        layout = self.info_panel.layout()
        layout.invalidate()
        height = layout.totalHeightForWidth(width)
        self.info_panel.resize(width, height if height >= 0 else layout.sizeHint().height())
        layout.activate()
        x = max(12, int(self.image_rect.left()) - width - 24)
        y = max(12, int(self.image_rect.top() + self.image_rect.height() * 0.38))
        if side_width < 146:
            y = max(12, self.height() - self.info_panel.height() - 12)
        y = min(y, max(0, self.height() - self.info_panel.height() - 8))
        self.info_panel.move(x, y)
        self.info_panel.raise_()

    def _layout_scene(self):
        bounds = self.contentsRect().adjusted(8, 8, -8, -8)
        scale = min(max(1, bounds.width()) / ARTWORK_SIZE[0], max(1, bounds.height()) / ARTWORK_SIZE[1])
        width, height = ARTWORK_SIZE[0] * scale, ARTWORK_SIZE[1] * scale
        self.image_rect = QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)
        self.image_transform = QTransform.fromTranslate(self.image_rect.x(), self.image_rect.y())
        self.image_transform.scale(scale, scale)
        for room_id, path in self.paths.items():
            self.navigation_buttons[room_id].set_path(self.image_transform.map(path))
        self._place_info()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_scene()

    def room_at(self, widget_point):
        inverse, invertible = self.image_transform.inverted()
        if not invertible:
            return None
        image_point = inverse.map(QPointF(widget_point))
        return next((room_id for room_id, path in self.paths.items() if path.contains(image_point)), None)

    def _selected(self, room_id):
        if not self.navigation_buttons[room_id].isEnabled():
            return
        self.selected_room = room_id
        self._show_observation(room_id)
        for button in self.navigation_buttons.values():
            button.update()
        self.room_selected.emit(room_id)

    def _move_focus(self, room_id, key):
        vector = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0),
                  Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}[key]
        origin = self.paths[room_id].boundingRect().center()
        choices = []
        for other_id, path in self.paths.items():
            if other_id == room_id or not self.navigation_buttons[other_id].isEnabled():
                continue
            delta = path.boundingRect().center() - origin
            forward = delta.x() * vector[0] + delta.y() * vector[1]
            sideways = abs(delta.x() * vector[1] - delta.y() * vector[0])
            if forward > 1 and sideways <= forward:
                choices.append((2 * sideways + forward, tuple(self.paths).index(other_id), other_id))
        if choices:
            self.navigation_buttons[min(choices)[2]].setFocus(Qt.OtherFocusReason)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawPixmap(self.image_rect, self.artwork, QRectF(self.artwork.rect()))
        if len(self.route_preview) > 1:
            path = QPainterPath()
            for edge in route_edges(self.route_preview):
                points = ROUTE_EDGE_POINTS.get(edge)
                if points is None:
                    points = tuple(reversed(ROUTE_EDGE_POINTS[edge[::-1]]))
                path.moveTo(self.image_transform.map(QPointF(*points[0])))
                for point in points[1:]:
                    path.lineTo(self.image_transform.map(QPointF(*point)))
            # A dark underlay keeps the restrained monochrome route legible on stone.
            p.setPen(QPen(QColor(0, 0, 0, 170), 5, Qt.SolidLine, Qt.SquareCap))
            p.drawPath(path)
            p.setPen(QPen(QColor(255, 255, 255, 115), 2, Qt.SolidLine, Qt.SquareCap))
            p.drawPath(path)
