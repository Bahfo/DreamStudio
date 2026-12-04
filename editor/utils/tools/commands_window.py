"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Command palette opened from the title-bar search field. Commands are declared in
``editor/utils/tools/json/commands_list.json`` and dispatched to the IDE window's editor API;
shortcuts come from the shortcut catalogue and availability from the title bar's action flags.
"""

from editor import *

from editor.base.window_frame import bind_popup_to_anchor
from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)

COMMANDS_FILE = "editor/utils/tools/json/commands_list.json"

ROLE_KIND = Qt.ItemDataRole.UserRole
ROLE_COMMAND = Qt.ItemDataRole.UserRole + 1
ROLE_ENABLED = Qt.ItemDataRole.UserRole + 2
ROLE_MATCH = Qt.ItemDataRole.UserRole + 3
ROLE_DETAIL = Qt.ItemDataRole.UserRole + 4

KIND_HEADER = "header"
KIND_COMMAND = "command"
KIND_EMPTY = "empty"

RECENT_LIMIT = 5


@dataclass(frozen=True)
class PaletteCommand:
    """One palette entry mapped onto the editor API.

    Attributes:
        id: Stable command id (``open-explorer``).
        title: Text shown in the palette.
        category: Category id.
        action: Method name called on the target.
        target: Dotted attribute path from the IDE window to the object owning *action*.
        args: Positional arguments for the call.
        kwargs: Keyword arguments for the call.
        keywords: Extra search terms.
        requires: Capability flag that must be set (``None`` uses the title-bar requirement).
    """

    id: str
    title: str
    category: str
    action: str
    target: str = ""
    args: tuple = ()
    kwargs: tuple = ()
    keywords: tuple[str, ...] = ()
    requires: Optional[str] = None


def load_commands(
    path: Optional[str] = None,
) -> tuple[list[tuple[str, str]], list[PaletteCommand]]:
    """Load the command catalogue.

    Args:
        path: Catalogue path; defaults to the bundled ``commands_list.json``.

    Returns:
        Ordered ``(category id, title)`` pairs and the commands in declaration order.

    Raises:
        OSError: When the file cannot be read.
        ValueError: When the file is not a valid catalogue.
    """
    with open(path or resource_path(COMMANDS_FILE), "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("commands"), list):
        raise ValueError("commands_list.json must hold a 'commands' list")
    categories = [(str(c["id"]), str(c["title"])) for c in data.get("categories", [])]
    commands = []
    seen = set()
    for raw in data["commands"]:
        command = PaletteCommand(
            id=str(raw["id"]),
            title=str(raw["title"]),
            category=str(raw.get("category", "")),
            action=str(raw["action"]),
            target=str(raw.get("target", "")),
            args=tuple(raw.get("args", ())),
            kwargs=tuple(sorted(dict(raw.get("kwargs", {})).items())),
            keywords=tuple(str(k) for k in raw.get("keywords", ())),
            requires=raw.get("requires"),
        )
        if command.id in seen:
            raise ValueError(f"duplicate command id '{command.id}'")
        seen.add(command.id)
        commands.append(command)
    return categories, commands


def score_command(
    command: PaletteCommand, category_title: str, query: str
) -> Optional[tuple[int, str]]:
    """Rank *command* against *query*.

    Every whitespace-separated token must match the title, id, category or keywords; title
    prefixes and word starts rank highest, a scattered subsequence of the title lowest.

    Args:
        command: Candidate command.
        category_title: Display title of the command's category.
        query: User query.

    Returns:
        ``(score, highlighted title substring)``, or ``None`` when a token does not match.
    """
    title = command.title.lower()
    words = re.findall(r"[a-z0-9]+", title)
    haystacks = (
        command.id.lower(),
        category_title.lower(),
        " ".join(command.keywords).lower(),
    )
    total = 0
    highlight = ""
    for token in query.lower().split():
        if title.startswith(token):
            score = 100
        elif any(word.startswith(token) for word in words):
            score = 80
        elif token in title:
            score = 60
        elif token in haystacks[0]:
            score = 50
        elif token in haystacks[2]:
            score = 40
        elif token in haystacks[1]:
            score = 30
        elif len(token) > 1 and _is_subsequence(token, title):
            score = 15
        else:
            return None
        if not highlight and token in title:
            start = title.index(token)
            highlight = command.title[start : start + len(token)]
        total += score
    return total, highlight


def _is_subsequence(needle: str, haystack: str) -> bool:
    """Return ``True`` when the characters of *needle* appear in order inside *haystack*."""
    iterator = iter(haystack)
    return all(char in iterator for char in needle)


class CommandList(QListWidget):
    """Palette rows (category headers and commands) painted by :class:`CommandDelegate`."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("commandList")
        self.setUniformItemSizes(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setItemDelegate(CommandDelegate(self))

        self._title_color = QColor("#BBBBBB")
        self._dim_color = QColor("#808080")
        self._match_color = QColor("#4A88C7")
        self._header_color = QColor("#ABABAB")
        self._select_bg = QColor("#2F65CA")
        self._select_color = QColor("#FFFFFF")
        self._hover_bg = QColor("#333537")
        self._disabled_color = QColor("#777777")
        self._key_bg = QColor("#4C5052")
        self._key_color = QColor("#BBBBBB")

    def _colour_property(name: str):  # noqa: N805 - class-body helper
        """Build a QColor pyqtProperty backed by ``self._<name>``."""
        attr = f"_{name}"

        def getter(self) -> QColor:
            return getattr(self, attr)

        def setter(self, colour: QColor) -> None:
            setattr(self, attr, QColor(colour))
            self.viewport().update()

        return pyqtProperty(QColor, getter, setter)

    title_color = _colour_property("title_color")
    dim_color = _colour_property("dim_color")
    match_color = _colour_property("match_color")
    header_color = _colour_property("header_color")
    select_bg = _colour_property("select_bg")
    select_color = _colour_property("select_color")
    hover_bg = _colour_property("hover_bg")
    disabled_color = _colour_property("disabled_color")
    key_bg = _colour_property("key_bg")
    key_color = _colour_property("key_color")
    del _colour_property

    def command_rows(self) -> list[int]:
        """Return the row numbers holding commands."""
        return [
            row
            for row in range(self.count())
            if self.item(row).data(ROLE_KIND) == KIND_COMMAND
        ]

    def move_selection(self, step: int) -> None:
        """Move the current row by *step* commands, skipping headers.

        Args:
            step: Signed number of command rows to move.
        """
        rows = self.command_rows()
        if not rows:
            return
        current = self.currentRow()
        position = (
            rows.index(current) if current in rows else (-1 if step > 0 else len(rows))
        )
        position = max(0, min(len(rows) - 1, position + step))
        self.setCurrentRow(rows[position])
        self.scrollToItem(self.item(rows[position]))

    def content_height(self, max_rows: int) -> int:
        """Return the height showing up to *max_rows* rows.

        Args:
            max_rows: Row cap before the list scrolls.

        Returns:
            Pixel height including the frame.
        """
        height = sum(
            self.sizeHintForRow(row) for row in range(min(self.count(), max_rows))
        )
        return height + self.frameWidth() * 2 + 4


class CommandDelegate(QStyledItemDelegate):
    """Paints palette headers and command rows."""

    HEADER_HEIGHT = 24
    COMMAND_HEIGHT = 28
    PAD = 12

    def __init__(self, view: CommandList) -> None:
        super().__init__(view)
        self._view = view

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        """Return the row height for the row kind.

        Args:
            option: Style option.
            index: Model index.

        Returns:
            The row size.
        """
        kind = index.data(ROLE_KIND)
        height = self.HEADER_HEIGHT if kind == KIND_HEADER else self.COMMAND_HEIGHT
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
        rect = option.rect
        kind = index.data(ROLE_KIND)
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        flags = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        if kind == KIND_HEADER:
            font = QFont(option.font)
            font.setPointSizeF(max(6.0, font.pointSizeF() - 1))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(view.header_color)
            painter.drawText(
                rect.adjusted(self.PAD, 4, -self.PAD, 0), flags, text.upper()
            )
            painter.restore()
            return

        if kind == KIND_EMPTY:
            painter.setPen(view.dim_color)
            painter.drawText(rect.adjusted(self.PAD, 0, -self.PAD, 0), flags, text)
            painter.restore()
            return

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        enabled = bool(index.data(ROLE_ENABLED))
        if selected:
            painter.fillRect(rect, view.select_bg)
        elif hovered:
            painter.fillRect(rect, view.hover_bg)

        base = QFont(option.font)
        metrics = QFontMetrics(base)
        right = rect.right() - self.PAD

        shortcut = index.data(ROLE_DETAIL) or ""
        if shortcut:
            key_font = QFont(base)
            key_font.setPointSizeF(max(6.0, base.pointSizeF() - 1))
            key_metrics = QFontMetrics(key_font)
            chip_w = key_metrics.horizontalAdvance(shortcut) + 12
            chip = QRect(right - chip_w, rect.top() + 5, chip_w, rect.height() - 10)
            if not selected:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(view.key_bg)
                painter.drawRoundedRect(chip, 3, 3)
            painter.setFont(key_font)
            painter.setPen(view.select_color if selected else view.key_color)
            painter.drawText(chip, int(Qt.AlignmentFlag.AlignCenter), shortcut)
            right = chip.left() - self.PAD

        category = index.data(Qt.ItemDataRole.ToolTipRole) or ""
        if category:
            painter.setFont(base)
            category_w = metrics.horizontalAdvance(category)
            painter.setPen(view.select_color if selected else view.dim_color)
            painter.drawText(
                QRect(right - category_w, rect.top(), category_w, rect.height()),
                flags,
                category,
            )
            right -= category_w + self.PAD

        x = rect.left() + self.PAD
        title = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(0, right - x))
        colour = view.title_color if enabled else view.disabled_color
        if selected:
            colour = view.select_color
        highlight = index.data(ROLE_MATCH) or ""
        start = title.lower().find(highlight.lower()) if highlight else -1
        painter.setFont(base)
        if start < 0:
            painter.setPen(colour)
            painter.drawText(
                QRect(x, rect.top(), right - x, rect.height()), flags, title
            )
        else:
            bold = QFont(base)
            bold.setBold(True)
            for part, font, pen in (
                (title[:start], base, colour),
                (
                    title[start : start + len(highlight)],
                    bold,
                    colour if selected else view.match_color,
                ),
                (title[start + len(highlight) :], base, colour),
            ):
                if not part:
                    continue
                painter.setFont(font)
                painter.setPen(pen)
                width = QFontMetrics(font).horizontalAdvance(part)
                painter.drawText(
                    QRect(x, rect.top(), width + 1, rect.height()), flags, part
                )
                x += width
        painter.restore()


