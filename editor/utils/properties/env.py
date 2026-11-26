from editor import *

from editor.utils.properties.theme import PropertiesTheme
from editor.widgets.QSegmentedProgressBar import (
    SegmentedProgressBar,
    FlowLayout,
)


def _badge_color(value: object) -> str:
    """Return a valid badge color, falling back to neutral white."""
    if isinstance(value, str):
        candidate = value.strip()
        if len(candidate) == 7 and candidate.startswith("#"):
            try:
                int(candidate[1:], 16)
                return candidate
            except ValueError:
                pass
    return "#ffffff"


def get_interpreter_info() -> dict:
    """Extracts the Python interpreter engine configurations and runtime
    variables, then returns a dictionary containing all these information."""
    version = platform.python_version()
    compiler = platform.python_compiler()
    implementation = platform.python_implementation()
    api_version = getattr(sys, "api_version", None)
    hex_version = sys.hexversion

    return {
        "version": version,
        "compiler": compiler,
        "implementation": implementation,
        "api_version": api_version,
        "hex_version": hex_version,
    }


class LanguageBadge(QWidget):
    """A single language share entry rendered in the analyzer legend.

    Attributes:
        _name: Display name of the language.
        _percentage: Share of the workspace taken by the language.
        _color_hex: Language colour taken from the language registry.
        _theme: Resolved colours used to paint the badge text.
    """

    def __init__(
        self,
        name: str,
        percentage: float,
        color_hex: str,
        parent=None,
        theme: PropertiesTheme | None = None,
    ):
        super().__init__(parent)
        self._name = name
        self._percentage = percentage
        self._color_hex = color_hex
        self._theme = theme or PropertiesTheme()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(6)

        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet(f"background-color: {color_hex}; border-radius: 4px;")

        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum)
        self._refresh_text()

        layout.addWidget(dot)
        layout.addWidget(self.text)

    def _refresh_text(self) -> None:
        """Rebuild the rich-text label from the current theme colours."""
        self.text.setText(
            "<span style='color: %s; font-weight: 600;'>%s</span> "
            "<span style='color: %s;'>%.1f%%</span>"
            % (
                self._theme.fg,
                self._name,
                self._theme.muted,
                self._percentage,
            )
        )

    def set_theme(self, theme: PropertiesTheme) -> None:
        """Re-colour the badge for the active IDE theme.

        Args:
            theme: Resolved theme colours.
        """
        self._theme = theme
        self._refresh_text()


