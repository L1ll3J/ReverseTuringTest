"""Typed, literal display records and reading-position aware message rendering.

The caller owns game semantics and supplies records on the GUI thread. An
existing QTextEdit subclass keeps its input and anchor handling unchanged.
"""

from dataclasses import dataclass
from time import monotonic
from typing import Callable, Iterable, Literal

from PyQt5.QtCore import QEvent, QPoint, QRectF, Qt, QSize, QTextBoundaryFinder, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextFormat
from PyQt5.QtWidgets import QHBoxLayout, QPushButton, QTextEdit, QVBoxLayout, QWidget


@dataclass(frozen=True)
class DisplayRecord:
    record_id: str
    kind: Literal["speech", "event", "section"]
    text: str
    speaker: str | None = None
    speaker_id: str | None = None
    round_number: int | None = None
    phase: str | None = None
    group_id: str | None = None
    recipient: str | None = None
    recipient_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.record_id, str) or not self.record_id:
            raise ValueError("Display records require a nonempty ID")
        if self.kind not in ("speech", "event", "section"):
            raise ValueError("Unsupported display record kind")
        if not isinstance(self.text, str):
            raise TypeError("Display text must be a string")
        for name in ("speaker", "speaker_id", "phase", "group_id", "recipient", "recipient_id"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value):
                raise ValueError(f"{name} must be nonempty text when supplied")
        if self.kind == "speech" and not self.speaker:
            raise ValueError("Speech records require a speaker")
        if self.round_number is not None and (type(self.round_number) is not int or self.round_number < 0):
            raise ValueError("A display round must be a nonnegative integer")


_EVENT_BLOCK = QTextFormat.UserProperty + 1


class _EventMarkers(QWidget):
    """Decorate native event blocks without changing document text or input."""

    def __init__(self, editor):
        # A viewport child would be translated by QTextEdit's content scrolling.
        super().__init__(editor)
        self.editor = editor
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setGeometry(editor.viewport().geometry())
        editor.viewport().installEventFilter(self)
        editor.verticalScrollBar().valueChanged.connect(self.update)
        editor.document().documentLayout().update.connect(lambda _rect: self.update())
        self.show()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self.setGeometry(watched.geometry())
        return super().eventFilter(watched, event)

    def paintEvent(self, event):
        painter = QPainter(self)
        block = self.editor.cursorForPosition(QPoint(0, 0)).block()
        document_layout = self.editor.document().documentLayout()
        while block.isValid():
            position = self.editor.cursorRect(QTextCursor(block))
            if position.top() > self.height():
                break
            if block.blockFormat().property(_EVENT_BLOCK):
                height = document_layout.blockBoundingRect(block).height()
                painter.fillRect(QRectF(position.left() - 12, position.top() - 2, 2, height + 4),
                                 QColor("#555555"))
            block = block.next()


