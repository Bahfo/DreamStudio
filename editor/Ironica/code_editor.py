"""
(C) COPYRIGHT 2026 - Gizmo Microsystems, All Rights Reserved.
Ironica Code Editor - Lightweight static text editor for DreamStudio.
"""

from editor import *

from editor.Ironica.language_engine import (
    IN_BUFFER_PATH,
    LanguageRegistry,
    BaseLanguageProvider,
)
from editor.Ironica.utils.documentation_flayout import DocumentationFlyout
from editor.Ironica.utils.hover_controller import HoverController
from editor.Ironica.utils.signature_help import SignatureHelpController
from editor.Ironica.utils.completion import CompletionController
from editor.Ironica.utils.debug_frame import StackInfoFrame
from editor.Ironica.utils.quick_access_widget import QuickAccessWidget
from editor.Ironica.analysis_worker import AnalysisManager
from editor.Ironica.document_io import (
    EOL_CR,
    EOL_CRLF,
    EOL_LF,
    DocumentFormat,
    read_document,
    write_document,
)
from editor.Ironica.right_click import RightClickMenu
from editor.Ironica.file_watcher import disk_signature, external_change_watcher
from editor.utils.shortcuts.manager import install_editor_shortcuts
from editor.Ironica.regex import *

from assets.fonts.font_strapper import Fonts
from editor.utils.resource_path import resource_path

logger = logging.getLogger(__name__)
SCI_SETDEFAULTFOLDDISPLAYTEXT = 2722
SCI_SETFOLDEXPANDEDTEXT = 2700


