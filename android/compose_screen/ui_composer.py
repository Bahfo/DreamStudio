"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

The UI Composer tab skeleton: a full DreamStudio code editor for a
``.kv`` file on the left and an Android device preview on the right.
The composer forwards the editor's API and signals so every tab, menu
and save path treats it like a regular code editor tab, and publishes
the source through ``source_changed`` for a preview model to render.
"""

from __future__ import annotations

from typing import Any

from android.compose_screen.devices import (
    DEVICE_PROFILES,
    DeviceProfile,
    profile_by_name,
)
from android.compose_screen.phone_chassis import AndroidChassisPreview
from editor import *
from editor.Ironica.utils.minimap import MiniMapHostWidget
from editor.utils.resource_path import resource_path

VIEW_SPLIT = "split"
VIEW_CODE = "code"
VIEW_PREVIEW = "preview"


class UIComposer(QWidget):
    position_changed = pyqtSignal(int, int)
    dirty_state_changed = pyqtSignal(bool)
    source_changed = pyqtSignal(str)

    REFRESH_DELAY_MS = 250

    _session_profile: str = ""
    _session_landscape: bool = False

    def __init__(self, editor: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("UIComposer")
        self._editor = editor
        self._live_update = True
        self._view_mode = VIEW_SPLIT
        self._disposed = False

        self._host = MiniMapHostWidget(editor, parent=self)
        self._host.position_changed.connect(self.position_changed.emit)
        self._host.dirty_state_changed.connect(self.dirty_state_changed.emit)

        self._preview = AndroidChassisPreview(self)
        self._preview.setStyleSheet("background-color: transparent;")
        self._preview.set_profile(profile_by_name(UIComposer._session_profile))
        self._preview.set_landscape(UIComposer._session_landscape)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(self.REFRESH_DELAY_MS)
        self._refresh_timer.timeout.connect(self.refresh_preview)

        self._build_ui()

        editor.textChanged.connect(self._on_text_changed)
        self.setFocusProxy(editor)

    def _build_ui(self) -> None:
        """Create the hotbar and the editor/preview splitter."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._toolbar = QFrame(self)
        self._toolbar.setObjectName("UIComposerToolbar")
        bar = QHBoxLayout(self._toolbar)
        bar.setContentsMargins(6, 3, 6, 3)
        bar.setSpacing(6)

        self.options_btn = self._icon_button(
            "assets/menus/squares.png", "Composer Options"
        )
        self.options_btn.setMenu(self._build_options_menu())
        self.reload_btn = self._icon_button(
            "assets/menus/hot_run.png", "Refresh Preview"
        )
        self.reload_btn.clicked.connect(self.refresh_preview)
        self.device_btn = self._icon_button(
            "assets/menus/devices.png", "Select Preview Device"
        )
        self.device_btn.setMenu(self._build_device_menu())

        bar.addWidget(self.options_btn)
        bar.addWidget(self.reload_btn)
        bar.addWidget(self.device_btn)
        bar.addStretch(1)
        layout.addWidget(self._toolbar)

        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.setObjectName("UIComposerSplitter")
        self._splitter.addWidget(self._host)
        self._splitter.addWidget(self._preview)
        self._splitter.setStretchFactor(0, 3)
        self._splitter.setStretchFactor(1, 2)
        self._splitter.setChildrenCollapsible(False)
        layout.addWidget(self._splitter, 1)

    def _icon_button(self, icon_path: str, tooltip: str) -> QToolButton:
        """Create a flat hotbar button."""
        button = QToolButton(self._toolbar)
        button.setIcon(QIcon(resource_path(icon_path)))
        button.setIconSize(QSize(18, 18))
        button.setFixedSize(QSize(26, 26))
        button.setAutoRaise(True)
        button.setToolTip(tooltip)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return button

    def _build_options_menu(self) -> QMenu:
        """Create the view and live-update menu."""
        menu = QMenu(self)
        self._view_group = QActionGroup(self)
        self._view_actions: dict[str, QAction] = {}
        for mode, text in (
            (VIEW_SPLIT, "Split View"),
            (VIEW_CODE, "Code Only"),
            (VIEW_PREVIEW, "Preview Only"),
        ):
            action = QAction(text, self, checkable=True)
            action.setChecked(mode == self._view_mode)
            action.triggered.connect(
                lambda _checked=False, m=mode: self.set_view_mode(m)
            )
            self._view_group.addAction(action)
            self._view_actions[mode] = action
            menu.addAction(action)
        menu.addSeparator()
        self.live_action = QAction("Live Update", self, checkable=True)
        self.live_action.setChecked(True)
        self.live_action.setToolTip("Refresh the preview while typing")
        self.live_action.toggled.connect(self.set_live_update)
        menu.addAction(self.live_action)
        return menu

    def _build_device_menu(self) -> QMenu:
        """Create the device and orientation menu."""
        menu = QMenu(self)
        self._device_group = QActionGroup(self)
        self._device_actions: dict[str, QAction] = {}

        for profile in DEVICE_PROFILES:
            label = f"{profile.name} ({int(profile.width_dp)} x {int(profile.height_dp)} dp)"
            action = QAction(label, self, checkable=True)
            action.setChecked(profile == self._preview.profile)
            action.triggered.connect(
                lambda _checked=False, p=profile: self.set_device(p)
            )
            self._device_group.addAction(action)
            self._device_actions[profile.name] = action
            menu.addAction(action)

        menu.addSeparator()
        self._orientation_group = QActionGroup(self)
        self.portrait_action = QAction("Portrait", self, checkable=True)
        self.landscape_action = QAction("Landscape", self, checkable=True)

        for action, landscape in (
            (self.portrait_action, False),
            (self.landscape_action, True),
        ):
            action.setChecked(landscape == self._preview.landscape)
            action.triggered.connect(
                lambda _checked=False, value=landscape: self.set_landscape(value)
            )
            self._orientation_group.addAction(action)
            menu.addAction(action)
        return menu

    @property
    def editor(self) -> QWidget:
        """Return the hosted ``CodeEditor``."""
        return self._editor

    @property
    def host(self) -> MiniMapHostWidget:
        """Return the ``MiniMapHostWidget`` that wraps the editor."""
        return self._host

    @property
    def preview(self) -> AndroidChassisPreview:
        """Return the device preview widget."""
        return self._preview

    @property
    def view_mode(self) -> str:
        """Return ``split``, ``code`` or ``preview``."""
        return self._view_mode

    @property
    def live_update(self) -> bool:
        """Return whether the preview refreshes while typing."""
        return self._live_update

    def set_minimap_visible(self, visible: bool) -> None:
        self._host.set_minimap_visible(visible)

    def set_view_mode(self, mode: str) -> None:
        """Show the editor, the preview, or both.

        Args:
            mode: ``split``, ``code`` or ``preview``.
        """
        if mode not in (VIEW_SPLIT, VIEW_CODE, VIEW_PREVIEW):
            return
        self._view_mode = mode
        self._host.setVisible(mode != VIEW_PREVIEW)
        self._preview.setVisible(mode != VIEW_CODE)
        action = self._view_actions.get(mode)
        if action is not None and not action.isChecked():
            action.setChecked(True)
        if mode != VIEW_PREVIEW:
            self._editor.setFocus()

    def set_live_update(self, enabled: bool) -> None:
        self._live_update = bool(enabled)
        if self.live_action.isChecked() != self._live_update:
            self.live_action.setChecked(self._live_update)
        if not self._live_update:
            self._refresh_timer.stop()

    def set_device(self, profile: DeviceProfile) -> None:
        self._preview.set_profile(profile)
        UIComposer._session_profile = profile.name
        action = self._device_actions.get(profile.name)
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def set_landscape(self, landscape: bool) -> None:
        self._preview.set_landscape(landscape)
        UIComposer._session_landscape = landscape
        action = self.landscape_action if landscape else self.portrait_action
        if not action.isChecked():
            action.setChecked(True)

    def refresh_preview(self) -> None:
        if self._disposed:
            return
        self._refresh_timer.stop()
        self.source_changed.emit(self._editor.text())
        self._preview.update()

    def dispose(self) -> None:
        """Stop pending work before the tab is destroyed."""
        self._disposed = True
        self._refresh_timer.stop()

    def _on_text_changed(self) -> None:
        """Schedule a debounced refresh when live update is on."""
        if self._live_update and not self._disposed:
            self._refresh_timer.start()

    def __getattr__(self, name: str) -> Any:
        host = self.__dict__.get("_host")
        if host is None:
            raise AttributeError(name)
        return getattr(host, name)
