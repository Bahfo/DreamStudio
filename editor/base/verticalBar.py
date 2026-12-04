from editor import *

from editor.base.chrome_style import CHROME_CLASSIC, CHROME_MODERN
from editor.widgets.QStripeButton import (
    STRIPE_ICON,
    STRIPE_LEFT,
    STRIPE_RIGHT,
    StripeButton,
)


class VerticalSidebar(QFrame):
    """A vertical sidebar that houses multiple buttons configured to a certain task.

    In the modern chrome the sidebar is a narrow column of icon buttons; in the classic chrome it
    becomes a tool-window stripe whose buttons carry rotated captions.

    Attributes:
        side: ``"left"`` or ``"right"``; decides the caption rotation in the classic chrome.
        chrome_style: Active chrome style.
        stripe_buttons: Buttons built from the JSON definition, in declaration order.
    """

    MODERN_WIDTH = 38
    MODERN_MARGINS: tuple[int, int, int, int] = (0, 5, 0, 5)
    MODERN_SPACING = 8
    CLASSIC_WIDTH = StripeButton.STRIPE_THICKNESS
    TRACK_PANEL_PREFIX = "panel:"

    BAR_POLICIES = {
        "compact": {
            "forbidden_ids": ["sep", "menu"],
            "max_items": 12,
            "required_ids": [],
        },
        "standard": {"forbidden_ids": [], "max_items": 15, "required_ids": []},
    }

    def __init__(self, master, json_file=None, bar_type="standard", side: str = "left"):
        super().__init__(master)
        self.master = master
        self.bar_type = bar_type if bar_type in self.BAR_POLICIES else "standard"
        self.side = side if side in ("left", "right") else "left"
        self.chrome_style = CHROME_MODERN
        self.stripe_buttons: list[StripeButton] = []
        self._tracked_panels: dict[StripeButton, str] = {}
        self._home_index: dict[StripeButton, int] = {}
        self._lent: set[StripeButton] = set()
        self._menus_api: Optional[QObject] = None

        self.setObjectName("VerticalSidebar")
        self.setProperty("side", self.side)
        self.setFrameShape(QFrame.Shape.Panel)
        self.setFixedWidth(self.MODERN_WIDTH)

        self.sidebar_layout = QVBoxLayout(self)
        self.sidebar_layout.setAlignment(
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
        )
        self.sidebar_layout.setContentsMargins(*self.MODERN_MARGINS)
        self.sidebar_layout.setSpacing(self.MODERN_SPACING)

        if json_file and os.path.exists(json_file):
            self._build_bar(json_file)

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
                size = tuple(item.get("size", [35, 35]))
                icon_size = tuple(item.get("icon_size", [28, 28]))

                callback_name = item.get("callback")
                callback_func = None
                if callback_name and hasattr(self.master, callback_name):
                    callback_func = getattr(self.master, callback_name)

                btn = StripeButton(
                    icon_path=icon_path,
                    tooltip=tooltip,
                    label=item.get("label", ""),
                    fixed_size=size,
                    icon_size=icon_size,
                    callback=callback_func,
                    classic_stripe=str(item.get("classic_stripe", "")),
                )
                if callback_func:
                    btn.setCheckable(True)
                    btn.setChecked(False)
                tracks = str(item.get("tracks", ""))
                if callback_func and tracks.startswith(self.TRACK_PANEL_PREFIX):
                    self._tracked_panels[btn] = tracks[len(self.TRACK_PANEL_PREFIX) :]
                self.stripe_buttons.append(btn)
                self._home_index[btn] = self.sidebar_layout.count()
                self.sidebar_layout.addWidget(btn)

            elif widget_id == "stretch":
                self.sidebar_layout.addStretch(1)

    def bind(self, vertical_menus_api: QObject) -> None:
        """Keep buttons declaring ``"tracks": "panel:<id>"`` checked while their panel is open.

        Args:
            vertical_menus_api: Panel controller emitting ``panel_visibility_changed``.
        """
        self._menus_api = vertical_menus_api
        vertical_menus_api.panel_visibility_changed.connect(
            lambda _panel, _visible: self.sync_states()
        )
        self.sync_states()

    def sync_states(self) -> None:
        """Mirror the visibility of every tracked panel on its button."""
        api = self._menus_api
        if api is None:
            return
        for btn, panel_id in self._tracked_panels.items():
            try:
                btn.setChecked(bool(api.is_visible(panel_id)))
            except RuntimeError:
                continue

    def lend_buttons(self, stripe: str) -> list[StripeButton]:
        """Hand the buttons declaring ``"classic_stripe": stripe`` over to another stripe.

        The caller re-parents the returned buttons; :meth:`return_buttons` puts them back.

        Args:
            stripe: Stripe name the buttons are declared for (``"bottom"``).

        Returns:
            The lent buttons in declaration order.
        """
        lent = [
            btn
            for btn in self.stripe_buttons
            if btn.classic_stripe == stripe and btn not in self._lent
        ]
        for btn in lent:
            self.sidebar_layout.removeWidget(btn)
            self._lent.add(btn)
        return lent

    def return_buttons(self, buttons: list[StripeButton]) -> None:
        """Re-insert lent buttons at the exact positions they were declared in.

        Args:
            buttons: Buttons previously returned by :meth:`lend_buttons`.
        """
        mode = STRIPE_ICON
        if self.chrome_style == CHROME_CLASSIC:
            mode = STRIPE_LEFT if self.side == "left" else STRIPE_RIGHT
        for btn in sorted(buttons, key=lambda b: self._home_index.get(b, 0)):
            if btn not in self._lent:
                continue
            self._lent.discard(btn)
            self.sidebar_layout.insertWidget(self._home_index.get(btn, 0), btn)
            btn.set_stripe_mode(mode)
            btn.show()

    def set_chrome_style(self, style: str) -> None:
        """Switch between the modern icon column and the classic captioned stripe.

        Args:
            style: ``CHROME_MODERN`` or ``CHROME_CLASSIC``.
        """
        classic = style == CHROME_CLASSIC
        self.chrome_style = CHROME_CLASSIC if classic else CHROME_MODERN
        stripe_mode = STRIPE_ICON
        if classic:
            stripe_mode = STRIPE_LEFT if self.side == "left" else STRIPE_RIGHT

        for btn in self.stripe_buttons:
            if btn in self._lent:
                continue
            btn.set_stripe_mode(stripe_mode)

        if classic:
            self.setFixedWidth(self.CLASSIC_WIDTH)
            self.sidebar_layout.setContentsMargins(0, 0, 0, 0)
            self.sidebar_layout.setSpacing(0)
        else:
            self.setFixedWidth(self.MODERN_WIDTH)
            self.sidebar_layout.setContentsMargins(*self.MODERN_MARGINS)
            self.sidebar_layout.setSpacing(self.MODERN_SPACING)

        self.setProperty("chrome", self.chrome_style)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