class LanguageAnalyzer(QWidget):
    """Visual breakdown of project languages by bytes on disk.

    Attributes:
        _theme: Resolved colours used to paint the legend and empty state.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme = PropertiesTheme()
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(4, 8, 4, 8)
        self.main_layout.setSpacing(10)
        self.setStyleSheet("background-color: transparent;")

        self.setMinimumHeight(65)

        self.bar = SegmentedProgressBar()

        self.legend_container = QWidget()
        self.legend_layout = FlowLayout(self.legend_container, margin=0, spacing=8)

        self.empty_label = QLabel("No recognized source files")
        self.empty_label.setStyleSheet(self._empty_style())
        self.empty_label.setVisible(False)

        self.main_layout.addWidget(self.bar)
        self.main_layout.addWidget(self.legend_container)
        self.main_layout.addWidget(self.empty_label)

        self.setStyleSheet("font-family: Segoe UI, Inter, sans-serif; font-size: 12px;")

    def _empty_style(self) -> str:
        """Build the empty-state stylesheet from the resolved theme colours."""
        return "color: %s; background: transparent;" % self._theme.muted

    def set_theme(self, bg: str, fg: str, sel: str) -> None:
        """Re-colour the analyzer for the active IDE theme.

        Args:
            bg: Theme background colour.
            fg: Theme foreground colour.
            sel: Theme selection colour.
        """
        self._theme = PropertiesTheme(bg, fg, sel)
        self.empty_label.setStyleSheet(self._empty_style())
        for badge in self.legend_container.findChildren(LanguageBadge):
            badge.set_theme(self._theme)

    def _get_ignore_patterns(self, target_dir: str) -> list:
        """Parses .gitignore if it exists, otherwise uses sensible defaults."""
        patterns = [
            ".git",
            "venv",
            ".venv",
            "env",
            "__pycache__",
            "node_modules",
            "build",
            "dist",
            ".idea",
            ".vscode",
        ]
        gitignore_path = os.path.join(target_dir, ".gitignore")

        if os.path.exists(gitignore_path):
            with open(gitignore_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        pat = line.strip("/")
                        if pat not in patterns:
                            patterns.append(pat)
        return patterns

    def _is_ignored(self, name: str, rel_path: str, patterns: list) -> bool:
        """Return True when a file/dir matches gitignore-style patterns."""
        for pattern in patterns:
            if "/" in pattern:
                if fnmatch.fnmatch(rel_path, pattern) or fnmatch.fnmatch(
                    rel_path, pattern.strip("/") + "/*"
                ):
                    return True
                if fnmatch.fnmatch(name, pattern.split("/")[-1]):
                    return True
            elif fnmatch.fnmatch(name, pattern):
                return True
        return False

    def clear_analysis(self) -> None:
        """Reset the bar, legend, and empty-state placeholder."""
        self.bar.set_data([])
        while self.legend_layout.count():
            child = self.legend_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self.empty_label.setVisible(False)
        self.legend_container.setVisible(True)

    def content_height_for_width(self, width: int) -> int:
        """Return the height needed to display the bar plus all badges."""
        margins = self.main_layout.contentsMargins()
        spacing = self.main_layout.spacing()
        bar_height = 8
        legend_width = max(0, width - margins.left() - margins.right())
        try:
            legend_height = self.legend_layout.heightForWidth(legend_width)
        except Exception:
            legend_height = 0
        empty_height = (
            self.empty_label.sizeHint().height() if self.empty_label.isVisible() else 0
        )
        total = (
            margins.top()
            + bar_height
            + spacing
            + max(legend_height, empty_height)
            + margins.bottom()
        )
        return max(65, total)

    def analyze_directory(self, target_dir: str) -> dict:
        """Scan a directory and render per-language byte shares."""
        self.clear_analysis()
        stats: dict = {}
        total_bytes = 0
        if not target_dir or not os.path.isdir(target_dir):
            self.empty_label.setVisible(True)
            self.legend_container.setVisible(False)
            return stats
        ignore_patterns = self._get_ignore_patterns(target_dir)
        try:
            from editor.Ironica.language_engine import LanguageRegistry
        except Exception:
            LanguageRegistry = None
        extensions = LanguageRegistry.get_all_extensions() if LanguageRegistry else {}
        normalized_extensions = {
            str(ext).lower(): lang for ext, lang in extensions.items()
        }
        language_details: dict = {}
        if LanguageRegistry is not None:
            for extension, lang_id in normalized_extensions.items():
                try:
                    config = LanguageRegistry.get_config(lang_id) or {}
                    language_details[extension] = (
                        LanguageRegistry.get_display_name(lang_id),
                        _badge_color(config.get("badge_color")),
                    )
                except Exception:
                    language_details[extension] = (lang_id, _badge_color(None))

        base = os.path.abspath(target_dir)
        for root, dirs, files in os.walk(base):
            rel_root = os.path.relpath(root, base)
            kept_dirs = []
            for d in dirs:
                rel = d if rel_root == os.curdir else f"{rel_root}/{d}"
                if not self._is_ignored(d, rel, ignore_patterns):
                    kept_dirs.append(d)
            dirs[:] = kept_dirs

            for f in files:
                rel = f if rel_root == os.curdir else f"{rel_root}/{f}"
                if self._is_ignored(f, rel, ignore_patterns):
                    continue

                ext = Path(f).suffix.lower()
                detail = language_details.get(ext)
                if detail is None:
                    continue
                display_name, color_hex = detail
                try:
                    size = os.path.getsize(os.path.join(root, f))
                    key = (normalized_extensions.get(ext, ""), display_name)
                    count, _old_color = stats.get(key, (0, color_hex))
                    stats[key] = (count + size, color_hex)
                    total_bytes += size
                except OSError:
                    pass

        if total_bytes == 0:
            self.empty_label.setVisible(True)
            self.legend_container.setVisible(False)
            return stats

        sorted_stats = sorted(stats.items(), key=lambda item: item[1][0], reverse=True)

        bar_data = []
        visible = 0
        for (_lang_id, display_name), (byte_count, color_hex) in sorted_stats:
            percentage = (byte_count / total_bytes) * 100
            if percentage < 0.1:
                continue

            bar_data.append((percentage, QColor(color_hex)))

            badge = LanguageBadge(
                display_name, percentage, color_hex, theme=self._theme
            )
            self.legend_layout.addWidget(badge)
            visible += 1

        self.bar.set_data(bar_data)
        if visible == 0:
            self.empty_label.setVisible(True)
            self.legend_container.setVisible(False)
        return stats
