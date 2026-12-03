"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Keyboard shortcuts reference tab (Help > View Shortcuts): every
shortcut of the catalogue grouped by category in searchable columns,
styled by the active IDE theme.
"""

from __future__ import annotations

from typing import Optional
from editor import *

from editor.utils.shortcuts.registry import (
    BINDING_BUILTIN,
    ShortcutEntry,
    ShortcutRegistry,
    get_shortcut_registry,
)

COLUMN_COMMAND = 0
COLUMN_KEYS = 1
COLUMN_WHERE = 2
COLUMN_WHEN = 3
COLUMN_TITLES = ("Command", "Keybinding", "Where", "When")

KEY_TOKENS_ROLE = Qt.ItemDataRole.UserRole + 1
SHORTCUT_ID_ROLE = Qt.ItemDataRole.UserRole + 2
SEARCH_TEXT_ROLE = Qt.ItemDataRole.UserRole + 3

_MODIFIER_NAMES = (
    (Qt.KeyboardModifier.ControlModifier, "Ctrl"),
    (Qt.KeyboardModifier.ShiftModifier, "Shift"),
    (Qt.KeyboardModifier.AltModifier, "Alt"),
    (Qt.KeyboardModifier.MetaModifier, "Meta"),
)

_KEY_DISPLAY_NAMES = {
    "Return": "Enter",
    "Ins": "Insert",
    "Del": "Delete",
    "PgUp": "Page Up",
    "PgDown": "Page Down",
}


def _key_name(combination: QKeyCombination) -> str:
    """Return the display name of the non-modifier key of *combination*.

    Args:
        combination: One chord of a key sequence.

    Returns:
        The key label, e.g. ``K``, ``F12`` or ``Enter``.
    """
    text = QKeySequence(combination.key()).toString(
        QKeySequence.SequenceFormat.NativeText
    )
    return _KEY_DISPLAY_NAMES.get(text, text)


def key_tokens(entry: ShortcutEntry) -> list[list[list[str]]]:
    """Split the keys of *entry* into alternatives, chords and individual key caps.

    Args:
        entry: The shortcut entry.

    Returns:
        ``[alternative][chord][key cap]`` labels; duplicate alternatives are dropped.
    """
    alternatives: list[list[list[str]]] = []
    for sequence in entry.sequences():
        chords: list[list[str]] = []
        for index in range(sequence.count()):
            combination = sequence[index]
            modifiers = combination.keyboardModifiers()
            caps = [name for flag, name in _MODIFIER_NAMES if modifiers & flag]
            caps.append(_key_name(combination))
            chords.append(caps)
        if chords not in alternatives:
            alternatives.append(chords)
    return alternatives


def _matches_key_query(query: str, tokens: list[list[list[str]]]) -> bool:
    """Return ``True`` when one chord of *tokens* matches a ``+``-joined key query.

    Args:
        query: Lower-case query such as ``ctrl+shift+p`` or ``ctrl+shift``.
        tokens: Output of :func:`key_tokens`.

    Returns:
        Whether any chord matches.
    """
    modifier_names = {name.lower() for _, name in _MODIFIER_NAMES}
    parts = [part for part in query.split("+") if part]
    if query.endswith("++"):
        parts.append("+")
    query_mods = {part for part in parts if part in modifier_names}
    query_keys = [part for part in parts if part not in modifier_names]
    if len(query_keys) > 1:
        return False
    for chords in tokens:
        for chord in chords:
            mods = {cap.lower() for cap in chord[:-1]}
            key = chord[-1].lower()
            if query_keys:
                if mods == query_mods and key == query_keys[0]:
                    return True
            elif query_mods <= mods:
                return True
    return False


def key_text(tokens: list[list[list[str]]]) -> str:
    """Render key tokens as plain text, e.g. ``Ctrl+K Ctrl+S or F1``.

    Args:
        tokens: Output of :func:`key_tokens`.

    Returns:
        Plain-text rendering used for search, copy and accessibility.
    """
    return " or ".join(
        " ".join("+".join(chord) for chord in chords) for chords in tokens
    )


class KeyCapDelegate(QStyledItemDelegate):
    """Paints the keybinding column as key caps in the colours of the active theme."""

    _CAP_PADDING_X = 6
    _CAP_PADDING_Y = 2
    _CAP_SPACING = 3
    _CHORD_SPACING = 8
    _CELL_PADDING_X = 6

    def _cap_font(self, option: QStyleOptionViewItem) -> QFont:
        """Return the key-cap font derived from the view font.

        Args:
            option: Style option of the cell.

        Returns:
            A slightly smaller font so the caps fit the row height.
        """
        font = QFont(option.font)
        size = font.pointSizeF()
        if size > 0:
            font.setPointSizeF(max(7.0, size * 0.92))
        elif font.pixelSize() > 0:
            font.setPixelSize(max(9, round(font.pixelSize() * 0.92)))
        return font

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        """Return the cell size needed for the key caps.

        Args:
            option: Style option of the cell.
            index: Model index of the cell.

        Returns:
            The preferred cell size.
        """
        base = super().sizeHint(option, index)
        tokens = index.data(KEY_TOKENS_ROLE)
        if not tokens:
            return base
        metrics = QFontMetrics(self._cap_font(option))
        width = self._tokens_width(tokens, metrics, option.fontMetrics)
        height = metrics.height() + 2 * self._CAP_PADDING_Y + 8
        return QSize(max(base.width(), width), max(base.height(), height))

    def _tokens_width(
        self, tokens, cap_metrics: QFontMetrics, text_metrics: QFontMetrics
    ) -> int:
        """Return the total painted width of *tokens*.

        Args:
            tokens: Key tokens of one entry.
            cap_metrics: Metrics of the key-cap font.
            text_metrics: Metrics of the view font for separators.

        Returns:
            Width in pixels including cell padding.
        """
        width = 2 * self._CELL_PADDING_X
        for alt_index, chords in enumerate(tokens):
            if alt_index:
                width += text_metrics.horizontalAdvance(" or ") + 2 * self._CAP_SPACING
            for chord_index, caps in enumerate(chords):
                if chord_index:
                    width += self._CHORD_SPACING
                for cap_index, cap in enumerate(caps):
                    if cap_index:
                        width += (
                            text_metrics.horizontalAdvance("+") + 2 * self._CAP_SPACING
                        )
                    width += (
                        cap_metrics.horizontalAdvance(cap) + 2 * self._CAP_PADDING_X
                    )
        return width

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Paint the row background and the key caps of one keybinding cell.

        Args:
            painter: Active painter.
            option: Style option of the cell.
            index: Model index of the cell.
        """
        tokens = index.data(KEY_TOKENS_ROLE)
        if not tokens:
            super().paint(painter, option, index)
            return

        view_option = QStyleOptionViewItem(option)
        self.initStyleOption(view_option, index)
        view_option.text = ""
        style = view_option.widget.style() if view_option.widget is not None else None
        if style is not None:
            style.drawControl(
                QStyle.ControlElement.CE_ItemViewItem,
                view_option,
                painter,
                view_option.widget,
            )

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        text_color = option.palette.color(
            option.palette.ColorRole.HighlightedText
            if selected
            else option.palette.ColorRole.Text
        )
        base_color = option.palette.color(option.palette.ColorRole.Base)
        cap_fill = self._blend(base_color, text_color, 0.10)
        cap_border = self._blend(base_color, text_color, 0.32)
        separator_color = self._blend(base_color, text_color, 0.55)

        cap_font = self._cap_font(option)
        cap_metrics = QFontMetrics(cap_font)
        text_metrics = option.fontMetrics
        cap_height = cap_metrics.height() + 2 * self._CAP_PADDING_Y
        top = option.rect.top() + (option.rect.height() - cap_height) / 2
        x = float(option.rect.left() + self._CELL_PADDING_X)
        right = option.rect.right() - self._CELL_PADDING_X

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipRect(option.rect)
        for alt_index, chords in enumerate(tokens):
            if alt_index:
                x = self._draw_separator(
                    painter, " or ", x, option, text_metrics, separator_color
                )
            for chord_index, caps in enumerate(chords):
                if chord_index:
                    x += self._CHORD_SPACING
                for cap_index, cap in enumerate(caps):
                    if cap_index:
                        x = self._draw_separator(
                            painter, "+", x, option, text_metrics, separator_color
                        )
                    width = cap_metrics.horizontalAdvance(cap) + 2 * self._CAP_PADDING_X
                    if x >= right:
                        break
                    rect = QRectF(x, top, width, cap_height)
                    painter.setPen(QPen(cap_border, 1.0))
                    painter.setBrush(cap_fill)
                    painter.drawRoundedRect(
                        rect.adjusted(0.5, 0.5, -0.5, -0.5), 3.0, 3.0
                    )
                    painter.setPen(text_color)
                    painter.setFont(cap_font)
                    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), cap)
                    x += width
        painter.restore()

    def _draw_separator(
        self,
        painter: QPainter,
        text: str,
        x: float,
        option: QStyleOptionViewItem,
        metrics: QFontMetrics,
        color: QColor,
    ) -> float:
        """Draw a ``+`` or ``or`` separator and return the next x position.

        Args:
            painter: Active painter.
            text: Separator text.
            x: Current x position.
            option: Style option of the cell.
            metrics: Metrics of the view font.
            color: Separator colour.

        Returns:
            The x position after the separator.
        """
        x += self._CAP_SPACING
        width = metrics.horizontalAdvance(text)
        rect = QRectF(x, option.rect.top(), width, option.rect.height())
        painter.setPen(color)
        painter.setFont(option.font)
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
        return x + width + self._CAP_SPACING

    @staticmethod
    def _blend(base: QColor, overlay: QColor, amount: float) -> QColor:
        """Mix *overlay* into *base*.

        Args:
            base: Background colour.
            overlay: Foreground colour.
            amount: Overlay weight between 0 and 1.

        Returns:
            The blended colour.
        """
        return QColor(
            round(base.red() + (overlay.red() - base.red()) * amount),
            round(base.green() + (overlay.green() - base.green()) * amount),
            round(base.blue() + (overlay.blue() - base.blue()) * amount),
        )


