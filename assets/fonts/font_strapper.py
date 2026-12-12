"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Registers the fonts bundled with DreamStudio and resolves font families against the fonts that are
really installed, so every Linux desktop (KDE, GNOME, Cinnamon, X11 or Wayland) renders the same faces.
"""

from editor import *

logger = logging.getLogger(__name__)

_FONT_EXTENSIONS = {".ttf", ".otf", ".woff", ".woff2"}

_FONT_DIR_CANDIDATES: tuple[str, ...] = ("assets/fonts", "fonts")


def _contains_fonts(directory: Path) -> bool:
    """Return whether *directory* holds at least one font file.

    Args:
        directory: Directory to probe recursively.

    Returns:
        True when a file with a known font extension exists below *directory*.
    """
    try:
        return any(
            entry.is_file() and entry.suffix.lower() in _FONT_EXTENSIONS for entry in directory.rglob("*")
        )
    except OSError:
        return False


def _get_fonts_dir() -> Path:
    """Locate the directory holding the bundled font files.

    The fonts live in ``assets/fonts`` in the source tree; older layouts and frozen builds used a
    top-level ``fonts`` folder, so every known location is probed before falling back to the folder of
    this module.

    Returns:
        The first candidate directory that contains font files.
    """
    candidates: list[Path] = []
    try:
        from editor.utils.resource_path import resource_path

        candidates.extend(Path(resource_path(sub)) for sub in _FONT_DIR_CANDIDATES)
    except Exception:
        pass
    candidates.append(Path(__file__).parent)

    for candidate in candidates:
        if candidate.is_dir() and _contains_fonts(candidate):
            return candidate
    return Path(__file__).parent


FONTS_DIR = _get_fonts_dir()

_MONOSPACE_FAMILIES: set[str] = {
    "Space Mono",
    "Cascadia Code",
    "Fira Code",
    "JetBrains Mono",
    "Consolas",
    "Courier New",
    "Noto Sans Mono",
}

MONOSPACE_FALLBACKS: tuple[str, ...] = (
    "JetBrains Mono",
    "Cascadia Code",
    "Fira Code",
    "Noto Sans Mono",
    "DejaVu Sans Mono",
    "Liberation Mono",
    "Ubuntu Mono",
    "Hack",
    "Source Code Pro",
    "Consolas",
    "Menlo",
    "Courier New",
)

UI_FALLBACKS: tuple[str, ...] = (
    "Segoe UI",
    "Inter",
    "Noto Sans",
    "Cantarell",
    "Ubuntu",
    "DejaVu Sans",
    "Liberation Sans",
    "Arial",
    "Helvetica",
)

# NOTE: Family names referenced by code and QSS. When one is not installed, fontconfig on some
# distributions (e.g. Fedora KDE) silently returns a *proportional* face, so each missing name is
# mapped to a real installed family through Qt's substitution table.
_SUBSTITUTED_MONOSPACE: tuple[str, ...] = (
    "JetBrains Mono",
    "Cascadia Code",
    "Fira Code",
    "Space Mono",
    "Noto Sans Mono",
    "Consolas",
    "Courier New",
)

_SUBSTITUTED_UI: tuple[str, ...] = (
    "Segoe UI",
    "Inter",
    "Montserrat",
    "Roboto",
    "Helvetica Neue",
)


_GENERIC_FAMILIES: frozenset[str] = frozenset(
    {"sans-serif", "sans serif", "sans", "serif", "monospace", "mono", "cursive", "fantasy", "system-ui"}
)

_UNMATCHABLE_FAMILY = "DreamStudio Unmatchable Family 0d9c41"


def load_font(path_to_font: Path) -> str | None:
    """Safely registers a font file and returns its family name.

    Args:
        path_to_font: Font file to register with Qt.

    Returns:
        The family name of the registered font, or ``None`` on failure.
    """
    if not path_to_font.exists():
        logger.error("Font file does not exist: %s", path_to_font)
        return None

    font_id = QFontDatabase.addApplicationFont(str(path_to_font))

    if font_id == -1:
        logger.error("Failed to load font from %s", path_to_font)
        return None

    font_families = QFontDatabase.applicationFontFamilies(font_id)
    if not font_families:
        logger.error("No valid font families found in %s", path_to_font)
        return None

    return font_families[0]


def _discover_font_files() -> list[Path]:
    """Recursively discover all font files under FONTS_DIR.

    Returns:
        Sorted list of font file paths.
    """
    font_files: list[Path] = []
    try:
        for entry in FONTS_DIR.rglob("*"):
            try:
                if entry.is_file() and entry.suffix.lower() in _FONT_EXTENSIONS:
                    font_files.append(entry)
            except OSError:
                continue
    except Exception:
        pass
    return sorted(font_files)


class Fonts:
    """Container for application fonts.

    Attributes:
        _registered_families: Families registered from the bundled font files.
        _loaded_paths: Font files already handed to Qt (keeps registration idempotent).
        _family_index: Lower-cased family name to installed family name cache.
    """

    FONT_SPACE_MONO: str = "Space Mono"
    FONT_MONTSERRAT: str = "Montserrat"
    FONT_SEGOE_UI: str = "Segoe UI"
    FONT_INTER: str = "Inter"
    FONT_CASCADIA_CODE: str = "Cascadia Code"
    FONT_FIRA_CODE: str = "Fira Code"
    FONT_JETBRAINS_MONO: str = "JetBrains Mono"

    _registered_families: list[str] = []
    _loaded_paths: set[str] = set()
    _family_index: Optional[dict[str, str]] = None

    @classmethod
    def init(cls) -> None:
        """Register all bundled fonts with Qt's font database and install substitutions."""
        for path in sorted(_discover_font_files(), key=lambda p: ("ital" in p.stem.lower(), str(p))):
            key = str(path.resolve())
            if key in cls._loaded_paths:
                continue
            cls._loaded_paths.add(key)
            family = load_font(path)
            if family and family not in cls._registered_families:
                cls._registered_families.append(family)

        cls._family_index = None
        cls.install_substitutions()

        logger.info(
            "Registered %d font families from %s: %s",
            len(cls._registered_families),
            FONTS_DIR,
            cls._registered_families,
        )

    @classmethod
    def available_families(cls) -> list[str]:
        """Return all font families registered via ``init()``.

        Returns:
            The registered family names.
        """
        return list(cls._registered_families)

    @classmethod
    def ui_families(cls) -> list[str]:
        """Return registered families suitable for UI use (non-monospace).

        Returns:
            The registered non-monospace family names.
        """
        return [f for f in cls._registered_families if f not in _MONOSPACE_FAMILIES]

    @classmethod
    def ensure_font(cls, family: str) -> str | None:
        """Load every bundled font file of *family* (regular, bold, italic, ...) at runtime.

        All matching files are registered, upright faces first, so a family is never left with only
        its italic face (which would make every widget using it render in italics).

        Args:
            family: Family name to load.

        Returns:
            The registered family name, or ``None`` when no bundled file matches.
        """
        if family in cls._registered_families:
            return family

        search_key = family.lower().replace(" ", "_").replace("-", "_")
        compact_key = search_key.replace("_", "")
        matches = [
            path
            for path in _discover_font_files()
            if search_key in (key := path.stem.lower().replace(" ", "_").replace("-", "_"))
            or compact_key in key.replace("_", "")
        ]
        matches.sort(key=lambda path: ("ital" in path.stem.lower(), str(path)))

        found: str | None = None
        for path in matches:
            key = str(path.resolve())
            if key in cls._loaded_paths:
                continue
            cls._loaded_paths.add(key)
            result = load_font(path)
            if result:
                found = found or result
                if result not in cls._registered_families:
                    cls._registered_families.append(result)
        if found:
            cls._family_index = None
            logger.info("Dynamically loaded font: %s", found)
            return found

        logger.debug("Font not found in bundled fonts directory: %s", family)
        return None

    @classmethod
    def _installed_index(cls) -> dict[str, str]:
        """Return the cached lower-case index of installed font families.

        Returns:
            Mapping of lower-cased family name to its real spelling.
        """
        if cls._family_index is None:
            try:
                families = QFontDatabase.families()
            except Exception:
                families = []
            cls._family_index = {name.lower(): name for name in families}
        return cls._family_index

    @classmethod
    def is_installed(cls, family: str) -> bool:
        """Return whether *family* is really available (system or bundled).

        Args:
            family: Family name to look up.

        Returns:
            True when Qt's font database knows the family.
        """
        return bool(family) and family.strip().strip("\"'").lower() in cls._installed_index()

    @classmethod
    def _system_family(cls, monospace: bool) -> str:
        """Return the desktop's own default family.

        Args:
            monospace: Whether the fixed-width system font is wanted.

        Returns:
            The resolved family name of the system font.
        """
        try:
            if monospace:
                font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
                font.setStyleHint(QFont.StyleHint.TypeWriter)
                font.setFixedPitch(True)
            else:
                font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
            return QFontInfo(font).family()
        except Exception:
            return "monospace" if monospace else ""

    @classmethod
    def resolve_family(cls, family: str | Sequence[str] | None, monospace: bool = False) -> str:
        """Return an installed family for *family*, falling back to a safe equivalent.

        Unlike Qt's own matching, this never returns a proportional face for a monospace request on
        systems whose fontconfig substitutes unknown names with the default sans-serif font.

        Args:
            family: Preferred family, or an ordered list of preferred families.
            monospace: Whether the result must be a fixed-width family.

        Returns:
            The first preferred family that is installed, else the first installed fallback, else the
            desktop's default (fixed-width) family.
        """
        if isinstance(family, str):
            preferred = [part.strip().strip("\"'") for part in family.split(",")]
        else:
            preferred = [str(part).strip().strip("\"'") for part in (family or [])]
        preferred = [name for name in preferred if name]

        index = cls._installed_index()
        for name in preferred:
            if name.lower() in index:
                return index[name.lower()]
            loaded = cls.ensure_font(name)
            if loaded:
                return loaded

        index = cls._installed_index()
        fallbacks = MONOSPACE_FALLBACKS if monospace else UI_FALLBACKS
        for name in fallbacks:
            if name.lower() in index:
                return index[name.lower()]

        system = cls._system_family(monospace)
        return system or (preferred[0] if preferred else "")

    @classmethod
    def match_installed_family(cls, family: str | None) -> str | None:
        """Return the installed family a user-typed *family* name really renders with.

        Matching is case-insensitive against Qt's font database first. Names Qt does not list itself
        (fontconfig aliases such as ``Arial`` -> ``Liberation Sans``) are resolved through the platform
        font matcher, but only when that yields a real match rather than the desktop's catch-all
        default or one of DreamStudio's own placeholder substitutions.

        Args:
            family: Family name as typed or stored by the user.

        Returns:
            The installed family name to hand to Qt, or ``None`` when no such font is installed.
        """
        name = (family or "").strip().strip("\"'").strip()
        if not name:
            return None

        index = cls._installed_index()
        if name.lower() in index:
            return index[name.lower()]

        # NOTE: A name DreamStudio substituted itself is a family that is missing on this system.
        if QFont.substitutes(name):
            return None

        resolved = QFontInfo(QFont(name)).family()
        if not resolved:
            return None
        if name.lower() in _GENERIC_FAMILIES:
            return resolved

        catch_all = QFontInfo(QFont(_UNMATCHABLE_FAMILY)).family()
        if resolved.lower() == catch_all.lower():
            return None
        return resolved

    @classmethod
    def install_substitutions(cls) -> None:
        """Map every well-known but missing family name to an installed family.

        This keeps hard-coded ``QFont("Name")`` calls and QSS ``font-family`` lists from falling back
        to a proportional face on desktops whose fontconfig picks the default sans-serif font.
        """
        for names, monospace in ((_SUBSTITUTED_MONOSPACE, True), (_SUBSTITUTED_UI, False)):
            for name in names:
                if cls.is_installed(name):
                    continue
                target = cls.resolve_family(None, monospace=monospace)
                if target and target.lower() != name.lower():
                    QFont.insertSubstitution(name, target)
                    logger.debug("Font substitution installed: %s -> %s", name, target)

    @classmethod
    def monospace(cls, family: str | Sequence[str] | None = None, size: int = 10) -> QFont:
        """Create a fixed-width font from an installed family.

        Args:
            family: Preferred family or ordered list of families.
            size: Point size.

        Returns:
            A ``QFont`` that is guaranteed to use a fixed-width family.
        """
        font = QFont(cls.resolve_family(family, monospace=True), size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        return font

    @classmethod
    def ui(cls, family: str | Sequence[str] | None = None, size: int = 10) -> QFont:
        """Create a UI font from an installed family.

        Args:
            family: Preferred family or ordered list of families.
            size: Point size.

        Returns:
            A ``QFont`` using an installed UI family.
        """
        font = QFont(cls.resolve_family(family, monospace=False), size)
        font.setStyleHint(QFont.StyleHint.SansSerif)
        return font

    @classmethod
    def space_mono(cls, size: int = 10) -> QFont:
        return cls.monospace("Space Mono", size)

    @classmethod
    def montserrat_regular(cls, size: int = 10) -> QFont:
        return cls.ui("Montserrat", size)

    @classmethod
    def montserrat_bold(cls, size: int = 10) -> QFont:
        font = cls.ui("Montserrat", size)
        font.setWeight(QFont.Weight.Bold)
        return font

    @classmethod
    def montserrat_semibold(cls, size: int = 10) -> QFont:
        font = cls.ui("Montserrat", size)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    @classmethod
    def montserrat_italic(cls, size: int = 10) -> QFont:
        font = cls.ui("Montserrat", size)
        font.setItalic(True)
        return font

    @classmethod
    def segoe_ui(cls, size: int = 10) -> QFont:
        return cls.ui("Segoe UI", size)

    @classmethod
    def segoe_ui_italic(cls, size: int = 10) -> QFont:
        font = cls.ui("Segoe UI", size)
        font.setItalic(True)
        return font

    @classmethod
    def inter(cls, size: int = 10) -> QFont:
        return cls.ui("Inter", size)

    @classmethod
    def inter_italic(cls, size: int = 10) -> QFont:
        font = cls.ui("Inter", size)
        font.setItalic(True)
        return font

    @classmethod
    def inter_bold(cls, size: int = 10) -> QFont:
        font = cls.ui("Inter", size)
        font.setWeight(QFont.Weight.Bold)
        return font

    @classmethod
    def cascadia_code(cls, size: int = 10) -> QFont:
        return cls.monospace("Cascadia Code", size)

    @classmethod
    def cascadia_code_italic(cls, size: int = 10) -> QFont:
        font = cls.monospace("Cascadia Code", size)
        font.setItalic(True)
        return font

    @classmethod
    def fira_code(cls, size: int = 10) -> QFont:
        return cls.monospace("Fira Code", size)

    @classmethod
    def fira_code_light(cls, size: int = 10) -> QFont:
        font = cls.monospace("Fira Code", size)
        font.setWeight(QFont.Weight.Light)
        return font

    @classmethod
    def fira_code_medium(cls, size: int = 10) -> QFont:
        font = cls.monospace("Fira Code", size)
        font.setWeight(QFont.Weight.Medium)
        return font

    @classmethod
    def fira_code_semibold(cls, size: int = 10) -> QFont:
        font = cls.monospace("Fira Code", size)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    @classmethod
    def fira_code_bold(cls, size: int = 10) -> QFont:
        font = cls.monospace("Fira Code", size)
        font.setWeight(QFont.Weight.Bold)
        return font

    @classmethod
    def jetbrains_mono(cls, size: int = 10) -> QFont:
        return cls.monospace("JetBrains Mono", size)

    @classmethod
    def make_font(cls, family: str, size: int = 10, **kwargs) -> QFont:
        """Create a QFont for any registered or system font family.

        Args:
            family: Preferred family name.
            size: Point size.
            **kwargs: ``bold``, ``italic``, ``weight`` and ``monospace`` modifiers.

        Returns:
            A ``QFont`` that uses an installed family.
        """
        monospace = bool(kwargs.get("monospace")) or family in _MONOSPACE_FAMILIES
        font = cls.monospace(family, size) if monospace else cls.ui(family, size)
        if kwargs.get("bold"):
            font.setWeight(QFont.Weight.Bold)
        if kwargs.get("italic"):
            font.setItalic(True)
        if "weight" in kwargs:
            font.setWeight(kwargs["weight"])
        return font
