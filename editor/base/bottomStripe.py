"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Horizontal tool-window stripe shown above the status bar in the classic chrome, holding the
bottom tool windows (Terminal, Problems, Python Console, Event Log).
Sidebar buttons declaring ``"classic_stripe": "bottom"`` are moved into it, not duplicated.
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
    STRIPE_NAME = "bottom"

    HEIGHT = StripeButton.STRIPE_THICKNESS - 6

    def __init__(self, master: QWidget, json_file: Optional[str] = None) -> None:
        super().__init__(master)
        self.master = master
        self.chrome_style = CHROME_MODERN
        self.stripe_buttons: list[StripeButton] = []
        self._tracks: dict[StripeButton, str] = {}
        self._lower_dock: Optional[QWidget] = None
        self._slots: list[tuple[QWidget, str, str]] = []
        self._sidebars: list[QWidget] = []
        self._adopted: dict[QWidget, list[StripeButton]] = {}
        self._sync_connected: set[StripeButton] = set()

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
            if widget_id == "slot":
                placeholder = QWidget(self)
                placeholder.setFixedSize(0, 0)
                placeholder.hide()
                self._layout.addWidget(placeholder)
                self._slots.append(
                    (
                        placeholder,
                        str(item.get("tooltip", "")),
                        str(item.get("tracks", "")),
                    )
                )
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
        self,
        lower_dock: QWidget,
        vertical_menus_api: Optional[QObject] = None,
        sidebars: Optional[list[QWidget]] = None,
    ) -> None:
        """Follow the lower dock and the side panels so tracked buttons mirror their state.

        Args:
            lower_dock: The ``UtilsContainer`` hosting the terminal and problems pages.
            vertical_menus_api: Panel controller emitting ``panel_visibility_changed``.
            sidebars: Sidebars that lend their ``"classic_stripe": "bottom"`` buttons.
        """
        self._sidebars = list(sidebars or [])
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

    def buttons(self) -> list[StripeButton]:
        """Return every button currently on the stripe, adopted ones included, in layout order.

        Returns:
            The buttons from left to right.
        """
        found = []
        for index in range(self._layout.count()):
            widget = self._layout.itemAt(index).widget()
            if isinstance(widget, StripeButton):
                found.append(widget)
        return found

    def _adopt_buttons(self) -> None:
        """Move the sidebar buttons named by the slots onto the stripe."""
        for sidebar in self._sidebars:
            if sidebar in self._adopted or not hasattr(sidebar, "lend_buttons"):
                continue
            lent = sidebar.lend_buttons(self.STRIPE_NAME)
            self._adopted[sidebar] = lent
            by_tooltip = {btn.toolTip(): btn for btn in lent}
            for placeholder, tooltip, tracks in self._slots:
                btn = by_tooltip.pop(tooltip, None)
                if btn is None:
                    continue
                self._layout.insertWidget(self._layout.indexOf(placeholder), btn)
                btn.set_stripe_mode(STRIPE_BOTTOM)
                btn.show()
                if tracks:
                    btn.setCheckable(True)
                    self._tracks[btn] = tracks
                    if btn not in self._sync_connected:
                        btn.clicked.connect(lambda _checked=False: self.sync_states())
                        self._sync_connected.add(btn)
            for orphan in by_tooltip.values():
                logger.warning("No bottom-stripe slot for '%s'", orphan.toolTip())
                self._layout.insertWidget(self._layout.count(), orphan)
                orphan.set_stripe_mode(STRIPE_BOTTOM)
                orphan.show()

    def _return_buttons(self) -> None:
        """Give every adopted button back to the sidebar it came from."""
        for sidebar, lent in self._adopted.items():
            for btn in lent:
                self._layout.removeWidget(btn)
                if self._tracks.pop(btn, None) is not None:
                    btn.setChecked(False)
            sidebar.return_buttons(lent)
        self._adopted.clear()

    def set_chrome_style(self, style: str) -> None:
        """Show the stripe in the classic chrome and hide it in the modern one.

        The classic chrome moves the lent sidebar buttons into their slots; the modern chrome
        returns them to the exact sidebar positions they were declared in.

        Args:
            style: ``CHROME_MODERN`` or ``CHROME_CLASSIC``.
        """
        self.chrome_style = CHROME_CLASSIC if style == CHROME_CLASSIC else CHROME_MODERN
        if self.chrome_style == CHROME_CLASSIC:
            self._adopt_buttons()
        else:
            self._return_buttons()
        self.setVisible(self.chrome_style == CHROME_CLASSIC)
        self.sync_states()