class CommandWindow(QFrame):
    """Searchable command palette anchored under the title-bar search field.

    Attributes:
        search_input: Query field; typing filters and ranks the commands.
        command_list: The rows.
        commands: Every command from the catalogue.
    """

    MAX_VISIBLE_ROWS = 14

    def __init__(
        self, hanging_widget: QWidget, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent or hanging_widget)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("CommandPalette")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(600)
        self._hang_widget = hanging_widget
        self._recent: list[str] = []
        self.categories: list[tuple[str, str]] = []
        self.commands: list[PaletteCommand] = []
        self._load_error = ""

        self._build_ui()
        self._load()
        self._filter_commands("")

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Create the search field, the command list and the tip row."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.search_input = QLineEdit()
        self.search_input.setObjectName("commandSearchInput")
        self.search_input.setPlaceholderText(
            "Search actions, commands and tool windows..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._filter_commands)
        self.search_input.installEventFilter(self)
        layout.addWidget(self.search_input)

        self.command_list = CommandList(self)
        self.command_list.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.command_list)

        self.tip_label = QLabel("↑↓ to navigate, Enter to run, Esc to close")
        self.tip_label.setObjectName("commandTipLabel")
        layout.addWidget(self.tip_label)

    def _load(self) -> None:
        """Read the catalogue, keeping the palette usable when it is broken."""
        try:
            self.categories, self.commands = load_commands()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.error("Failed to load commands: %s", exc)
            self._load_error = f"Commands could not be loaded: {exc}"

    # ------------------------------------------------------------------
    # IDE window access
    # ------------------------------------------------------------------

    def ide_window(self) -> Optional[QWidget]:
        """Return the DreamStudio window that owns the editor API."""
        anchor = self.parentWidget() or self._hang_widget
        return anchor.window() if anchor is not None else None

    def _resolve(self, command: PaletteCommand):
        """Return the bound callable for *command*, or ``None`` when it does not exist."""
        owner = self.ide_window()
        for part in filter(None, command.target.split(".")):
            owner = getattr(owner, part, None)
            if owner is None:
                return None
        func = getattr(owner, command.action, None)
        return func if callable(func) else None

    def _flags(self) -> dict[str, bool]:
        """Return the live capability flags (empty when the title bar is unavailable)."""
        title_bar = getattr(self.ide_window(), "title_bar", None)
        try:
            return title_bar._editor_action_flags() if title_bar is not None else {}
        except Exception as exc:
            logger.debug("Action flags unavailable: %s", exc)
            return {}

    def _requirement(self, command: PaletteCommand) -> Optional[str]:
        """Return the capability flag *command* needs, if any."""
        if command.requires:
            return command.requires
        title_bar = getattr(self.ide_window(), "title_bar", None)
        requirements = getattr(title_bar, "_ACTION_REQUIREMENTS", {})
        return requirements.get(command.action)

    def is_enabled(self, command: PaletteCommand, flags: Optional[dict] = None) -> bool:
        """Return ``True`` when *command* exists and its requirement is met.

        Args:
            command: The command.
            flags: Pre-computed capability flags.

        Returns:
            Whether the command can run now.
        """
        if self._resolve(command) is None:
            return False
        requirement = self._requirement(command)
        if not requirement:
            return True
        flags = self._flags() if flags is None else flags
        return bool(flags.get(requirement, True))

    @staticmethod
    def _shortcut_for(command: PaletteCommand) -> str:
        """Return the first key sequence bound to *command*'s action, in native text."""
        try:
            from editor.utils.shortcuts.registry import get_shortcut_registry

            entry = get_shortcut_registry().for_menu_action(command.action)
        except Exception:
            return ""
        if entry is None or not entry.keys:
            return ""
        return QKeySequence(entry.keys[0]).toString(
            QKeySequence.SequenceFormat.NativeText
        )

    # ------------------------------------------------------------------
    # Filtering
    # ------------------------------------------------------------------

    def _category_title(self, category_id: str) -> str:
        """Return the display title of *category_id*."""
        for cid, title in self.categories:
            if cid == category_id:
                return title
        return category_id.title()

    def _add_header(self, text: str) -> None:
        """Append a category header row."""
        item = QListWidgetItem(text)
        item.setData(ROLE_KIND, KIND_HEADER)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        self.command_list.addItem(item)

    def _add_command(
        self,
        command: PaletteCommand,
        flags: dict,
        highlight: str = "",
        show_category: bool = False,
    ) -> None:
        """Append a command row."""
        item = QListWidgetItem(command.title)
        item.setData(ROLE_KIND, KIND_COMMAND)
        item.setData(ROLE_COMMAND, command)
        item.setData(ROLE_ENABLED, self.is_enabled(command, flags))
        item.setData(ROLE_MATCH, highlight)
        item.setData(ROLE_DETAIL, self._shortcut_for(command))
        if show_category:
            item.setData(
                Qt.ItemDataRole.ToolTipRole, self._category_title(command.category)
            )
        self.command_list.addItem(item)

    def _filter_commands(self, text: str) -> None:
        """Rebuild the rows for *text*: grouped by category when empty, ranked otherwise.

        Args:
            text: Current query.
        """
        query = text.strip()
        flags = self._flags()
        self.command_list.clear()

        if self._load_error:
            item = QListWidgetItem(self._load_error)
            item.setData(ROLE_KIND, KIND_EMPTY)
            self.command_list.addItem(item)
        elif not query:
            by_id = {c.id: c for c in self.commands}
            recent = [by_id[cid] for cid in self._recent if cid in by_id]
            if recent:
                self._add_header("Recently Used")
                for command in recent:
                    self._add_command(command, flags)
            for category_id, title in self.categories:
                members = [c for c in self.commands if c.category == category_id]
                if not members:
                    continue
                self._add_header(title)
                for command in members:
                    self._add_command(command, flags)
        else:
            ranked = []
            for order, command in enumerate(self.commands):
                result = score_command(
                    command, self._category_title(command.category), query
                )
                if result is not None:
                    score, highlight = result
                    ranked.append((-score, order, command, highlight))
            ranked.sort(key=lambda entry: (entry[0], entry[1]))
            for _score, _order, command, highlight in ranked:
                self._add_command(command, flags, highlight, show_category=True)
            if not ranked:
                item = QListWidgetItem(f"No commands match '{query}'.")
                item.setData(ROLE_KIND, KIND_EMPTY)
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                self.command_list.addItem(item)

        rows = self.command_list.command_rows()
        if rows:
            self.command_list.setCurrentRow(rows[0])
            self.command_list.scrollToTop()
        self.command_list.setFixedHeight(
            self.command_list.content_height(self.MAX_VISIBLE_ROWS)
        )
        self.adjustSize()

    def visible_commands(self) -> list[PaletteCommand]:
        """Return the commands currently listed, in display order."""
        return [
            self.command_list.item(row).data(ROLE_COMMAND)
            for row in self.command_list.command_rows()
        ]

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        """Run the clicked command."""
        if item.data(ROLE_KIND) == KIND_COMMAND:
            self.command_list.setCurrentItem(item)
            self.run_current()

    def run_current(self) -> bool:
        """Run the selected command after the palette has closed.

        Returns:
            ``True`` when a command was scheduled.
        """
        item = self.command_list.currentItem()
        if item is None or item.data(ROLE_KIND) != KIND_COMMAND:
            return False
        command: PaletteCommand = item.data(ROLE_COMMAND)
        if not self.is_enabled(command):
            self.tip_label.setText(f"'{command.title}' is not available right now.")
            return False
        self.hide()
        QTimer.singleShot(0, lambda c=command: self.execute(c))
        return True

    def execute(self, command: PaletteCommand) -> bool:
        """Call *command*'s editor API method.

        Args:
            command: The command to run.

        Returns:
            ``True`` when the call completed without raising.
        """
        func = self._resolve(command)
        if func is None:
            logger.warning(
                "Command '%s' has no target '%s'", command.id, command.action
            )
            return False
        self._recent = [command.id] + [cid for cid in self._recent if cid != command.id]
        del self._recent[RECENT_LIMIT:]
        try:
            func(*command.args, **dict(command.kwargs))
        except Exception:
            logger.exception("Command '%s' failed", command.id)
            return False
        return True

    # ------------------------------------------------------------------
    # Keyboard and display
    # ------------------------------------------------------------------

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Drive the list from the search field: arrows, page keys, Enter and Esc.

        Args:
            obj: Watched object.
            event: Delivered event.

        Returns:
            ``True`` when the key was consumed.
        """
        if obj is self.search_input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            steps = {
                Qt.Key.Key_Down: 1,
                Qt.Key.Key_Up: -1,
                Qt.Key.Key_PageDown: self.MAX_VISIBLE_ROWS // 2,
                Qt.Key.Key_PageUp: -(self.MAX_VISIBLE_ROWS // 2),
            }
            if key in steps:
                self.command_list.move_selection(steps[key])
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.run_current()
                return True
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(obj, event)

    def _show(self, event=None) -> None:
        """Open the palette under the hanging widget with an empty, focused query.

        Args:
            event: Mouse event when installed as the field's ``mousePressEvent``.
        """
        self.search_input.clear()
        self._filter_commands("")
        self.tip_label.setText("↑↓ to navigate, Enter to run, Esc to close")
        anchor = self._hang_widget
        bind_popup_to_anchor(self, anchor)
        self.move(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        self.show()
        self.raise_()
        self.search_input.setFocus()
