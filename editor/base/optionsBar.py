from editor import *

from editor.utils.resource_path import resource_path
from editor.utils.icons import get_qicon

from editor.Ironica.utils.debug_frame import DebugControlFrame
from editor.widgets.QOptionsMenu import ToolbarMenuButton
from editor.widgets.QToolButton import ToolbarButton
from editor.widgets.QSeparator import Separator

logger = logging.getLogger(__name__)


class OptionsMenu(QFrame):
    BAR_POLICIES = {
        "compact": {
            "forbidden_ids": [],
            "max_items": 25,
            "required_ids": [],
        },
        "standard": {"forbidden_ids": [], "max_items": 30, "required_ids": []},
        "context_menu": {
            "forbidden_ids": [],
            "max_items": 10,
            "required_ids": [],
        },
    }

    def __init__(self, master, json_file=None, bar_type="standard"):
        super().__init__(master)
        self.master = master
        self.bar_type = bar_type if bar_type in self.BAR_POLICIES else "standard"

        self.setObjectName("OptionsMenu")
        self.setFrameShape(QFrame.Shape.Panel)
        self.setFixedHeight(28)

        self._menu_buttons: dict[str, ToolbarMenuButton] = {}
        self._menu_actions: dict[str, dict[str, QAction]] = {}

        # Items before the "stretch" entry may collapse into the overflow menu;
        # items after it stay pinned to the right edge.
        self._leading_items: list[tuple[QWidget, dict]] = []
        self._trailing_widgets: list[QWidget] = []
        self._after_stretch = False
        self._overflow_button: Optional[QToolButton] = None
        self._overflow_menu: Optional[QMenu] = None
        self._overflow_pending = False

        # NOTE: The bar must never dictate the window's minimum width; on small or
        # high-DPI screens that pushed the maximized window past the screen edge.
        self.setMinimumWidth(1)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

        self.optionsMenu_layout = QHBoxLayout(self)
        self.optionsMenu_layout.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.optionsMenu_layout.setContentsMargins(5, 0, 5, 0)
        self.optionsMenu_layout.setSpacing(8)

        if json_file and os.path.exists(json_file):
            self._build_bar(json_file)
        else:
            self._report_missing_config(json_file)
        self._build_overflow_button()

        self.debug_frame = DebugControlFrame(self.master)
        self.debug_frame.hide()

    def _report_missing_config(self, json_file) -> None:
        """Log and notify that the bar's JSON layout is missing, so the empty bar is explained.

        Args:
            json_file: Configured path, or None when no layout was given.
        """
        detail = f"'{json_file}' was not found" if json_file else "no layout file was given"
        logger.warning("Options bar (%s): %s; showing an empty bar.", self.bar_type, detail)
        try:
            from editor.utils.notifications.notification_manager import (
                get_notification_manager,
            )

            get_notification_manager().add_warning(
                "Toolbar Layout Missing",
                f"The {self.bar_type} toolbar is empty because {detail}.",
                "Options Bar",
            )
        except Exception:
            logger.debug("Could not report the missing options bar layout", exc_info=True)

    def _validate_config(self, menu_data: list) -> None:
        """Validates the entire JSON structure against the selected bar_type
        rules before any UI widgets are instantiated."""
        policy = self.BAR_POLICIES[self.bar_type]

        present_ids = [item.get("id") for item in menu_data if "id" in item]

        for forbidden in policy["forbidden_ids"]:
            if forbidden in present_ids:
                raise ValueError(
                    f"Strict Rule Violation: Bar type '{self.bar_type}' "
                    f"is forbidden from containing '{forbidden}' elements."
                )

        if len(menu_data) > policy["max_items"]:
            raise ValueError(
                f"Strict Rule Violation: Bar type '{self.bar_type}' "
                f"exceeds max item limit of {policy['max_items']} (found {len(menu_data)})."
            )

        for required in policy["required_ids"]:
            if required not in present_ids:
                raise ValueError(
                    f"Strict Rule Violation: Bar type '{self.bar_type}' "
                    f"requires at least one '{required}' element."
                )

    def _build_bar(self, json_file):
        """Reads JSON contents, runs strict validations, and maps components."""
        try:
            with open(json_file, "r", encoding="utf-8") as file:
                menu_data = json.load(file)
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON file: {e}")
            return

        try:
            self._validate_config(menu_data)
        except ValueError as error:
            print(f"UI Generation Aborted: {error}")
            return

        for item in menu_data:
            widget_id = item.get("id")

            if widget_id == "btn":
                icon_path = item.get("icon_path", "")
                tooltip = item.get("tooltip", "")
                size = tuple(item.get("size", [26, 26]))
                icon_size = tuple(item.get("icon_size", [16, 16]))
                text = item.get("text", "")

                callback_name = item.get("callback")
                callback_func = None
                if callback_name and hasattr(self.master, callback_name):
                    callback_func = getattr(self.master, callback_name)

                btn = ToolbarButton(
                    icon_path=icon_path,
                    tooltip=tooltip,
                    fixed_size=size,
                    icon_size=icon_size,
                    callback=callback_func,
                    text=text,
                )
                self.optionsMenu_layout.addWidget(btn)
                self._track_item(btn, item)

                if tooltip == "Debug Current File":
                    self._debug_button = btn

            elif widget_id == "sep":
                width = item.get("width", 1)
                height = item.get("height", 24)

                sep = Separator(_width=width, _height=height)
                self.optionsMenu_layout.addWidget(sep)
                self._track_item(sep, item)

            elif widget_id == "menu":
                text = item.get("text", "")
                icon_path = item.get("icon_path", None)
                tooltip = item.get("tooltip", "")
                size = tuple(item.get("size", [100, 30]))
                icon_size = tuple(item.get("icon_size", [16, 16]))

                menu_btn = ToolbarMenuButton(
                    text=text,
                    icon_path=icon_path,
                    tooltip=tooltip,
                    fixed_size=size,
                    icon_size=icon_size,
                )

                self._menu_buttons[text] = menu_btn

                menu_actions: dict[str, QAction] = {}
                for option in item.get("options", []):
                    if option.get("type") == "separator":
                        menu_btn.menu.addSeparator()
                    else:
                        opt_text = option.get("text", "")
                        opt_icon = option.get("icon_path", None)
                        opt_shortcut = option.get("shortcut", "")
                        opt_callback = option.get("callback")

                        action = QAction(opt_text, menu_btn.menu)
                        if opt_icon and os.path.exists(resource_path(opt_icon)):
                            action.setIcon(QIcon(resource_path(opt_icon)))
                        if opt_shortcut:
                            action.setShortcut(opt_shortcut)

                        if opt_callback and hasattr(self.master, opt_callback):
                            action.triggered.connect(getattr(self.master, opt_callback))

                        menu_btn.menu.addAction(action)
                        menu_actions[opt_text] = action

                self._menu_actions[text] = menu_actions
                menu_btn.menu.setTitle(text.strip() or tooltip)

                self.optionsMenu_layout.addWidget(menu_btn)
                self._track_item(menu_btn, item)

            elif widget_id == "stretch":
                size = item.get("int", 1)
                self._overflow_index = self.optionsMenu_layout.count()
                self.optionsMenu_layout.addStretch(size)
                self._after_stretch = True

            elif widget_id == "frame":
                self.frame = QHBoxLayout()
                self.frame.setContentsMargins(0, 0, 0, 0)
                self.optionsMenu_layout.addLayout(self.frame)

    # ------------------------------------------------------------------
    # Overflow handling
    # ------------------------------------------------------------------
    def _track_item(self, widget: QWidget, item: dict) -> None:
        """Remember a bar widget so it can take part in overflow handling.

        Args:
            widget: The widget that was added to the bar.
            item: The JSON entry it was built from.
        """
        if self._after_stretch:
            self._trailing_widgets.append(widget)
        else:
            self._leading_items.append((widget, item))

    def _build_overflow_button(self) -> None:
        """Create the hidden "»" button that hosts items which do not fit."""
        self._overflow_menu = QMenu(self)
        self._overflow_menu.aboutToShow.connect(self._populate_overflow_menu)

        button = QToolButton(self)
        button.setObjectName("OptionsOverflowButton")
        button.setText("\u00bb")
        button.setToolTip("More actions")
        button.setAutoRaise(True)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setMenu(self._overflow_menu)
        button.setFixedSize(26, 26)
        button.setStyleSheet(
            "QToolButton#OptionsOverflowButton::menu-indicator { image: none; width: 0px; }"
        )
        button.hide()

        index = getattr(self, "_overflow_index", self.optionsMenu_layout.count())
        self.optionsMenu_layout.insertWidget(index, button)
        self._overflow_button = button

    def _hidden_items(self) -> list[tuple[QWidget, dict]]:
        """Return the leading items currently collapsed into the overflow menu.

        Returns:
            The overflowed widgets with their JSON entries, in bar order.
        """
        return [
            (widget, item)
            for widget, item in self._leading_items
            if getattr(widget, "_overflowed", False)
        ]

    def _populate_overflow_menu(self) -> None:
        """Fill the overflow menu with the collapsed items' actions."""
        menu = self._overflow_menu
        if menu is None:
            return
        menu.clear()
        pending_separator = False
        for widget, item in self._hidden_items():
            kind = item.get("id")
            if kind == "sep":
                pending_separator = bool(menu.actions())
                continue
            if pending_separator:
                menu.addSeparator()
                pending_separator = False
            if kind == "menu" and isinstance(widget, ToolbarMenuButton):
                menu.addMenu(widget.menu)
                continue
            label = (item.get("text") or "").strip() or item.get("tooltip", "")
            action = menu.addAction(widget.icon(), label)
            action.setEnabled(widget.isEnabled())
            action.triggered.connect(widget.click)

    def _schedule_overflow_update(self) -> None:
        """Coalesce overflow recomputation into the next event-loop turn."""
        if self._overflow_pending:
            return
        self._overflow_pending = True
        QTimer.singleShot(0, self._update_overflow)

    def _item_width(self, widget: QWidget) -> int:
        """Return the width a bar widget needs.

        Args:
            widget: A bar widget (visible or collapsed).

        Returns:
            Its preferred width in pixels.
        """
        if widget.minimumWidth() > 0 and widget.minimumWidth() == widget.maximumWidth():
            return widget.minimumWidth()
        return max(widget.sizeHint().width(), widget.minimumWidth())

    def _update_overflow(self) -> None:
        """Collapse trailing leading-items into the overflow menu until the bar fits."""
        self._overflow_pending = False
        button = self._overflow_button
        if button is None or not self._leading_items:
            return
        try:
            layout = self.optionsMenu_layout
            margins = layout.contentsMargins()
            spacing = max(0, layout.spacing())
            available = self.width() - margins.left() - margins.right()

            trailing = sum(
                self._item_width(w) + spacing for w in self._trailing_widgets
            )
            frame = getattr(self, "frame", None)
            if frame is not None:
                trailing += frame.sizeHint().width() + spacing

            widths = [self._item_width(w) + spacing for w, _ in self._leading_items]
            budget = available - trailing
            cut = len(widths)
            if sum(widths) > budget:
                budget -= button.width() + spacing
                used = 0
                cut = 0
                for width in widths:
                    if used + width > budget:
                        break
                    used += width
                    cut += 1
                while cut > 0 and self._leading_items[cut - 1][1].get("id") == "sep":
                    cut -= 1

            for index, (widget, _item) in enumerate(self._leading_items):
                overflowed = index >= cut
                widget._overflowed = overflowed
                if widget.isHidden() != overflowed:
                    widget.setVisible(not overflowed)
            button.setVisible(cut < len(self._leading_items))
        except RuntimeError:
            return

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Re-flow the bar into the overflow menu when its width changes.

        Args:
            event: The resize event.
        """
        super().resizeEvent(event)
        self._update_overflow()

    def showEvent(self, event: QShowEvent) -> None:
        """Re-flow the bar once it is shown with its real width.

        Args:
            event: The show event.
        """
        super().showEvent(event)
        self._schedule_overflow_update()

    def changeEvent(self, event: QEvent) -> None:
        """Re-flow the bar when fonts or styles change item sizes.

        Args:
            event: The change event.
        """
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._schedule_overflow_update()
