"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
High-Performance Virtual Minimap for DreamStudio.
"""

from __future__ import annotations

from editor import *
from editor.Ironica.utils.diagnostics_ruler import DiagnosticsRuler
from assets.fonts.font_strapper import Fonts
from editor.Ironica.supportive.file_browser import FileBrowser
from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)


#: Quiet period after the last keystroke before the minimap repaints.
_TEXT_REPAINT_DEBOUNCE_MS = 120

#: Longest the minimap may lag behind continuous typing.
_TEXT_REPAINT_MAX_MS = 300


class VirtualMinimap(QWidget):
    """Lightweight minimap that renders only the visible chunk of the source
    editor's text buffer using QPainter."""

    MAX_LINE_CHARS = 200

    def __init__(
        self,
        source: QWidget,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._source = source
        self.setObjectName("MiniMapHostWidget")

        self._char_width: float = 1.8
        self._line_height: float = 3.0
        self._padding: int = 2

        self._line_cache: dict[int, str] = {}
        self._bar_cache: dict[int, Optional[tuple[int, str]]] = {}
        self._line_width_cache: dict[int, float] = {}
        self._last_font_key: Optional[str] = None

        self._first_visible_source: int = 0
        self._visible_line_count: int = 0

        self._overlay_y: int = 0
        self._overlay_h: int = 0

        self._is_dragging: bool = False

        self._scroll_debounce = QTimer(self)
        self._scroll_debounce.setSingleShot(True)
        self._scroll_debounce.setInterval(16)
        self._scroll_debounce.timeout.connect(self.update)

        # NOTE: typing does not need a per-keystroke minimap; repaint once a burst
        # settles, but at least every _TEXT_REPAINT_MAX_MS while typing continues.
        self._text_debounce = QTimer(self)
        self._text_debounce.setSingleShot(True)
        self._text_debounce.setInterval(_TEXT_REPAINT_DEBOUNCE_MS)
        self._text_debounce.timeout.connect(self._flush_text_change)
        self._text_dirty_since: Optional[float] = None

        self._apply_theme()

        self.setFixedWidth(110)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def _apply_theme(
        self,
        palette: Optional[dict] = None,
    ) -> None:
        """Resolve the syntax-approximation bar colours from the theme palette."""
        from editor.Ironica.retheme import active_theme_name, theme_palette

        if palette is None:
            palette = theme_palette(active_theme_name())

        self._overlay_color = QColor(128, 128, 128, 60)
        self._line_default_color = QColor(160, 160, 160, 40)

        def token(key: str, default: str) -> QColor:
            colour = palette.get(key, default)
            c = QColor(colour)
            c.setAlpha(50)
            return c

        self._line_comment_color = token("COMMENT_COLOR", "#6A9955")
        self._line_string_color = token("STRING_COLOR", "#CE9178")
        self._line_class_color = token("CLASS_COLOR", "#4EC9B0")
        self._line_function_color = token("DEFINITION_COLOR", "#DCDCAA")
        self._line_import_color = token("IMPORT_COLOR", "#C586C0")
        self._line_number_color = token("NUMBER_COLOR", "#B5CEA8")

    def _font_key(self) -> str:
        """Return a hashable key for the current source editor font."""
        font = self._source.font()
        return f"{font.family()}-{font.pointSize()}-{font.pixelSize()}"

    def _ensure_metrics(self) -> None:
        """Recalculate line metrics if the source font has changed."""
        key = self._font_key()
        if key == self._last_font_key:
            return
        self._last_font_key = key

        font = Fonts.jetbrains_mono()
        font.setPixelSize(max(1, int(self._line_height)))
        fm = QFontMetrics(font)
        self._char_width = fm.horizontalAdvance("M") * 0.18
        self._line_height = max(2.0, fm.height() * 0.25)

        self._line_width_cache.clear()

    def _source_line_count(self) -> int:
        """Return the total number of lines in the source editor."""
        try:
            return self._source.lines()
        except Exception:
            return 0

    def _source_line_text(self, line: int) -> str:
        """Return the text of source line *line*, cached."""
        if line in self._line_cache:
            return self._line_cache[line]
        try:
            text = self._source.text(line)
            if len(text) > self.MAX_LINE_CHARS:
                text = text[: self.MAX_LINE_CHARS]
            self._line_cache[line] = text
            return text
        except Exception:
            return ""

    def _invalidate_cache(self) -> None:
        """Clear the line text cache (called on text change)."""
        self._line_cache.clear()
        self._line_width_cache.clear()
        self._bar_cache.clear()

    def _calculate_visible_range(self) -> None:
        """Determine which source lines are visible in the minimap viewport."""
        total = self._source_line_count()
        if total == 0:
            self._first_visible_source = 0
            self._visible_line_count = 0
            return

        viewport_h = self.height() - 2 * self._padding
        if viewport_h <= 0:
            self._first_visible_source = 0
            self._visible_line_count = 0
            return

        lines_per_viewport = max(1, int(viewport_h / max(1.0, self._line_height)))
        total_source_lines = total

        source_scrollbar = self._source.verticalScrollBar()
        if source_scrollbar is not None:
            sb_max = source_scrollbar.maximum()
            if sb_max > 0:
                scroll_ratio = source_scrollbar.value() / sb_max
                self._first_visible_source = int(
                    scroll_ratio * max(0, total_source_lines - lines_per_viewport)
                )
            else:
                self._first_visible_source = 0
        else:
            self._first_visible_source = 0

        self._first_visible_source = max(0, min(self._first_visible_source, total_source_lines - 1))
        self._visible_line_count = min(lines_per_viewport, total_source_lines)

    def _update_overlay(self) -> None:
        """Calculate the position and height of the overlay rectangle."""
        try:
            source_first = self._source.SendScintilla(2152)
            source_visible = self._source.SendScintilla(2156)
        except Exception:
            return

        minimap_first = self._first_visible_source
        line_h = max(2.0, self._line_height)

        y = (source_first - minimap_first) * line_h + self._padding
        h = source_visible * line_h

        self._overlay_y = int(y)
        self._overlay_h = int(h)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Render only the visible chunk of the source document."""
        self._ensure_metrics()
        self._calculate_visible_range()
        self._update_overlay()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        option = QStyleOption()
        option.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, option, painter, self)

        total = self._source_line_count()
        if total == 0 or self._visible_line_count == 0:
            painter.end()
            return

        line_h = max(2.0, self._line_height)
        char_w = max(0.5, self._char_width)
        x_offset = 4
        max_w = self.width() - x_offset - 2

        # NOTE: one drawRects call per colour instead of one fillRect per line keeps a
        # scroll-step repaint cheap; bar shapes are cached per line until the text changes.
        buckets: dict[str, list[QRect]] = {}
        bar_height = int(line_h)
        last = min(total, self._first_visible_source + self._visible_line_count)
        for src_line in range(self._first_visible_source, last):
            bar = self._line_bar(src_line)
            if bar is None:
                continue
            length, colour_name = bar
            y = int(self._padding + (src_line - self._first_visible_source) * line_h)
            width = int(min(length * char_w, max_w))
            buckets.setdefault(colour_name, []).append(QRect(x_offset, y, width, bar_height))

        painter.setPen(Qt.PenStyle.NoPen)
        for colour_name, rects in buckets.items():
            painter.setBrush(getattr(self, colour_name))
            painter.drawRects(rects)

        painter.fillRect(
            0,
            self._overlay_y,
            self.width(),
            max(4, self._overlay_h),
            self._overlay_color,
        )

        painter.end()

    def _line_bar(self, line: int) -> Optional[tuple[int, str]]:
        """Return the cached ``(length, colour attribute)`` bar of source *line*.

        Args:
            line: 0-based source line.

        Returns:
            ``None`` for a blank line.
        """
        if line in self._bar_cache:
            return self._bar_cache[line]
        stripped = self._source_line_text(line).rstrip()
        bar = None
        if stripped.strip():
            first_char = stripped.lstrip()[:1]
            colour = "_line_default_color"
            if first_char == "#":
                colour = "_line_comment_color"
            elif first_char in ('"', "'", "f"):
                colour = "_line_string_color"
            elif first_char.isupper():
                colour = "_line_class_color"
            elif stripped.startswith(("def ", "async ")):
                colour = "_line_function_color"
            elif stripped.startswith(("import ", "from ")):
                colour = "_line_import_color"
            elif first_char.isdigit() or first_char == "-":
                colour = "_line_number_color"
            bar = (len(stripped), colour)
        self._bar_cache[line] = bar
        return bar

    def _on_source_scroll(self) -> None:
        """Debounced handler for source editor scroll changes."""
        self._scroll_debounce.start()

    def _on_source_text_changed(self) -> None:
        """Coalesce a typing burst into one cache rebuild and repaint."""
        now = time.monotonic()
        if self._text_dirty_since is None:
            self._text_dirty_since = now
        if (now - self._text_dirty_since) * 1000.0 >= _TEXT_REPAINT_MAX_MS:
            self._flush_text_change()
            return
        self._text_debounce.start()

    def _flush_text_change(self) -> None:
        """Drop stale line text and repaint once for all edits since the last flush."""
        self._text_debounce.stop()
        self._text_dirty_since = None
        self._invalidate_cache()
        self.update()

    def _scroll_source_to_y(self, y: int) -> None:
        """Translate a minimap Y coordinate to a source editor scroll."""
        total = self._source_line_count()
        if total == 0:
            return

        line_h = max(2.0, self._line_height)
        clicked_line_offset = max(0, int((y - self._padding) / line_h))
        target_line = self._first_visible_source + clicked_line_offset
        target_line = max(0, min(target_line, total - 1))

        try:
            visible_on_screen = self._source.SendScintilla(2156)
        except Exception:
            visible_on_screen = 20

        first_visible = max(0, target_line - visible_on_screen // 2)
        self._source.SendScintilla(2152, first_visible)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = True
            self._scroll_source_to_y(int(event.position().y()))
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_dragging:
            self._scroll_source_to_y(int(event.position().y()))
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.ignore()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Forward scroll wheel events directly to the source editor."""
        self._source.wheelEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.update()


class MinimapOverlay(QWidget):
    """Transparent overlay that highlights the visible region of the source
    editor inside the minimap container."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def update_geometry(self, y_offset: int, height: int) -> None:
        """Update the position and height of the highlight box."""
        if self.parent():
            self.setGeometry(0, y_offset, self.parent().width(), height)


class MiniMapHostWidget(QWidget):
    """Wraps a ``CodeEditor`` and a ``VirtualMinimap`` side by side, with a file browser above the editor."""

    position_changed = pyqtSignal(int, int)
    dirty_state_changed = pyqtSignal(bool)

    def __init__(
        self,
        editor: QWidget,
        parent: Optional[QWidget] = None,
        minimap_width: int = 80,
    ):
        super().__init__(parent)

        self._editor = editor
        self._minimap_width = minimap_width
        self._minimap_visible = True

        if self._editor.parent() is not self:
            self._editor.setParent(self)

        self._editor.position_changed.connect(self.position_changed.emit)
        self._editor.dirty_state_changed.connect(self.dirty_state_changed.emit)

        # Main vertical layout: file browser on top, editor area below
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # File browser widget
        self._file_browser = FileBrowser(self, opened_file=getattr(editor, "current_file_path", "") or "")
        main_layout.addWidget(self._file_browser)

        # Connect to file path changes
        if hasattr(self._editor, "file_path_changed"):
            self._editor.file_path_changed.connect(self._file_browser.set_file_path)

        # Editor area (horizontal layout: editor + ruler + minimap)
        editor_area = QWidget(self)
        editor_layout = QHBoxLayout(editor_area)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)
        editor_layout.addWidget(self._editor, 1)

        self._ruler = DiagnosticsRuler(self._editor, self)
        editor_layout.addWidget(self._ruler, 0)

        self._minimap_container = QWidget(self)
        self._minimap_container.setObjectName("MinimapPanel")
        self._minimap_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        minimap_layout = QVBoxLayout(self._minimap_container)
        minimap_layout.setContentsMargins(0, 0, 0, 0)
        minimap_layout.setSpacing(0)

        self._btn_up = QToolButton(self._minimap_container)
        self._btn_up.setArrowType(Qt.ArrowType.UpArrow)
        self._btn_up.setAutoRepeat(True)
        self._btn_up.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._btn_up.setStyleSheet(
            "QToolButton { border: none; background: transparent; padding: 4px; }"
            "QToolButton:hover { background: rgba(128, 128, 128, 0.2); }"
        )
        self._btn_up.clicked.connect(self._scroll_up)

        self._minimap = VirtualMinimap(editor, self._minimap_container)

        self._btn_down = QToolButton(self._minimap_container)
        self._btn_down.setArrowType(Qt.ArrowType.DownArrow)
        self._btn_down.setAutoRepeat(True)
        self._btn_down.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._btn_down.setStyleSheet(
            "QToolButton { border: none; background: transparent; padding: 4px; }"
            "QToolButton:hover { background: rgba(128, 128, 128, 0.2); }"
        )
        self._btn_down.clicked.connect(self._scroll_down)

        minimap_layout.addWidget(self._btn_up)
        minimap_layout.addWidget(self._minimap, 1)
        minimap_layout.addWidget(self._btn_down)

        self._minimap_container.setFixedWidth(self._minimap_width)
        editor_layout.addWidget(self._minimap_container, 0)

        main_layout.addWidget(editor_area, 1)

        source_scrollbar = self._editor.verticalScrollBar()
        if source_scrollbar is not None:
            source_scrollbar.valueChanged.connect(self._minimap._on_source_scroll)

        self._editor.textChanged.connect(self._minimap._on_source_text_changed)
        self._editor.cursorPositionChanged.connect(self._minimap._on_source_scroll)

        ticks_signal = getattr(self._editor, "diagnostic_ticks_changed", None)
        if ticks_signal is not None:
            ticks_signal.connect(self._ruler.set_ticks)
        self._ruler.line_hovered.connect(self._on_ruler_line_hovered)

        self._minimap.update()
        self._register_minimap_button()

    MINIMAP_BUTTON_KEY = "minimap"

    def _register_minimap_button(self) -> None:
        """Put the show/hide toggle into the editor's quick-access strip."""
        getter = getattr(self._editor, "quick_access_widget", None)
        strip = getter() if callable(getter) else None
        if strip is None:
            return
        strip.add_button(
            self.MINIMAP_BUTTON_KEY,
            QIcon(resource_path("assets/editor/minimap.png")),
            "Hide Minimap",
            on_clicked=self._on_minimap_button_clicked,
            checkable=True,
        )
        self._sync_minimap_button()

    def _minimap_button(self) -> Optional[QToolButton]:
        """Return the strip's minimap toggle, if the editor has a strip."""
        getter = getattr(self._editor, "quick_access_widget", None)
        strip = getter() if callable(getter) else None
        return strip.button(self.MINIMAP_BUTTON_KEY) if strip is not None else None

    def _sync_minimap_button(self) -> None:
        """Mirror the minimap's visibility in the toggle's checked state and tooltip."""
        button = self._minimap_button()
        if button is None:
            return
        button.blockSignals(True)
        button.setChecked(self._minimap_visible)
        button.blockSignals(False)
        button.setToolTip("Hide Minimap" if self._minimap_visible else "Show Minimap")

    def _on_minimap_button_clicked(self, _checked: bool = False) -> None:
        """Toggle the minimap for every tab of the owning tab editor, or just this host."""
        owner = self.parentWidget()
        while owner is not None and not hasattr(type(owner), "_toggle_minimap"):
            owner = owner.parentWidget()
        if owner is not None:
            owner._toggle_minimap()
        else:
            self.toggle_minimap()
        self._sync_minimap_button()

    def _on_ruler_line_hovered(self, line: int) -> None:
        """Forward a ruler hover to the editor as a highlight or a clear."""
        setter = getattr(self._editor, "set_hover_line", None)
        if setter is None:
            return
        if line < 0:
            clearer = getattr(self._editor, "clear_hover_line", None)
            if clearer is not None:
                clearer()
            return
        setter(line)

    @property
    def editor(self):
        """Return the underlying ``CodeEditor``."""
        return self._editor

    @property
    def ruler(self) -> DiagnosticsRuler:
        """Return the ``DiagnosticsRuler`` instance."""
        return self._ruler

    @property
    def minimap(self) -> VirtualMinimap:
        """Return the ``VirtualMinimap`` instance."""
        return self._minimap

    def _scroll_up(self) -> None:
        """Scroll the source editor up one step."""
        sb = self._editor.verticalScrollBar()
        if sb:
            sb.setValue(sb.value() - sb.singleStep())

    def _scroll_down(self) -> None:
        """Scroll the source editor down one step."""
        sb = self._editor.verticalScrollBar()
        if sb:
            sb.setValue(sb.value() + sb.singleStep())

    def set_minimap_visible(self, visible: bool) -> None:
        """Show or hide the minimap panel."""
        self._minimap_visible = visible
        self._minimap_container.setVisible(visible)
        self._minimap_container.setFixedWidth(self._minimap_width if visible else 0)
        if visible:
            self._minimap.update()
        self._sync_minimap_button()

    def toggle_minimap(self) -> None:
        """Flip minimap visibility."""
        self.set_minimap_visible(not self._minimap_visible)

    def __getattr__(self, name: str):
        return getattr(self._editor, name)


def attach_minimap(editor, parent: Optional[QWidget] = None, minimap_width: int = 110) -> MiniMapHostWidget:
    """Create and return a ``MiniMapHostWidget`` wrapping *editor*."""
    return MiniMapHostWidget(editor, parent=parent, minimap_width=minimap_width)


def ensure_inner(widget):
    """Return underlying CodeEditor for host or plain widget."""
    try:
        from editor.Ironica.utils.minimap import MiniMapHostWidget
    except Exception:
        MiniMapHostWidget = None
    if MiniMapHostWidget is not None and isinstance(widget, MiniMapHostWidget):
        return widget.editor
    for attr in ("editor", "code_editor", "text_edit"):
        inner = getattr(widget, attr, None)
        if inner is not None and hasattr(inner, "isModified"):
            return inner
    if hasattr(widget, "isModified"):
        return widget
    return None