class CodeEditor(QsciScintilla):
    """Base class code editor for complex language support for DreamStudio."""

    position_changed = pyqtSignal(int, int)
    dirty_state_changed = pyqtSignal(bool)
    analysis_started = pyqtSignal()
    analysis_finished = pyqtSignal()
    diagnostic_ticks_changed = pyqtSignal(list)
    file_path_changed = pyqtSignal(str)
    _navigation_resolved = pyqtSignal(int, str, object, int, str, str)

    _INDENTATION_SPACING = 4

    _NAVIGATION_LABELS = {
        "definition": "Go to Definition",
        "declaration": "Go to Declaration",
        "implementation": "Go to Implementation",
        "reference": "Find References",
    }
    _NAVIGATION_RESOLVERS = {
        "definition": "get_definition_location",
        "declaration": "get_declaration_location",
        "implementation": "get_implementation_location",
        "reference": "get_references",
    }
    #: Kinds searched project-wide; without an async manager they run on a worker thread.
    #: A provider widens the set with a ``background_navigation`` frozenset attribute.
    _BACKGROUND_NAVIGATION = frozenset({"reference"})
    _NAVIGATION_MISSES = {
        "definition": "No definition found for {symbol}.",
        "declaration": "No declaration found for {symbol}.",
        "implementation": "No implementation found for {symbol}.",
        "reference": "No references found for {symbol}.",
    }
    _UNUSED_SYMBOL_NOTICE = "No usages found for {symbol} other than its definition."

    BRACKET_HL_SLOT = 16
    BRACKET_BAD_SLOT = 17

    OCCURRENCE_HL_SLOT = 18
    OCCURRENCE_MIN_LENGTH = 2
    OCCURRENCE_MAX_OCC = 200

    # NOTE: indicatorDefine(-1) auto-allocates slot 8, which collides with
    # _DIAGNOSTIC_SLOT_RANGE (8-15) driven directly through SendScintilla.
    MODULE_HL_SLOT = 19
    MODULE_HL_DARK_ALPHAS = (75, 0)
    MODULE_HL_LIGHT_ALPHAS = (60, 0)

    _SEMANTIC_CHUNK_RANGES = 8000

    MARGIN_LINENUMBER = 0
    MARGIN_BREAKPOINT = 1
    MARKER_BREAKPOINT = 1
    COLOR_MARGIN = 2
    MARKER_HOVER = 3
    MARKER_EXEC_LINE = 4

    COLOR_BREAKPOINT = QColor("#E53935")
    COLOR_HOVER = QColor(229, 57, 53, 100)
    COLOR_EXEC_LINE = QColor("#FFD54F")
    CIRCLE_RADIUS = 4

    COLOR_MARKER_START = 10
    COLOR_MARKER_END = 24

    MARGIN_FOLD = 3
    MARGIN_MODIFIED = 4
    MARKER_MODIFIED = 6
    MARKER_SAVED = 7

    COLOR_MODIFED = QColor("#FFB900")
    COLOR_SAVED = QColor("#107C10")

    COLOR_MODULE_HIGHLIGHTER = QColor("#3898C1")

    MARGIN_ELF = 3
    MARKER_ELF = 5

    MARKER_RULER_HOVER = 9
    RULER_HOVER_ALPHA = 60

    def _get_link_color(self) -> QColor:
        """Return the colour of Ctrl+hover navigation links."""
        return self._link_color

    def _set_link_color(self, color: QColor) -> None:
        """Set the colour of Ctrl+hover navigation links (``qproperty-link_color`` in themes)."""
        self._link_color = QColor(color)
        controller = getattr(self, "_goto_link", None)
        if controller is not None:
            controller.set_link_color(self._link_color)

    link_color = pyqtProperty(QColor, _get_link_color, _set_link_color)

    def __init__(self, _parent=None, language=None, file_path=None):
        """Initialise the editor widget."""
        super().__init__(_parent)

        self.setObjectName("CodeEditor")
        self._lexer = None
        self._parent = _parent
        self.current_file_path = None
        self._document_format = DocumentFormat(eol=self._eol_from_mode(self.eolMode()))
        self._navigation_manager = None
        self._font_size = 10
        self._is_dirty = False
        self._disk_signature: tuple | None = None
        self._external_prompt_open = False
        self._file_deleted = False
        self._diagnostic_ranges: list = []
        self._diagnostic_labels: list = []
        self._deemphasized_ranges: list = []
        self._configured_diagnostic_slots: dict = {}
        self._severity_slots: dict = dict(self._SEVERITY_SLOTS)

        self._diagnostic_ticks: list = []
        self._hover_line: int = -1
        self._link_color = QColor("#4A88C7")

        self.SendScintilla(QsciScintilla.SCI_SETENDATLASTLINE, 0)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.show_context_menu(pos))

        self._bracket_hl_ranges: list = []

        self.file_path_changed.connect(self._watch_file_on_disk)
        self._navigation_resolved.connect(self._on_background_navigation)

        self._hovered_breakpoint_line = None

        self._disabled_breakpoints: set[int] = set()

        self._is_zoomed = False

        self.shortcut_reset = QShortcut(QKeySequence("Ctrl+0"), self)
        self.shortcut_reset.setContext(Qt.ShortcutContext.WidgetShortcut)
        self.shortcut_reset.activated.connect(self.reset_zoom_level)

        self._zoom_in_shortcuts: list = []
        for _seq in ("Ctrl++", "Ctrl+=", "Ctrl+Shift++", "Ctrl+Shift+="):
            _sc = QShortcut(QKeySequence(_seq), self)
            _sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            _sc.activated.connect(self.zoomIn)
            self._zoom_in_shortcuts.append(_sc)
        self.shortuct_zoomIn = self._zoom_in_shortcuts[0]
        self.shortcut_zoom_in = self._zoom_in_shortcuts[0]

        self._zoom_out_shortcuts: list = []
        for _seq in ("Ctrl+-", "Ctrl+Shift+-"):
            _sc = QShortcut(QKeySequence(_seq), self)
            _sc.setContext(Qt.ShortcutContext.WidgetShortcut)
            _sc.activated.connect(self.zoomOut)
            self._zoom_out_shortcuts.append(_sc)
        self.shortcut_zoom_out = self._zoom_out_shortcuts[0]

        install_editor_shortcuts(self)

        self._debug_stack_widget = None
        self._paused_line = -1

        self.verticalScrollBar().valueChanged.connect(self._update_debug_stack_position)
        self.horizontalScrollBar().valueChanged.connect(
            self._update_debug_stack_position
        )

        self.snippet_map = {}
        self._is_replacing = False
        self.textChanged.connect(self._on_text_changed)

        self.textChanged.connect(self._handle_text_modification)

        self._color_marker_cache = {}
        self._next_color_marker_id = self.COLOR_MARKER_START
        self._color_scanned_lines: set[int] = set()

        self.textChanged.connect(self.update_visible_color_indicators)
        self._init_color_debouncer()

        from editor.Ironica.utils.goto_link import GotoLinkController

        self._goto_link = GotoLinkController(self)
        self._goto_link.set_link_color(self._link_color)
        self.verticalScrollBar().valueChanged.connect(
            self.update_visible_color_indicators
        )

        self.current_lang: Optional[str] = None
        self.current_provider: Optional[Any] = None
        self._theme_name = "dark"

        self._analysis_active = False
        self._analysis_enabled = False
        self._analysis_owner_id = id(self)
        self._analysis_manager = AnalysisManager(self)
        self._analysis_deferrals = 0

        self._fold_display_text_cache: dict = {}

        self._font = Fonts.cascadia_code(10)
        self.setFont(self._font)
        try:
            self.setUtf8(True)
        except Exception:
            pass

        self.setMouseTracking(True)
        self._setup_indentation()
        self._setup_auto_indent()
        self._setup_margins()
        self._setup_folding()
        self._setup_caret()
        self._setup_edge()
        self._setup_wrap()

        self._hover_flyout: Optional[DocumentationFlyout] = None
        self._hover_controller: Optional[HoverController] = None
        self._signature_help: Optional[SignatureHelpController] = None
        self._last_mouse_pos = None

        self._import_highlight_timer = QTimer(self)
        self._import_highlight_timer.setSingleShot(True)
        self._import_highlight_timer.setInterval(300)
        self._import_highlight_timer.timeout.connect(self._apply_semantic_indicators)

        self._fold_recompute_timer = QTimer(self)
        self._fold_recompute_timer.setSingleShot(True)
        self._fold_recompute_timer.setInterval(500)
        self._fold_recompute_timer.timeout.connect(self._recompute_folds)

        self.cursorPositionChanged.connect(self._emit_position)

        self.marginClicked.connect(self._on_margin_clicked)

        if language:
            self.setLanguage(language)

        if file_path:
            self.load_from_file(file_path)

        self._setup_occurrence_highlight()

        self.retheme(self._active_theme())

        self._autocompletion_widget = CompletionController(self)

        self._binary_mode: bool = False
        self._elf_header = None
        self._elf_sections: list = []
        self._elf_file_path: str | None = None
        self._elf_popup = None
        self._elf_button: QPushButton | None = None
        self._binary_drag_enabled = True

        self.module_highlighter = self.MODULE_HL_SLOT
        self._module_hl_color = QColor(self.COLOR_MODULE_HIGHLIGHTER)
        self._apply_module_highlighter_colors()
        self._module_update_scanner = None
        self._quick_access = QuickAccessWidget(self)

    def show_context_menu(self, pos):
        menu = RightClickMenu(self)
        menu.exec(QCursor.pos())

    def _on_text_changed(self) -> None:
        if getattr(self, "_binary_mode", False):
            return
        if not self._is_dirty:
            self._is_dirty = True
            self.dirty_state_changed.emit(True)
            try:
                from editor.utils.git_control.status_service import get_status_service

                get_status_service().request_scan("editor:dirty_true")
            except Exception:
                pass
        if self.current_provider and self.current_provider.has_folding():
            from editor.Ironica import completion_profile as _profile

            _profile.mark(self, "fold-sched")
            self._schedule_fold_recompute()
        if self.current_provider:
            provider_cls = type(self.current_provider)
            if (
                provider_cls.get_semantic_highlights
                is not BaseLanguageProvider.get_semantic_highlights
            ):
                try:
                    from editor.Ironica.debounce import adaptive_delay_for_editor

                    self._import_highlight_timer.setInterval(
                        adaptive_delay_for_editor(300, self)
                    )
                except Exception:
                    pass
                from editor.Ironica import completion_profile as _profile

                _profile.mark(self, "hl-sched")
                self._import_highlight_timer.start()

        if self._is_replacing:
            return

        line, col = self.getCursorPosition()
        line_text = self.text(line)[:col]

        for trigger, content in self.snippet_map.items():
            if line_text.endswith(trigger):
                QTimer.singleShot(
                    0,
                    lambda t=trigger, c=content, l=line, cl=col: self._expand_snippet(
                        l, cl, t, c
                    ),
                )
                break

    def clear_dirty(self) -> None:
        """Reset the editor's modified (dirty) flag."""
        self.setModified(False)
        if self._is_dirty:
            self._is_dirty = False
            self.dirty_state_changed.emit(False)
            try:
                from editor.utils.git_control.status_service import get_status_service

                get_status_service().request_scan("editor:dirty_false")
            except Exception:
                pass

    def is_dirty(self) -> bool:
        """Return ``True`` if the editor buffer has been modified."""
        return self._is_dirty

    def load_snippets(self, snippets_path: str) -> None:
        """Load snippet definitions from a JSON file into ``snippet_map``."""
        self.snippet_map.clear()
        path = pathlib.Path(snippets_path)
        if not path.is_file():
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("Failed to load snippets from %s: %s", path, exc)
            return
        self._extract_snippets(data)

    def _extract_snippets(self, data) -> None:
        """Recursively flatten nested snippet dicts into ``snippet_map``."""
        if isinstance(data, dict):
            for key, val in data.items():
                if isinstance(val, list):
                    self.snippet_map[f"/{key}"] = "\n".join(val)
                elif isinstance(val, dict):
                    self._extract_snippets(val)

    def _expand_snippet(self, line: int, col: int, trigger: str, content: str) -> None:
        self._is_replacing = True
        start_col = col - len(trigger)
        line_text = self.text(line)

        indentation = line_text[: len(line_text) - len(line_text.lstrip())]

        formatted_lines = content.split("\n")
        if len(formatted_lines) > 1:
            indented_content = (
                formatted_lines[0]
                + "\n"
                + "\n".join(indentation + l for l in formatted_lines[1:])
            )
        else:
            indented_content = formatted_lines[0]

        self.beginUndoAction()
        self.setSelection(line, start_col, line, col)
        self.replaceSelectedText(indented_content)

        end_line = line + len(formatted_lines) - 1
        if len(formatted_lines) == 1:
            end_col = start_col + len(formatted_lines[0])
        else:
            end_col = len(indentation) + len(formatted_lines[-1])

        self.setCursorPosition(end_line, end_col)
        self.endUndoAction()
        self._is_replacing = False

    def _schedule_fold_recompute(self) -> None:
        """Debounce fold recomputation on text change, backing off on size."""
        self._analysis_manager.invalidate()
        try:
            from editor.Ironica.debounce import adaptive_delay_for_editor

            self._fold_recompute_timer.setInterval(adaptive_delay_for_editor(500, self))
        except Exception:
            pass
        self._fold_recompute_timer.start()

    def _completion_in_flight(self) -> bool:
        """Return whether a completion round-trip is still outstanding."""
        widget = getattr(self, "_autocompletion_widget", None)
        return bool(getattr(widget, "_request_pending", False))

    def _defer_rival_paint(self, timer) -> bool:
        """Defer one analysis cycle while completion owns the paint."""
        if not self._completion_in_flight():
            self._analysis_deferrals = 0
            return False
        if self._analysis_deferrals >= 3:
            self._analysis_deferrals = 0
            return False
        self._analysis_deferrals += 1
        try:
            timer.start()
        except Exception:
            pass
        return True

    def _recompute_folds(self) -> None:
        """Schedule whole-document analysis (folds + semantic overlays)."""
        if self._defer_rival_paint(self._fold_recompute_timer):
            return
        self._request_analysis()

    def _request_analysis(self) -> None:
        """Hand the latest buffer to the threaded analysis manager."""
        if not self._analysis_enabled:
            return
        if not self.current_provider or not self.current_lang:
            return

        text = self.text()
        if not text:
            return

        if not self._analysis_active:
            self._analysis_active = True
            self.analysis_started.emit()
        self._analysis_manager.request_analysis(text)

    def _on_analysis_finished(self) -> None:
        """Clear the active-analysis flag and notify listeners."""
        self._analysis_active = False
        self.analysis_finished.emit()

    def set_analysis_active(self, active: bool) -> None:
        """Enable/disable whole-document analysis for this editor."""
        if active == self._analysis_enabled:
            return
        self._analysis_enabled = active
        manager = getattr(self, "_analysis_manager", None)
        if manager is not None:
            manager.set_enabled(active)
        if not active:
            if manager is not None:
                manager.invalidate()
            if self._analysis_active:
                self._analysis_active = False
                self.analysis_finished.emit()
        else:
            self._request_analysis()

    def _apply_semantic_overlays(self, highlights) -> None:
        """Paint semantic-highlight overlays from *highlights*."""
        self._semantic_paint_gen = getattr(self, "_semantic_paint_gen", 0) + 1
        gen = self._semantic_paint_gen
        length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)

        for ind in range(8):
            self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, ind)
            self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, 0, length)

        if not highlights:
            self._semantic_paint_state = None
            return

        _SLOTS = 8
        colour_to_slot: dict = {}
        slot_ranges: dict = {}
        for start, token_len, colour_hex in highlights:
            if start < 0 or token_len <= 0 or start + token_len > length:
                continue
            slot = colour_to_slot.get(colour_hex)
            if slot is None:
                if len(colour_to_slot) >= _SLOTS:
                    continue
                slot = len(colour_to_slot)
                colour_to_slot[colour_hex] = slot
                slot_ranges[slot] = []
                self.SendScintilla(
                    QsciScintilla.SCI_INDICSETSTYLE, slot, QsciScintilla.INDIC_TEXTFORE
                )
                self.SendScintilla(
                    QsciScintilla.SCI_INDICSETFORE,
                    slot,
                    self._scintilla_rgb(colour_hex),
                )
            merged = slot_ranges[slot]
            end = start + token_len
            if merged and start <= merged[-1][1]:
                if end > merged[-1][1]:
                    merged[-1][1] = end
            else:
                merged.append([start, end])

        try:
            first_visible = self.SendScintilla(QsciScintilla.SCI_GETFIRSTVISIBLELINE)
            on_screen = self.SendScintilla(QsciScintilla.SCI_LINESONSCREEN)
            view_start = self.SendScintilla(
                QsciScintilla.SCI_POSITIONFROMLINE, max(0, first_visible)
            )
            view_end = self.SendScintilla(
                QsciScintilla.SCI_POSITIONFROMLINE,
                first_visible + on_screen + 1,
            )
            if view_end < 0:
                view_end = length
        except Exception:
            view_start, view_end = 0, length

        deferred: list = []
        for slot, merged in slot_ranges.items():
            self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
            for start, end in merged:
                if end <= view_start or start >= view_end:
                    deferred.append((slot, start, end - start))
                else:
                    self.SendScintilla(
                        QsciScintilla.SCI_INDICATORFILLRANGE, start, end - start
                    )
        if deferred:
            deferred.sort(key=lambda item: item[1])
            self._semantic_paint_state = [gen, deferred, 0]
            QTimer.singleShot(0, self._paint_semantic_chunk)
        else:
            self._semantic_paint_state = None

    def _paint_semantic_chunk(self) -> None:
        """Paint one idle chunk of deferred semantic ranges, then reschedule."""
        state = getattr(self, "_semantic_paint_state", None)
        if not state:
            return
        gen, deferred, pos = state
        if gen != getattr(self, "_semantic_paint_gen", 0):
            return
        stop = min(len(deferred), pos + self._SEMANTIC_CHUNK_RANGES)
        current_slot = -1
        try:
            while pos < stop:
                slot, start, token_len = deferred[pos]
                if slot != current_slot:
                    self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
                    current_slot = slot
                self.SendScintilla(
                    QsciScintilla.SCI_INDICATORFILLRANGE, start, token_len
                )
                pos += 1
        except RuntimeError:
            self._semantic_paint_state = None
            return
        if pos < len(deferred):
            self._semantic_paint_state = [gen, deferred, pos]
            QTimer.singleShot(0, self._paint_semantic_chunk)
        else:
            self._semantic_paint_state = None

    def _apply_fold_regions(self, fold_regions) -> None:
        """Push *fold_regions* into the FoldManager."""
        if not self.current_lang or not self._fold_manager:
            return

        try:
            if self.current_provider and self.current_provider.has_folding():
                self.current_provider.post_fold_setup(self, fold_regions)
                self._fold_manager.set_fold_regions(fold_regions)
        except Exception as exc:
            logger.debug("Fold application failed: %s", exc)

    def _get_zoom_level(self) -> int:
        """
        A helper method to return zoom level in current editor.
        """
        return self.SendScintilla(QsciScintilla.SCI_GETZOOM)

    def is_zoomed(self) -> bool:
        """
        A public API to indicate if the editor is zoomed or not.

        Returns:
            True when the zoom level differs from the base level (0).
        """
        self._is_zoomed = self._get_zoom_level() != 0
        return self._is_zoomed

    def reset_zoom_level(self) -> None:
        """
        A public API to reset current editor instance zoom level.
        """
        self.zoomTo(0)

    def _setup_signature_help(self) -> None:
        """Attach parameter hints when the language provider supplies signature help."""
        provider = self.current_provider
        supports = getattr(provider, "supports_signature_help", None)
        if provider is None or not callable(supports) or not supports():
            return
        self._signature_help = SignatureHelpController(
            self, provider, self.current_lang or ""
        )
        try:
            self._signature_help.retheme(
                self.paper(), self.color(), self.selectionBackgroundColor()
            )
        except Exception:
            pass

    def _teardown_signature_help(self) -> None:
        """Detach parameter hints from this editor."""
        controller = getattr(self, "_signature_help", None)
        self._signature_help = None
        if controller is not None:
            try:
                controller.shutdown()
            except RuntimeError:
                pass

    def trigger_signature_help(self) -> None:
        """Show parameter hints for the call around the caret, when the language supports it."""
        controller = getattr(self, "_signature_help", None)
        if controller is not None:
            controller.trigger()

    def _setup_hover_engine(self) -> None:
        """Create and attach the DocumentationFlyout."""
        self._setup_signature_help()
        if not self.current_provider:
            return
        if not hasattr(self.current_provider, "get_hover_display"):
            return

        self._hover_flyout = DocumentationFlyout(parent=self)
        self._hover_controller = HoverController(
            editor=self, flyout=self._hover_flyout, provider=self.current_provider
        )

        self._hover_flyout.jump_to_source_requested.connect(
            lambda: self.execute_goto_definition(
                self._hover_controller._target_line,
                self._hover_controller._target_col,
            )
        )

    def _teardown_hover_engine(self) -> None:
        """Destroy the current hover flyout and controller."""
        self._teardown_signature_help()
        if self._hover_controller:
            try:
                self._hover_controller.shutdown()
            except Exception:
                pass
            self._hover_controller = None
        if self._hover_flyout:
            try:
                self._hover_flyout.hide()
            except Exception:
                pass
            self._hover_flyout = None

    def _dismiss_hover_flyout(self, force: bool = False) -> None:
        """Dismiss the flyout unless pinned or mouse is inside it."""
        if self._hover_flyout and self._hover_flyout.isVisible():
            self._hover_flyout.dismiss(force=force)

    def _dismiss_all_popups(self, force: bool = False) -> None:
        """Dismiss every open sub-menu (hover flyout + ELF + error popup)."""
        self._dismiss_hover_flyout(force=force)
        signature_help = getattr(self, "_signature_help", None)
        if signature_help is not None and force:
            signature_help.hide()
        self.hide_error_message()
        self._hide_module_update_card()
        try:
            pop = getattr(self, "_elf_popup", None)
            if pop is not None and pop.isVisible():
                if force:
                    pop.hide()
        except Exception:
            pass

    def _hide_module_update_card(self) -> None:
        """Hide the outdated-package card if the scanner has one open."""
        scanner = getattr(self, "_module_update_scanner", None)
        hide = getattr(scanner, "hide_card", None)
        if callable(hide):
            try:
                hide()
            except RuntimeError:
                pass

    def is_comment_or_string_at(self, position: int) -> bool:
        """Return ``True`` when *position* lies in a comment or string literal.

        The answer comes from the syntax lexer, so block comments, docstrings and multi-line
        strings are recognised. ``#include``/``#import`` targets are not treated as strings.

        Args:
            position: Byte position in the document.

        Returns:
            Whether the lexer styled *position* as a comment or a string.
        """
        lexer = getattr(self, "_lexer", None)
        if lexer is None or position is None or position < 0:
            return False
        styles = {
            getattr(lexer, "_string_style", 0),
            getattr(lexer, "_comment_style", 0),
        } - {0}
        if not styles:
            return False
        try:
            end_styled = self.SendScintilla(QsciScintilla.SCI_GETENDSTYLED)
            if end_styled <= position:
                self.SendScintilla(
                    QsciScintilla.SCI_COLOURISE, end_styled, position + 1
                )
            style = self.SendScintilla(QsciScintilla.SCI_GETSTYLEAT, position)
        except RuntimeError:
            return False
        if style not in styles:
            return False
        if style == getattr(lexer, "_string_style", -1) and getattr(
            lexer, "_supports_c_comments", False
        ):
            line = self.SendScintilla(QsciScintilla.SCI_LINEFROMPOSITION, position)
            if (
                self.text(line)
                .lstrip()
                .startswith(("#include", "#import", "# include"))
            ):
                return False
        return True

    def dismiss_transient_popups(self, include_pinned: bool = True) -> None:
        """Close every popup this editor owns and cancel pending ones.

        Called when the IDE window is minimized, hidden or loses focus, so no popup is left on
        the desktop and no late hover/completion result re-opens one.

        Args:
            include_pinned: Also close a pinned documentation flyout.
        """
        controller = getattr(self, "_hover_controller", None)
        if controller is not None:
            try:
                controller.cancel_pending_hover()
            except RuntimeError:
                pass
        self._dismiss_hover_flyout(force=include_pinned)
        self.hide_error_message()
        self._hide_module_update_card()
        for name in ("_elf_popup", "_navigation_popup"):
            popup = getattr(self, name, None)
            try:
                if popup is not None and popup.isVisible():
                    popup.hide()
            except RuntimeError:
                pass
        completion = getattr(self, "_autocompletion_widget", None)
        if completion is not None:
            try:
                completion._close()
            except RuntimeError:
                pass
        link = getattr(self, "_goto_link", None)
        if link is not None:
            link.clear()

    def _setup_indentation(self) -> None:
        """Configure indentation, tab width, and backspace behaviour."""
        self.setAutoIndent(True)
        self.setBackspaceUnindents(True)
        self.setTabIndents(True)
        self.setIndentationWidth(self._INDENTATION_SPACING)
        self.setIndentationsUseTabs(False)
        self.setTabWidth(self._INDENTATION_SPACING)
        self.SendScintilla(QsciScintilla.SCI_SETINDENTATIONGUIDES, 3)

    def _theme_colors(self):
        """Derive palette colours for margins, caret, and folding."""
        pal = self.palette()
        bg = pal.color(QPalette.ColorRole.Window)
        text = pal.color(QPalette.ColorRole.WindowText)
        mid = bg.lighter(130) if bg.lightness() < 128 else bg.darker(115)
        border = bg.lighter(150) if bg.lightness() < 128 else bg.darker(130)
        return bg, text, mid, border

    def setup_symbol_margin(
        self, margin: int, *marker_ids: int, width: int = 18
    ) -> None:
        self.setMarginType(margin, QsciScintilla.MarginType.SymbolMargin)
        self.setMarginSensitivity(margin, True)
        self.setMarginWidth(margin, width)

        mask = 0
        for m in marker_ids:
            mask |= 1 << m
        self.setMarginMarkerMask(margin, mask)

    def _setup_margins(self) -> None:
        """Configure margins left-to-right with modified/saved last."""
        bg, text, _, _ = self._theme_colors()
        self.setPaper(bg)
        self.setColor(text)
        try:
            self.setMargins(5)
        except Exception:
            pass

        self.setMarginType(
            self.MARGIN_LINENUMBER, QsciScintilla.MarginType.NumberMargin
        )
        self.setMarginWidth(self.MARGIN_LINENUMBER, "000000")
        self.setMarginLineNumbers(self.MARGIN_LINENUMBER, True)
        self.setMarginsBackgroundColor(bg)
        self.setMarginsForegroundColor(text)
        self._apply_indent_guide_color(text)

        self.markerDefine(
            self._create_circle_image(18, self.CIRCLE_RADIUS, self.COLOR_BREAKPOINT),
            self.MARKER_BREAKPOINT,
        )
        self.markerDefine(
            self._create_circle_image(18, self.CIRCLE_RADIUS, self.COLOR_HOVER),
            self.MARKER_HOVER,
        )
        self.markerDefine(
            QsciScintilla.MarkerSymbol.FullRectangle,
            self.MARKER_EXEC_LINE,
        )
        self.markerDefine(
            QsciScintilla.MarkerSymbol.FullRectangle,
            self.MARKER_MODIFIED,
        )
        self.markerDefine(
            QsciScintilla.MarkerSymbol.FullRectangle,
            self.MARKER_SAVED,
        )
        self.setMarkerBackgroundColor(self.COLOR_SAVED, self.MARKER_SAVED)
        self.setMarkerBackgroundColor(self.COLOR_MODIFED, self.MARKER_MODIFIED)
        self.setMarkerForegroundColor(self.COLOR_EXEC_LINE, self.MARKER_EXEC_LINE)
        self.setMarkerBackgroundColor(self.COLOR_EXEC_LINE, self.MARKER_EXEC_LINE)

        self.setup_symbol_margin(
            self.MARGIN_BREAKPOINT,
            self.MARKER_BREAKPOINT,
            self.MARKER_HOVER,
            self.MARKER_EXEC_LINE,
        )

        color_marker_ids = list(
            range(self.COLOR_MARKER_START, self.COLOR_MARKER_END + 1)
        )
        self.setup_symbol_margin(self.COLOR_MARGIN, *color_marker_ids)

        self.setup_symbol_margin(
            self.MARGIN_MODIFIED,
            self.MARKER_MODIFIED,
            self.MARKER_SAVED,
            width=4,
        )
        self.setMarginSensitivity(self.MARGIN_MODIFIED, False)

        self.SendScintilla(QsciScintilla.SCI_SETMARGINLEFT, 0, 10)

    def _apply_indent_guide_color(self, text_color) -> None:
        """Set indentation guide line to a smooth, light neutral gray."""
        from PyQt6.QtGui import QColor

        guide = QColor(160, 160, 160)
        guide.setAlpha(30)
        self.setIndentationGuidesForegroundColor(guide)

    def _setup_caret(self) -> None:
        """Configure caret appearance."""
        bg, text, mid, _ = self._theme_colors()
        self.setCaretForegroundColor(text)
        self.setCaretLineVisible(True)
        self.setCaretLineBackgroundColor(mid)
        self.setCaretWidth(2)

    def _setup_folding(self) -> None:
        """Configure code folding markers and attach a FoldManager once."""
        if not hasattr(self, "_fold_manager") or self._fold_manager is None:
            from editor.Ironica.utils.folding import FoldManager

            self._fold_manager = FoldManager(self)

    def _setup_folding_display_text(self) -> None:
        """Sets up text that appears beside a folded text."""
        self.SendScintilla(QsciScintilla.SCI_FOLDDISPLAYTEXTSETSTYLE, 1)

        self._apply_folding_display_colors()

        self.SendScintilla(SCI_SETDEFAULTFOLDDISPLAYTEXT, 0, b" ... ")

    def _apply_folding_display_colors(self) -> None:
        """Blend the fold display text with the editor paper colour."""
        bg = self._theme_colors()[0]
        self.SendScintilla(
            QsciScintilla.SCI_STYLESETFORE,
            QsciScintilla.STYLE_FOLDDISPLAYTEXT,
            QColor(128, 128, 128),
        )
        self.SendScintilla(
            QsciScintilla.SCI_STYLESETBACK,
            QsciScintilla.STYLE_FOLDDISPLAYTEXT,
            bg,
        )

    def set_custom_import_fold_text(
        self, line: int, import_count: int, label: str = "imports"
    ):
        """Set custom text on a specific line when a grouped fold is made."""
        if self._fold_display_text_cache.get(line) == import_count:
            return
        was_expanded = bool(self.SendScintilla(QsciScintilla.SCI_GETFOLDEXPANDED, line))
        full_text = f"(... +{import_count} {label})"
        self.SendScintilla(SCI_SETFOLDEXPANDEDTEXT, line, full_text.encode("utf-8"))
        if (
            bool(self.SendScintilla(QsciScintilla.SCI_GETFOLDEXPANDED, line))
            != was_expanded
        ):
            self.SendScintilla(QsciScintilla.SCI_TOGGLEFOLD, line)
        self._fold_display_text_cache[line] = import_count

    def _setup_edge(self) -> None:
        """Configure the long-line edge marker."""
        _, _, mid, _ = self._theme_colors()
        self.setEdgeMode(QsciScintilla.EdgeMode.EdgeLine)
        self.setEdgeColumn(80)
        self.setEdgeColor(mid)

    def _setup_wrap(self) -> None:
        """Configure word-wrap mode."""
        self.setWrapMode(QsciScintilla.WrapMode.WrapNone)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def _setup_auto_indent(self) -> None:
        """Configure indentation, auto-indent and bracket-pair matching."""
        self.setBraceMatching(QsciScintilla.BraceMatch.NoBraceMatch)
        self._setup_brace_highlight()

    def set_wrap_mode(self, enabled: bool = False) -> None:
        """Enable or disable word wrapping."""
        self.setWrapMode(
            QsciScintilla.WrapMode.WrapNone
            if not enabled
            else QsciScintilla.WrapMode.WrapWord
        )
        if not enabled:
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def _handle_text_modification(self):
        """
        Mark the current line with modified color when modified.
        """
        line, _ = self.getCursorPosition()
        self.markerDelete(line, self.MARKER_SAVED)
        if not (self.markersAtLine(line) & (1 << self.MARKER_MODIFIED)):
            self.markerAdd(line, self.MARKER_MODIFIED)

    def mark_document_saved(self) -> None:
        line_count = self.lines()
        for line in range(line_count):
            if self.markersAtLine(line) & (1 << self.MARKER_MODIFIED):
                self.markerDelete(line, self.MARKER_MODIFIED)
                self.markerAdd(line, self.MARKER_SAVED)

        self.setModified(False)

    def clear_save_indicators(self) -> None:
        self.markerDeleteAll(self.MARKER_SAVED)
        self.markerDeleteAll(self.MARKER_MODIFIED)

    def _setup_brace_highlight(self) -> None:
        """Configure the smooth, theme-aware bracket-pair highlight."""
        self._bracket_hl_ranges = []
        self.cursorPositionChanged.connect(self._update_brace_highlight)
        self.textChanged.connect(self._on_brace_text_changed)
        self._apply_brace_highlight_colors()

    def _apply_brace_highlight_colors(self, bg=None) -> None:
        """Derive the bracket-highlight indicator colours from the theme."""
        if bg is None:
            bg, _, _, _ = self._theme_colors()

        if bg.lightness() < 128:
            match, match_alpha, outline = "#FFC24D", 60, 130
            bad, bad_alpha = "#E06C75", 70
        else:
            match, match_alpha, outline = "#4A8AF4", 60, 130
            bad, bad_alpha = "#C42B1C", 70

        self.SendScintilla(
            QsciScintilla.SCI_INDICSETSTYLE,
            self.BRACKET_HL_SLOT,
            QsciScintilla.INDIC_ROUNDBOX,
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETFORE,
            self.BRACKET_HL_SLOT,
            self._scintilla_rgb(match),
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETALPHA, self.BRACKET_HL_SLOT, match_alpha
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETOUTLINEALPHA, self.BRACKET_HL_SLOT, outline
        )
        self.SendScintilla(QsciScintilla.SCI_INDICSETUNDER, self.BRACKET_HL_SLOT, 0)

        self.SendScintilla(
            QsciScintilla.SCI_INDICSETSTYLE,
            self.BRACKET_BAD_SLOT,
            QsciScintilla.INDIC_ROUNDBOX,
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETFORE,
            self.BRACKET_BAD_SLOT,
            self._scintilla_rgb(bad),
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETALPHA, self.BRACKET_BAD_SLOT, bad_alpha
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETOUTLINEALPHA, self.BRACKET_BAD_SLOT, outline
        )
        self.SendScintilla(QsciScintilla.SCI_INDICSETUNDER, self.BRACKET_BAD_SLOT, 0)

    def _on_brace_text_changed(self, *args) -> None:
        """Clear stale bracket highlights after edits, then recompute."""
        try:
            length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        except Exception:
            return
        self._bracket_hl_ranges = []
        if length > 0:
            for slot in (self.BRACKET_HL_SLOT, self.BRACKET_BAD_SLOT):
                self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
                self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, 0, length)
        self._update_brace_highlight(*args)

    def _update_brace_highlight(self, *args) -> None:
        """Highlight the bracket pair adjacent to the caret, if any."""
        prev = self._bracket_hl_ranges
        self._bracket_hl_ranges = []
        if prev:
            for slot in (self.BRACKET_HL_SLOT, self.BRACKET_BAD_SLOT):
                self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
                for p, n in prev:
                    self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, p, n)

        length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        if length <= 0:
            return
        pos = self.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS)

        active = -1
        active_ch = -1
        for cand in (pos - 1, pos):
            if 0 <= cand < length:
                ch = self.SendScintilla(QsciScintilla.SCI_GETCHARAT, cand)
                if ch in (0x28, 0x29, 0x5B, 0x5D, 0x7B, 0x7D):
                    active = cand
                    active_ch = ch
                    break
        if active < 0:
            return

        match = self.SendScintilla(QsciScintilla.SCI_BRACEMATCH, active, 0)
        if match >= 0 and match != active and match < length:
            match_ch = self.SendScintilla(QsciScintilla.SCI_GETCHARAT, match)
            if self._is_complementary_bracket(active_ch, match_ch):
                self.SendScintilla(
                    QsciScintilla.SCI_SETINDICATORCURRENT, self.BRACKET_HL_SLOT
                )
                for p in (active, match):
                    self.SendScintilla(QsciScintilla.SCI_INDICATORFILLRANGE, p, 1)
                self._bracket_hl_ranges = [(active, 1), (match, 1)]
                return
        self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, self.BRACKET_BAD_SLOT)
        self.SendScintilla(QsciScintilla.SCI_INDICATORFILLRANGE, active, 1)
        self._bracket_hl_ranges = [(active, 1)]

    @staticmethod
    def _is_complementary_bracket(active_ch: int, match_ch: int) -> bool:
        """Return True when two char codes form a valid bracket pair."""
        pairs = {0x28: 0x29, 0x29: 0x28, 0x5B: 0x5D, 0x5D: 0x5B, 0x7B: 0x7D, 0x7D: 0x7B}
        return pairs.get(active_ch) == match_ch

    def _setup_occurrence_highlight(self) -> None:
        """Configure VS Code-style word-occurrence highlight."""
        self._occurrence_ranges: list = []
        self._occurrence_timer = QTimer(self)
        self._occurrence_timer.setSingleShot(True)
        self._occurrence_timer.setInterval(90)
        self._occurrence_timer.timeout.connect(self._update_occurrence_highlight)
        try:
            self.selectionChanged.connect(self._schedule_occurrence_update)
        except Exception:
            pass
        self.textChanged.connect(self._schedule_occurrence_update)
        self._apply_occurrence_highlight_colors()

    def _apply_occurrence_highlight_colors(self, bg=None) -> None:
        """Derive the occurrence indicator colours from the theme."""
        if bg is None:
            bg, _, _, _ = self._theme_colors()
        if bg.lightness() < 128:
            hex_color, alpha, outline = "#8A8A8A", 55, 45
        else:
            hex_color, alpha, outline = "#9E9E9E", 70, 60
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETSTYLE,
            self.OCCURRENCE_HL_SLOT,
            QsciScintilla.INDIC_ROUNDBOX,
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETFORE,
            self.OCCURRENCE_HL_SLOT,
            self._scintilla_rgb(hex_color),
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETALPHA, self.OCCURRENCE_HL_SLOT, alpha
        )
        self.SendScintilla(
            QsciScintilla.SCI_INDICSETOUTLINEALPHA,
            self.OCCURRENCE_HL_SLOT,
            outline,
        )
        self.SendScintilla(QsciScintilla.SCI_INDICSETUNDER, self.OCCURRENCE_HL_SLOT, 0)

    def _schedule_occurrence_update(self) -> None:
        """Debounce occurrence highlight recomputation."""
        timer = getattr(self, "_occurrence_timer", None)
        if timer is not None:
            timer.start()

    def _clear_occurrence_highlight(self) -> None:
        """Remove every active occurrence highlight."""
        ranges = getattr(self, "_occurrence_ranges", None)
        if not ranges:
            return
        self.SendScintilla(
            QsciScintilla.SCI_SETINDICATORCURRENT, self.OCCURRENCE_HL_SLOT
        )
        for pos, length in ranges:
            self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, pos, length)
        self._occurrence_ranges = []

    def _update_occurrence_highlight(self) -> None:
        """Highlight all other occurrences of the selected word."""
        self._clear_occurrence_highlight()
        if not self.hasSelectedText():
            return
        sel = self.selectedText()
        if not sel or "\n" in sel or "\r" in sel:
            return
        if len(sel.strip()) < self.OCCURRENCE_MIN_LENGTH:
            return
        if len(sel) > 100:
            return
        if sel.strip() == "":
            return

        is_word = bool(re.match(r"^\w+$", sel))
        if is_word:
            pattern = r"\b" + re.escape(sel) + r"\b"
        else:
            pattern = re.escape(sel)

        try:
            regex = re.compile(pattern)
        except re.error:
            return

        try:
            sel_start = self.SendScintilla(QsciScintilla.SCI_GETSELECTIONSTART)
            sel_end = self.SendScintilla(QsciScintilla.SCI_GETSELECTIONEND)
        except Exception:
            return
        if sel_start > sel_end:
            sel_start, sel_end = sel_end, sel_start

        ranges: list = []
        try:
            text = self.text()
        except Exception:
            return
        if sel not in text:
            return
        # NOTE: One buffer copy serves the whole scan. Per-line
        char_starts = [0]
        byte_starts = [0]
        for line_text in text.split("\n"):
            char_starts.append(char_starts[-1] + len(line_text) + 1)
            byte_starts.append(byte_starts[-1] + len(line_text.encode("utf-8")) + 1)
        for match in regex.finditer(text):
            if len(ranges) >= self.OCCURRENCE_MAX_OCC:
                break
            line = bisect.bisect_right(char_starts, match.start()) - 1
            byte_start = byte_starts[line] + len(
                text[char_starts[line] : match.start()].encode("utf-8")
            )
            byte_len = len(match.group(0).encode("utf-8"))
            if byte_start >= sel_start and byte_start + byte_len <= sel_end:
                continue
            ranges.append((byte_start, byte_len))

        if not ranges:
            return
        self.SendScintilla(
            QsciScintilla.SCI_SETINDICATORCURRENT, self.OCCURRENCE_HL_SLOT
        )
        for pos, length in ranges:
            self.SendScintilla(QsciScintilla.SCI_INDICATORFILLRANGE, pos, length)
        self._occurrence_ranges = ranges

    def _emit_position(self, line: int, col: int) -> None:
        """Forward cursor position changes to the ``position_changed`` signal."""
        self.position_changed.emit(line, col)

    def resizeEvent(self, event) -> None:
        self.hide_error_message()
        super().resizeEvent(event)
        self._update_debug_stack_position()
        try:
            self._update_elf_button_position()
        except Exception:
            pass

    def wheelEvent(self, event) -> None:
        """Dismiss all popups when the editor scrolls."""
        if bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            delta = event.angleDelta().y()
            if delta > 0:
                self.zoomIn()
            elif delta < 0:
                self.zoomOut()
            event.accept()
            return
        self._dismiss_all_popups()
        try:
            popup = getattr(self, "_elf_popup", None)
            if popup is not None and popup.isVisible():
                popup.hide()
        except Exception:
            pass
        super().wheelEvent(event)
        self._goto_link.clear()
        QTimer.singleShot(0, self._goto_link.refresh_from_cursor)

    def changeEvent(self, event) -> None:
        if event.type() in (
            QEvent.Type.StyleChange,
            QEvent.Type.PaletteChange,
        ):
            if getattr(self, "_in_change_event", False):
                return
            self._in_change_event = True
            try:
                self._setup_margins()
                self._setup_caret()
                self._setup_folding()
                self._setup_edge()
                self._apply_brace_highlight_colors()
                try:
                    self._apply_occurrence_highlight_colors()
                except Exception:
                    pass
            finally:
                self._in_change_event = False
        elif event.type() == QEvent.Type.WindowStateChange:
            self._dismiss_all_popups(force=True)
        super().changeEvent(event)

    def hideEvent(self, event) -> None:
        """Dismiss hover when the editor is hidden (tab switch)."""
        self._dismiss_all_popups(force=True)
        super().hideEvent(event)

    def focusOutEvent(self, event) -> None:
        """Dismiss hover flyout and the navigation link when the editor loses focus.

        NOTE: focus moving into the hover flyout keeps both the flyout and the Ctrl+hover link;
        the next pointer move re-evaluates the link with the live Ctrl state.
        """
        try:
            flyout = getattr(self, "_hover_flyout", None)
            if flyout is not None and flyout.isVisible():
                try:
                    new_focus = QApplication.focusWidget()
                    if new_focus is not None and (
                        new_focus is flyout or flyout.isAncestorOf(new_focus)
                    ):
                        super().focusOutEvent(event)
                        return
                except Exception:
                    pass
                try:
                    if flyout.underMouse() or flyout.contains_global_pos(QCursor.pos()):
                        super().focusOutEvent(event)
                        return
                except Exception:
                    pass
                try:
                    active = QApplication.activeWindow()
                    if active is not None and (
                        active is flyout or flyout.isAncestorOf(active)
                    ):
                        super().focusOutEvent(event)
                        return
                except Exception:
                    pass
        except Exception:
            pass
        self._goto_link.clear()
        self._dismiss_hover_flyout(force=True)
        super().focusOutEvent(event)

    @property
    def font_size(self) -> int:
        """Current font point size."""
        return self._font_size

    @font_size.setter
    def font_size(self, size: int) -> None:
        self._font_size = int(size)
        self._font.setPointSize(self._font_size)
        self.setFont(self._font)
        self.setMarginsFont(self._font)
        if self._lexer and hasattr(self._lexer, "setFont"):
            self._lexer.setFont(self._font, -1)

    def set_editor_font(self, font) -> None:
        """Set the editor font family or QFont instance."""
        if isinstance(font, QFont):
            self._font = QFont(font)
            if not Fonts.is_installed(self._font.family()):
                self._font.setFamily(
                    Fonts.resolve_family(self._font.family(), monospace=True)
                )
        else:
            # NOTE: Scintilla receives the family *name*; an uninstalled name makes fontconfig pick
            # a proportional face on some desktops (e.g. Fedora KDE) and glyphs overlap.
            self._font = Fonts.monospace(
                [str(font), "Consolas", "Courier New"], self.font_size
            )
        self._font.setStyleHint(QFont.StyleHint.Monospace)
        self._font.setFixedPitch(True)

        self._font.setPointSize(self.font_size)
        self.setFont(self._font)
        self.setMarginsFont(self._font)

        if self._lexer and hasattr(self._lexer, "setFont"):
            self._lexer.setFont(self._font, -1)

    def set_editor_font_size(self, font_size: int) -> None:
        """Set the editor font point size."""
        self.font_size = int(font_size)

    def keyReleaseEvent(self, e: QKeyEvent) -> None:
        """Remove the navigation link when Ctrl is released."""
        if e.key() == Qt.Key.Key_Control and not e.isAutoRepeat():
            self._goto_link.clear()
        super().keyReleaseEvent(e)

    def keyPressEvent(self, e: QKeyEvent) -> None:
        """Intercept key events for goto definition and enhanced enter/return behaviour."""
        if e.key() == Qt.Key.Key_Control and not e.isAutoRepeat():
            self._goto_link.refresh_from_cursor(ctrl_down=True)
        self.hide_error_message()
        if bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            _k = e.key()
            if _k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self.zoomIn()
                e.accept()
                return
            if _k == Qt.Key.Key_Minus:
                self.zoomOut()
                e.accept()
                return
            if _k == Qt.Key.Key_0:
                self.reset_zoom_level()
                e.accept()
                return
        if getattr(self, "_binary_mode", False):
            allowed = {
                Qt.Key.Key_Left,
                Qt.Key.Key_Right,
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
                Qt.Key.Key_PageUp,
                Qt.Key.Key_PageDown,
                Qt.Key.Key_Home,
                Qt.Key.Key_End,
                Qt.Key.Key_Escape,
            }
            mods = e.modifiers()
            is_ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
            if is_ctrl and e.key() in (
                Qt.Key.Key_A,
                Qt.Key.Key_C,
                Qt.Key.Key_F,
                Qt.Key.Key_G,
            ):
                super().keyPressEvent(e)
                return
            if e.key() in allowed:
                super().keyPressEvent(e)
                return
            e.ignore()
            return

        if e.key() == Qt.Key.Key_F12:
            self.execute_goto_definition()
            e.accept()
            return

        if self.isReadOnly():
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                e.ignore()
                return
            super().keyPressEvent(e)
            return

        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            line, index = self.getCursorPosition()
            current_line_text = self.text(line)

            base_indent = ""
            for ch in current_line_text:
                if ch in (" ", "\t"):
                    base_indent += ch
                else:
                    break

            if current_line_text.rstrip().endswith((":", "{", "(")):
                indent = base_indent + (" " * self._INDENTATION_SPACING)
            else:
                indent = base_indent

            self.beginUndoAction()
            self.insert("\n" + indent)
            self.endUndoAction()
            self.setCursorPosition(line + 1, len(indent))
            return

        super().keyPressEvent(e)

    def mouseMoveEvent(self, e):
        """Track cursor movement for breakpoint margin hover and Ctrl+hover links."""
        super().mouseMoveEvent(e)
        self._last_mouse_pos = e.position().toPoint()
        self._goto_link.update(
            self._last_mouse_pos,
            bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier),
        )

        if self._hover_controller is not None:
            self._hover_controller.eventFilter(self, e)

        w0 = self.SendScintilla(QsciScintilla.SCI_GETMARGINWIDTHN, 0)
        w1 = self.SendScintilla(QsciScintilla.SCI_GETMARGINWIDTHN, 1)

        margin_start = w0
        margin_end = w0 + w1

        x = self._last_mouse_pos.x()
        y = self._last_mouse_pos.y()

        if margin_start <= x < margin_end:
            pos = self.SendScintilla(QsciScintilla.SCI_POSITIONFROMPOINT, x, y)
            if pos != -1:
                line = self.SendScintilla(QsciScintilla.SCI_LINEFROMPOSITION, pos)
                self._update_hover_breakpoint(line)
            else:
                self._clear_hover_breakpoint()
        else:
            self._clear_hover_breakpoint()

    def leaveEvent(self, event):
        """Mouse left the editor."""
        self._clear_hover_breakpoint()
        self._goto_link.clear()
        super().leaveEvent(event)

    def mousePressEvent(self, e: QKeyEvent) -> None:
        """Intercept Ctrl+Click for go-to-definition navigation."""
        self.hide_error_message()
        if (
            e.button() == Qt.MouseButton.LeftButton
            and e.modifiers() == Qt.KeyboardModifier.ControlModifier
        ):
            px = int(e.position().x())
            py = int(e.position().y())
            position = self.SendScintilla(QsciScintilla.SCI_POSITIONFROMPOINT, px, py)
            self._goto_link.clear()
            if position != -1:
                line, col = self.lineIndexFromPosition(position)
                self.setCursorPosition(line, col)
                self.execute_goto_definition()
                e.accept()
                return

        super().mousePressEvent(e)

    @staticmethod
    def _create_circle_image(size: int, radius: int, color: QColor) -> QImage:
        """Draws a centered anti-aliased circle on a transparent QImage."""
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)

        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))

        center = size // 2
        painter.drawEllipse(center - radius, center - radius, radius * 2, radius * 2)
        painter.end()
        return image

    def _update_hover_breakpoint(self, line: int) -> None:
        """Render semi-transparent hover circle if line has no active breakpoint."""
        if line < 0 or line >= self.lines():
            self._clear_hover_breakpoint()
            return

        if self._hovered_breakpoint_line == line:
            return

        self._clear_hover_breakpoint()

        mask = self.markersAtLine(line)
        if not (mask & (1 << self.MARKER_BREAKPOINT)):
            self.markerAdd(line, self.MARKER_HOVER)
            self._hovered_breakpoint_line = line

    def _clear_hover_breakpoint(self) -> None:
        """Remove active hover preview circle."""
        if self._hovered_breakpoint_line is not None:
            self.markerDelete(self._hovered_breakpoint_line, self.MARKER_HOVER)
            self._hovered_breakpoint_line = None

    def _on_margin_clicked(
        self, margin: int, line: int, modifiers: Qt.KeyboardModifier
    ) -> None:
        """Handles click actions for breakpoints and colorpicker margins."""

        if margin == self.MARGIN_BREAKPOINT:
            mask = self.markersAtLine(line)
            if mask & (1 << self.MARKER_BREAKPOINT):
                self.markerDelete(line, self.MARKER_BREAKPOINT)
                self.markerAdd(line, self.MARKER_HOVER)
                self._hovered_breakpoint_line = line
            else:
                self.markerDelete(line, self.MARKER_HOVER)
                self.markerAdd(line, self.MARKER_BREAKPOINT)
                self._hovered_breakpoint_line = None

        elif margin == self.COLOR_MARGIN:
            info = self._get_color_by_line(line)
            if not info:
                return

            current_color, old_str, start_col, end_col = info

            options = QColorDialog.ColorDialogOption.ShowAlphaChannel
            new_color = QColorDialog.getColor(
                current_color, self, "Select Color", options
            )

            if new_color.isValid() and new_color != current_color:
                self._apply_color_to_line(line, old_str, new_color, start_col, end_col)

    def get_breakpoint_lines(self) -> set[int]:
        """Scans the document and returns a set of 1-based line numbers where
        breakpoint markers currently exist."""
        breakpoint_lines = set()

        mask = 1 << self.MARKER_BREAKPOINT
        current_line = 0
        total_lines = self.lines()

        while current_line < total_lines:
            found_line = self.markerFindNext(current_line, mask)
            if found_line == -1:
                break

            breakpoint_lines.add(found_line + 1)

            current_line = found_line + 1

        return breakpoint_lines

    def set_execution_line_highlight(self, line: int) -> None:
        """Highlight the given 1-based line as the current execution point."""
        self.clear_all_execution_highlights()
        line_idx = line - 1
        if 0 <= line_idx < self.lines():
            self.markerAdd(line_idx, self.MARKER_EXEC_LINE)
            self.ensureLineVisible(line_idx)

    def clear_all_execution_highlights(self) -> None:
        """Remove every execution-line highlight marker from the document."""
        self.markerDeleteAll(self.MARKER_EXEC_LINE)

    def show_debug_stack_frame(
        self, line: int, info_text: str = "Stack Info Placeholder"
    ):
        """Displays a red-bordered frame widget directly below the given 1-based line number."""
        if self._paused_line != -1 and self._paused_line != line:
            old_idx = self._paused_line - 1
            if 0 <= old_idx < self.lines():
                self.clearAnnotations(old_idx)

        self._paused_line = line
        line_idx = line - 1

        if self._debug_stack_widget is None:
            self._debug_stack_widget = StackInfoFrame(self)

        self._debug_stack_widget.content_label.setText(info_text)
        self.annotate(line_idx, "\n\n", 0)

        self._debug_stack_widget.show()
        self._update_debug_stack_position()

    def hide_debug_stack_frame(self):
        """Removes the debug stack frame and collapses reserved space back together."""
        if self._paused_line != -1:
            line_idx = self._paused_line - 1
            self.clearAnnotations(line_idx)
            self._paused_line = -1

        if self._debug_stack_widget:
            self._debug_stack_widget.hide()

    def _update_debug_stack_position(self):
        """Calculates exact viewport coordinates and moves/resizes frame on viewport scroll or resize."""
        if self._paused_line < 1 or self._debug_stack_widget is None:
            return

        line_idx = self._paused_line - 1

        char_pos = self.positionFromLineIndex(line_idx, 0)
        line_y = self.SendScintilla(QsciScintilla.SCI_POINTYFROMPOSITION, 0, char_pos)
        line_height = self.SendScintilla(QsciScintilla.SCI_TEXTHEIGHT, line_idx)

        # SCI_POINTYFROMPOSITION already includes left margins, so do not add
        # a separate margin_offset here (was a 1px/width regression).
        frame_x = 10
        frame_y = line_y + line_height + 2
        frame_width = max(300, self.viewport().width() - frame_x - 35)
        frame_height = 55

        if frame_y < 0 or frame_y > self.viewport().height():
            self._debug_stack_widget.hide()
        else:
            self._debug_stack_widget.show()
            self._debug_stack_widget.setGeometry(
                frame_x, frame_y, frame_width, frame_height
            )

    def _get_color_by_line(self, line_number: int) -> tuple[Any, str, int, int] | None:
        """Scans a specific line and extracts the indicated color from it by
        using a set of compiled regular expressions (COLOR_REGEX)."""
        line_text = self.text(line_number)
        match = COLOR_REGEX.search(line_text)
        if not match:
            return None

        color_str = match.group(0)
        color = self._parse_color(color_str)

        if color and color.isValid():
            return (color, color_str, match.start(), match.end())

        return None

    def _parse_color(self, color_str: str) -> QColor | None:
        """
        Parses Hex, RGB, or RGBA string colors into QColor instances.
        """
        color_str = color_str.strip()

        if color_str.startswith("#"):
            hex_body = color_str[1:]
            if len(hex_body) in (3, 4):
                expanded = "".join(c * 2 for c in hex_body)
                color_str = f"#{expanded}"

            color = QColor(color_str)
            return color if color.isValid() else None

        if color_str.startswith("rgb"):
            nums = re.findall(r"[\d\.]+", color_str)
            if len(nums) in (3, 4):
                r, g, b = map(int, nums[:3])
                a = int(float(nums[3]) * 255) if len(nums) == 4 else 255
                return QColor(r, g, b, a)

        return None

    def _create_color_swatch(self, color: QColor, size: int = 14) -> QPixmap:
        """Draws a clean, rounded square color preview with a border."""
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if color.alpha() < 255:
            painter.fillRect(0, 0, size, size, QColor(220, 220, 220))
            painter.fillRect(0, 0, size // 2, size // 2, QColor(255, 255, 255))
            painter.fillRect(
                size // 2, size // 2, size // 2, size // 2, QColor(255, 255, 255)
            )

        painter.setBrush(QBrush(color))
        painter.setPen(QPen(QColor(120, 120, 120, 200), 1))
        painter.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
        painter.end()

        return pixmap

    def _get_or_create_color_marker(self, color: QColor) -> int:
        """Returns an existing marker ID for this color, or defines a new one."""
        rgba = color.rgba()
        if rgba in self._color_marker_cache:
            return self._color_marker_cache[rgba]

        marker_id = self._next_color_marker_id
        self._next_color_marker_id += 1
        if self._next_color_marker_id > self.COLOR_MARKER_END:
            self._next_color_marker_id = self.COLOR_MARKER_START

        for cached_rgba, m_id in list(self._color_marker_cache.items()):
            if m_id == marker_id:
                del self._color_marker_cache[cached_rgba]
                break

        swatch = self._create_color_swatch(color)
        self.markerDefine(swatch, marker_id)

        self._color_marker_cache[rgba] = marker_id
        return marker_id

    _COLOR_MARKER_MASK = (1 << (COLOR_MARKER_END + 1)) - (1 << COLOR_MARKER_START)

    def update_line_color_indicator(self, line_number: int) -> None:
        """Checks a line for a color string and updates its margin marker."""
        info = self._get_color_by_line(line_number)

        present = self.markersAtLine(line_number) & self._COLOR_MARKER_MASK
        if present:
            for m_id in range(self.COLOR_MARKER_START, self.COLOR_MARKER_END + 1):
                if present & (1 << m_id):
                    self.markerDelete(line_number, m_id)

        if info:
            color, _, _, _ = info
            marker_id = self._get_or_create_color_marker(color)
            self.markerAdd(line_number, marker_id)

    def _init_color_debouncer(self) -> None:
        """Route color-margin rendering through a 300 ms single-shot timer."""
        self._color_update_timer = QTimer(self)
        self._color_update_timer.setSingleShot(True)
        self._color_update_timer.setInterval(300)
        self._color_update_timer.timeout.connect(self.update_visible_color_indicators)
        self.textChanged.disconnect(self.update_visible_color_indicators)
        self.textChanged.connect(self._trigger_color_update)

    def _trigger_color_update(self) -> None:
        """Restart the color-margin debounce timer on text change."""
        self._color_scanned_lines.clear()
        self._color_update_timer.start()

    def update_visible_color_indicators(self) -> None:
        """Scans and updates color markers only for lines currently visible in the editor."""
        first_line = self.firstVisibleLine()
        visible_count = self.SendScintilla(QsciScintilla.SCI_LINESONSCREEN)

        if visible_count <= 0:
            last_line = self.lines()
        else:
            last_line = min(self.lines(), first_line + visible_count + 1)

        # NOTE: scanned lines are remembered until the text changes, so scrolling only scans
        # the lines that newly come into view.
        scanned = self._color_scanned_lines
        for line in range(first_line, last_line):
            if line in scanned:
                continue
            self.update_line_color_indicator(line)
            scanned.add(line)

    def _apply_color_to_line(
        self, line: int, old_str: str, new_color: QColor, start_col: int, end_col: int
    ) -> None:
        """Replaces the color string in the editor while preserving undo history."""
        new_str = self._format_color_string(old_str, new_color)

        self.beginUndoAction()
        self.setSelection(line, start_col, line, end_col)
        self.replaceSelectedText(new_str)
        self.endUndoAction()

    def _format_color_string(self, old_str: str, new_color: QColor) -> str:
        """Formats new_color to match the format (Hex/RGB/RGBA) and case of old_str."""
        r, g, b, a = (
            new_color.red(),
            new_color.green(),
            new_color.blue(),
            new_color.alpha(),
        )

        if old_str.strip().startswith("rgb"):
            if "rgba" in old_str or a < 255:
                alpha_str = f"{a / 255.0:.2f}".rstrip("0").rstrip(".")
                return f"rgba({r}, {g}, {b}, {alpha_str})"
            return f"rgb({r}, {g}, {b})"

        is_uppercase = any(c.isupper() for c in old_str)

        if a < 255:
            hex_str = f"#{r:02x}{g:02x}{b:02x}{a:02x}"
        else:
            hex_str = f"#{r:02x}{g:02x}{b:02x}"

        return hex_str.upper() if is_uppercase else hex_str

    def _request_async_navigation(
        self, action: str, line: int, col: int, file_path: str | None
    ) -> bool:
        """Queue an async navigation request for this editor when available."""
        self._ensure_navigation_manager()
        manager = getattr(self, "_navigation_manager", None)
        provider = getattr(self, "current_provider", None)
        if manager is None or provider is None:
            return False
        if getattr(manager, "provider", None) is not provider:
            return False
        if not hasattr(self, "_navigation_symbols"):
            self._navigation_symbols = {}
        if not hasattr(self, "_async_navigation_generations"):
            self._async_navigation_generations = {}
        self._navigation_symbols[action] = self._symbol_at(line, col)
        self._async_navigation_generations[action] = getattr(
            self, "_navigation_generation", 0
        )
        try:
            return bool(manager.request(action, self.text(), line, col, file_path))
        except Exception as exc:
            logger.debug("Async %s request failed: %s", action, exc)
            return False

    def _ensure_navigation_manager(self) -> None:
        """Create the C++ navigation manager when this editor has none yet."""
        if getattr(self, "_navigation_manager", None) is not None:
            return
        provider = getattr(self, "current_provider", None)
        factory = getattr(provider, "create_navigation_manager", None)
        if not callable(factory):
            return
        tab_editor = getattr(self, "_parent", None)
        try:
            factory(
                self,
                self.current_file_path,
                self,
                tab_editor=tab_editor,
            )
        except Exception as exc:
            logger.warning("Could not initialize C++ navigation manager: %s", exc)

    def _on_navigation_ready(
        self,
        request_id: int,
        action: str,
        targets: list,
        line: int,
        file_path: str,
    ) -> None:
        """Handle completed async navigation results from the worker thread.

        A result is dropped when another navigation request was made after it, so a slow
        lookup cannot override the user's latest jump.

        Args:
            request_id: Manager request id.
            action: Navigation kind.
            targets: Provider targets.
            line: Line the request started from.
            file_path: File the request started from.
        """
        symbol = getattr(self, "_navigation_symbols", {}).pop(action, None)
        generation = getattr(self, "_async_navigation_generations", {}).pop(
            action, None
        )
        if generation is not None and generation != getattr(
            self, "_navigation_generation", 0
        ):
            return
        self._finish_navigation(action, targets, line, symbol, file_path)

    def execute_goto_definition(self, line: int = None, col: int = None) -> None:
        """Resolve the symbol under the cursor and navigate to its definition."""
        self._execute_navigation("definition", line, col)

    def execute_goto_declaration(self, line: int = None, col: int = None) -> None:
        """Resolve the symbol under the cursor and navigate to its declaration."""
        self._execute_navigation("declaration", line, col)

    def execute_goto_implementation(self, line: int = None, col: int = None) -> None:
        """Resolve the symbol under the cursor and navigate to its implementation(s)."""
        self._execute_navigation("implementation", line, col)

    def execute_find_references(self, line: int = None, col: int = None) -> None:
        """Find all references to the symbol under the cursor."""
        self._execute_navigation("reference", line, col)

    def _execute_navigation(self, action: str, line: int | None, col: int | None) -> None:
        """Resolve *action* for the symbol at *line*/*col* and navigate to the result.

        The provider's async navigation manager is used when it has one. Otherwise kinds in
        ``_background_kinds`` run on a worker thread and the rest are resolved inline. Every
        request advances one generation counter, so only the newest request's result is
        applied, whichever path it took. An empty result is reported with
        ``_show_navigation_failure``.

        Args:
            action: ``definition``, ``declaration``, ``implementation`` or ``reference``.
            line: 0-based line, or None for the cursor position.
            col: 0-based column, or None for the cursor position.
        """
        self._dismiss_hover_flyout(force=True)
        try:
            controller = getattr(self, "_hover_controller", None)
            if controller is not None:
                controller.cancel_pending_hover()
        except Exception:
            pass

        provider = self.current_provider
        if not provider:
            return

        self._navigation_generation = getattr(self, "_navigation_generation", 0) + 1
        try:
            if line is None or col is None:
                line, col = self.getCursorPosition()
            file_path = getattr(self, "current_file_path", None) or None
            try:
                from editor.utils.workspace import get_workspace_dir

                project_root = get_workspace_dir(self) or None
            except Exception:
                project_root = None

            if self._request_async_navigation(action, line, col, file_path):
                return
            symbol = self._symbol_at(line, col)
            if action in self._background_kinds(provider):
                self._navigate_in_background(
                    provider, action, line, col, symbol, file_path, project_root
                )
                return
            targets = self._resolve_navigation(
                provider, action, self.text(), line, col, file_path, project_root
            )
            self._finish_navigation(action, targets, line, symbol, file_path)
        except Exception as exc:
            logger.debug("%s failed: %s", self._NAVIGATION_LABELS.get(action, action), exc)

    @classmethod
    def _background_kinds(cls, provider) -> frozenset:
        """Return the navigation kinds *provider* resolves on a worker thread.

        Args:
            provider: The language provider.

        Returns:
            The provider's ``background_navigation`` set when it declares one, else the
            project-wide kinds in ``_BACKGROUND_NAVIGATION``.
        """
        kinds = getattr(type(provider), "background_navigation", None)
        if isinstance(kinds, frozenset):
            return kinds | cls._BACKGROUND_NAVIGATION
        return cls._BACKGROUND_NAVIGATION

    @classmethod
    def _resolve_navigation(
        cls,
        provider,
        action: str,
        text: str,
        line: int,
        col: int,
        file_path: str | None,
        project_root: str | None,
    ) -> list:
        """Ask *provider* for the *action* targets, falling back to the legacy signature.

        Args:
            provider: The language provider.
            action: Navigation kind.
            text: Buffer snapshot.
            line: 0-based line.
            col: 0-based column.
            file_path: Path of the buffer, when saved.
            project_root: Workspace root, when known.

        Returns:
            The provider's targets (any supported shape), or an empty list.
        """
        resolver = getattr(provider, cls._NAVIGATION_RESOLVERS[action])
        try:
            targets = resolver(text, line, col, file_path, project_root)
        except TypeError:
            targets = resolver(text, line, col)
        return targets or []

    def _finish_navigation(
        self,
        action: str,
        targets,
        line: int,
        symbol: str | None,
        file_path: str | None,
    ) -> None:
        """Open the targets of a finished request, or report that there are none.

        Args:
            action: Navigation kind.
            targets: Provider targets.
            line: Line the request started from.
            symbol: Identifier the request was made for.
            file_path: File the request started from.
        """
        if not targets:
            self._show_navigation_failure(action, symbol)
            return
        if action == "reference" and self._only_origin(targets, line, file_path):
            self._show_navigation_notice(action, self._UNUSED_SYMBOL_NOTICE, symbol)
            return
        self._navigate_to_targets(targets, line, file_path, kind=action)

    def _only_origin(self, targets, line: int, file_path: str | None) -> bool:
        """Tell whether *targets* holds nothing but the line the request started from.

        Args:
            targets: Provider targets in any supported shape.
            line: Line the request started from.
            file_path: File the request started from, or None for an unsaved buffer.

        Returns:
            True when every target is on *line* of *file_path*.
        """
        origin = file_path or IN_BUFFER_PATH
        normalized = self.normalize_targets(targets)
        return bool(normalized) and all(
            path == origin and target_line == line
            for path, target_line, _col in normalized
        )

    def _navigate_in_background(
        self,
        provider,
        action: str,
        line: int,
        col: int,
        symbol: str,
        file_path: str | None,
        project_root: str | None,
    ) -> None:
        """Resolve *action* on a worker thread; only the newest request is applied.

        The request belongs to the generation ``_execute_navigation`` started for it; any later
        navigation request, background or not, supersedes it.

        Args:
            provider: The language provider (thread-safe for navigation calls).
            action: Navigation kind.
            line: 0-based line.
            col: 0-based column.
            symbol: Identifier at the position.
            file_path: Path of the buffer, when saved.
            project_root: Workspace root, when known.
        """
        generation = getattr(self, "_navigation_generation", 0)
        text = self.text()
        resolve = self._resolve_navigation
        signal = self._navigation_resolved

        def work() -> None:
            try:
                targets = resolve(provider, action, text, line, col, file_path, project_root)
            except Exception:
                logger.debug("Background %s lookup failed", action, exc_info=True)
                targets = []
            try:
                signal.emit(generation, action, targets, line, symbol, file_path or "")
            except RuntimeError:
                logger.debug("Editor closed before the %s lookup finished", action)

        threading.Thread(target=work, name="DreamStudio-Navigation", daemon=True).start()

    def _on_background_navigation(
        self,
        generation: int,
        action: str,
        targets: object,
        line: int,
        symbol: str,
        file_path: str,
    ) -> None:
        """Apply a background lookup on the GUI thread unless a newer one superseded it.

        Args:
            generation: Request generation.
            action: Navigation kind.
            targets: Provider targets.
            line: Line the request started from.
            symbol: Identifier the request was made for.
            file_path: File the request started from, or an empty string.
        """
        if generation != getattr(self, "_navigation_generation", 0):
            return
        self._finish_navigation(action, targets, line, symbol, file_path or None)

    def execute_goto_implementation_file(self) -> bool:
        """Open the companion file of this buffer (C/C++ header <-> source) off the GUI thread.

        The provider's search runs on a worker thread; only the newest request opens a tab. A
        missing companion is reported with a warning notification.

        Returns:
            Whether a lookup was started (the file is saved and its provider has companions).
        """
        file_path = getattr(self, "current_file_path", None) or ""
        provider = self.current_provider
        if not file_path or provider is None or not provider.supports_alternate_file():
            return False

        lookup = getattr(self, "_alternate_file_lookup", None)
        if lookup is None:
            from editor.Ironica.utils.alternate_file import AlternateFileLookup

            lookup = AlternateFileLookup(self)
            self._alternate_file_lookup = lookup
        try:
            from editor.utils.workspace import get_workspace_dir

            workspace = get_workspace_dir(self) or None
        except Exception:
            workspace = None
        self._navigation_generation = getattr(self, "_navigation_generation", 0) + 1
        generation = self._navigation_generation

        def deliver(origin: str, companion: str) -> None:
            if generation == getattr(self, "_navigation_generation", 0):
                self._open_implementation_file(origin, companion)

        lookup.request(provider, file_path, workspace, deliver)
        return True

    def _open_implementation_file(self, file_path: str, companion: str) -> None:
        """Open *companion*, or report that *file_path* has none.

        Args:
            file_path: File the lookup started from.
            companion: Companion path, or an empty string when none was found.
        """
        if not companion:
            try:
                from editor.utils.notifications.notification_manager import (
                    get_notification_manager,
                )

                get_notification_manager().add_warning(
                    "Switch Header/Source",
                    f"No matching header or source file found for "
                    f"'{os.path.basename(file_path)}'.",
                    "Navigation",
                )
            except Exception:
                logger.debug("Could not report a missing companion for %s", file_path)
            return
        tab_widget = self._parent
        if tab_widget is not None and hasattr(tab_widget, "open_file_by_path"):
            tab_widget.open_file_by_path(companion)

    def _coerce_target(self, item) -> tuple[str, int, int] | None:
        """Return (file_path, line, col), or None if item has no usable path.

        ``IN_BUFFER_PATH`` is a location in this buffer (a provider's answer for an unsaved
        file); it becomes this buffer's path when it has one. A missing or empty path is dropped.

        Args:
            item: One provider target: a dict, a tuple/list or an object with attributes.

        Returns:
            The normalised triple, or None.
        """
        if item is None:
            return None
        if isinstance(item, dict):
            path = item.get("file_path") or item.get("path")
            line = item.get("line", 0)
            col = item.get("col", item.get("column", 0))
        elif isinstance(item, (tuple, list)):
            if len(item) < 2 or not isinstance(item[0], (str, type(None))):
                return None
            path, line = item[0], item[1]
            col = item[2] if len(item) > 2 else 0
        else:
            path = getattr(item, "file_path", None) or getattr(item, "path", None)
            line = getattr(item, "line", 0)
            col = getattr(item, "col", getattr(item, "column", 0))
        if not path:
            return None
        path = str(path)
        if path == IN_BUFFER_PATH:
            path = getattr(self, "current_file_path", None) or IN_BUFFER_PATH
        try:
            return (path, int(line or 0), int(col or 0))
        except (TypeError, ValueError):
            return None

    def normalize_targets(self, targets) -> list[tuple[str, int, int]]:
        """Accept any plugin's result shape and return a list of 3-tuples.

        Args:
            targets: Provider result: one target or a sequence of targets.

        Returns:
            Unique ``(file_path, line, col)`` triples; ``file_path`` is ``IN_BUFFER_PATH`` for a
            location in this unsaved buffer.
        """
        if not targets:
            return []
        if (
            isinstance(targets, (tuple, list))
            and len(targets) >= 2
            and isinstance(targets[0], str)
            and isinstance(targets[1], int)
        ):
            one = self._coerce_target(targets)
            return [one] if one else []
        if not isinstance(targets, (list, tuple)):
            targets = [targets]
        out, seen = [], set()
        for t in targets:
            c = self._coerce_target(t)
            if c and c not in seen:
                seen.add(c)
                out.append(c)
        return out

    def _navigate_to_targets(
        self,
        targets: list,
        current_line: int,
        current_file: str,
        kind: str = "target",
    ) -> None:
        """Navigate to a target or show a popup for multiple targets.

        Args:
            targets: Provider results in any supported shape.
            current_line: Line where navigation started.
            current_file: File where navigation started.
            kind: Navigation kind used for the popup label.
        """
        targets = self.normalize_targets(targets)
        if not targets:
            return

        if len(targets) == 1:
            file_path, target_line, target_col = targets[0]
            if (
                file_path == (current_file or IN_BUFFER_PATH)
                and target_line == current_line
            ):
                return
            self._open_target(file_path, target_line, target_col)
            return

        self._show_navigation_popup(targets, kind=kind)

    def _open_target(self, file_path: str, line: int, col: int) -> None:
        """Move the caret to *line*/*col* of *file_path*, opening the file when needed.

        Args:
            file_path: Target file; ``IN_BUFFER_PATH`` means this unsaved buffer.
            line: 0-based line.
            col: 0-based column.
        """
        if file_path == IN_BUFFER_PATH:
            self.setCursorPosition(line, col)
            self.ensureLineVisible(line)
            self.setFocus()
            return
        tab_widget = self._parent
        if tab_widget and hasattr(tab_widget, "open_file_at_line"):
            tab_widget.open_file_at_line(file_path, line)

            current_editor = tab_widget.currentWidget()
            if current_editor and hasattr(current_editor, "setCursorPosition"):
                current_editor.setCursorPosition(line, col)

    def _show_navigation_popup(self, targets: list, kind: str = "target") -> None:
        """Show or update the reusable popup for multiple navigation targets."""
        try:
            from editor.Ironica.plugins.cpp.navigation.popup import NavigationPopup
            from editor.Ironica.plugins.cpp.navigation.engine import NavigationResult

            nav_results = []
            for file_path, target_line, target_col in self.normalize_targets(targets):
                nav_results.append(
                    NavigationResult(
                        file_path=file_path,
                        line=target_line,
                        col=target_col,
                        display_name="",
                        kind=kind,
                    )
                )

            popup = getattr(self, "_navigation_popup", None)
            if popup is not None:
                try:
                    popup.isVisible()
                except RuntimeError:
                    popup = None
            if popup is None:
                popup = NavigationPopup(self.window())
                self._navigation_popup = popup
                try:
                    self.destroyed.connect(popup.deleteLater)
                except (AttributeError, TypeError):
                    pass
            if popup.isVisible():
                popup.hide()
            popup.set_results(
                nav_results, on_select=lambda r: self._navigate_to_result(r)
            )
            popup.show_at_cursor(self)
        except Exception as exc:
            logger.debug("Failed to show navigation popup: %s", exc)

    def _navigate_to_result(self, result) -> None:
        """Navigate to a specific navigation result."""
        try:
            self._open_target(result.file_path, result.line, result.col)
        except Exception as exc:
            logger.debug("Navigation to result failed: %s", exc)

    def _symbol_at(self, line: int, col: int) -> str:
        """Return the identifier at *line*/*col*, or an empty string.

        Args:
            line: 0-based line.
            col: 0-based column.

        Returns:
            The word Scintilla sees at that position.
        """
        try:
            return self.wordAtLineIndex(line, col) or ""
        except Exception:
            return ""

    def _show_navigation_failure(self, action: str, symbol: str | None = None) -> None:
        """Tell the user that a navigation request found nothing.

        The notification names the symbol and comes from the active language, e.g.
        ``No definition found for 'greet'.`` from ``Python``.

        Args:
            action: Navigation kind: ``definition``, ``declaration``, ``implementation`` or
                ``reference``.
            symbol: Identifier the request was made for, when known.
        """
        template = self._NAVIGATION_MISSES.get(action, "Nothing found for {symbol}.")
        self._show_navigation_notice(action, template, symbol)

    def _show_navigation_notice(
        self, action: str, template: str, symbol: str | None = None
    ) -> None:
        """Show a navigation warning titled after *action* and sent from the active language.

        Args:
            action: Navigation kind, used for the title.
            template: Message with a ``{symbol}`` placeholder.
            symbol: Identifier the request was made for, when known.
        """
        try:
            from editor.utils.notifications.notification_manager import (
                get_notification_manager,
            )

            title = self._NAVIGATION_LABELS.get(action, "Navigation")
            subject = f"'{symbol}'" if symbol else "the symbol under the cursor"
            lang = getattr(self, "current_lang", None)
            source = LanguageRegistry.get_display_name(lang) if lang else "Navigation"
            get_notification_manager().add_warning(
                title, template.format(symbol=subject), source=source
            )
        except Exception:
            logger.debug("Could not show the %s navigation notice", action, exc_info=True)

    def apply_visual_language(self, lang: str) -> None:
        """Preview *lang* highlighting without touching disk or session state."""
        if not lang or lang == "--":
            return
        try:
            from editor.Ironica.language_engine import LanguageRegistry

            if not LanguageRegistry.is_registered(lang):
                return
        except Exception:
            pass
        self.setLanguage(lang)
        try:
            self.retheme(getattr(self, "_theme_name", None) or self._active_theme())
        except Exception:
            pass

    def setLanguage(self, lang: str) -> None:
        """Assign a language to the editor and isolate native folding features."""
        self._teardown_hover_engine()

        if not lang:
            self._lexer = None
            self.setLexer(None)
            self.current_lang = None
            self.current_provider = None
            self.snippet_map.clear()
            return

        self.current_lang = lang
        self.current_provider = LanguageRegistry.get_provider(lang)
        config = LanguageRegistry.get_config(lang)

        self.snippet_map.clear()
        try:
            snippet_path = LanguageRegistry.get_snippet_path(lang)
        except Exception:
            snippet_path = None
        if snippet_path:
            self.load_snippets(snippet_path)

        if config:
            self._lexer = self._create_lexer(lang, self._resolve_config(config))
            self.setLexer(self._lexer)

            if hasattr(self._lexer, "setFont"):
                self._lexer.setFont(self._font, -1)
            self._apply_semantic_indicators()
            self._recompute_folds()
        else:
            self._lexer = None
            self.setLexer(None)

        self._setup_hover_engine()

    def _create_lexer(self, lang: str, config: dict):
        """Create an ``IronicaLexer`` for *lang*."""
        return IronicaLexer(self, config)

    def _active_theme(self) -> str:
        """Return the current IDE theme name, falling back to the active one."""
        win = self.window()
        if win is not self:
            name = getattr(win, "_current_theme_name", None)
            if name:
                return name
        from editor.Ironica.retheme import active_theme_name

        return active_theme_name() or self._theme_name

    def _resolve_config(self, config: dict) -> dict:
        """Resolve symbolic style colours for the active IDE theme."""
        from editor.Ironica.retheme import resolve_language_config

        return resolve_language_config(config, self._active_theme())

    def retheme(self, theme_name: str) -> None:
        """Re-apply base colours and the lexer palette for *theme_name*."""
        from editor.Ironica.retheme import (
            editor_colors,
            resolve_language_config,
            set_active_theme,
        )

        self._theme_name = theme_name or self._theme_name
        set_active_theme(self._theme_name)
        colors = editor_colors(self._theme_name)

        bg = colors["bg"]
        fg = colors["fg"]
        sel = colors["sel"]

        self.setPaper(bg)
        self.setColor(fg)
        self.setCaretForegroundColor(fg)
        self.setCaretLineBackgroundColor(colors["caret_line"])
        self.setMarginsBackgroundColor(bg)
        self.setMarginsForegroundColor(fg)
        self.setSelectionBackgroundColor(sel)
        self.setSelectionForegroundColor(fg)
        self.setEdgeColor(colors["edge"])
        self._apply_indent_guide_color(fg)
        self._apply_brace_highlight_colors(bg)
        try:
            self._apply_occurrence_highlight_colors(bg)
        except Exception:
            pass
        try:
            self._apply_diagnostic_colors(bg)
        except Exception:
            pass
        if getattr(self, "module_highlighter", None) is not None:
            self._apply_module_highlighter_colors(bg)
        strip = getattr(self, "_quick_access", None)
        if strip is not None:
            strip.refresh_theme()

        if self._lexer is not None and self.current_lang:
            config = LanguageRegistry.get_config(self.current_lang)
            if config:
                self._lexer.retheme(
                    resolve_language_config(config, self._theme_name),
                    bg=bg,
                    fg=fg,
                )

        fold_manager = getattr(self, "_fold_manager", None)
        if fold_manager is not None:
            try:
                fold_manager.retheme(bg)
            except Exception:
                pass

        self._apply_folding_display_colors()

        autocompletion = getattr(self, "_autocompletion_widget", None)
        if autocompletion is not None:
            try:
                autocompletion.retheme(bg, fg, sel)
            except Exception:
                pass

        hover_flyout = getattr(self, "_hover_flyout", None)
        if hover_flyout is not None:
            try:
                hover_flyout.retheme(self._theme_name)
            except Exception:
                pass

        signature_help = getattr(self, "_signature_help", None)
        if signature_help is not None:
            try:
                signature_help.retheme(bg, fg, sel)
            except Exception:
                pass

        parent = self.parent()
        minimap = getattr(parent, "minimap", None)
        if minimap is not None:
            retheme = getattr(minimap, "retheme", None)
            if retheme is not None:
                try:
                    retheme(self._theme_name, bg)
                except Exception:
                    pass

        if self.current_provider is not None:
            try:
                self.current_provider.invalidate_cache()
            except Exception:
                pass
        try:
            self._apply_semantic_indicators()
        except Exception:
            pass

    @staticmethod
    def _scintilla_rgb(hex_color: str) -> int:
        """Convert a ``#RRGGBB`` CSS colour to Scintilla's ``0x00BBGGRR``."""
        from PyQt6.QtGui import QColor

        c = QColor(hex_color)
        return ((c.blue() & 0xFF) << 16) | ((c.green() & 0xFF) << 8) | (c.red() & 0xFF)

    _IND_PROVIDER_BASE = 0

    def define_highlighter(
        self,
        slot: int,
        color: QColor,
        style: QsciScintilla.IndicatorStyle = QsciScintilla.IndicatorStyle.FullBoxIndicator,
        fill_alpha: Optional[int] = None,
        outline_alpha: Optional[int] = None,
        draw_under: bool = True,
    ) -> int:
        """Define a text highlighter usable with :meth:`highlight_range`.

        Args:
            slot: Fixed indicator number. It must not collide with the slots the editor drives
                through ``SendScintilla`` (0-18 and 24-25 are taken).
            color: Highlight colour.
            style: QScintilla indicator style.
            fill_alpha: Box fill opacity (0-255); ``None`` keeps the colour's own alpha.
            outline_alpha: Box outline opacity (0-255); ``None`` keeps QScintilla's default.
            draw_under: Paint the highlight under the text so the glyphs stay readable.

        Returns:
            The indicator number to pass to the other highlighter methods.
        """
        indicator = self.indicatorDefine(style, int(slot))
        fill = QColor(color)
        if fill_alpha is not None:
            fill.setAlpha(max(0, min(255, int(fill_alpha))))
        self.setIndicatorForegroundColor(fill, indicator)
        if outline_alpha is not None:
            outline = QColor(color)
            outline.setAlpha(max(0, min(255, int(outline_alpha))))
            self.setIndicatorOutlineColor(outline, indicator)
        self.setIndicatorDrawUnder(bool(draw_under), indicator)
        return indicator

    def _apply_module_highlighter_colors(self, bg: Optional[QColor] = None) -> None:
        """Tint the module highlighter with the theme's informational colour.

        The update notice is informational, so it reuses the colour the theme gives ``INFO``
        diagnostics, drawn as a flat full-height rectangle under the text, without an outline.

        Args:
            bg: Editor background; defaults to the current theme's.
        """
        try:
            from editor.Ironica.retheme import diagnostic_palette

            color = QColor(diagnostic_palette().get("INFO") or self.COLOR_MODULE_HIGHLIGHTER)
        except Exception:
            color = QColor(self.COLOR_MODULE_HIGHLIGHTER)
        if not color.isValid():
            color = QColor(self.COLOR_MODULE_HIGHLIGHTER)
        if bg is None:
            bg = self.paper()
        dark = QColor(bg).lightness() < 128
        fill_alpha, outline_alpha = self.MODULE_HL_DARK_ALPHAS if dark else self.MODULE_HL_LIGHT_ALPHAS
        self._module_hl_color = QColor(color)
        self.define_highlighter(
            self.MODULE_HL_SLOT,
            color,
            style=QsciScintilla.IndicatorStyle.FullBoxIndicator,
            fill_alpha=fill_alpha,
            outline_alpha=outline_alpha,
        )

    def module_highlight_color(self) -> QColor:
        """Return the theme colour currently used by the module highlighter."""
        return QColor(self._module_hl_color)

    def highlight_range(
        self,
        line_from: int,
        index_from: int,
        line_to: int,
        index_to: int,
        indicator_highlight: int,
    ) -> None:
        """Paint a highlighter over a text range.

        Works for any highlighter defined with :meth:`define_highlighter` (or QScintilla's
        ``indicatorDefine``). The range follows later edits of the text.

        Args:
            line_from: 0-based start line.
            index_from: 0-based start column, in characters.
            line_to: 0-based end line.
            index_to: 0-based end column (exclusive), in characters.
            indicator_highlight: Indicator number of the highlighter.
        """
        self.fillIndicatorRange(
            line_from, index_from, line_to, index_to, indicator_highlight
        )

    def clear_highlight(
        self,
        line_from: int,
        index_from: int,
        line_to: int,
        index_to: int,
        indicator_highlight: int,
    ) -> None:
        """Remove a highlighter from a text range.

        Args:
            line_from: 0-based start line.
            index_from: 0-based start column, in characters.
            line_to: 0-based end line.
            index_to: 0-based end column (exclusive), in characters.
            indicator_highlight: Indicator number of the highlighter.
        """
        self.clearIndicatorRange(
            line_from, index_from, line_to, index_to, indicator_highlight
        )

    def clear_all_highlights(self, indicator_highlight: int) -> None:
        """Remove a highlighter from the whole buffer.

        Args:
            indicator_highlight: Indicator number of the highlighter.
        """
        length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        if length <= 0:
            return
        self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, int(indicator_highlight))
        self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, 0, length)

    def highlight_span_at(self, position: int, indicator_highlight: int) -> Optional[tuple]:
        """Return the highlighted run that covers a byte position.

        Args:
            position: Byte position in the document.
            indicator_highlight: Indicator number of the highlighter.

        Returns:
            ``(start, end)`` byte positions of the run, or ``None`` when *position* is not
            highlighted.
        """
        length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        if position is None or position < 0 or position >= length:
            return None
        slot = int(indicator_highlight)
        if not self.SendScintilla(QsciScintilla.SCI_INDICATORVALUEAT, slot, position):
            return None
        start = self.SendScintilla(QsciScintilla.SCI_INDICATORSTART, slot, position)
        end = self.SendScintilla(QsciScintilla.SCI_INDICATOREND, slot, position)
        return (int(start), int(end)) if end > start else None

    def highlight_spans(self, indicator_highlight: int) -> list:
        """Return every highlighted run of a highlighter.

        Args:
            indicator_highlight: Indicator number of the highlighter.

        Returns:
            ``(start, end)`` byte positions of each run, in document order.
        """
        slot = int(indicator_highlight)
        length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        spans: list = []
        position = 0
        while position < length:
            end = int(self.SendScintilla(QsciScintilla.SCI_INDICATOREND, slot, position))
            if self.SendScintilla(QsciScintilla.SCI_INDICATORVALUEAT, slot, position):
                spans.append((position, end))
            if end <= position:
                break
            position = end
        return spans

    def is_hover_claimed(self, line: int, column: int) -> bool:
        """Return ``True`` when a feature shows its own card for the token at a position.

        The documentation flyout stays away from such tokens so two popups never stack.

        Args:
            line: 0-based line.
            column: 0-based column.

        Returns:
            Whether the hover belongs to another feature.
        """
        scanner = getattr(self, "_module_update_scanner", None)
        claims = getattr(scanner, "claims_hover", None)
        if not callable(claims):
            return False
        try:
            return bool(claims(line, column))
        except Exception:
            return False

    def quick_access_widget(self) -> "QuickAccessWidget":
        """Return the quick-access button strip pinned to the editor's top-right corner."""
        return self._quick_access

    def _apply_semantic_indicators(self) -> None:
        """Schedule semantic-highlight overlay analysis."""
        if self._defer_rival_paint(self._import_highlight_timer):
            return
        self._request_analysis()

    def load_from_file(self, file_path: str) -> None:
        """Load file contents into the editor."""
        if getattr(self, "_binary_mode", False):
            try:
                self.exit_binary_mode()
            except Exception:
                pass

        path_obj = pathlib.Path(file_path)
        if not path_obj.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # NOTE: Line endings are kept untranslated so CRLF/CR/mixed files round-trip byte-exactly;
        # the encoding (including a UTF-8 BOM) is remembered and reused on save.
        content, document_format = read_document(
            file_path, default_eol=self._eol_from_mode(self.eolMode())
        )
        self._document_format = document_format
        if document_format.lossy:
            logger.warning(
                "%s is not valid UTF-8 or %s; undecodable bytes were replaced",
                file_path,
                document_format.encoding,
            )

        self.current_file_path = file_path
        self.file_path_changed.emit(file_path)

        if self.current_provider and hasattr(self.current_provider, "invalidate_cache"):
            try:
                self.current_provider.invalidate_cache()
            except Exception:
                pass

        prev_dirty = self._is_dirty
        self.blockSignals(True)
        try:
            self.setText(content)
            self.setEolMode(self._eol_mode_for(document_format.eol))
        finally:
            self.blockSignals(False)
        self.setModified(False)
        self.clear_save_indicators()
        self._is_dirty = False
        self._fold_display_text_cache.clear()
        self.dirty_state_changed.emit(False)
        if prev_dirty:
            try:
                from editor.utils.git_control.status_service import get_status_service

                get_status_service().request_scan("editor:load_dirty_false")
            except Exception:
                pass
        self._dismiss_hover_flyout()
        self._recompute_folds()
        self._disk_signature = disk_signature(file_path)
        self.set_file_deleted(False)

        try:
            write_bits = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
            if not (path_obj.stat().st_mode & write_bits):
                self.setReadOnly(True)
                try:
                    self._update_readonly_tab_indicator(True)
                except Exception:
                    pass
            else:
                if self.isReadOnly():
                    self.setReadOnly(False)
                    try:
                        self._update_readonly_tab_indicator(False)
                    except Exception:
                        pass
        except OSError as exc:
            logger.warning(
                "Could not check file permissions for %s: %s", file_path, exc
            )

    def _watch_file_on_disk(self, file_path: str) -> None:
        """Register *file_path* with the process-wide external-change watcher."""
        try:
            external_change_watcher().track(self, file_path)
        except Exception as exc:
            logger.debug("Could not watch %s for external changes: %s", file_path, exc)

    def is_file_deleted(self) -> bool:
        """Return ``True`` when this editor's file no longer exists on disk."""
        return self._file_deleted

    def set_file_deleted(self, deleted: bool) -> None:
        """Record whether the file was deleted and repaint the owning tab.

        Args:
            deleted: ``True`` once the file is gone, ``False`` when it exists again.
        """
        deleted = bool(deleted)
        if deleted == self._file_deleted:
            return
        self._file_deleted = deleted
        tab_bar = self._owning_tab_bar()
        if tab_bar is not None:
            tab_bar.update()

    def _owning_tab_bar(self):
        """Return the tab bar of the tab widget that shows this editor, if any."""
        parent = self.parent()
        while parent is not None:
            if hasattr(parent, "tabBar") and hasattr(parent, "count"):
                try:
                    return parent.tabBar()
                except Exception:
                    return None
            parent = parent.parent() if hasattr(parent, "parent") else None
        return None

    def handle_external_deletion(self) -> None:
        """Mark the tab as deleted; the buffer is kept so it can be saved again."""
        path = self.current_file_path
        if path and not os.path.exists(path):
            self.set_file_deleted(True)

    def handle_external_change(self) -> None:
        """React to another program changing this editor's file on disk.

        A clean buffer reloads in place. A buffer with unsaved edits asks first, so local
        work is never discarded silently. Changes this editor wrote itself are ignored.
        """
        path = self.current_file_path
        if not path or getattr(self, "_binary_mode", False):
            return
        if os.path.exists(path):
            self.set_file_deleted(False)
        signature = disk_signature(path)
        if signature is None or signature == self._disk_signature:
            return
        if self._is_dirty:
            if self._external_prompt_open:
                return
            self._external_prompt_open = True
            try:
                from editor.widgets.QExitDialog import ConfirmDialog

                dialog = ConfirmDialog(
                    parent=self,
                    title="File Changed on Disk",
                    message=(
                        f"{os.path.basename(path)} was changed by another program.\n"
                        "Reload it and discard your unsaved changes?"
                    ),
                    confirm_text="RELOAD",
                    cancel_text="KEEP MINE",
                    destructive=True,
                )
                accepted = dialog.exec() == QDialog.DialogCode.Accepted
            finally:
                self._external_prompt_open = False
            if not accepted:
                # NOTE: remember this disk version so the same change is not asked about twice.
                self._disk_signature = signature
                return
        self.reload_from_disk()

    def reload_from_disk(self) -> None:
        """Replace the buffer with the file's current contents, keeping the view.

        The replacement is one undo step, so ``Ctrl+Z`` restores the previous text.
        Cursor and scroll position are preserved (clamped to the new length).
        """
        path = self.current_file_path
        if not path:
            return
        content, document_format = read_document(
            path, default_eol=self._eol_from_mode(self.eolMode())
        )
        self._document_format = document_format
        self._disk_signature = disk_signature(path)
        if content == self.text():
            self.clear_dirty()
            return

        line, col = self.getCursorPosition()
        first_visible = self.firstVisibleLine()
        was_read_only = self.isReadOnly()
        self._is_replacing = True
        try:
            if was_read_only:
                self.setReadOnly(False)
            self.beginUndoAction()
            self.selectAll()
            self.replaceSelectedText(content)
            self.endUndoAction()
            self.setEolMode(self._eol_mode_for(document_format.eol))
        finally:
            if was_read_only:
                self.setReadOnly(True)
            self._is_replacing = False

        last_line = max(0, self.lines() - 1)
        line = min(line, last_line)
        self.setCursorPosition(line, min(col, len(self.text(line).rstrip("\r\n"))))
        self.setFirstVisibleLine(min(first_visible, last_line))
        self.clear_dirty()
        self._fold_display_text_cache.clear()
        self._recompute_folds()

    def save(self) -> bool:
        """Save the current buffer to ``current_file_path``."""
        if self.isReadOnly():
            from editor.widgets.QExitDialog import ConfirmDialog

            dialog = ConfirmDialog(
                parent=self,
                title="Read-Only",
                message="Cannot save a read-only file.",
                confirm_text="OK",
                cancel_text="CANCEL",
                destructive=False,
            )
            dialog.exec()
            return False
        if self.current_file_path:
            return self.save_to_file(self.current_file_path)
        return self.save_as()

    def save_as(self) -> bool:
        """Prompt the user for a path and save the buffer."""
        if self.isReadOnly():
            from editor.widgets.QExitDialog import ConfirmDialog

            dialog = ConfirmDialog(
                parent=self,
                title="Read-Only",
                message="File is read-only. Toggle read-only off to save.",
                confirm_text="OK",
                cancel_text="CANCEL",
                destructive=False,
            )
            dialog.exec()
            return False
        from PyQt6.QtWidgets import QFileDialog

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save File As",
            self.current_file_path or "",
            "All Files (*)",
        )
        if not file_path:
            return False
        return self.save_to_file(file_path)

    def save_to_file(self, file_path: str) -> bool:
        """Write the editor buffer to *file_path*."""
        if self.isReadOnly():
            from editor.widgets.QExitDialog import ConfirmDialog

            dialog = ConfirmDialog(
                parent=self,
                title="Read-Only",
                message="Cannot save a file in read-only state.",
                confirm_text="OK",
                cancel_text="CANCEL",
                destructive=False,
            )
            dialog.exec()
            return False
        try:
            previous_format = self._document_format
            written_format = write_document(file_path, self.text(), previous_format)
            self._disk_signature = disk_signature(file_path)
            self.set_file_deleted(False)
            self._document_format = written_format
            self._report_format_change(file_path, previous_format, written_format)
            self.current_file_path = file_path
            self.file_path_changed.emit(file_path)
            self.setModified(False)
            self.mark_document_saved()
            was_dirty = self._is_dirty
            if self._is_dirty:
                self._is_dirty = False
                self.dirty_state_changed.emit(False)
            try:
                from editor.utils.git_control.status_service import get_status_service

                if was_dirty:
                    get_status_service().request_scan("editor:save_dirty_false")
                else:
                    get_status_service().request_scan("editor:save")
            except Exception:
                pass
            # Notify provider of successful save (for incremental indexing)
            self._notify_provider_file_saved(file_path)
            return True
        except (OSError, UnicodeError, ValueError) as exc:
            logger.error("Save failed for %s: %s", file_path, exc)
            self._report_save_failure(file_path, exc)
            return False

    @staticmethod
    def _report_save_failure(file_path: str, exc: BaseException) -> None:
        """Tell the user a save failed; the buffer stays modified so nothing is lost silently.

        Args:
            file_path: File that could not be written.
            exc: The error raised while writing.
        """
        try:
            from editor.utils.notifications.notification_manager import (
                get_notification_manager,
            )

            get_notification_manager().add_error(
                "Save Failed",
                f"Could not save {file_path}: {exc}. Your changes are still in the editor.",
                "Editor",
            )
        except Exception as notify_exc:
            logger.debug("Save-failure notification failed: %s", notify_exc)

    @property
    def document_format(self) -> DocumentFormat:
        """Return the on-disk format (encoding, BOM, line ending) of the loaded document.

        Returns:
            The format used when the document is saved.
        """
        return self._document_format

    @staticmethod
    def _eol_mode_for(eol: str) -> QsciScintilla.EolMode:
        """Map a line-ending string to the matching Scintilla EOL mode.

        Args:
            eol: ``"\n"``, ``"\r\n"`` or ``"\r"``.

        Returns:
            The corresponding ``QsciScintilla.EolMode``.
        """
        if eol == EOL_CRLF:
            return QsciScintilla.EolMode.EolWindows
        if eol == EOL_CR:
            return QsciScintilla.EolMode.EolMac
        return QsciScintilla.EolMode.EolUnix

    @staticmethod
    def _eol_from_mode(mode: QsciScintilla.EolMode) -> str:
        """Map a Scintilla EOL mode to its line-ending string.

        Args:
            mode: The editor's EOL mode.

        Returns:
            The corresponding line-ending string.
        """
        if mode == QsciScintilla.EolMode.EolWindows:
            return EOL_CRLF
        if mode == QsciScintilla.EolMode.EolMac:
            return EOL_CR
        return EOL_LF

    @staticmethod
    def _report_format_change(
        file_path: str, previous: DocumentFormat, written: DocumentFormat
    ) -> None:
        """Tell the user when a save could not keep the document's original format.

        Args:
            file_path: The saved file.
            previous: Format the document was loaded with.
            written: Format actually written.
        """
        messages = []
        if written.encoding != previous.encoding:
            messages.append(
                f"'{os.path.basename(file_path)}' contains characters that cannot be stored as "
                f"{previous.encoding}; it was saved as {written.encoding}."
            )
        if previous.lossy:
            messages.append(
                f"'{os.path.basename(file_path)}' was not valid text when opened; undecodable "
                "bytes were saved as replacement characters."
            )
        if not messages:
            return
        logger.warning("%s", " ".join(messages))
        try:
            from editor.utils.notifications.notification_manager import (
                get_notification_manager,
            )

            get_notification_manager().add_warning(
                "File Encoding", " ".join(messages), "Editor"
            )
        except Exception:
            pass

    def _notify_provider_file_saved(self, file_path: str) -> None:
        """Notify the current provider that a file was saved (for incremental indexing)."""
        provider = getattr(self, "current_provider", None)
        if provider is not None:
            hook = getattr(provider, "on_file_saved", None)
            if callable(hook):
                try:
                    hook(file_path)
                except Exception as exc:
                    logger.debug("Provider on_file_saved hook failed: %s", exc)

    def copy_selection_as_plain_text(self) -> None:
        """Copy the current selection to the system clipboard as plain text."""
        selected_text = self.selectedText()
        if selected_text:
            clipboard = QApplication.clipboard()
            clipboard.setText(selected_text)

    def make_file_readonly(self) -> None:
        """Toggle the file's read-only permission on disk and in the editor."""
        if not self.current_file_path:
            from editor.widgets.QExitDialog import ConfirmDialog

            dialog = ConfirmDialog(
                parent=self,
                title="No File Path",
                message="This file isn't provided with a path. Save it first.",
                confirm_text="OK",
                cancel_text="CANCEL",
                destructive=False,
            )
            dialog.exec()
            return

        try:
            file_path = pathlib.Path(self.current_file_path)
            current_mode = file_path.stat().st_mode
            write_bits = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH

            if current_mode & write_bits:
                self._pre_readonly_mode = current_mode
                new_mode = current_mode & ~write_bits
                self.setReadOnly(True)
                self._update_readonly_tab_indicator(True)
            else:
                pre = getattr(self, "_pre_readonly_mode", None)
                if pre is not None and (pre & write_bits):
                    new_mode = current_mode | (pre & write_bits)
                else:
                    new_mode = current_mode | stat.S_IWUSR
                self.setReadOnly(False)
                self._update_readonly_tab_indicator(False)
                try:
                    delattr(self, "_pre_readonly_mode")
                except AttributeError:
                    pass

            file_path.chmod(new_mode)
        except OSError as exc:
            logger.error("Could not change file permissions: %s", exc)
            from editor.widgets.QExitDialog import ConfirmDialog

            dialog = ConfirmDialog(
                parent=self,
                title="Read-Only Error",
                message=f"Could not change file permissions: {exc}",
                confirm_text="OK",
                cancel_text="CANCEL",
                destructive=False,
            )
            dialog.exec()

    def _update_readonly_tab_indicator(self, is_readonly: bool) -> None:
        """Notify the tab bar to show or hide the read-only lock icon."""
        tab_widget = self._parent
        if tab_widget is None:
            parent = self.parent()
            while parent is not None:
                if hasattr(parent, "tabBar") and hasattr(parent, "count"):
                    tab_widget = parent
                    break
                parent = parent.parent() if hasattr(parent, "parent") else None
        if tab_widget is None:
            return
        try:
            tab_bar = tab_widget.tabBar()
        except Exception:
            return
        for i in range(tab_widget.count()):
            w = tab_widget.widget(i)
            if w is self or getattr(w, "editor", None) is self:
                tab_bar.mark_readonly(i, is_readonly)
                break
            try:
                from editor.Ironica.utils.minimap import MiniMapHostWidget

                if isinstance(w, MiniMapHostWidget) and w.editor is self:
                    tab_bar.mark_readonly(i, is_readonly)
                    break
            except Exception:
                pass

    def is_binary_mode(self) -> bool:
        """Return ``True`` when editor is in binary read-only mode."""
        return bool(getattr(self, "_binary_mode", False))

    def _ensure_elf_button(self) -> QPushButton | None:
        """Create the gutter inspection button if needed."""
        if getattr(self, "_elf_button", None) is not None:
            return self._elf_button
        try:
            btn = QPushButton(self)
            btn.setObjectName("ElfInspectorButton")
            btn.setToolTip("Show ELF information")
            btn.setFixedSize(18, 18)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            icon_path = resource_path("assets/menus/info.png")
            if pathlib.Path(icon_path).is_file():
                btn.setIcon(QIcon(icon_path))
                btn.setIconSize(QSize(12, 12))
            else:
                btn.setText("i")
            btn.setStyleSheet(
                "QPushButton#ElfInspectorButton {"
                " background: rgba(80, 140, 255, 90);"
                " border: 1px solid rgba(80, 140, 255, 160);"
                " border-radius: 3px; font-size: 10px; font-weight: 700;"
                " color: #FFFFFF;"
                "}"
                "QPushButton#ElfInspectorButton:hover {"
                " background: rgba(80, 140, 255, 160);"
                "}"
            )
            btn.clicked.connect(self._show_elf_popup)
            btn.setVisible(False)
            self._elf_button = btn
            return btn
        except Exception as exc:
            logger.debug("Failed to create ELF button: %s", exc)
            return None

    def _update_elf_button_position(self) -> None:
        """Place the ELF button inside the left margin/gutter area."""
        btn = getattr(self, "_elf_button", None)
        if btn is None or not btn.isVisible():
            return
        try:
            total_margin = 0
            for m in (0, 1, 2):
                try:
                    w = self.SendScintilla(QsciScintilla.SCI_GETMARGINWIDTHN, m)
                    total_margin += int(w) if w else 0
                except Exception:
                    pass
            x = 6
            y = 6
            btn.move(x, y)
            btn.raise_()
        except Exception:
            pass

    def _show_elf_popup(self) -> None:
        """Open compact QWidget popover with ELF summary + section table."""
        anchor = getattr(self, "_elf_button", None)
        if anchor is None:
            anchor = self
        try:
            from editor.Ironica.inspector.popup import ElfInfoPopup
            from editor.Ironica.inspector.binding import get_inspector

            hdr = getattr(self, "_elf_header", None)
            secs = getattr(self, "_elf_sections", []) or []
            file_name = pathlib.Path(
                getattr(self, "_elf_file_path", None)
                or getattr(self, "current_file_path", "")
                or "binary"
            ).name
            version = ""
            try:
                version = get_inspector().version()
            except Exception:
                pass

            if self._elf_popup is None or not isinstance(self._elf_popup, ElfInfoPopup):
                parent_win = self.window()
                self._elf_popup = ElfInfoPopup(parent_win)

            self._elf_popup.set_content(file_name, hdr, secs, version)
            self._elf_popup.show_near(anchor, self)
        except Exception as exc:
            logger.debug("Failed to show ELF popup: %s", exc)
            try:
                from editor.utils.notifications.notification_manager import (
                    get_notification_manager,
                )

                get_notification_manager().add_error(
                    "ELF Inspection",
                    f"Failed to show ELF popup: {exc}",
                    "Inspector",
                )
            except Exception:
                pass

    def _hide_elf_popup(self) -> None:
        """Hide the ELF popover if visible."""
        pop = getattr(self, "_elf_popup", None)
        if pop is not None:
            try:
                pop.hide()
            except Exception:
                pass

    def load_binary_file(self, file_path: str) -> bool:
        """Load *file_path* as a binary/ELF file in strict read-only mode."""
        try:
            p = pathlib.Path(file_path)
            if not p.is_file():
                raise FileNotFoundError(f"File not found: {file_path}")

            hdr = None
            secs: list = []
            try:
                from editor.Ironica.inspector.binding import get_inspector

                inspector = get_inspector()
                h, s, err = inspector.inspect(file_path)
                if err == "" and h is not None:
                    hdr = h
                    secs = s
            except Exception as exc:
                logger.debug("ELF inspection failed for %s: %s", file_path, exc)
                hdr = None
                secs = []

            self._elf_header = hdr
            self._elf_sections = secs
            self._elf_file_path = file_path
            self.current_file_path = file_path
            self._binary_mode = True

            try:
                from editor.Ironica.inspector.hex_view import generate_hex_dump

                hex_text = generate_hex_dump(file_path)
            except Exception as exc:
                hex_text = f"; Failed to generate hex dump: {exc}\n"

            self.blockSignals(True)
            try:
                self.setLexer(None)
                self.current_lang = None
                self.current_provider = None
                self.setText(hex_text)
                self.setModified(False)
                self._is_dirty = False
                self.dirty_state_changed.emit(False)
            finally:
                self.blockSignals(False)

            self.setReadOnly(True)
            try:
                self.SendScintilla(QsciScintilla.SCI_SETUNDOCOLLECTION, 0)
            except Exception:
                pass

            try:
                self.setAcceptDrops(False)
            except Exception:
                pass

            try:
                self.setCaretLineVisible(False)
            except Exception:
                pass

            try:
                self._update_readonly_tab_indicator(True)
            except Exception:
                pass

            btn = self._ensure_elf_button()
            if btn is not None:
                btn.setVisible(True)
                QTimer.singleShot(0, self._update_elf_button_position)

            try:
                self.setWrapMode(QsciScintilla.WrapMode.WrapNone)
            except Exception:
                pass

            try:
                self._fold_display_text_cache.clear()
            except Exception:
                pass

            try:
                from editor.utils.git_control.status_service import (
                    get_status_service,
                )

                get_status_service().request_scan("editor:binary_load")
            except Exception:
                pass

            return True
        except Exception as exc:
            logger.error("load_binary_file failed for %s: %s", file_path, exc)
            try:
                self.blockSignals(True)
                self.setText(f"; Failed to open binary file: {exc}\n")
                self.setModified(False)
                self._is_dirty = False
            finally:
                try:
                    self.blockSignals(False)
                except Exception:
                    pass
            return False

    def exit_binary_mode(self) -> None:
        """Exit binary inspection mode and restore editable state."""
        self._binary_mode = False
        self._elf_header = None
        self._elf_sections = []
        self._elf_file_path = None
        try:
            self.SendScintilla(QsciScintilla.SCI_SETUNDOCOLLECTION, 1)
        except Exception:
            pass
        try:
            self.setAcceptDrops(True)
        except Exception:
            pass
        try:
            self.setCaretLineVisible(True)
        except Exception:
            pass
        try:
            self.setReadOnly(False)
        except Exception:
            pass
        btn = getattr(self, "_elf_button", None)
        if btn is not None:
            try:
                btn.setVisible(False)
            except Exception:
                pass
        pop = getattr(self, "_elf_popup", None)
        if pop is not None:
            try:
                pop.hide()
            except Exception:
                pass

    def format_current_file(self) -> None:
        """Pass the buffer through the current provider's formatter."""
        if self.isReadOnly():
            return
        if not self.current_provider:
            return

        try:
            raw_text = self.text()
            formatted_text = self.current_provider.format_source(raw_text)

            if formatted_text and formatted_text != raw_text:
                line, col = self.getCursorPosition()
                first_visible = self.SendScintilla(
                    QsciScintilla.SCI_GETFIRSTVISIBLELINE
                )
                try:
                    old_lines = raw_text.split("\n")
                    old_line_text = (
                        old_lines[line] if 0 <= line < len(old_lines) else ""
                    )
                    was_at_eol = col >= len(old_line_text)
                except Exception:
                    old_line_text = ""
                    was_at_eol = False

                self.beginUndoAction()
                self.setText(formatted_text)
                self.endUndoAction()

                total_lines = self.lines()
                clamped_line = max(0, min(line, total_lines - 1))
                try:
                    new_lines = formatted_text.split("\n")
                    new_line_text = (
                        new_lines[clamped_line]
                        if 0 <= clamped_line < len(new_lines)
                        else ""
                    )
                    if was_at_eol:
                        new_col = len(new_line_text)
                    else:
                        new_col = min(col, len(new_line_text))
                except Exception:
                    new_col = col
                self.setCursorPosition(clamped_line, new_col)
                self.SendScintilla(QsciScintilla.SCI_SETFIRSTVISIBLELINE, first_visible)
        except Exception as exc:
            logger.debug("Format query failed: %s", exc)

    _INDIC_SQUIGGLE = getattr(QsciScintilla, "INDIC_SQUIGGLE", 1)

    _DIAGNOSTIC_ALPHA = 170

    _DIAGNOSTIC_HOVER_ALPHA = 235

    _SEVERITY_SLOTS = {
        "#F14C4C": 8,
        "#FCC700": 9,
        "#C586C0": 10,
        "#3794FF": 11,
        "#4EC9B0": 12,
    }

    _DIAGNOSTIC_SLOT_RANGE = range(8, 16)

    def _diagnostic_slot(self, color_hex: str) -> int:
        """Return the indicator slot for *color_hex*, configured as a squiggle."""
        slots = self._severity_slots
        slot = slots.get(color_hex)
        if slot is None:
            used = set(slots.values()) | set(self._RESERVED_INDIC_SLOTS)
            free = [c for c in self._DIAGNOSTIC_SLOT_RANGE if c not in used]
            slot = free[0] if free else self._DIAGNOSTIC_SLOT_RANGE[-1]
            slots[color_hex] = slot
        if self._configured_diagnostic_slots.get(slot) != color_hex:
            self._configure_diagnostic_slot(slot, color_hex)
        return slot

    def _apply_diagnostic_colors(self, bg: str) -> None:
        """Reserve indicator slots for the active theme's severity colours."""
        try:
            from editor.Ironica.retheme import diagnostic_palette

            palette = diagnostic_palette()
        except Exception:
            return
        reserved = set(self._RESERVED_INDIC_SLOTS)
        previous = self._severity_slots
        rebuilt: dict = {}
        taken = set()
        for color in palette.values():
            if color in previous and previous[color] not in taken:
                rebuilt[color] = previous[color]
                taken.add(previous[color])
        free = [c for c in self._DIAGNOSTIC_SLOT_RANGE if c not in taken | reserved]
        for color in palette.values():
            if color in rebuilt:
                continue
            if not free:
                logger.debug("No free indicator slot for diagnostic %s", color)
                continue
            slot = free.pop(0)
            rebuilt[color] = slot
            taken.add(slot)
        if rebuilt:
            self._severity_slots = rebuilt
            self._configured_diagnostic_slots.clear()

    def _configure_diagnostic_slot(self, slot: int, color_hex: str) -> None:
        """Configure *slot* as a wavy, theme-coloured diagnostic indicator."""
        colour = self._scintilla_rgb(color_hex)
        try:
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETSTYLE, slot, self._INDIC_SQUIGGLE
            )
            self.SendScintilla(QsciScintilla.SCI_INDICSETFORE, slot, colour)
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETHOVERSTYLE, slot, self._INDIC_SQUIGGLE
            )
            self.SendScintilla(QsciScintilla.SCI_INDICSETHOVERFORE, slot, colour)
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETALPHA, slot, self._DIAGNOSTIC_ALPHA
            )
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETOUTLINEALPHA,
                slot,
                self._DIAGNOSTIC_ALPHA,
            )
            self.SendScintilla(QsciScintilla.SCI_INDICSETUNDER, slot, 1)
        except Exception as exc:
            logger.debug("Indicator configuration failed for slot %s: %s", slot, exc)
        self._configured_diagnostic_slots[slot] = color_hex

    def add_diagnostic_underline(
        self,
        line: int,
        start_col: int,
        end_col: int,
        color_hex: str = "#F14C4C",
        severity=None,
    ) -> None:
        """Underline the exact range on *line* with a diagnostic squiggle."""
        self.add_diagnostic_range(line, start_col, line, end_col, color_hex, severity)

    def add_diagnostic_range(
        self,
        start_line: int,
        start_col: int,
        end_line: int,
        end_col: int,
        color_hex: str = "#F14C4C",
        severity=None,
    ) -> None:
        """Underline an exact (possibly multi-line) range with a squiggle."""
        if start_line < 0 or start_line >= self.lines():
            return
        end_line = max(start_line, min(end_line, self.lines() - 1))
        if end_line == start_line:
            start_col = max(0, min(start_col, len(self.text(start_line))))
            end_col = max(start_col + 1, min(end_col, len(self.text(start_line))))
            if end_col <= start_col:
                end_col = min(len(self.text(start_line)), start_col + 1)
        if end_col < 0:
            end_col = 1
        slot = self._diagnostic_slot(color_hex)
        byte_start = self._byte_offset(start_line, start_col)
        byte_end = self._byte_offset(end_line, end_col)
        if byte_start < 0 or byte_end <= byte_start:
            return
        self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
        self.SendScintilla(
            QsciScintilla.SCI_INDICATORFILLRANGE, byte_start, byte_end - byte_start
        )
        self._set_diagnostic_ticks(
            list(self._diagnostic_ticks) + [(int(start_line), str(color_hex), severity)]
        )

    def _byte_offset(self, line: int, column: int) -> int:
        """Return the UTF-8 byte offset of *column* on *line*."""
        line_start = self.SendScintilla(QsciScintilla.SCI_POSITIONFROMLINE, line)
        if line_start == -1:
            return -1
        line_text = self.text(line)
        prefix = line_text[: max(0, min(column, len(line_text)))]
        return line_start + len(prefix.encode("utf-8"))

    def _line_length(self, line: int) -> int:
        """Return the character length of *line* without its line break."""
        return len(self.text(line).rstrip("\r\n"))

    def diagnostic_line_segments(
        self, start_line: int, start_col: int, end_line: int, end_col: int
    ) -> list:
        """Split a diagnostic range into per-line segments that never cross a line break.

        The first line starts at *start_col*, continuation lines start at their first
        non-blank character, and every line but the last ends at its own text end. A range
        that ends at column 0 of a line ends at the previous line's break instead.

        Args:
            start_line: 0-based start line.
            start_col: 0-based start column.
            end_line: 0-based end line.
            end_col: 0-based end column (exclusive).

        Returns:
            ``(line, start_col, end_col)`` tuples, top to bottom, each non-empty.
        """
        last_line = self.lines() - 1
        if last_line < 0 or start_line > last_line:
            return []
        start_line = max(0, int(start_line))
        start_col = max(0, int(start_col))
        end_line = min(max(start_line, int(end_line)), last_line)
        end_col = max(0, int(end_col))
        if end_line > start_line and end_col == 0:
            end_line -= 1
            end_col = self._line_length(end_line)
        segments = []
        for line in range(start_line, end_line + 1):
            text = self.text(line).rstrip("\r\n")
            length = len(text)
            if line == start_line:
                first = start_col
            else:
                first = length - len(text.lstrip())
            last = end_col if line == end_line else length
            first = min(first, length)
            last = min(last, length)
            if last > first:
                segments.append((line, first, last))
        if not segments:
            length = self._line_length(start_line)
            if length > 0:
                first = min(start_col, length - 1)
                segments.append((start_line, first, first + 1))
        return segments

    def _segment_on_line(self, label: dict, line: int):
        """Return the ``(start_col, end_col)`` part of *label* that lies on *line*, if any."""
        try:
            start_line = int(label.get("start_line", 0))
            start_col = int(label.get("start_col", 0))
            end_line = int(label.get("end_line", start_line))
            end_col = int(label.get("end_col", start_col))
        except (TypeError, ValueError, AttributeError):
            return None
        if not start_line <= line <= end_line:
            return None
        for seg_line, first, last in self.diagnostic_line_segments(
            start_line, start_col, end_line, end_col
        ):
            if seg_line == line:
                return first, last
        return None

    def _labels_covering(self, line: int, column: int) -> list:
        """Return the diagnostic labels whose segment on *line* covers *column*."""
        covering = []
        for label in self._diagnostic_labels:
            segment = self._segment_on_line(label, line)
            if segment is not None and segment[0] <= column <= segment[1]:
                covering.append(label)
        return covering

    def set_diagnostic_ranges(self, ranges) -> None:
        """Replace every diagnostic indicator with *ranges*."""
        try:
            normalized = []
            for item in ranges or []:
                start_line, start_col, end_line, end_col, color_hex = item[:5]
                severity = item[5] if len(item) > 5 else None
                normalized.append(
                    (
                        int(start_line),
                        int(start_col),
                        int(end_line),
                        int(end_col),
                        str(color_hex),
                        severity,
                    )
                )
            normalized.sort(key=lambda entry: (entry[0], entry[1], entry[3], entry[4]))
            if normalized == self._diagnostic_ranges:
                return
            self.clear_diagnostic_underlines()
            self._diagnostic_ranges = normalized
            grouped: dict = {}
            for (
                start_line,
                start_col,
                end_line,
                end_col,
                color_hex,
                _severity,
            ) in normalized:
                grouped.setdefault(color_hex, []).append(
                    (start_line, start_col, end_line, end_col)
                )
            for color_hex, entries in grouped.items():
                slot = self._diagnostic_slot(color_hex)
                self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
                for start_line, start_col, end_line, end_col in entries:
                    for line, first, last in self.diagnostic_line_segments(
                        start_line, start_col, end_line, end_col
                    ):
                        byte_start = self._byte_offset(line, first)
                        byte_end = self._byte_offset(line, last)
                        if byte_start < 0 or byte_end <= byte_start:
                            continue
                        self.SendScintilla(
                            QsciScintilla.SCI_INDICATORFILLRANGE,
                            byte_start,
                            byte_end - byte_start,
                        )
            self._diagnostic_labels = [
                {
                    "start_line": start_line,
                    "start_col": start_col,
                    "end_line": end_line,
                    "end_col": end_col,
                    "color": color_hex,
                }
                for start_line, start_col, end_line, end_col, color_hex, _severity in normalized
            ]
            self._set_diagnostic_ticks(
                [
                    (start_line, color_hex, severity)
                    for start_line, _start_col, _end_line, _end_col, color_hex, severity in normalized
                ]
            )
        except Exception as exc:
            logger.debug("Painting diagnostic ranges failed: %s", exc)

    def set_diagnostics(self, marks) -> None:
        """Paint squiggle indicators for single-line *marks*."""
        ranges = []
        for mark in marks or []:
            try:
                line0, start_col0, end_col0, color_hex = mark[:4]
                severity = mark[4] if len(mark) > 4 else None
                ranges.append(
                    (
                        int(line0),
                        int(start_col0),
                        int(line0),
                        int(end_col0),
                        str(color_hex),
                        severity,
                    )
                )
            except Exception:
                continue
        self.set_diagnostic_ranges(ranges)

    def diagnostic_ranges(self) -> list:
        """Return the diagnostic ranges currently painted."""
        return [tuple(entry[:4]) for entry in self._diagnostic_ranges]

    def set_diagnostic_labels(self, labels) -> None:
        """Attach hover metadata (code/source/message) to painted ranges."""
        self._diagnostic_labels = list(labels or [])

    def diagnostic_label_at(self, line: int, column: int) -> str:
        """Return hover text for diagnostics covering *line*/*column*.

        Only the per-line segments of each diagnostic count, so a position never resolves to a
        problem through a line break.
        """
        messages = []
        for label in self._labels_covering(line, column):
            text = str(label.get("text") or "").strip()
            if text:
                messages.append(text)
        return "\n\n".join(messages)

    _CARD_SEVERITY_RANK = ("error", "warning", "check", "typo", "info")

    def diagnostic_labels_at(self, line: int, column: int) -> list:
        """Return the diagnostic labels covering *line*/*column*, most severe first.

        Args:
            line: 0-based line.
            column: 0-based column.

        Returns:
            The covering label dictionaries.
        """
        covering = self._labels_covering(line, column)

        def rank(label: dict) -> int:
            key = str(label.get("severity") or "error").lower()
            ranks = self._CARD_SEVERITY_RANK
            return ranks.index(key) if key in ranks else 0

        return sorted(covering, key=rank)

    def show_diagnostic_card(self, line: int, column: int, text: str = "") -> bool:
        """Show the :class:`QErrorMessage` card for the diagnostic under *line*/*column*.

        This is the same card the Problems panel opens on click, carrying the diagnostic's
        severity, rule code and source. It points at the diagnostic's segment on the hovered
        line, so a multi-line problem opens its card where the mouse is.

        Args:
            line: 0-based hovered line.
            column: 0-based hovered column.
            text: Message to use when no structured label covers the position.

        Returns:
            ``True`` when the card was shown.
        """
        labels = self.diagnostic_labels_at(line, column)
        if not labels:
            if not str(text or "").strip():
                return False
            return self.show_error_message(line, column, text=text, severity="error")
        primary = labels[0]
        messages = []
        for label in labels:
            message = str(label.get("message") or label.get("text") or "").strip()
            if message and message not in messages:
                messages.append(message)
        if not messages:
            return False
        first, last = self._segment_on_line(primary, line) or (column, column + 1)
        return self.show_error_message(
            line,
            first,
            line,
            last,
            "\n\n".join(messages),
            severity=str(primary.get("severity") or "error"),
            code=str(primary.get("code") or ""),
            source=str(primary.get("source") or ""),
            scroll=False,
        )

    def error_message_contains(self, global_pos: QPoint) -> bool:
        """Return ``True`` when *global_pos* lies on the visible error-message card.

        Args:
            global_pos: Screen position to test.

        Returns:
            Whether the card is visible and under *global_pos*.
        """
        popup = getattr(self, "_error_message", None)
        try:
            return bool(
                popup is not None
                and popup.isVisible()
                and popup.rect().contains(popup.mapFromGlobal(global_pos))
            )
        except RuntimeError:
            return False

    _INDIC_TEXTFORE = getattr(QsciScintilla, "INDIC_TEXTFORE", 17)

    _DEEMPHASIS_SLOT = 13

    _RESERVED_INDIC_SLOTS = (_DEEMPHASIS_SLOT,)

    _DEEMPHASIS_COLOR = "#8A8A8A"

    def set_deemphasized_ranges(self, ranges) -> None:
        """Render *ranges* in a muted colour instead of flagging them."""
        try:
            normalized = []
            for item in ranges or []:
                start_line, start_col, end_line, end_col = item[:4]
                normalized.append(
                    (int(start_line), int(start_col), int(end_line), int(end_col))
                )
            normalized.sort()
            if normalized == self._deemphasized_ranges:
                return
            self._clear_deemphasis()
            self._deemphasized_ranges = normalized
            if not normalized:
                return
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETSTYLE,
                self._DEEMPHASIS_SLOT,
                self._INDIC_TEXTFORE,
            )
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETFORE,
                self._DEEMPHASIS_SLOT,
                self._scintilla_rgb(self._DEEMPHASIS_COLOR),
            )
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETALPHA, self._DEEMPHASIS_SLOT, 255
            )
            self.SendScintilla(
                QsciScintilla.SCI_INDICSETUNDER, self._DEEMPHASIS_SLOT, 0
            )
            self.SendScintilla(
                QsciScintilla.SCI_SETINDICATORCURRENT, self._DEEMPHASIS_SLOT
            )
            for start_line, start_col, end_line, end_col in normalized:
                byte_start = self._byte_offset(start_line, start_col)
                byte_end = self._byte_offset(end_line, end_col)
                if byte_start < 0 or byte_end <= byte_start:
                    continue
                self.SendScintilla(
                    QsciScintilla.SCI_INDICATORFILLRANGE,
                    byte_start,
                    byte_end - byte_start,
                )
        except Exception as exc:
            logger.debug("Painting de-emphasized ranges failed: %s", exc)

    def deemphasized_ranges(self) -> list:
        """Return the currently de-emphasized ranges."""
        return [tuple(entry) for entry in self._deemphasized_ranges]

    def _clear_deemphasis(self) -> None:
        """Remove every de-emphasized range from the buffer."""
        self._deemphasized_ranges = []
        doc_length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        if doc_length <= 0:
            return
        self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, self._DEEMPHASIS_SLOT)
        self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, 0, doc_length)

    def clear_diagnostics(self) -> None:
        """Remove all painted diagnostic squiggles from this editor."""
        try:
            self.hide_error_message()
            self.clear_diagnostic_underlines()
            self._clear_deemphasis()
            self._diagnostic_ranges = []
            self._diagnostic_labels = []
            self._set_diagnostic_ticks([])
        except Exception:
            pass

    def show_error_message(
        self,
        line: int,
        column: int,
        end_line: int = None,
        end_column: int = None,
        text: str = None,
        severity: str = None,
        code: str = "",
        source: str = "",
        scroll: bool = True,
    ) -> bool:
        """Show the :class:`QErrorMessage` diagnostic card under the given token.

        A multi-line range is split at its line breaks and the card points at the first segment
        on screen, so it never anchors to the range's last line or to a line out of view.

        Args:
            line: 0-based start line of the token.
            column: 0-based start column of the token.
            end_line: 0-based end line (defaults to *line*).
            end_column: 0-based end column (defaults to *column* + 1).
            text: Message to show; defaults to the diagnostic label at the position.
            severity: Severity tint of the card (keeps the current one when ``None``).
            code: Rule code shown in the card footer.
            source: Diagnostic source shown in the card footer.
            scroll: Bring the start line into view first; hover passes ``False``.

        Returns:
            ``True`` when the card was shown.
        """
        try:
            self.hide_error_message()
            line = max(0, int(line))
            column = max(0, int(column))
            end_line = line if end_line is None else max(line, int(end_line))
            end_column = (
                column + 1 if end_column is None else max(column + 1, int(end_column))
            )
            message = str(text) if text else self.diagnostic_label_at(line, column)
            if not message.strip():
                return False
            if line >= self.lines():
                return False
            if scroll:
                try:
                    self.ensureLineVisible(line)
                except Exception:
                    pass
            anchor_line, anchor_col, anchor_end = self._visible_anchor_segment(
                line, column, end_line, end_column
            )

            popup = self._error_popup_widget()
            popup.set_theme_color(self.palette().color(QPalette.ColorRole.Base))
            popup.set_message(message)
            if severity is not None:
                popup.set_severity(severity)
            if hasattr(popup, "set_details"):
                popup.set_details(code, source)
            popup.adjustSize()

            return self.place_token_popup(
                popup, anchor_line, anchor_col, anchor_line, anchor_end, scroll=False
            )
        except Exception:
            return False

    def _visible_anchor_segment(
        self, line: int, column: int, end_line: int, end_column: int
    ) -> tuple:
        """Return the ``(line, start_col, end_col)`` segment of a range the card should point at.

        This is the first per-line segment on screen, or the range's first segment when none is.

        Args:
            line: 0-based start line.
            column: 0-based start column.
            end_line: 0-based end line.
            end_column: 0-based end column.

        Returns:
            The anchor segment, never crossing a line break.
        """
        segments = self.diagnostic_line_segments(line, column, end_line, end_column)
        if not segments:
            return line, column, column + 1
        try:
            top = int(self.SendScintilla(QsciScintilla.SCI_GETFIRSTVISIBLELINE))
            on_screen = max(1, int(self.SendScintilla(QsciScintilla.SCI_LINESONSCREEN)))
            to_doc = QsciScintilla.SCI_DOCLINEFROMVISIBLE
            first_doc = int(self.SendScintilla(to_doc, top))
            last_doc = int(self.SendScintilla(to_doc, top + on_screen - 1))
        except Exception:
            return segments[0]
        for segment in segments:
            if first_doc <= segment[0] <= last_doc:
                return segment
        return segments[0]

    def place_token_popup(
        self,
        popup: QWidget,
        line: int,
        column: int,
        end_line: int,
        end_column: int,
        scroll: bool = True,
    ) -> bool:
        """Place and show a pointer card (``QErrorMessage`` look) under or above a token.

        The card is clamped inside the editor, flips above the token when there is no room
        below, and its pointer is aimed at the token's first character.

        Args:
            popup: Card exposing ``set_arrow_up``, ``set_arrow_x_position`` and ``fitted_size``.
            line: 0-based start line of the token.
            column: 0-based start column of the token.
            end_line: 0-based end line of the token.
            end_column: 0-based end column of the token.
            scroll: Bring the token's lines into view first.

        Returns:
            ``True`` when the card was shown.
        """
        try:
            if scroll:
                try:
                    self.ensureLineVisible(line)
                    self.ensureLineVisible(end_line)
                except Exception:
                    pass
            position = self.positionFromLineIndex(line, column)
            if position is None or position < 0:
                return False

            line_height = self.SendScintilla(QsciScintilla.SCI_TEXTHEIGHT) or (
                self.fontMetrics().lineSpacing()
            )
            first_visible = self.SendScintilla(QsciScintilla.SCI_GETFIRSTVISIBLELINE)
            start_y = (line - first_visible) * line_height
            end_y = (end_line - first_visible) * line_height
            start_x = self._token_pixel_x(position, start_y)

            if start_y < 0 or start_y >= self.height():
                return False
            if start_x < 0 or start_x >= self.width():
                return False

            margin = 4
            room_w = self.width() - 2 * margin
            room_h = self.height() - 2 * margin
            if room_w < 80 or room_h < 40:
                return False
            if room_w < popup.minimumWidth():
                popup.setMinimumWidth(room_w)
            if room_h < popup.minimumHeight():
                popup.setMinimumHeight(room_h)
            width = min(
                max(int(popup.sizeHint().width()), int(popup.minimumWidth())),
                room_w,
            )
            try:
                fitted_height = int(popup.fitted_size(width).height())
            except Exception:
                fitted_height = int(popup.sizeHint().height())
            height = min(
                max(fitted_height, int(popup.minimumHeight())),
                room_h,
            )

            arrow_inset = int(getattr(popup, "ARROW_MIN_PAD", 22))
            lo = margin
            hi = max(margin, self.width() - width - margin)
            left = start_x - arrow_inset
            if left < lo or left > hi:
                right_anchored = start_x - (width - arrow_inset)
                if lo <= right_anchored <= hi:
                    left = right_anchored
            left = min(max(left, lo), hi)
            gap = 2
            top = end_y + line_height + gap
            arrow_up = top + height <= self.height() - margin
            if not arrow_up:
                top = start_y - height - gap
            top = min(max(top, margin), max(margin, self.height() - height - margin))

            popup.set_arrow_up(arrow_up)
            popup.setGeometry(left, top, width, height)
            popup.set_arrow_x_position(start_x - left)
            popup._anchor = (line, column, end_line, end_column)
            popup.show()
            popup.raise_()
            return True
        except Exception:
            return False

    def _text_start_x(self) -> int:
        """Return the pixel width of the gutter (line numbers + markers)."""
        total = 0
        get_width = getattr(QsciScintilla, "SCI_GETMARGINWIDTHN", 2242)
        try:
            for margin in range(5):
                try:
                    total += int(self.SendScintilla(get_width, margin))
                except Exception:
                    break
        except Exception:
            pass
        return max(0, total + 20)

    def _token_pixel_x(self, position: int, y: int) -> int:
        """Return the left pixel of *position* on the screen line at *y*."""
        width = max(1, self.width())
        low = min(self._text_start_x(), width - 1)
        high = width
        while low < high:
            middle = (low + high) // 2
            probed = self.SendScintilla(QsciScintilla.SCI_POSITIONFROMPOINT, middle, y)
            if probed != -1 and probed >= position:
                high = middle
            else:
                low = middle + 1
        return low

    def hide_error_message(self) -> None:
        """Hide the error-message bubble if one is open."""
        try:
            popup = getattr(self, "_error_message", None)
            if popup is not None and popup.isVisible():
                popup.hide()
        except Exception:
            pass

    def error_message_visible(self) -> bool:
        """Return ``True`` while the error-message bubble is on screen."""
        try:
            popup = getattr(self, "_error_message", None)
            return bool(popup is not None and popup.isVisible())
        except Exception:
            return False

    def error_message_text(self) -> str:
        """Return the text currently shown in the error-message bubble."""
        popup = getattr(self, "_error_message", None)
        return getattr(popup, "message", "") if popup is not None else ""

    def _error_popup_widget(self):
        """Return (creating on first use) the editor's error-message bubble."""
        popup = getattr(self, "_error_message", None)
        if popup is not None:
            return popup
        from editor.widgets.QErrorMessage import QErrorMessage

        popup = QErrorMessage("", self)
        popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        popup.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        popup.setToolTip("")
        popup.hide()
        self._error_message = popup
        return popup

    def clear_diagnostic_underlines(self) -> None:
        """Wipe every diagnostic indicator from the whole buffer."""
        doc_length = self.SendScintilla(QsciScintilla.SCI_GETLENGTH)
        self._diagnostic_ranges = []
        self._set_diagnostic_ticks([])
        if doc_length <= 0:
            return
        reserved = set(self._RESERVED_INDIC_SLOTS)
        for slot in set(self._severity_slots.values()) - reserved:
            self.SendScintilla(QsciScintilla.SCI_SETINDICATORCURRENT, slot)
            self.SendScintilla(QsciScintilla.SCI_INDICATORCLEARRANGE, 0, doc_length)

    def set_hover_line(self, line: int) -> None:
        """Tint *line* (0-based) without moving the caret, e.g. for a hovered ruler tick.

        The tint is a translucent line-background marker, so Scintilla keeps it on the right
        rows through folding, wrapping, scrolling and zooming.

        Args:
            line: Line to tint; out-of-range values clear the tint.
        """
        try:
            line = int(line)
        except (TypeError, ValueError):
            self.clear_hover_line()
            return
        if line < 0 or line >= self.lines():
            self.clear_hover_line()
            return
        if line == self._hover_line:
            return
        self.SendScintilla(QsciScintilla.SCI_MARKERDELETEALL, self.MARKER_RULER_HOVER)
        self.SendScintilla(
            QsciScintilla.SCI_MARKERDEFINE,
            self.MARKER_RULER_HOVER,
            QsciScintilla.SC_MARK_BACKGROUND,
        )
        color = QColor(self.palette().color(QPalette.ColorRole.Highlight))
        self.SendScintilla(
            QsciScintilla.SCI_MARKERSETBACK, self.MARKER_RULER_HOVER, color
        )
        self.SendScintilla(
            QsciScintilla.SCI_MARKERSETALPHA,
            self.MARKER_RULER_HOVER,
            self.RULER_HOVER_ALPHA,
        )
        self.SendScintilla(QsciScintilla.SCI_MARKERADD, line, self.MARKER_RULER_HOVER)
        self._hover_line = line

    def clear_hover_line(self) -> None:
        """Remove the tint added by :meth:`set_hover_line`."""
        if self._hover_line < 0:
            return
        self._hover_line = -1
        self.SendScintilla(QsciScintilla.SCI_MARKERDELETEALL, self.MARKER_RULER_HOVER)

    def hover_line(self) -> int:
        """Return the tinted line, or ``-1`` when none is tinted."""
        return self._hover_line

    def set_ghost_text(self, line: int, text: str, color_hex: str = "#8a8a8a") -> None:
        """Renders light gray overlay annotation text directly beneath or after a target line."""
        if line < 0 or line >= self.lines():
            return

        style_id = 140
        self.SendScintilla(
            QsciScintilla.SCI_STYLESETFORE, style_id, self._scintilla_rgb(color_hex)
        )
        try:
            paper = self._theme_colors()[0]
        except Exception:
            paper = None
        if paper is not None:
            self.SendScintilla(QsciScintilla.SCI_STYLESETBACK, style_id, paper)

        if hasattr(self._font, "family"):
            self.SendScintilla(
                QsciScintilla.SCI_STYLESETFONT,
                style_id,
                self._font.family().encode("utf-8"),
            )
        self.SendScintilla(
            QsciScintilla.SCI_STYLESETSIZE, style_id, self._font.pointSize()
        )

        self.SendScintilla(
            QsciScintilla.SCI_ANNOTATIONSETTEXT, line, text.encode("utf-8")
        )
        self.SendScintilla(QsciScintilla.SCI_ANNOTATIONSETSTYLE, line, style_id)

        self.SendScintilla(
            QsciScintilla.SCI_ANNOTATIONSETVISIBLE, QsciScintilla.ANNOTATION_STANDARD
        )

    def clear_ghost_text(self, line: int) -> None:
        """Clear custom ghost text rendered on a specific line index."""
        if line < 0 or line >= self.lines():
            return
        self.SendScintilla(QsciScintilla.SCI_ANNOTATIONSETTEXT, line, b"")

    def clear_all_ghost_text(self) -> None:
        """Clear every active ghost text annotation throughout the entire document buffer."""
        self.SendScintilla(QsciScintilla.SCI_ANNOTATIONCLEARALL)

    def deleteLater(self) -> None:
        """Shut down the analysis worker before destroying the widget."""
        try:
            pop = getattr(self, "_elf_popup", None)
            if pop is not None:
                pop.hide()
                pop.deleteLater()
                self._elf_popup = None
        except Exception:
            pass
        try:
            btn = getattr(self, "_elf_button", None)
            if btn is not None:
                btn.hide()
                btn.deleteLater()
                self._elf_button = None
        except Exception:
            pass
        scanner = getattr(self, "_module_update_scanner", None)
        if scanner is not None:
            try:
                scanner.shutdown()
            except Exception:
                pass
            self._module_update_scanner = None
        manager = getattr(self, "_analysis_manager", None)
        if manager is not None:
            try:
                manager.shutdown()
            except Exception:
                pass
        super().deleteLater()

    def _set_diagnostic_ticks(self, ticks) -> None:
        """Replace the overview-ruler ticks and notify listeners."""

        payload = []
        for item in ticks or ():
            try:
                payload.append(
                    (int(item[0]), str(item[1]), item[2] if len(item) > 2 else None)
                )
            except Exception:
                continue
        if payload == self._diagnostic_ticks:
            return
        self._diagnostic_ticks = payload
        try:
            self.diagnostic_ticks_changed.emit(list(payload))
        except Exception:
            pass

    def diagnostic_ticks(self) -> list:
        """
        Returns a copy of the current overview-ruler ticks.
        """

        return list(self._diagnostic_ticks)

    def set_utf_styling(self, set_utf=False): 
        """
        Used as an API to indicate if UTF8 is needed to be used or not.
        
        Follows QScintilla API `setUTF8`
        """
        self.setUtf8(set_utf)

    def highlight_deprecated_modules(self, diagnostics, outdated_distributions):
        self.clear()

        for diagnostic in diagnostics:
            reference = diagnostic.reference
            indicator = None

            if diagnostic.status == "missing":
                indicator = self.missing_indicator

            elif any(
                name in outdated_distributions
                for name, _ in diagnostic.distributions
            ):
                indicator = self.outdated_indicator

            if indicator is None:
                continue

            self.editor.fillIndicatorRange(
                reference.start_line,
                reference.start_col,
                reference.end_line,
                reference.end_col,
                indicator
            )
