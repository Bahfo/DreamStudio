"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Grouped search-results list for the Find/Replace popup: one row per file (type icon, name, folder,
match count) followed by one row per occurrence (line, column and the matching line text, elided
around the match), with an inline replacement preview.
"""

import os
import re
from typing import Optional

from PyQt6.QtCore import QModelIndex, QRect, QSize, Qt, pyqtProperty
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from assets.fonts.font_strapper import Fonts
from editor.utils.find_replace.search_engine import Occurrence, expand_replacement
from editor.widgets.QDreamTabEditor import file_type_icon

ROLE_PATH = Qt.ItemDataRole.UserRole
ROLE_LINE = Qt.ItemDataRole.UserRole + 1
ROLE_KIND = Qt.ItemDataRole.UserRole + 2
ROLE_KEY = Qt.ItemDataRole.UserRole + 3
ROLE_OCCURRENCE = Qt.ItemDataRole.UserRole + 4
ROLE_COUNT = Qt.ItemDataRole.UserRole + 5
ROLE_COLUMN = Qt.ItemDataRole.UserRole + 6

KIND_FILE = "file"
KIND_OCCURRENCE = "occurrence"
KIND_MESSAGE = "message"

ELLIPSIS = "..."
TAB_WIDTH = 4


def display_line(occurrence: Occurrence) -> tuple[str, int, int]:
    """Return the occurrence line prepared for display, with the match bounds inside it.

    Leading indentation is dropped (unless the match lies inside it) and tabs become spaces.

    Args:
        occurrence: The match.

    Returns:
        ``(text, match_start, match_length)``.
    """
    text = occurrence.snippet
    start = occurrence.start
    length = occurrence.length
    stripped = len(text) - len(text.lstrip())
    if stripped <= start:
        text = text[stripped:]
        start -= stripped
    before = text[:start].count("\t")
    inside = text[start : start + length].count("\t")
    pad = TAB_WIDTH - 1
    return (
        text.replace("\t", " " * TAB_WIDTH),
        start + before * pad,
        length + inside * pad,
    )


def fit_left(text: str, width: int, metrics: QFontMetrics) -> str:
    """Return the tail of *text* that fits *width*, prefixed with ``...`` when cut.

    Args:
        text: Text before the match.
        width: Available pixels.
        metrics: Font metrics of the drawing font.

    Returns:
        The fitted text.
    """
    if metrics.horizontalAdvance(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi) // 2
        if metrics.horizontalAdvance(ELLIPSIS + text[mid:]) <= width:
            hi = mid
        else:
            lo = mid + 1
    return ELLIPSIS + text[lo:] if lo < len(text) else ELLIPSIS


def fit_right(text: str, width: int, metrics: QFontMetrics) -> str:
    """Return the head of *text* that fits *width*, followed by ``...`` when cut.

    Args:
        text: Text after the match.
        width: Available pixels.
        metrics: Font metrics of the drawing font.

    Returns:
        The fitted text (possibly empty).
    """
    if metrics.horizontalAdvance(text) <= width:
        return text
    if metrics.horizontalAdvance(ELLIPSIS) > width:
        return ""
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if metrics.horizontalAdvance(text[:mid] + ELLIPSIS) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + ELLIPSIS


class SearchResultsList(QListWidget):
    """List of grouped search results with a custom-painted row per file and per occurrence.

    Plain item text stays meaningful (``name`` for files, ``name:line:col - text`` for
    occurrences) so the list can be inspected and tested without the delegate.

    Attributes:
        root: Project root used to show file folders relative to it.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("resultsList")
        self.root = ""
        self._preview: Optional[str] = None
        self._pattern: Optional[re.Pattern] = None
        self._is_regex = False
        self._files: dict[str, QListWidgetItem] = {}

        self._file_color = QColor("#DFDFDF")
        self._text_color = QColor("#A9B7C6")
        self._dim_color = QColor("#808080")
        self._match_bg = QColor("#214283")
        self._match_color = QColor("#FFFFFF")
        self._removed_color = QColor("#C75450")
        self._added_color = QColor("#629755")
        self._badge_bg = QColor("#4C5052")
        self._badge_color = QColor("#BBBBBB")
        self._select_bg = QColor("#2F65CA")
        self._select_color = QColor("#FFFFFF")
        self._hover_bg = QColor("#333537")

        self.setUniformItemSizes(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setMouseTracking(True)
        self.setItemDelegate(SearchResultDelegate(self))
        self.itemClicked.connect(self._on_item_clicked)

    # ------------------------------------------------------------------
    # Theme properties
    # ------------------------------------------------------------------

    def _colour_property(name: str):  # noqa: N805 - class-body helper
        """Build a QColor pyqtProperty backed by ``self._<name>``."""
        attr = f"_{name}"

        def getter(self) -> QColor:
            return getattr(self, attr)

        def setter(self, colour: QColor) -> None:
            setattr(self, attr, QColor(colour))
            self.viewport().update()

        return pyqtProperty(QColor, getter, setter)

    file_color = _colour_property("file_color")
    text_color = _colour_property("text_color")
    dim_color = _colour_property("dim_color")
    match_bg = _colour_property("match_bg")
    match_color = _colour_property("match_color")
    removed_color = _colour_property("removed_color")
    added_color = _colour_property("added_color")
    badge_bg = _colour_property("badge_bg")
    badge_color = _colour_property("badge_color")
    select_bg = _colour_property("select_bg")
    select_color = _colour_property("select_color")
    hover_bg = _colour_property("hover_bg")
    del _colour_property

    # ------------------------------------------------------------------
    # Content
    # ------------------------------------------------------------------

    @property
    def preview_replacement(self) -> Optional[str]:
        """Return the replacement previewed inline, or ``None`` when no preview is shown."""
        return self._preview

    def set_preview(
        self, replacement: Optional[str], pattern: Optional[re.Pattern], is_regex: bool
    ) -> None:
        """Show (or, with ``None``, hide) the inline replacement preview.

        Args:
            replacement: Replacement field text, or ``None`` to hide the preview.
            pattern: Compiled search pattern used to expand regex group references.
            is_regex: Regular-expression mode.
        """
        self._preview = replacement
        self._pattern = pattern
        self._is_regex = is_regex
        self.viewport().update()

    def preview_text(self, occurrence: Occurrence) -> str:
        """Return the text that would replace *occurrence*.

        Args:
            occurrence: The match being previewed.

        Returns:
            The expanded replacement (raw replacement text outside regex mode).
        """
        replacement = self._preview or ""
        if self._pattern is None or not self._is_regex:
            return replacement
        match = self._pattern.match(occurrence.snippet, occurrence.start)
        if match is None or match.end() == match.start():
            return replacement
        return expand_replacement(match, replacement, True)

    def clear_results(self) -> None:
        """Remove every row."""
        self._files.clear()
        self.clear()

    def add_message(self, text: str) -> QListWidgetItem:
        """Append an informational row.

        Args:
            text: Message text.

        Returns:
            The created item.
        """
        item = QListWidgetItem(text)
        item.setData(ROLE_KIND, KIND_MESSAGE)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.addItem(item)
        return item

    def remove_messages(self) -> None:
        """Drop every informational row (used when the first match arrives)."""
        for row in reversed(range(self.count())):
            if self.item(row).data(ROLE_KIND) == KIND_MESSAGE:
                self.takeItem(row)

    def add_file(
        self, key: str, display_path: str, occurrences: list[Occurrence]
    ) -> None:
        """Append one file row and a row per occurrence.

        Args:
            key: Target identity (normalised path or ``untitled:<id>``).
            display_path: File path or tab title.
            occurrences: Matches inside the file, in document order.
        """
        if not occurrences:
            return
        name = os.path.basename(display_path) or display_path
        header = QListWidgetItem(name)
        header.setData(ROLE_KIND, KIND_FILE)
        header.setData(ROLE_PATH, display_path)
        header.setData(ROLE_KEY, key)
        header.setData(ROLE_LINE, occurrences[0].line)
        header.setData(ROLE_COLUMN, occurrences[0].column)
        header.setData(ROLE_COUNT, len(occurrences))
        header.setToolTip(display_path)
        self.addItem(header)
        self._files[key] = header
        for occurrence in occurrences:
            text = occurrence.snippet.strip()
            item = QListWidgetItem(
                f"{name}:{occurrence.line}:{occurrence.column} - {text}"
            )
            item.setData(ROLE_KIND, KIND_OCCURRENCE)
            item.setData(ROLE_PATH, display_path)
            item.setData(ROLE_KEY, key)
            item.setData(ROLE_LINE, occurrence.line)
            item.setData(ROLE_COLUMN, occurrence.column)
            item.setData(ROLE_OCCURRENCE, occurrence)
            self.addItem(item)

    def occurrence_count(self) -> int:
        """Return the number of occurrence rows."""
        return sum(
            1
            for row in range(self.count())
            if self.item(row).data(ROLE_KIND) == KIND_OCCURRENCE
        )

    def file_count(self) -> int:
        """Return the number of file rows."""
        return len(self._files)

    def relative_folder(self, display_path: str) -> str:
        """Return the folder of *display_path* relative to :attr:`root` when it lies inside.

        Args:
            display_path: File path or tab title.

        Returns:
            The folder text shown next to the file name.
        """
        folder = os.path.dirname(display_path)
        if not folder:
            return ""
        if self.root:
            try:
                rel = os.path.relpath(folder, self.root)
            except ValueError:
                return folder
            if not rel.startswith(".."):
                return "" if rel == "." else rel.replace(os.sep, "/")
        return folder

    def is_collapsed(self, header: QListWidgetItem) -> bool:
        """Return ``True`` when the occurrences of *header* are hidden.

        Args:
            header: A file row.

        Returns:
            The collapsed state.
        """
        row = self.row(header) + 1
        return row < self.count() and self.item(row).isHidden()

    def toggle_file(self, header: QListWidgetItem) -> None:
        """Collapse or expand the occurrence rows below a file row.

        Args:
            header: A file row.
        """
        hide = not self.is_collapsed(header)
        row = self.row(header) + 1
        while row < self.count() and self.item(row).data(ROLE_KIND) == KIND_OCCURRENCE:
            self.item(row).setHidden(hide)
            row += 1
        self.viewport().update()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        """Toggle a file group when its arrow is clicked."""
        if item.data(ROLE_KIND) != KIND_FILE:
            return
        rect = self.visualItemRect(item)
        pos = self.viewport().mapFromGlobal(self.cursor().pos())
        if pos.x() - rect.left() <= SearchResultDelegate.ARROW_SLOT:
            self.toggle_file(item)

    def content_height(self, max_rows: int = 16) -> int:
        """Return the height that shows up to *max_rows* visible rows.

        Args:
            max_rows: Row cap before the list scrolls.

        Returns:
            Pixel height including the frame.
        """
        height = 0
        shown = 0
        for row in range(self.count()):
            if self.item(row).isHidden():
                continue
            height += self.sizeHintForRow(row)
            shown += 1
            if shown >= max_rows:
                break
        return height + self.frameWidth() * 2 + 4


class SearchResultDelegate(QStyledItemDelegate):
    """Paints file, occurrence and message rows of a :class:`SearchResultsList`."""

    FILE_HEIGHT = 26
    OCCURRENCE_HEIGHT = 22
    MESSAGE_HEIGHT = 24
    ARROW_SLOT = 16
    ICON_SIZE = 16
    OCCURRENCE_INDENT = 34
    PAD = 6

    def __init__(self, view: SearchResultsList) -> None:
        super().__init__(view)
        self._view = view
        self._code_font: Optional[QFont] = None

    def _mono(self, base: QFont) -> QFont:
        """Return the fixed-width font used for line text, sized like *base*."""
        if self._code_font is None:
            font = Fonts.monospace(
                size=max(8, base.pointSize() if base.pointSize() > 0 else 10)
            )
            if base.pixelSize() > 0:
                font.setPixelSize(base.pixelSize())
            self._code_font = font
        return self._code_font

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        """Return the row height for the row kind.

        Args:
            option: Style option.
            index: Model index.

        Returns:
            The row size.
        """
        kind = index.data(ROLE_KIND)
        height = {
            KIND_FILE: self.FILE_HEIGHT,
            KIND_OCCURRENCE: self.OCCURRENCE_HEIGHT,
        }.get(kind, self.MESSAGE_HEIGHT)
        return QSize(option.rect.width(), height)

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Paint one row.

        Args:
            painter: Active painter.
            option: Style option carrying the row rect and state.
            index: Model index.
        """
        view = self._view
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            painter.fillRect(option.rect, view.select_bg)
        elif hovered and index.data(ROLE_KIND) != KIND_MESSAGE:
            painter.fillRect(option.rect, view.hover_bg)

        kind = index.data(ROLE_KIND)
        if kind == KIND_FILE:
            self._paint_file(painter, option, index, selected)
        elif kind == KIND_OCCURRENCE:
            self._paint_occurrence(painter, option, index, selected)
        else:
            painter.setPen(view.dim_color)
            painter.drawText(
                option.rect.adjusted(self.PAD + 2, 0, -self.PAD, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                index.data(Qt.ItemDataRole.DisplayRole) or "",
            )
        painter.restore()

    def _paint_file(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
        selected: bool,
    ) -> None:
        """Paint a file row: arrow, type icon, name, folder and match-count badge."""
        view = self._view
        rect = option.rect
        item = view.item(index.row())
        collapsed = item is not None and view.is_collapsed(item)
        base_font = QFont(option.font)

        painter.setPen(view.select_color if selected else view.dim_color)
        painter.drawText(
            QRect(rect.left() + 2, rect.top(), self.ARROW_SLOT, rect.height()),
            int(Qt.AlignmentFlag.AlignCenter),
            "▸" if collapsed else "▾",
        )

        x = rect.left() + self.ARROW_SLOT + 2
        path = index.data(ROLE_PATH) or ""
        icon = file_type_icon(path)
        if not icon.isNull():
            top = rect.top() + (rect.height() - self.ICON_SIZE) // 2
            icon.paint(painter, QRect(x, top, self.ICON_SIZE, self.ICON_SIZE))
        x += self.ICON_SIZE + self.PAD

        count = str(index.data(ROLE_COUNT) or 0)
        badge_font = QFont(base_font)
        badge_font.setPointSizeF(max(6.0, base_font.pointSizeF() - 1))
        badge_metrics = QFontMetrics(badge_font)
        badge_w = badge_metrics.horizontalAdvance(count) + 12
        badge = QRect(
            rect.right() - badge_w - self.PAD,
            rect.top() + 5,
            badge_w,
            rect.height() - 10,
        )

        name_font = QFont(base_font)
        name_font.setBold(True)
        name = index.data(Qt.ItemDataRole.DisplayRole) or ""
        name_metrics = QFontMetrics(name_font)
        available = badge.left() - self.PAD - x
        name = name_metrics.elidedText(
            name, Qt.TextElideMode.ElideRight, max(0, available)
        )
        painter.setFont(name_font)
        painter.setPen(view.select_color if selected else view.file_color)
        painter.drawText(
            QRect(x, rect.top(), available, rect.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            name,
        )
        x += name_metrics.horizontalAdvance(name) + self.PAD + 2

        folder = view.relative_folder(path)
        if folder and badge.left() - self.PAD - x > 20:
            painter.setFont(base_font)
            metrics = QFontMetrics(base_font)
            folder = metrics.elidedText(
                folder, Qt.TextElideMode.ElideMiddle, badge.left() - self.PAD - x
            )
            painter.setPen(view.select_color if selected else view.dim_color)
            painter.drawText(
                QRect(x, rect.top(), badge.left() - self.PAD - x, rect.height()),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                folder,
            )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(view.badge_bg)
        painter.drawRoundedRect(badge, badge.height() / 2, badge.height() / 2)
        painter.setFont(badge_font)
        painter.setPen(view.badge_color)
        painter.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), count)

    def _paint_occurrence(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
        selected: bool,
    ) -> None:
        """Paint an occurrence row: ``Ln x, Col y`` then the line text around the match."""
        view = self._view
        occurrence: Optional[Occurrence] = index.data(ROLE_OCCURRENCE)
        if occurrence is None:
            return
        rect = option.rect
        base_font = QFont(option.font)
        base_metrics = QFontMetrics(base_font)

        x = rect.left() + self.OCCURRENCE_INDENT
        location = f"Ln {occurrence.line}, Col {occurrence.column}"
        location_w = max(
            base_metrics.horizontalAdvance("Ln 0000, Col 000"),
            base_metrics.horizontalAdvance(location),
        )
        painter.setFont(base_font)
        painter.setPen(view.select_color if selected else view.dim_color)
        painter.drawText(
            QRect(x, rect.top(), location_w, rect.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            location,
        )
        x += location_w + self.PAD * 2

        font = self._mono(base_font)
        metrics = QFontMetrics(font)
        text, start, length = display_line(occurrence)
        before = text[:start]
        matched = text[start : start + length]
        after = text[start + length :]
        preview = view.preview_replacement is not None
        added = view.preview_text(occurrence) if preview else ""

        width = rect.right() - self.PAD - x
        matched_w = metrics.horizontalAdvance(matched)
        added_w = metrics.horizontalAdvance(added) + (2 if added else 0)
        if matched_w + added_w > width:
            matched = fit_right(matched, max(0, width - added_w), metrics)
            matched_w = metrics.horizontalAdvance(matched)
            if matched_w + added_w > width:
                added = fit_right(added, max(0, width - matched_w), metrics)
                added_w = metrics.horizontalAdvance(added)
        rest = max(0, width - matched_w - added_w)
        full = metrics.horizontalAdvance(before) + metrics.horizontalAdvance(after)
        if full > rest:
            left_budget = min(
                metrics.horizontalAdvance(before),
                max(rest // 4, rest - metrics.horizontalAdvance(after)),
            )
            before = fit_left(before, left_budget, metrics)
            after = fit_right(after, rest - metrics.horizontalAdvance(before), metrics)

        painter.setFont(font)
        text_color = view.select_color if selected else view.text_color
        baseline_rect = QRect(x, rect.top(), width, rect.height())
        flags = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        painter.setPen(text_color)
        painter.drawText(baseline_rect, flags, before)
        x += metrics.horizontalAdvance(before)

        match_rect = QRect(x, rect.top() + 3, matched_w, rect.height() - 6)
        if preview:
            struck = QFont(font)
            struck.setStrikeOut(True)
            removed_bg = QColor(view.removed_color)
            removed_bg.setAlpha(60)
            painter.fillRect(match_rect, removed_bg)
            painter.setFont(struck)
            painter.setPen(view.removed_color if not selected else view.select_color)
            painter.drawText(
                QRect(x, rect.top(), matched_w, rect.height()), flags, matched
            )
            x += matched_w
            if added:
                added_bg = QColor(view.added_color)
                added_bg.setAlpha(60)
                painter.fillRect(
                    QRect(x + 1, rect.top() + 3, added_w, rect.height() - 6), added_bg
                )
                painter.setFont(font)
                painter.setPen(view.added_color if not selected else view.select_color)
                painter.drawText(
                    QRect(x + 1, rect.top(), added_w, rect.height()), flags, added
                )
                x += added_w
        else:
            if not selected:
                painter.fillRect(match_rect, view.match_bg)
            painter.setPen(view.match_color if not selected else view.select_color)
            painter.drawText(
                QRect(x, rect.top(), matched_w, rect.height()), flags, matched
            )
            x += matched_w

        painter.setFont(font)
        painter.setPen(text_color)
        painter.drawText(
            QRect(x, rect.top(), rect.right() - self.PAD - x, rect.height()),
            flags,
            after,
        )

    def helpEvent(self, event, view, option, index) -> bool:  # noqa: N802 - Qt override
        """Show the full line (and the replacement) as the tooltip of an occurrence row."""
        occurrence: Optional[Occurrence] = index.data(ROLE_OCCURRENCE)
        if occurrence is not None:
            from PyQt6.QtWidgets import QToolTip

            tip = occurrence.snippet.strip()
            if self._view.preview_replacement is not None:
                tip += f"\n→ {self._view.preview_text(occurrence)!r}"
            QToolTip.showText(event.globalPos(), tip, view)
            return True
        return super().helpEvent(event, view, option, index)