class MessageLog(QWidget):
    """Wrap an existing editor without parsing its content or handling name clicks.

    Body and header text are inserted literally. ``name_format`` is a trusted
    formatter for speaker headers; it may provide an ``npc:`` anchor format.
    Existing editor content is retained until an explicit clear/set_records.
    """

    unread_changed = pyqtSignal(int)
    follow_tail_changed = pyqtSignal(bool)
    reveal_started = pyqtSignal(str)
    reveal_finished = pyqtSignal(str)

    def sizeHint(self):
        height = getattr(self, '_height_hint', None)
        return QSize(1280, super().sizeHint().height() if height is None else height)

    def set_height_hint(self, height):
        """Prefer a bounded reading height without raising the window minimum."""
        if height is not None and (type(height) is not int or height < 0):
            raise ValueError("A reading height must be a nonnegative integer or None")
        if getattr(self, '_height_hint', None) == height:
            return
        self._height_hint = height
        self.setMaximumHeight(16777215 if height is None else height)
        self.updateGeometry()

    def __init__(self, editor: QTextEdit, *, body_font=None, speaker_font=None,
                 name_format: Callable[[DisplayRecord], QTextCharFormat] | None = None,
                 parent=None):
        super().__init__(parent)
        if not isinstance(editor, QTextEdit):
            raise TypeError("MessageLog requires a QTextEdit-compatible editor")
        self.editor = editor
        self.body_font = QFont(body_font if body_font is not None else editor.document().defaultFont())
        self.speaker_font = QFont(speaker_font if speaker_font is not None else self.body_font)
        if speaker_font is None:
            self.speaker_font.setBold(True)
        self.name_format = name_format
        self._records = []
        self._event_grouping = False
        self._expanded_groups = set()
        self._expand_all_groups = False
        self._by_id = {}
        self._unread_count = 0
        self._rendering = False
        self._reveal_enabled = False
        self._revealing_id = None
        self._reveal_positions = ()
        self._reveal_extras = []
        self._reveal_visible = 0
        self._reveal_timer = QTimer(self)
        self._reveal_timer.setInterval(16)
        self._reveal_timer.timeout.connect(self._advance_reveal)
        bar = editor.verticalScrollBar()
        self._follow_tail = bar.maximum() - bar.value() <= 1

        editor.setReadOnly(True)
        editor.setAcceptRichText(False)
        editor.document().setDefaultFont(self.body_font)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(editor, 1)
        layout.setSpacing(4)
        editor.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        editor.verticalScrollBar().setStyleSheet('''
            QScrollBar:vertical { background:transparent; width:9px; margin:2px; }
            QScrollBar::handle:vertical { background:#4b4b4b; min-height:28px; border-radius:2px; }
            QScrollBar::handle:vertical:hover { background:#888; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
        ''')
        editor.document().setDocumentMargin(16)
        self._event_markers = _EventMarkers(editor)
        controls = QHBoxLayout()
        self.details_button = QPushButton("Show all details", self)
        self.details_button.setFont(self.body_font)
        self.details_button.setMinimumHeight(30)
        self.details_button.setAccessibleName("Show or hide grouped night observations")
        self.details_button.setStyleSheet(f'QPushButton {{ font-family:"{self.body_font.family()}"; font-size:14px; color:#aaa; background:transparent; border:0; }} '
                                         'QPushButton:hover { color:white; }')
        self.details_button.clicked.connect(self.toggle_all_details)
        self.details_button.hide()
        controls.addWidget(self.details_button)
        controls.addStretch()
        self.latest_button = QPushButton("Latest", self)
        self.latest_button.setFont(self.body_font)
        self.latest_button.setMinimumHeight(34)
        self.latest_button.setCursor(Qt.PointingHandCursor)
        self.latest_button.setStyleSheet(
            "QPushButton { color: #eeeae2; background: #242321; border: 1px solid #625f59;"
            " padding: 4px 14px; } QPushButton:hover { background: #363430; }"
            "QPushButton:focus { border-color: #eeeae2; }")
        self.latest_button.setAccessibleName("Jump to latest messages")
        self.latest_button.clicked.connect(self.jump_to_latest)
        self.latest_button.hide()
        controls.addWidget(self.latest_button)
        layout.addLayout(controls)
        bar = editor.verticalScrollBar()
        bar.valueChanged.connect(self._scroll_changed)
        bar.rangeChanged.connect(self._range_changed)
        editor.selectionChanged.connect(self._selection_changed)
        self._editor_viewport = editor.viewport()
        self._editor_viewport.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self._editor_viewport and event.type() == QEvent.MouseButtonRelease:
            if event.button() == Qt.LeftButton:
                anchor = self.editor.anchorAt(event.pos())
                if anchor.startswith('night-details:'):
                    key = anchor.removeprefix('night-details:')
                    if key in self._by_id:
                        if key in self._expanded_groups:
                            self._expanded_groups.remove(key)
                        else:
                            self._expanded_groups.add(key)
                        self._render_grouped_records()
                    return True
        return super().eventFilter(watched, event)

    def set_event_grouping(self, enabled):
        if type(enabled) is not bool:
            raise TypeError("Event grouping requires a boolean setting")
        if enabled == self._event_grouping:
            return
        self._event_grouping = enabled
        self.details_button.setVisible(False)
        self._expanded_groups.clear()
        self._expand_all_groups = False
        self.details_button.setText('Show all details')
        if self._records:
            self._render_grouped_records()

    def set_text_fonts(self, body_font, speaker_font):
        """Resize existing text while retaining selection and the reading anchor."""
        if self.body_font == body_font and self.speaker_font == speaker_font:
            return
        selection = self.editor.textCursor()
        anchor, position = selection.anchor(), selection.position()
        top = self.editor.cursorForPosition(QPoint(0, 0))
        top_position, top_y = top.position(), self.editor.cursorRect(top).top()
        follow = self._follow_tail
        self.body_font, self.speaker_font = QFont(body_font), QFont(speaker_font)
        self.editor.document().setDefaultFont(self.body_font)
        self.details_button.setFont(self.body_font)
        self.latest_button.setFont(self.body_font)
        pixels = min(14, max(10, self.body_font.pixelSize()))
        self.details_button.setStyleSheet(f'QPushButton {{ font-family:"{self.body_font.family()}"; font-size:{pixels}px; color:#aaa; background:transparent; border:0; }} QPushButton:hover {{ color:white; }}')
        if not self._records:
            return
        self._render_grouped_records()
        self._rendering = True
        try:
            selection = QTextCursor(self.editor.document())
            selection.setPosition(anchor)
            selection.setPosition(position, QTextCursor.KeepAnchor)
            self.editor.setTextCursor(selection)
            bar = self.editor.verticalScrollBar()
            top = QTextCursor(self.editor.document())
            top.setPosition(top_position)
            bar.setValue(bar.maximum() if follow else bar.value() + self.editor.cursorRect(top).top() - top_y)
        finally:
            self._rendering = False

    def toggle_all_details(self):
        self._expand_all_groups = not self._expand_all_groups
        self.details_button.setText('Hide details' if self._expand_all_groups else 'Show all details')
        self._render_grouped_records()

    def _render_grouped_records(self, *, animate_last=False):
        self.finish_reveal()
        body_range = None
        has_groups = False
        bar = self.editor.verticalScrollBar()
        old_value, follow = bar.value(), self._follow_tail
        self._rendering = True
        try:
            self.editor.clear()
            cursor = QTextCursor(self.editor.document())
            prepared = self._prepare(self._records, {})
            index = 0
            while index < len(prepared):
                record, header = prepared[index]
                end = index + 1
                if self._event_grouping and record.kind == 'event' and record.group_id is not None:
                    while (end < len(prepared) and prepared[end][0].kind == 'event'
                           and prepared[end][0].group_id == record.group_id):
                        end += 1
                if end - index > 1:
                    has_groups = True
                    expanded = self._expand_all_groups or record.record_id in self._expanded_groups
                    block = QTextBlockFormat()
                    block.setTopMargin(8)
                    block.setBottomMargin(4)
                    fmt = QTextCharFormat()
                    font = QFont(self.body_font)
                    font.setPixelSize(min(14, max(10, self.body_font.pixelSize())))
                    fmt.setFont(font)
                    fmt.setForeground(QColor('#aaaaaa'))
                    fmt.setAnchor(True)
                    fmt.setAnchorHref('night-details:' + record.record_id)
                    if not cursor.document().isEmpty():
                        cursor.insertBlock(block, fmt)
                    else:
                        cursor.setBlockFormat(block)
                    caption = 'Hide details' if expanded else 'Show details'
                    cursor.insertText(f'{end - index} observations - {caption}', fmt)
                    for item, style in prepared[index:end] if expanded else prepared[end-1:end]:
                        self._render_record(cursor, item, style)
                else:
                    body_range = self._render_record(cursor, record, header)
                index = end
            bar.setValue(bar.maximum() if follow else old_value)
        finally:
            self._rendering = False
        self.details_button.setVisible(self._event_grouping and has_groups)
        self._set_unread(0 if follow else self._unread_count)
        if (animate_last and self._reveal_enabled and follow and self._records
                and self._records[-1].kind == 'speech' and body_range is not None):
            self._start_reveal(self._records[-1], *body_range)

    @property
    def revealing_record_id(self):
        return self._revealing_id

    def set_reveal_enabled(self, enabled):
        """Animate committed live speech without delaying canonical records or text."""
        if type(enabled) is not bool:
            raise TypeError("Speech reveal requires a boolean setting")
        self._reveal_enabled = enabled
        if not enabled:
            self.finish_reveal()

    def _selection_changed(self):
        if self.editor.textCursor().hasSelection():
            self.finish_reveal()

    def _start_reveal(self, record, start, end):
        finder = QTextBoundaryFinder(QTextBoundaryFinder.Grapheme, record.text)
        boundaries = [start]
        while True:
            boundary = finder.toNextBoundary()
            if boundary < 0:
                break
            boundaries.append(start + boundary)
        if len(boundaries) <= 1:
            return
        self._revealing_id = record.record_id
        self._reveal_positions = tuple(boundaries)
        self._reveal_end = end
        self._reveal_visible = 0
        self._reveal_extras = self.editor.extraSelections()
        self._reveal_started_at = monotonic()
        self._reveal_duration = min(.9, max(.24, len(boundaries) / 550))
        self._paint_reveal()
        self._reveal_timer.start()
        self.reveal_started.emit(record.record_id)

    def _paint_reveal(self):
        position = self._reveal_positions[self._reveal_visible]
        hidden = QTextEdit.ExtraSelection()
        hidden.cursor = QTextCursor(self.editor.document())
        hidden.cursor.setPosition(position)
        hidden.cursor.setPosition(self._reveal_end, QTextCursor.KeepAnchor)
        hidden.format.setForeground(QColor(0, 0, 0, 0))
        self.editor.setExtraSelections([*self._reveal_extras, hidden])
        # Follow the revealed line without changing the user's actual cursor.
        if self._follow_tail:
            cursor = QTextCursor(self.editor.document())
            cursor.setPosition(position)
            rect = self.editor.cursorRect(cursor)
            bar = self.editor.verticalScrollBar()
            self._rendering = True
            try:
                if rect.top() < 0:
                    bar.setValue(bar.value() + rect.top())
                elif rect.bottom() > self.editor.viewport().height():
                    bar.setValue(bar.value() + rect.bottom() - self.editor.viewport().height())
            finally:
                self._rendering = False

    def _advance_reveal(self):
        if self._revealing_id is None:
            return
        count = len(self._reveal_positions) - 1
        progress = (monotonic() - self._reveal_started_at) / self._reveal_duration
        self._reveal_visible = min(count, max(1, int(progress * count)))
        if self._reveal_visible == count:
            self.finish_reveal()
        else:
            self._paint_reveal()

    def finish_reveal(self):
        """Immediately expose any pending speech; safe on append, selection or clear."""
        if self._revealing_id is None:
            return
        record_id, self._revealing_id = self._revealing_id, None
        self._reveal_timer.stop()
        self.editor.setExtraSelections(self._reveal_extras)
        self._reveal_extras = []
        self._reveal_positions = ()
        if self._follow_tail:
            self._rendering = True
            try:
                self.editor.verticalScrollBar().setValue(self.editor.verticalScrollBar().maximum())
            finally:
                self._rendering = False
        self.reveal_finished.emit(record_id)

    @property
    def records(self):
        return tuple(self._records)

    @property
    def unread_count(self):
        return self._unread_count

    @property
    def follows_tail(self):
        return self._follow_tail

    def _at_tail(self):
        bar = self.editor.verticalScrollBar()
        return bar.maximum() - bar.value() <= 1

    def _set_follow_tail(self, value):
        if self._follow_tail != value:
            self._follow_tail = value
            self.follow_tail_changed.emit(value)

    def _set_unread(self, count):
        changed = self._unread_count != count
        self._unread_count = count
        self.latest_button.setText(f"Latest - {count} new" if count else "Latest")
        self.latest_button.setVisible(count > 0)
        if changed:
            self.unread_changed.emit(count)

    def _scroll_changed(self, _value):
        if self._rendering:
            return
        if self._revealing_id is not None:
            # A deliberate scroll takes precedence over presentation animation.
            self._set_follow_tail(self._at_tail())
            self.finish_reveal()
        at_tail = self._at_tail()
        self._set_follow_tail(at_tail)
        if at_tail:
            self._set_unread(0)

    def _range_changed(self, _minimum, maximum):
        if not self._rendering and self._revealing_id is not None:
            self._paint_reveal()
            return
        if not self._rendering and self._follow_tail:
            self._rendering = True
            try:
                self.editor.verticalScrollBar().setValue(maximum)
            finally:
                self._rendering = False

    def _prepare(self, records, existing):
        pending = []
        known = dict(existing)
        for record in records:
            if not isinstance(record, DisplayRecord):
                raise TypeError("MessageLog accepts DisplayRecord values")
            previous = known.get(record.record_id)
            if previous is not None:
                if previous != record:
                    raise ValueError("A display ID cannot identify different records")
                continue
            header = QTextCharFormat()
            header.setFont(self.speaker_font)
            if record.speaker and self.name_format is not None:
                supplied = self.name_format(record)
                if not isinstance(supplied, QTextCharFormat):
                    raise TypeError("The name formatter must return QTextCharFormat")
                header.merge(supplied)
            header.setForeground(QColor(Qt.white))
            if record.speaker_id is None:
                header.setAnchor(False)
                header.setAnchorHref("")
                header.setAnchorNames([])
            pending.append((record, header))
            known[record.record_id] = record
        return pending

    def append_record(self, record: DisplayRecord):
        return bool(self.append_records((record,)))

    def append_records(self, records: Iterable[DisplayRecord]):
        pending = self._prepare(records, self._by_id)
        if not pending:
            return 0
        self._append_prepared(pending)
        return len(pending)

    def _append_prepared(self, pending, *, animate=True):
        if self._event_grouping and self._at_tail() and not self.editor.textCursor().hasSelection():
            for record, _ in pending:
                self._records.append(record)
                self._by_id[record.record_id] = record
            self._render_grouped_records(animate_last=animate and len(pending) == 1)
            return
        self.finish_reveal()
        vertical = self.editor.verticalScrollBar()
        horizontal = self.editor.horizontalScrollBar()
        follow = self._at_tail()
        old_vertical, old_horizontal = vertical.value(), horizontal.value()
        selection = self.editor.textCursor()
        anchor, position = selection.anchor(), selection.position()
        preserve_cursor = selection.hasSelection() or not follow
        self._rendering = True
        try:
            cursor = QTextCursor(self.editor.document())
            cursor.movePosition(QTextCursor.End)
            cursor.beginEditBlock()
            for record, header in pending:
                body_range = self._render_record(cursor, record, header)
                self._records.append(record)
                self._by_id[record.record_id] = record
            cursor.endEditBlock()
            self._set_follow_tail(follow)
            if preserve_cursor:
                restored = QTextCursor(self.editor.document())
                restored.setPosition(anchor)
                restored.setPosition(position, QTextCursor.KeepAnchor)
                self.editor.setTextCursor(restored)
            vertical.setValue(vertical.maximum() if follow else old_vertical)
            horizontal.setValue(old_horizontal)
        finally:
            self._rendering = False
        self._set_unread(0 if follow else self._unread_count + len(pending))
        if (animate and self._reveal_enabled and follow and not preserve_cursor
                and len(pending) == 1 and record.kind == "speech" and body_range is not None):
            self._start_reveal(record, *body_range)

    def _render_record(self, cursor, record, header):
        body = QTextCharFormat()
        body.setFont(self.body_font)
        body.setAnchor(False)
        body.setAnchorHref("")
        body.setAnchorNames([])
        block = QTextBlockFormat()
        block.setLineHeight(130, QTextBlockFormat.ProportionalHeight)
        block.setTopMargin(0)
        block.setBottomMargin(18)
        if record.kind == "event":
            block.setLeftMargin(20)
            block.setRightMargin(12)
            block.setTopMargin(8)
            block.setBackground(QColor("#101010"))
            block.setProperty(_EVENT_BLOCK, True)
            body.setForeground(QColor("#c5c5c5"))
        if not cursor.document().isEmpty():
            cursor.insertBlock(block, body)
        else:
            cursor.setBlockFormat(block)
            cursor.setCharFormat(body)
        if record.kind == "section":
            block.setTopMargin(14)
            block.setBottomMargin(8)
            cursor.setBlockFormat(block)
            cursor.insertText(record.text, header)
            return
        if record.speaker:
            heading = QTextBlockFormat()
            heading.setLineHeight(130, QTextBlockFormat.ProportionalHeight)
            heading.setTopMargin(16)
            heading.setBottomMargin(6)
            cursor.setBlockFormat(heading)
            cursor.insertText(record.speaker, header)
            if record.kind == "speech" and record.recipient:
                recipient_format = QTextCharFormat(body)
                recipient_format.setFontPointSize(10)
                recipient_format.setForeground(QColor("#b8b8b8"))
                cursor.insertText(f"  to {record.recipient}", recipient_format)
            cursor.insertBlock(block, body)
        start = cursor.position()
        cursor.insertText(record.text.replace("\n", "\u2028"), body)
        return start, cursor.position()

    def set_records(self, records: Iterable[DisplayRecord], *, follow_tail=True):
        pending = self._prepare(records, {})
        self.clear()
        self._append_prepared(pending, animate=False)
        if not follow_tail:
            self.editor.verticalScrollBar().setValue(self.editor.verticalScrollBar().minimum())
            self._set_follow_tail(self._at_tail())
            self._set_unread(0)

    def clear(self):
        self.finish_reveal()
        self._rendering = True
        try:
            self.editor.clear()
            self._records.clear()
            self._by_id.clear()
            self._expanded_groups.clear()
            self._expand_all_groups = False
            self.details_button.setText('Show all details')
            self.details_button.hide()
            self._set_follow_tail(True)
        finally:
            self._rendering = False
        self._set_unread(0)

    def jump_to_latest(self):
        self._set_follow_tail(True)
        if self._event_grouping:
            self._render_grouped_records()
        self._rendering = True
        try:
            bar = self.editor.verticalScrollBar()
            bar.setValue(bar.maximum())
        finally:
            self._rendering = False
        self._set_unread(0)
