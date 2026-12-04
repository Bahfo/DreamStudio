"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Custom-painted editor tab bar. Each tab is laid out left to right as:
[read-only lock] [file-type icon] [file name] [close button] [unsaved-changes dot].
"""

from editor import *

import math

from editor.base.chrome_style import CHROME_CLASSIC

logger = logging.getLogger(__name__)

_FILE_ICON_CACHE: dict[str, QIcon] = {}
_ICON_PROVIDER = None


def file_type_icon(path: str) -> QIcon:
    """Return the explorer's file-type icon for *path*, cached per file name.

    Args:
        path: File path (or bare file name) whose type selects the icon.

    Returns:
        The icon from ``DreamStudioIconProvider``, or an empty icon when unavailable.
    """
    global _ICON_PROVIDER
    key = os.path.basename(path or "").lower()
    if not key:
        return QIcon()
    cached = _FILE_ICON_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        if _ICON_PROVIDER is None:
            from editor.utils.explorer.icons import DreamStudioIconProvider

            _ICON_PROVIDER = DreamStudioIconProvider()
        icon = _ICON_PROVIDER.icon(QFileInfo(key))
    except Exception:
        icon = QIcon()
    _FILE_ICON_CACHE[key] = icon
    return icon


class DreamStudioIDETabBar(QTabBar):
    """Editor tab bar that paints lock, file icon, title, close button and dirty dot.

    Attributes:
        _dirty_indices: Tab indices whose editor has unsaved changes.
        _readonly_indices: Tab indices whose editor is read-only.
    """

    LEFT_PADDING = 12
    LOCK_WIDTH = 9
    ICON_SIZE = 16
    ITEM_SPACING = 6
    CLOSE_SIZE = 14
    CLOSE_GAP = 8
    DOT_SLOT = 14
    RIGHT_PADDING = 4
    DOT_RADIUS = 3
    TAB_HEIGHT = 32
    CLASSIC_UNDERLINE_WIDTH = 3

    def __init__(self, _parent=None):
        super().__init__(_parent)
        self.setDrawBase(False)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setUsesScrollButtons(True)
        self._parent = _parent

        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)

        self._hover_index = -1
        self._is_syncing = False
        self._dirty_indices: set = set()
        self._readonly_indices: set = set()

        self._selected_bg = QColor("#1E1E1E")
        self._hover_bg = QColor("#3E3E42")
        self._inactive_bg = QColor("#252526")
        self._border_color = QColor("#1E1E1E")
        self._hover_border_color = QColor("#3E3E42")
        self._inactive_border_color = QColor("#252526")
        self._border_bottom = QColor("#005190")

        self._text_selected = QColor("#FFFFFF")
        self._text_inactive = QColor("#969696")
        self._dirty_dot = QColor("#EAB308")
        self._readonly_color = QColor("#888888")
        self._deleted_color = QColor("#E5534B")
        self._git_modified_color = QColor("#E58E3A")
        self._git_added_color = QColor("#73C991")
        self._vcs_index: dict = {}
        self._underline_width = 0

        self.currentChanged.connect(self._on_current_changed)
        self._connect_git_status()


    def get_selected_bg(self):
        return self._selected_bg

    def set_selected_bg(self, color):
        self._selected_bg = QColor(color)
        self.update()

    selected_bg = pyqtProperty(QColor, get_selected_bg, set_selected_bg)

    def get_hover_bg(self):
        return self._hover_bg

    def set_hover_bg(self, color):
        self._hover_bg = QColor(color)
        self.update()

    hover_bg = pyqtProperty(QColor, get_hover_bg, set_hover_bg)

    def get_inactive_bg(self):
        return self._inactive_bg

    def set_inactive_bg(self, color):
        self._inactive_bg = QColor(color)
        self.update()

    inactive_bg = pyqtProperty(QColor, get_inactive_bg, set_inactive_bg)

    def get_border_color(self):
        return self._border_color

    def set_border_color(self, color):
        self._border_color = QColor(color)
        self.update()

    border_color = pyqtProperty(QColor, get_border_color, set_border_color)

    def get_hover_border_color(self):
        return self._hover_border_color

    def set_hover_border_color(self, color):
        self._hover_border_color = QColor(color)
        self.update()

    hover_border_color = pyqtProperty(
        QColor, get_hover_border_color, set_hover_border_color
    )

    def get_inactive_border_color(self):
        return self._inactive_border_color

    def set_inactive_border_color(self, color):
        self._inactive_border_color = QColor(color)
        self.update()

    inactive_border_color = pyqtProperty(
        QColor, get_inactive_border_color, set_inactive_border_color
    )

    def get_text_selected(self):
        return self._text_selected

    def set_text_selected(self, color):
        self._text_selected = QColor(color)
        self.update()

    text_selected = pyqtProperty(QColor, get_text_selected, set_text_selected)

    def get_text_inactive(self):
        return self._text_inactive

    def set_text_inactive(self, color):
        self._text_inactive = QColor(color)
        self.update()

    text_inactive = pyqtProperty(QColor, get_text_inactive, set_text_inactive)

    def get_dirty_dot(self):
        return self._dirty_dot

    def set_dirty_dot(self, color):
        self._dirty_dot = QColor(color)
        self.update()

    dirty_dot = pyqtProperty(QColor, get_dirty_dot, set_dirty_dot)

    def get_readonly_color(self):
        return self._readonly_color

    def set_readonly_color(self, color):
        self._readonly_color = QColor(color)
        self.update()

    readonly_color = pyqtProperty(QColor, get_readonly_color, set_readonly_color)

    def get_deleted_color(self):
        return self._deleted_color

    def set_deleted_color(self, color):
        self._deleted_color = QColor(color)
        self.update()

    deleted_color = pyqtProperty(QColor, get_deleted_color, set_deleted_color)

    def get_git_modified_color(self):
        return self._git_modified_color

    def set_git_modified_color(self, color):
        self._git_modified_color = QColor(color)
        self.update()

    git_modified_color = pyqtProperty(QColor, get_git_modified_color, set_git_modified_color)

    def get_git_added_color(self):
        return self._git_added_color

    def set_git_added_color(self, color):
        self._git_added_color = QColor(color)
        self.update()

    git_added_color = pyqtProperty(QColor, get_git_added_color, set_git_added_color)

    def _connect_git_status(self) -> None:
        """Follow the shared git status snapshot used by the Solution Explorer."""
        try:
            from editor.utils.git_control.status_service import get_status_service

            service = get_status_service()
            service.statuses_updated.connect(self.apply_git_statuses)
            self.apply_git_statuses(service.repo_root(), service.snapshot())
        except Exception as exc:
            logger.debug("Tab git colours unavailable: %s", exc)

    def apply_git_statuses(self, repo_root: str, snapshot: dict) -> None:
        """Rebuild the per-file git status index and repaint the tabs.

        Args:
            repo_root: Repository working directory of the snapshot.
            snapshot: Repo-relative path to status code (``M``, ``A``, ``U``).
        """
        from editor.utils.explorer.vcs_colors import build_status_index

        index = build_status_index(repo_root, snapshot) if repo_root and snapshot else {}
        if index != self._vcs_index:
            self._vcs_index = index
            self.update()

    def git_status_kind(self, index: int) -> Optional[str]:
        """Return ``"modified"``, ``"added"`` or ``None`` for the file in tab *index*.

        Args:
            index: Tab index.

        Returns:
            The git change kind of the tab's file, if it has one.
        """
        path = self._tab_file_path(index)
        if not path or not self._vcs_index:
            return None
        return self._vcs_index.get(os.path.normcase(os.path.normpath(os.path.abspath(path))))

    def get_border_bottom(self):
        return self._border_bottom

    def set_border_bottom(self, color):
        self._border_bottom = QColor(color)
        self.update()

    border_bottom = pyqtProperty(QColor, get_border_bottom, set_border_bottom)

    def set_chrome_style(self, style: str) -> None:
        """Switch the selected-tab marker between the modern line and the classic underline.

        The classic chrome paints the thick, full-width underline of 2020-era IntelliJ editor tabs.

        Args:
            style: ``CHROME_MODERN`` or ``CHROME_CLASSIC``.
        """
        self._underline_width = (
            self.CLASSIC_UNDERLINE_WIDTH if style == CHROME_CLASSIC else 0
        )
        self.update()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        index = self.tabAt(event.position().toPoint())
        if index != self._hover_index:
            self._hover_index = index
            self._sync_close_buttons(update_geometry=False)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hover_index = -1
        self._sync_close_buttons(update_geometry=False)

    def _sync_close_buttons(self, update_geometry=True):
        if getattr(self, "_is_syncing", False) or not self.tabsClosable():
            return

        self._is_syncing = True
        current_idx = self.currentIndex()

        for i in range(self.count()):
            button = self.tabButton(i, QTabBar.ButtonPosition.RightSide)
            if not button:
                continue

            is_visible = i == current_idx or i == self._hover_index

            effect = button.graphicsEffect()
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(button)
                button.setGraphicsEffect(effect)

            effect.setOpacity(1.0 if is_visible else 0.0)
            button.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents, not is_visible
            )

            if update_geometry:
                rect = self.tabRect(i)
                if not rect.isNull():
                    new_geo = self._close_button_rect(rect)
                    if button.geometry() != new_geo:
                        button.setGeometry(new_geo)
                    button.raise_()

        self._is_syncing = False
        win = self.window()
        if win is not None and hasattr(win, "update_editor_visibility"):
            win.update_editor_visibility()

    def _on_current_changed(self):
        QTimer.singleShot(0, self._sync_close_buttons)

    def tabLayoutChange(self):
        super().tabLayoutChange()
        self._on_current_changed()
        self.rebuild_dirty_indices()
        self.rebuild_readonly_indices()

    def tabInserted(self, index):
        super().tabInserted(index)
        self._sync_close_buttons()
        # The tab's file (and so its icon) may only be known right after insertion.
        QTimer.singleShot(0, self._relayout)

    def tabRemoved(self, index):
        super().tabRemoved(index)
        self._sync_close_buttons()
        self.rebuild_readonly_indices()

    def changeEvent(self, event):
        if getattr(self, "_in_change_event", False):
            return
        self._in_change_event = True
        try:
            super().changeEvent(event)
            if event.type() in (
                QEvent.Type.FontChange,
                QEvent.Type.StyleChange,
                QEvent.Type.PaletteChange,
            ):
                self._sync_close_buttons()
        finally:
            self._in_change_event = False

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        painter.fillRect(self.rect(), self.inactive_bg)

        selected_index = self.currentIndex()

        for i in range(self.count()):
            if i == selected_index:
                continue

            option = QStyleOptionTab()
            self.initStyleOption(option, i)
            is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)

            bg = self.hover_bg if is_hovered else self.inactive_bg
            border = (
                self.hover_border_color if is_hovered else self.inactive_border_color
            )

            self._draw_tab(painter, i, bg, border, False, option)

        if selected_index >= 0:
            option = QStyleOptionTab()
            self.initStyleOption(option, selected_index)
            self._draw_tab(
                painter,
                selected_index,
                self.selected_bg,
                self.border_color,
                True,
                option,
            )

    def _draw_tab(self, painter, index, bg_color, border_color, selected, option):
        rect = self.tabRect(index)
        if rect.isNull():
            return

        painter.save()

        painter.fillRect(rect, bg_color)

        pen = QPen(border_color)
        pen.setWidth(2)
        painter.setPen(pen)

        if selected and self._underline_width > 0:
            width = self._underline_width
            painter.fillRect(
                rect.left(), rect.bottom() - width + 1, rect.width(), width, border_color
            )
        elif selected:
            painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        else:
            painter.setPen(QPen(self.inactive_bg.lighter(110)))
            painter.drawLine(
                rect.right(), rect.top() + 4, rect.right(), rect.bottom() - 4
            )

        self._draw_tab_contents(painter, index, rect, selected)

        painter.restore()

    def _close_button_rect(self, rect: QRect) -> QRect:
        """Return where the close button sits inside tab *rect* (left of the dirty-dot slot).

        Args:
            rect: The tab rectangle.

        Returns:
            The close button geometry.
        """
        x = rect.x() + rect.width() - self.RIGHT_PADDING - self.DOT_SLOT - self.CLOSE_SIZE
        y = rect.center().y() - self.CLOSE_SIZE // 2
        return QRect(x, y, self.CLOSE_SIZE, self.CLOSE_SIZE)

    def _tab_file_path(self, index: int) -> Optional[str]:
        """Return the file shown by tab *index*, if the owning tab widget knows it.

        Args:
            index: Tab index.

        Returns:
            The file path, or ``None`` for non-file tabs.
        """
        parent = self._parent if self._parent is not None else self.parent()
        resolver = getattr(parent, "tab_file_path", None)
        if callable(resolver):
            try:
                return resolver(index)
            except (RuntimeError, IndexError):
                return None
        return None

    def is_tab_file_deleted(self, index: int) -> bool:
        """Return whether the file shown by tab *index* was deleted from disk.

        Args:
            index: Tab index.

        Returns:
            ``True`` when the tab's editor reports its file as deleted.
        """
        parent = self._parent if self._parent is not None else self.parent()
        widget = parent.widget(index) if parent is not None and hasattr(parent, "widget") else None
        for candidate in (widget, getattr(widget, "editor", None)):
            checker = getattr(candidate, "is_file_deleted", None)
            if callable(checker):
                try:
                    return bool(checker())
                except RuntimeError:
                    return False
        return False

    def tab_icon(self, index: int) -> QIcon:
        """Return the file-type icon of tab *index*.

        Code editors without a path (untitled buffers) use the generic file icon; tabs that do not
        show a file (welcome page, settings, tools) have no icon.

        Args:
            index: Tab index.

        Returns:
            The icon to draw, possibly null.
        """
        path = self._tab_file_path(index)
        if path:
            return file_type_icon(path)
        parent = self._parent if self._parent is not None else self.parent()
        widget = parent.widget(index) if parent is not None and hasattr(parent, "widget") else None
        if widget is not None and hasattr(widget, "is_dirty") and hasattr(widget, "isReadOnly"):
            return file_type_icon(self.tabText(index) or "untitled")
        return QIcon()

    def _draw_lock(self, painter: QPainter, x: int, center_y: int) -> None:
        """Draw the read-only padlock with its left edge at *x*.

        Args:
            painter: Active painter.
            x: Left edge of the lock.
            center_y: Vertical centre of the tab.
        """
        painter.save()
        pen = QPen(self._readonly_color)
        pen.setWidthF(1.5)
        painter.setPen(pen)
        lock_y = center_y - 2
        painter.drawRect(x, lock_y, self.LOCK_WIDTH - 2, 6)
        painter.drawArc(x + 1, lock_y - 3, self.LOCK_WIDTH - 4, 6, 0 * 16, 180 * 16)
        painter.restore()

    def _draw_tab_contents(self, painter: QPainter, index: int, rect: QRect, selected: bool) -> None:
        """Paint lock, file icon, title and dirty dot of one tab.

        Args:
            painter: Active painter.
            index: Tab index.
            rect: Tab rectangle.
            selected: Whether the tab is the current one.
        """
        center_y = rect.center().y()
        x = rect.left() + self.LEFT_PADDING

        if index in self._readonly_indices:
            self._draw_lock(painter, x, center_y)
            x += self.LOCK_WIDTH + self.ITEM_SPACING

        icon = self.tab_icon(index)
        if not icon.isNull():
            icon_rect = QRect(x, center_y - self.ICON_SIZE // 2, self.ICON_SIZE, self.ICON_SIZE)
            icon.paint(painter, icon_rect)
            x += self.ICON_SIZE + self.ITEM_SPACING

        # NOTE: QRect.right() is the last pixel (left + width - 1); use the exclusive edge so the
        # title gets exactly the width tabSizeHint() reserved for it and is not elided.
        right_limit = rect.x() + rect.width() - self.RIGHT_PADDING - self.DOT_SLOT
        if self.tabsClosable():
            right_limit -= self.CLOSE_SIZE + self.CLOSE_GAP
        text_rect = QRect(x, rect.top(), max(0, right_limit - x), rect.height())
        metrics = QFontMetrics(self.font())
        title = metrics.elidedText(self.tabText(index), Qt.TextElideMode.ElideRight, text_rect.width())
        font = QFont(self.font())
        git_kind = self.git_status_kind(index)
        if self.is_tab_file_deleted(index):
            # NOTE: deleted files keep their buffer; the struck-out red title flags them.
            font.setStrikeOut(True)
            painter.setPen(self._deleted_color)
        elif git_kind == "added":
            painter.setPen(self._git_added_color)
        elif git_kind == "modified":
            painter.setPen(self._git_modified_color)
        else:
            painter.setPen(self._text_selected if selected else self._text_inactive)
        painter.setFont(font)
        painter.drawText(
            text_rect,
            int((Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter).value),
            title,
        )

        if index in self._dirty_indices:
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._dirty_dot)
            dot_x = rect.x() + rect.width() - self.RIGHT_PADDING - self.DOT_SLOT // 2
            painter.drawEllipse(QPoint(dot_x, center_y), self.DOT_RADIUS, self.DOT_RADIUS)
            painter.restore()

    def tabSizeHint(self, index: int) -> QSize:
        """Return a tab size that fits lock, icon, title, close button and dirty-dot slot.

        Args:
            index: Tab index.

        Returns:
            The preferred tab size.
        """
        width = self.LEFT_PADDING
        if index in self._readonly_indices:
            width += self.LOCK_WIDTH + self.ITEM_SPACING
        if not self.tab_icon(index).isNull():
            width += self.ICON_SIZE + self.ITEM_SPACING
        width += self._title_width(self.tabText(index))
        if self.tabsClosable():
            width += self.CLOSE_GAP + self.CLOSE_SIZE
        width += self.DOT_SLOT + self.RIGHT_PADDING
        return QSize(width, self.TAB_HEIGHT)

    def _title_width(self, text: str) -> int:
        """Return the pixel width reserved for a tab title.

        Integer font metrics round fractional advances down, which made titles one pixel too wide
        for their slot and elided them; the fractional width is rounded up with a small margin.

        Args:
            text: The tab title.

        Returns:
            The width in pixels.
        """
        return math.ceil(QFontMetricsF(self.font()).horizontalAdvance(text)) + 2

    def minimumTabSizeHint(self, index: int) -> QSize:
        """Return the smallest useful tab size (decorations plus a short elided title).

        Args:
            index: Tab index.

        Returns:
            The minimum tab size.
        """
        full = self.tabSizeHint(index)
        title = self._title_width(self.tabText(index))
        short = self._title_width("M\u2026") * 2
        return QSize(full.width() - title + min(title, short), self.TAB_HEIGHT)

    def _relayout(self) -> None:
        """Ask the tab bar to recompute tab sizes after a decoration appeared or disappeared."""
        try:
            self.setIconSize(self.iconSize())
        except RuntimeError:
            return
        self.updateGeometry()
        self.update()

    def mark_dirty(self, index: int, is_dirty: bool) -> None:
        if is_dirty:
            self._dirty_indices.add(index)
        else:
            self._dirty_indices.discard(index)
        rect = self.tabRect(index)
        if not rect.isNull():
            self.update(rect)

    def mark_readonly(self, index: int, is_readonly: bool) -> None:
        changed = (index in self._readonly_indices) != bool(is_readonly)
        if is_readonly:
            self._readonly_indices.add(index)
        else:
            self._readonly_indices.discard(index)
        if changed:
            # The lock adds width to the tab, so its size must be recomputed.
            self._relayout()
            QTimer.singleShot(0, self._sync_close_buttons)
            return
        rect = self.tabRect(index)
        if not rect.isNull():
            self.update(rect)

    def _rebuild_indices(self, attr: str, target: set) -> None:
        target.clear()
        parent = self._parent if self._parent is not None else self.parent()
        if parent is None or not hasattr(parent, "count") or not hasattr(parent, "widget"):
            return
        for i in range(parent.count()):
            w = parent.widget(i)
            if w is not None and hasattr(w, attr):
                try:
                    if getattr(w, attr)():
                        target.add(i)
                except RuntimeError:
                    pass

    def rebuild_dirty_indices(self) -> None:
        self._rebuild_indices("is_dirty", self._dirty_indices)

    def rebuild_readonly_indices(self) -> None:
        before = set(self._readonly_indices)
        self._rebuild_indices("isReadOnly", self._readonly_indices)
        if before != self._readonly_indices:
            # Deferred: this also runs from tabLayoutChange, which must not re-enter layout.
            QTimer.singleShot(0, self._relayout)


class QDreamTabEditor(QTabWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabBar(DreamStudioIDETabBar(self))
        self.setTabsClosable(False)
        self.setMovable(True)
        self.setDocumentMode(True)

        self.setTabPosition(QTabWidget.TabPosition.North)
