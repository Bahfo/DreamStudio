"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Horizontal tool-window stripe shown above the status bar in the classic chrome, holding the
bottom tool windows (Terminal, Problems, Python Console, Event Log) the way 2020-era IntelliJ did.
"""

import json
import logging
import os
from typing import Optional

from PyQt6.QtCore import QEvent, QObject
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QWidget

from editor.base.chrome_style import CHROME_CLASSIC, CHROME_MODERN
from editor.widgets.QStripeButton import STRIPE_BOTTOM, StripeButton

logger = logging.getLogger(__name__)

TRACK_DOCK_PREFIX = "dock:"
TRACK_PANEL_PREFIX = "panel:"


class ToolWindowStripe(QFrame):
    """Bottom tool-window stripe built from a bar JSON definition.

    Entries use the sidebar schema (``btn`` / ``stretch``) plus ``label`` for the caption and an
    optional ``tracks`` key that keeps the button checked while its tool window is open:
    ``"dock:<attr>"`` follows a widget of the lower dock stack, ``"panel:<id>"`` a side panel.

    Attributes:
        master: Main window whose methods the button callbacks name.
        chrome_style: Active chrome style; the stripe is only visible in the classic chrome.
        stripe_buttons: Buttons in declaration order.
    """

    HEIGHT = StripeButton.STRIPE_THICKNESS - 6

    def __init__(self, master: QWidget, json_file: Optional[str] = None) -> None:
        super().__init__(master)
        self.master = master
        self.chrome_style = CHROME_MODERN
        self.stripe_buttons: list[StripeButton] = []
        self._tracks: dict[StripeButton, str] = {}
        self._lower_dock: Optional[QWidget] = None

        self.setObjectName("ToolWindowStripe")
        self.setFixedHeight(self.HEIGHT)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        if json_file and os.path.exists(json_file):
            self._build_bar(json_file)
        self.setVisible(False)

    def _build_bar(self, json_file: str) -> None:
        """Create the stripe buttons declared in *json_file*.

        Args:
            json_file: Path to the bar JSON definition.
        """
        try:
            with open(json_file, "r", encoding="utf-8") as file:
                entries = json.load(file)
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Bottom stripe not built from %s: %s", json_file, exc)
            return

        for item in entries:
            widget_id = item.get("id")
            if widget_id == "stretch":
                self._layout.addStretch(1)
                continue
            if widget_id != "btn":
                continue

            callback_name = item.get("callback")
            callback = None
            if callback_name and hasattr(self.master, callback_name):
                callback = getattr(self.master, callback_name)

            btn = StripeButton(
                icon_path=item.get("icon_path", ""),
                tooltip=item.get("tooltip", ""),
                label=item.get("label", ""),
                callback=callback,
            )
            btn.setObjectName("ToolWindowStripeButton")
            tracks = item.get("tracks")
            if tracks:
                btn.setCheckable(True)
                self._tracks[btn] = str(tracks)
                btn.clicked.connect(lambda _checked=False: self.sync_states())
            btn.set_stripe_mode(STRIPE_BOTTOM)
            self.stripe_buttons.append(btn)
            self._layout.addWidget(btn)

    def bind(
        self, lower_dock: QWidget, vertical_menus_api: Optional[QObject] = None
    ) -> None:
        """Follow the lower dock and the side panels so tracked buttons mirror their state.

        Args:
            lower_dock: The ``UtilsContainer`` hosting the terminal and problems pages.
            vertical_menus_api: Panel controller emitting ``panel_visibility_changed``.
        """
        self._lower_dock = lower_dock
        lower_dock.installEventFilter(self)
        stack = getattr(lower_dock, "_stack", None)
        if stack is not None:
            stack.currentChanged.connect(lambda _index: self.sync_states())
        if vertical_menus_api is not None:
            vertical_menus_api.panel_visibility_changed.connect(
                lambda _panel, _visible: self.sync_states()
            )
        self.sync_states()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Re-sync tracked buttons when the lower dock is shown or hidden.

        Args:
            obj: Watched object.
            event: Delivered event.

        Returns:
            Always ``False``; the event continues to its target.
        """
        if obj is self._lower_dock and event.type() in (
            QEvent.Type.Show,
            QEvent.Type.Hide,
        ):
            self.sync_states()
        return super().eventFilter(obj, event)

    def sync_states(self) -> None:
        """Check every tracked button whose tool window is currently open."""
        for btn, tracks in self._tracks.items():
            try:
                btn.setChecked(self._is_open(tracks))
            except RuntimeError:
                continue

    def _is_open(self, tracks: str) -> bool:
        """Return ``True`` when the tool window named by *tracks* is open.

        Args:
            tracks: ``"dock:<attr>"`` or ``"panel:<id>"``.

        Returns:
            The open state; unknown targets count as closed.
        """
        if tracks.startswith(TRACK_DOCK_PREFIX):
            dock = self._lower_dock
            if dock is None or not dock.isVisible():
                return False
            target = getattr(dock, tracks[len(TRACK_DOCK_PREFIX) :], None)
            stack = getattr(dock, "_stack", None)
            return (
                target is not None
                and stack is not None
                and stack.currentWidget() is target
            )
        if tracks.startswith(TRACK_PANEL_PREFIX):
            hero = getattr(self.master, "hero_window", None)
            api = getattr(hero, "_vertical_menus_api", None)
            if api is None:
                return False
            return bool(api.is_visible(tracks[len(TRACK_PANEL_PREFIX) :]))
        return False

    def set_chrome_style(self, style: str) -> None:
        """Show the stripe in the classic chrome and hide it in the modern one.

        Args:
            style: ``CHROME_MODERN`` or ``CHROME_CLASSIC``.
        """
        self.chrome_style = CHROME_CLASSIC if style == CHROME_CLASSIC else CHROME_MODERN
        self.setVisible(self.chrome_style == CHROME_CLASSIC)
        self.sync_states()
