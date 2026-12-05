"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

The in-editor Welcome tab: quick actions and the release notes rendered from
``assets/whats_new.md``, styled from the active IDE theme in every dark and light variant.
"""

from editor import *
from editor.utils.resource_path import resource_path
from editor.utils.theme import extract_rule_value

logger = logging.getLogger(__name__)

_WHATS_NEW_FILE = "assets/whats_new.md"
_LOGO_FILE = "assets/ds_gray.png"
_LOGO_SIZE = 36
_NO_NOTES_TEXT = "No release notes are currently available."

_HEADING_POINT_SIZES = {1: 16, 2: 13, 3: 11}

_FALLBACK_TOKENS = {
    "dark": {
        "bg": "#3C3F41",
        "fg": "#BBBBBB",
        "accent": "#4A88C7",
        "separator": "#323232",
    },
    "light": {
        "bg": "#F2F2F2",
        "fg": "#1E1E1E",
        "accent": "#0066B8",
        "separator": "#D1D1D1",
    },
}


def _blend(front: QColor, back: QColor, amount: float) -> QColor:
    """Mix *front* towards *back*.

    Args:
        front: Colour kept at ``amount == 0``.
        back: Colour reached at ``amount == 1``.
        amount: Mix ratio in ``[0, 1]``.

    Returns:
        The blended colour.
    """
    ratio = max(0.0, min(1.0, amount))
    return QColor(
        round(front.red() + (back.red() - front.red()) * ratio),
        round(front.green() + (back.green() - front.green()) * ratio),
        round(front.blue() + (back.blue() - front.blue()) * ratio),
    )


class IDEStartPage(QWidget):
    """Welcome tab shown inside the editor area.

    The page carries no colours of its own: it reads them from the IDE theme (canvas, text,
    accent, separators and the dialog-button rules every theme defines) and is re-coloured
    through the ``apply_theme(bg, fg, sel)`` hook that ``EditorAPI._retheme_tabs`` calls on
    every theme switch.

    Attributes:
        whats_new_file: Path of the release-notes Markdown file.
        whats_new_browser: Browser rendering the release notes.
        new_project_button: Opens the solution start window on the Create page.
        open_recent_button: Opens the solution start window on the Recent page.
        _markdown: Release-notes Markdown currently shown.
        _tokens: Theme colours currently applied, keyed by role.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Build the page and apply the current IDE theme.

        Args:
            parent: Owning widget, normally the editor tab widget.
        """
        super().__init__(parent)
        self.setObjectName("IDEStartPage")
        self.setWindowTitle("DreamStudio IDE")

        self.whats_new_file = Path(resource_path(_WHATS_NEW_FILE))
        self._markdown = ""
        self._tokens: dict[str, str] = {}

        self._setup_ui()
        self._load_whats_new()
        self.refresh_theme()

    # ------------------------------------------------------------------ layout

    def _setup_ui(self) -> None:
        """Create the header, quick actions and release-notes sections."""
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(32, 28, 32, 28)
        self._layout.setSpacing(0)

        self._create_header()
        self._layout.addSpacing(20)
        self._add_separator()
        self._layout.addSpacing(16)
        self._create_quick_actions()
        self._layout.addSpacing(20)
        self._add_separator()
        self._layout.addSpacing(16)
        self._create_whats_new()

    def _create_header(self) -> None:
        """Create the logo, product name and tagline."""
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)

        self._welcome_icon = QLabel(self)
        self._welcome_icon.setObjectName("WelcomeLogo")
        self._welcome_icon.setFixedSize(_LOGO_SIZE, _LOGO_SIZE)
        pixmap = QPixmap(resource_path(_LOGO_FILE))
        if not pixmap.isNull():
            self._welcome_icon.setPixmap(
                pixmap.scaled(
                    _LOGO_SIZE,
                    _LOGO_SIZE,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)

        self.welcome_label = QLabel("DreamStudio IDE", self)
        self.welcome_label.setObjectName("WelcomeTitle")

        self._subtitle = QLabel("Editing Enhanced Experience", self)
        self._subtitle.setObjectName("WelcomeSubtitle")

        titles.addWidget(self.welcome_label)
        titles.addWidget(self._subtitle)

        header.addWidget(self._welcome_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addLayout(titles)
        header.addStretch(1)
        self._layout.addLayout(header)

    def _add_separator(self) -> None:
        """Append a one-pixel themed separator line."""
        separator = QFrame(self)
        separator.setObjectName("WelcomeSeparator")
        separator.setFrameShape(QFrame.Shape.NoFrame)
        separator.setFixedHeight(1)
        self._layout.addWidget(separator)

    def _section_title(self, text: str) -> QLabel:
        """Create a section heading label.

        Args:
            text: Heading text.

        Returns:
            The heading label.
        """
        label = QLabel(text, self)
        label.setObjectName("WelcomeSectionTitle")
        return label

    def _create_quick_actions(self) -> None:
        """Create the New Project / Open Recent Project actions."""
        self._layout.addWidget(self._section_title("Start"))
        self._layout.addSpacing(10)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(10)

        self.new_project_button = QPushButton("New Project", self)
        self.new_project_button.setObjectName("WelcomePrimaryButton")
        self.new_project_button.setToolTip("Create a new solution from a template")

        self.open_recent_button = QPushButton("Open Recent Project", self)
        self.open_recent_button.setObjectName("WelcomeSecondaryButton")
        self.open_recent_button.setToolTip("Open a recent or existing solution")

        for button in (self.new_project_button, self.open_recent_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumSize(150, 28)
            buttons.addWidget(button)
        buttons.addStretch(1)

        self.new_project_button.clicked.connect(self._new_project)
        self.open_recent_button.clicked.connect(self._open_recent_project)

        self._layout.addLayout(buttons)

    def _create_whats_new(self) -> None:
        """Create the release-notes browser."""
        self._layout.addWidget(self._section_title("What's New"))
        self._layout.addSpacing(6)

        self.whats_new_browser = QTextBrowser(self)
        self.whats_new_browser.setObjectName("WelcomeWhatsNew")
        self.whats_new_browser.setOpenExternalLinks(True)
        self.whats_new_browser.setOpenLinks(True)
        self.whats_new_browser.setFrameShape(QFrame.Shape.NoFrame)
        self.whats_new_browser.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._layout.addWidget(self.whats_new_browser, 1)

    # ------------------------------------------------------------ release notes

    def _load_whats_new(self) -> None:
        """Read the release-notes Markdown and render it."""
        if self.whats_new_file.is_file():
            try:
                self._markdown = self.whats_new_file.read_text(encoding="utf-8")
            except OSError as exc:
                logger.warning("Could not read %s: %s", self.whats_new_file, exc)
                self._markdown = _NO_NOTES_TEXT
            self.whats_new_browser.document().setBaseUrl(
                QUrl.fromLocalFile(str(self.whats_new_file.resolve().parent) + "/")
            )
        else:
            self._markdown = _NO_NOTES_TEXT
        self._render_markdown()

    def _render_markdown(self) -> None:
        """Render the release notes with the current theme's link colour and the IDE font."""
        accent = self._tokens.get("accent", "")
        link_rule = f"a {{ color: {accent}; }}" if accent else ""
        self.whats_new_browser.document().setDefaultStyleSheet(
            "h1, h2, h3 { font-weight: normal; } "
            "code, pre { font-family: monospace; } " + link_rule
        )
        self.whats_new_browser.setMarkdown(self._markdown)
        self._normalize_markdown_fonts()

    def _normalize_markdown_fonts(self) -> None:
        """Give headings the IDE font at fixed sizes and paragraphs even spacing."""
        document = self.whats_new_browser.document()
        family = self.font().family()
        block = document.begin()

        while block.isValid():
            cursor = QTextCursor(block)
            block_format = block.blockFormat()
            heading_level = block_format.headingLevel()

            block_format.setTopMargin(6)
            block_format.setBottomMargin(6)
            block_format.setLineHeight(
                125,
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )

            if heading_level in _HEADING_POINT_SIZES:
                block_format.setTopMargin(14)
                cursor.setBlockFormat(block_format)
                cursor.select(QTextCursor.SelectionType.BlockUnderCursor)

                char_format = QTextCharFormat()
                char_format.setFont(
                    QFont(
                        family,
                        _HEADING_POINT_SIZES[heading_level],
                        QFont.Weight.Normal,
                    )
                )
                cursor.mergeCharFormat(char_format)
            else:
                cursor.setBlockFormat(block_format)

            block = block.next()

    # ------------------------------------------------------------------- theme

    def _theme_source(self) -> str:
        """Return the stylesheet of the IDE theme in effect for this page."""
        window = self.window()
        if window is not None and window is not self:
            qss = window.styleSheet()
            if qss:
                return qss
        app = QApplication.instance()
        return app.styleSheet() if app is not None else ""

    def _window_token(self, name: str) -> str:
        """Return a colour the main window extracted from its theme, or ``""``.

        Args:
            name: Attribute name on the main window (``_qss_bg``, ``_qss_fg``...).

        Returns:
            The colour string.
        """
        window = self.window()
        value = getattr(window, name, "") if window is not self else ""
        return value if isinstance(value, str) else ""

    def refresh_theme(self) -> None:
        """Re-read the IDE theme and restyle the page."""
        bg = self._window_token("_qss_bg")
        fg = self._window_token("_qss_fg")
        sel = self._window_token("_qss_sel")
        if not bg or not fg:
            palette = self.palette()
            bg = bg or palette.color(QPalette.ColorRole.Window).name()
            fg = fg or palette.color(QPalette.ColorRole.WindowText).name()
        self.apply_theme(bg, fg, sel)

    def apply_theme(self, bg: str, fg: str, sel: str = "") -> None:
        """Restyle the page for the IDE theme (called by ``EditorAPI._retheme_tabs``).

        Args:
            bg: Theme canvas colour.
            fg: Theme text colour.
            sel: Theme selection colour (used as the accent fallback).
        """
        self._tokens = self._resolve_tokens(bg, fg, sel)
        self.setStyleSheet(self._build_stylesheet(self._tokens))
        self._render_markdown()

    def _resolve_tokens(self, bg: str, fg: str, sel: str) -> dict[str, str]:
        """Derive every colour role of the page from the active IDE theme.

        Args:
            bg: Theme canvas colour.
            fg: Theme text colour.
            sel: Theme selection colour.

        Returns:
            Mapping of role name to colour (or border) value.
        """
        bg_color = QColor(bg)
        fg_color = QColor(fg)
        mode = "dark" if bg_color.isValid() and bg_color.lightness() < 128 else "light"
        fallback = _FALLBACK_TOKENS[mode]
        if not bg_color.isValid():
            bg_color = QColor(fallback["bg"])
        if not fg_color.isValid():
            fg_color = QColor(fallback["fg"])

        qss = self._theme_source()
        primary = r"QDialog\s+QPushButton:default"
        secondary = r"QDialog\s+QPushButton"

        def rule(selector: str, prop: str, default: str) -> str:
            return extract_rule_value(qss, selector, prop) or default

        accent = (
            extract_rule_value(qss, r"QSplitter::handle:pressed", "background-color")
            or sel
            or fallback["accent"]
        )
        secondary_bg = rule(secondary, "background-color", bg_color.name())
        secondary_border = rule(secondary, "border", f"1px solid {accent}")

        return {
            "bg": bg_color.name(),
            "fg": fg_color.name(),
            "strong": (
                fg_color.lighter(120) if mode == "dark" else fg_color.darker(130)
            ).name(),
            "muted": _blend(fg_color, bg_color, 0.38).name(),
            "accent": accent,
            "separator": rule(
                r"QSplitter::handle", "background-color", fallback["separator"]
            ),
            "primary_bg": rule(primary, "background-color", accent),
            "primary_fg": rule(primary, "color", "#FFFFFF"),
            "primary_border": rule(primary, "border", f"1px solid {accent}"),
            "secondary_bg": secondary_bg,
            "secondary_fg": rule(secondary, "color", fg_color.name()),
            "secondary_border": secondary_border,
            "secondary_hover_border": rule(
                secondary + r":hover", "border", secondary_border
            ),
            "pressed_bg": rule(secondary + r":pressed", "background-color", secondary_bg),
            "focus_border": rule(secondary + r":focus", "border", f"1px solid {accent}"),
        }

    @staticmethod
    def _build_stylesheet(tokens: dict[str, str]) -> str:
        """Build the page's scoped stylesheet from theme *tokens*.

        Args:
            tokens: Colour roles from :meth:`_resolve_tokens`.

        Returns:
            QSS text scoped to the page's object names.
        """
        return f"""
QWidget#IDEStartPage {{
    background-color: {tokens["bg"]};
}}
QLabel#WelcomeLogo {{
    background: transparent;
}}
QLabel#WelcomeTitle {{
    color: {tokens["strong"]};
    background: transparent;
    font-size: 22px;
    font-weight: 300;
}}
QLabel#WelcomeSubtitle {{
    color: {tokens["muted"]};
    background: transparent;
    font-size: 13px;
}}
QLabel#WelcomeSectionTitle {{
    color: {tokens["strong"]};
    background: transparent;
    font-size: 13px;
    font-weight: bold;
}}
QFrame#WelcomeSeparator {{
    background-color: {tokens["separator"]};
    border: none;
}}
QPushButton#WelcomePrimaryButton,
QPushButton#WelcomeSecondaryButton {{
    border-radius: 3px;
    padding: 4px 14px;
    font-size: 12px;
}}
QPushButton#WelcomePrimaryButton {{
    background-color: {tokens["primary_bg"]};
    color: {tokens["primary_fg"]};
    border: {tokens["primary_border"]};
}}
QPushButton#WelcomePrimaryButton:hover {{
    border: {tokens["focus_border"]};
}}
QPushButton#WelcomeSecondaryButton {{
    background-color: {tokens["secondary_bg"]};
    color: {tokens["secondary_fg"]};
    border: {tokens["secondary_border"]};
}}
QPushButton#WelcomeSecondaryButton:hover {{
    border: {tokens["secondary_hover_border"]};
}}
QPushButton#WelcomePrimaryButton:pressed,
QPushButton#WelcomeSecondaryButton:pressed {{
    background-color: {tokens["pressed_bg"]};
}}
QPushButton#WelcomePrimaryButton:focus,
QPushButton#WelcomeSecondaryButton:focus {{
    border: {tokens["focus_border"]};
}}
QTextBrowser#WelcomeWhatsNew {{
    background: transparent;
    color: {tokens["fg"]};
    border: none;
    font-size: 12px;
    selection-background-color: {tokens["accent"]};
}}
"""

    # ----------------------------------------------------------------- actions

    def _call_window_action(self, name: str) -> bool:
        """Invoke the main-window menu action *name* when it exists.

        Args:
            name: ``MenusAPI`` method name.

        Returns:
            True when the action was found and called.
        """
        window = self.window()
        handler = getattr(window, name, None) if window is not self else None
        if not callable(handler):
            logger.warning("Welcome action %s is unavailable", name)
            return False
        handler()
        return True

    def _new_project(self) -> None:
        """Open the solution start window on the Create page."""
        self._call_window_action("set_new_project")

    def _open_recent_project(self) -> None:
        """Open the solution start window on the Recent Solutions page."""
        self._call_window_action("set_open_recent_project")