class ShortcutsView(QWidget):
    """Editor tab listing every DreamStudio keyboard shortcut in searchable, categorised columns.

    Attributes:
        tree: The shortcut table, one top-level row per category.
        filter_input: Search field filtering by command, key, context or source.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        registry: Optional[ShortcutRegistry] = None,
    ):
        """Build the view from the shortcut catalogue.

        Args:
            parent: Parent widget, normally the tab editor.
            registry: Catalogue to show; defaults to the shared registry.
        """
        super().__init__(parent)
        self.setObjectName("ShortcutsView")
        self._registry = registry or get_shortcut_registry()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)

        title = QLabel("Keyboard Shortcuts")
        title.setObjectName("ShortcutsTitle")
        title.setStyleSheet("font-size: 16px;")
        layout.addWidget(title)

        self._summary = QLabel()
        self._summary.setObjectName("ShortcutsSummary")
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.filter_input = QLineEdit()
        self.filter_input.setObjectName("ShortcutsFilter")
        self.filter_input.setPlaceholderText(
            "Search by command, key (e.g. ctrl+shift), or context"
        )
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.textChanged.connect(self.apply_filter)
        search_row.addWidget(self.filter_input, 1)
        layout.addLayout(search_row)

        self.tree = QTreeWidget()
        self.tree.setObjectName("ShortcutsTree")
        self.tree.setColumnCount(len(COLUMN_TITLES))
        self.tree.setHeaderLabels(list(COLUMN_TITLES))
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setUniformRowHeights(False)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.tree.setItemDelegateForColumn(COLUMN_KEYS, KeyCapDelegate(self.tree))
        layout.addWidget(self.tree, 1)

        self._empty_label = QLabel("No shortcuts match your search.")
        self._empty_label.setObjectName("ShortcutsEmpty")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setVisible(False)
        layout.addWidget(self._empty_label)

        self._populate()
        self._configure_header()

    def _populate(self) -> None:
        """Fill the table with one group row per category followed by its shortcuts."""
        self.tree.clear()
        bold = QFont(self.tree.font())
        bold.setBold(True)
        total = 0
        groups = 0
        for category in self._registry.categories:
            entries = self._registry.entries_in_category(category.category_id)
            if not entries:
                continue
            groups += 1
            group = QTreeWidgetItem(self.tree, [category.title])
            group.setFirstColumnSpanned(True)
            group.setFont(COLUMN_COMMAND, bold)
            group.setFlags(Qt.ItemFlag.ItemIsEnabled)
            group.setData(COLUMN_COMMAND, SEARCH_TEXT_ROLE, category.title.lower())
            for entry in entries:
                self._add_entry_row(group, entry)
                total += 1
            group.setExpanded(True)
        self._summary.setText(
            f"{total} shortcuts in {groups} categories. “Where” names the part of the IDE that "
            "must have keyboard focus; “When” lists the state the command needs."
        )

    @staticmethod
    def _add_entry_row(group: QTreeWidgetItem, entry: ShortcutEntry) -> QTreeWidgetItem:
        """Append the row of one shortcut under its category.

        Args:
            group: The category row.
            entry: The shortcut entry.

        Returns:
            The created row.
        """
        tokens = key_tokens(entry)
        keys = key_text(tokens)
        source = (
            "handled natively by the widget"
            if entry.binding == BINDING_BUILTIN
            else "dispatched by DreamStudio"
        )
        row = QTreeWidgetItem(
            group, [entry.command, keys, entry.where_text(), entry.when_text()]
        )
        row.setData(COLUMN_KEYS, KEY_TOKENS_ROLE, tokens)
        row.setData(COLUMN_COMMAND, SHORTCUT_ID_ROLE, entry.shortcut_id)
        row.setToolTip(COLUMN_COMMAND, f"{entry.shortcut_id} ({source})")
        row.setToolTip(COLUMN_KEYS, keys)
        row.setToolTip(COLUMN_WHERE, entry.condition_text())
        row.setToolTip(COLUMN_WHEN, entry.condition_text())
        row.setData(
            COLUMN_COMMAND,
            SEARCH_TEXT_ROLE,
            " ".join(
                (entry.command, keys, entry.condition_text(), entry.shortcut_id)
            ).lower(),
        )
        return row

    def _configure_header(self) -> None:
        """Size the columns so keys and commands stay readable while the context column stretches."""
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionsMovable(False)
        header.setSectionResizeMode(COLUMN_COMMAND, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COLUMN_KEYS, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COLUMN_WHERE, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COLUMN_WHEN, QHeaderView.ResizeMode.Stretch)
        for column, minimum, padding in (
            (COLUMN_COMMAND, 240, 24),
            (COLUMN_KEYS, 180, 12),
            (COLUMN_WHERE, 160, 24),
        ):
            self.tree.resizeColumnToContents(column)
            header.resizeSection(
                column, max(minimum, header.sectionSize(column) + padding)
            )

    def apply_filter(self, text: str) -> None:
        """Show only the shortcuts matching every search term.

        Plain words match the command, keys, context or source. Terms joined with ``+`` are key
        queries: ``ctrl+`` lists bindings using exactly those modifiers with that key, while a
        modifier-only query such as ``ctrl+shift`` lists every binding holding those modifiers.

        Args:
            text: The search text.
        """
        terms = text.lower().split()
        key_queries = [term for term in terms if "+" in term.strip("+")]
        words = [
            term.strip("+")
            for term in terms
            if term not in key_queries and term.strip("+")
        ]
        any_visible = False
        for group_index in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(group_index)
            group_text = group.data(COLUMN_COMMAND, SEARCH_TEXT_ROLE) or ""
            group_match = (
                bool(words) and not key_queries and all(w in group_text for w in words)
            )
            visible_rows = 0
            for row_index in range(group.childCount()):
                row = group.child(row_index)
                haystack = row.data(COLUMN_COMMAND, SEARCH_TEXT_ROLE) or ""
                tokens = row.data(COLUMN_KEYS, KEY_TOKENS_ROLE) or []
                match = group_match or (
                    all(word in haystack for word in words)
                    and all(_matches_key_query(query, tokens) for query in key_queries)
                )
                row.setHidden(not match)
                visible_rows += int(match)
            group.setHidden(visible_rows == 0)
            any_visible = any_visible or visible_rows > 0
        self.tree.setVisible(any_visible)
        self._empty_label.setVisible(not any_visible)

    def visible_shortcut_ids(self) -> list[str]:
        """Return the ids of the rows currently shown, in display order.

        Returns:
            Shortcut ids of visible rows.
        """
        visible: list[str] = []
        for group_index in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(group_index)
            if group.isHidden():
                continue
            for row_index in range(group.childCount()):
                row = group.child(row_index)
                if not row.isHidden():
                    visible.append(row.data(COLUMN_COMMAND, SHORTCUT_ID_ROLE))
        return visible

    def focus_filter(self) -> None:
        """Put keyboard focus in the search field."""
        self.filter_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.filter_input.selectAll()

    def apply_theme(self, _bg: str, _fg: str, _sel: str = "") -> None:
        """Repaint after a theme change; colours come from the inherited stylesheet palette.

        Args:
            _bg: Theme background colour (unused).
            _fg: Theme foreground colour (unused).
            _sel: Theme selection colour (unused).
        """
        self.tree.viewport().update()
