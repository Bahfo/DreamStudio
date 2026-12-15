"""
(C) COPYRIGHT - 2026 Gizmo Microsystems Cooperation - All Rights Reserved
Public API for the DreamStudio text editor.
"""

import re

from editor import *

from editor.Ironica.utils.folding import FoldRegion, FoldManager

logger = logging.getLogger(__name__)


class EditorAPI:
    """Facade wrapping a ``CodeEditor`` instance and exposing every editor
    operation through clean Python methods."""

    def __init__(self, editor: QsciScintilla) -> None:
        if editor is None:
            raise ValueError("EditorAPI requires a non-None editor instance")
        self._editor = editor

    @property
    def editor(self) -> QsciScintilla:
        """Return the underlying ``QsciScintilla`` widget (escape hatch)."""
        return self._editor

    def cut(self) -> None:
        """Cut the current selection to the clipboard."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.hasSelectedText():
            self._editor.cut()

    def copy(self) -> None:
        """Copy the current selection to the clipboard."""
        if self._editor.hasSelectedText():
            self._editor.copy()

    def copy_as_plain_text(self) -> None:
        """Copy the current selection as plain text (no syntax highlighting)."""
        if self._editor.hasSelectedText():
            if hasattr(self._editor, "copy_selection_as_plain_text"):
                self._editor.copy_selection_as_plain_text()

    def paste(self) -> None:
        """Paste from the clipboard at the current cursor position."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        self._editor.paste()

    def delete(self) -> None:
        """Delete the current selection."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.hasSelectedText():
            self._editor.removeSelectedText()

    def duplicate_line(self) -> None:
        """Duplicate the line containing the cursor."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        line, _ = self._editor.getCursorPosition()
        text = self._editor.text(line)
        self._editor.insertAt(f"{text}\n", line + 1, 0)

    def duplicate_selection(self) -> None:
        """Duplicate the current selection on the line below it."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if not self._editor.hasSelectedText():
            return
        text = self._editor.selectedText()
        _, _, line_to, _ = self._editor.getSelection()
        self._editor.beginUndoAction()
        self._editor.insertAt(text + "\n", line_to + 1, 0)
        self._editor.endUndoAction()

    def select_all(self) -> None:
        """Select all text in the editor."""
        self._editor.selectAll()

    def select_none(self) -> None:
        """Clear the current selection without moving the cursor."""
        line, col = self._editor.getCursorPosition()
        self._editor.setSelection(line, col, line, col)

    def select_line(self) -> None:
        """Select the entire line at the cursor."""
        line = self._editor.getCursorPosition()[0]
        line_text = self._editor.text(line)
        self._editor.setSelection(line, 0, line, len(line_text))

    def expand_selection(self) -> None:
        """Expand the selection to the surrounding word boundaries."""
        line, col = self._editor.getCursorPosition()
        line_text = self._editor.text(line)
        start = line_text.rfind(" ", 0, col) + 1
        end = line_text.find(" ", col)
        if end == -1:
            end = len(line_text)
        self._editor.setSelection(line, start, line, end)

    def move_up(self) -> None:
        """Move the cursor one line up, preserving column."""
        line, col = self._editor.getCursorPosition()
        if line > 0:
            self._editor.setCursorPosition(line - 1, col)

    def move_down(self) -> None:
        """Move the cursor one line down, preserving column."""
        line, col = self._editor.getCursorPosition()
        if line < self._editor.lines() - 1:
            self._editor.setCursorPosition(line + 1, col)

    def move_left(self) -> None:
        """Move the cursor one character left, wrapping to the previous line."""
        line, col = self._editor.getCursorPosition()
        if col > 0:
            self._editor.setCursorPosition(line, col - 1)
        elif line > 0:
            prev_text = self._editor.text(line - 1).rstrip("\r\n")
            self._editor.setCursorPosition(line - 1, len(prev_text))

    def move_right(self) -> None:
        """Move the cursor one character right, wrapping to the next line."""
        line, col = self._editor.getCursorPosition()
        line_text = self._editor.text(line)
        if col < len(line_text):
            self._editor.setCursorPosition(line, col + 1)
        elif line < self._editor.lines() - 1:
            self._editor.setCursorPosition(line + 1, 0)

    def goto_line(self, line: int) -> None:
        """Jump to *line* (0-indexed), clamped to valid range."""
        if not isinstance(line, int):
            logger.warning("goto_line: expected int, got %s", type(line).__name__)
            return
        clamped = max(0, min(line, self._editor.lines() - 1))
        self._editor.setCursorPosition(clamped, 0)
        self._editor.ensureLineVisible(clamped)

    def goto_position(self, line: int, col: int) -> None:
        """Jump to *line*/*col* (both 0-indexed), clamped to valid range."""
        if not isinstance(line, int) or not isinstance(col, int):
            logger.warning(
                "goto_position: expected (int, int), got (%s, %s)",
                type(line).__name__,
                type(col).__name__,
            )
            return
        clamped_line = max(0, min(line, self._editor.lines() - 1))
        line_text = self._editor.text(clamped_line)
        clamped_col = max(0, min(col, len(line_text)))
        self._editor.setCursorPosition(clamped_line, clamped_col)
        self._editor.ensureLineVisible(clamped_line)

    def goto_definition(self, line: int = None, col: int = None) -> None:
        """Resolve the symbol under the cursor and jump to its definition."""
        if hasattr(self._editor, "execute_goto_definition"):
            self._editor.execute_goto_definition(line, col)

    def goto_declaration(self, line: int = None, col: int = None) -> None:
        """Jump to the declaration of the symbol under the cursor."""
        if hasattr(self._editor, "execute_goto_declaration"):
            self._editor.execute_goto_declaration(line, col)

    def goto_implementation(self, line: int = None, col: int = None) -> None:
        """Jump to the implementation of the symbol under the cursor."""
        if hasattr(self._editor, "execute_goto_implementation"):
            self._editor.execute_goto_implementation(line, col)

    def find_usages(self, line: int = None, col: int = None) -> None:
        """Find every reference to the symbol under the cursor."""
        if hasattr(self._editor, "execute_find_references"):
            self._editor.execute_find_references(line, col)

    def goto_reference(self, line: int = None, col: int = None) -> None:
        """Navigate to the references of the symbol under the cursor.

        One reference is opened directly; several are offered in the navigation picker.

        Args:
            line: 0-based line of the symbol, or None for the cursor line.
            col: 0-based column of the symbol, or None for the cursor column.
        """
        if hasattr(self._editor, "execute_find_references"):
            self._editor.execute_find_references(line, col)

    def goto_usage(self, line: int = None, col: int = None) -> bool:
        """Select the next usage of the identifier under the cursor in this file, wrapping around.

        Matching is case-sensitive and whole-word, so ``count`` does not match ``counter``.

        Args:
            line: 0-based line of the identifier, or None for the cursor line.
            col: 0-based column of the identifier, or None for the cursor column.

        Returns:
            Whether another usage was found and selected.
        """
        if line is None or col is None:
            line, col = self._editor.getCursorPosition()
        word = _identifier_at(self._editor.text(line), col)
        if word is None:
            return False
        name, start = word
        pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
        total = self._editor.lines()
        for step in range(total + 1):
            current = (line + step) % total
            text = self._editor.text(current)
            for match in pattern.finditer(text):
                if step == 0 and match.start() <= start:
                    continue
                if step == total and match.start() >= start:
                    break
                self._editor.setSelection(current, match.start(), current, match.end())
                self._editor.ensureLineVisible(current)
                return True
        return False

    def undo(self) -> None:
        """Undo the last editing action, if available."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.isUndoAvailable():
            self._editor.undo()

    def redo(self) -> None:
        """Redo the last undone action, if available."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.isRedoAvailable():
            self._editor.redo()

    def indent(self) -> None:
        """Indent the selection or insert a tab of spaces."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.hasSelectedText():
            self._editor.SendScintilla(QsciScintilla.SCI_TAB)
        else:
            line, col = self._editor.getCursorPosition()
            self._editor.insert("    ")
            self._editor.setCursorPosition(line, col + 4)

    def unindent(self) -> None:
        """Unindent the current selection."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.hasSelectedText():
            self._editor.SendScintilla(QsciScintilla.SCI_BACKTAB)

    def comment(self) -> None:
        """Comment out every selected line with a ``#`` prefix."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if not self._editor.hasSelectedText():
            return
        self._editor.beginUndoAction()
        line_from, _, line_to, _ = self._editor.getSelection()
        for i in range(line_from, line_to + 1):
            self._editor.insertAt("# ", i, 0)
        self._editor.endUndoAction()

    def uncomment(self) -> None:
        """Remove a leading ``# `` from every selected line."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if not self._editor.hasSelectedText():
            return
        self._editor.beginUndoAction()
        line_from, _, line_to, _ = self._editor.getSelection()
        for i in range(line_from, line_to + 1):
            text = self._editor.text(i)
            if text.lstrip().startswith("# "):
                indent = len(text) - len(text.lstrip())
                self._editor.setSelection(i, indent, i, indent + 2)
                self._editor.removeSelectedText()
        self._editor.endUndoAction()

    def comment_line(self) -> None:
        """Comment out the line under the cursor (no selection required)."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        line, _ = self._editor.getCursorPosition()
        line_text = self._editor.text(line)
        length = len(line_text.rstrip("\n"))
        self._editor.beginUndoAction()
        self._editor.setSelection(line, 0, line, length)
        self._editor.insertAt("# ", line, 0)
        self._editor.endUndoAction()
        self._editor.setCursorPosition(line, length + 2)

    def uncomment_line(self) -> None:
        """Remove a leading ``# `` from the line under the cursor."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        line, _ = self._editor.getCursorPosition()
        line_text = self._editor.text(line)
        stripped = line_text.lstrip()
        if not stripped.startswith("# "):
            return
        indent = len(line_text) - len(stripped)
        self._editor.beginUndoAction()
        self._editor.setSelection(line, indent, line, indent + 2)
        self._editor.removeSelectedText()
        self._editor.endUndoAction()
        self._editor.setCursorPosition(line, max(0, len(stripped) - 2))

    def uppercase(self) -> None:
        """Convert the selection to upper case."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.hasSelectedText():
            text = self._editor.selectedText()
            self._editor.replaceSelectedText(text.upper())

    def lowercase(self) -> None:
        """Convert the selection to lower case."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if self._editor.hasSelectedText():
            text = self._editor.selectedText()
            self._editor.replaceSelectedText(text.lower())

    def load_file(self, file_path: str) -> None:
        """Load a file into the editor."""
        if not file_path or not isinstance(file_path, str):
            raise ValueError("load_file requires a non-empty file path string")
        self._editor.load_from_file(file_path)

    def set_language(self, lang: str) -> bool:
        """Switch the buffer's language (highlighting, folding and provider features).

        The file on disk is untouched, so this also works on read-only buffers.

        Args:
            lang: Registered language identifier, e.g. ``"python"`` or ``"cpp"``.

        Returns:
            Whether *lang* is registered and was applied.
        """
        from editor.Ironica.language_engine import LanguageRegistry

        if not lang or not isinstance(lang, str) or not LanguageRegistry.is_registered(lang):
            logger.warning("set_language: unknown language %r", lang)
            return False
        if not hasattr(self._editor, "apply_visual_language"):
            return False
        self._editor.apply_visual_language(lang)
        return True

    def goto_implementation_file(self) -> bool:
        """Open the companion file of this buffer (C/C++ header <-> source).

        Returns:
            Whether a lookup was started; the companion opens asynchronously.
        """
        handler = getattr(self._editor, "execute_goto_implementation_file", None)
        return bool(handler()) if handler is not None else False

    def save(self) -> bool:
        """Save the editor buffer to its current file path."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return False
        return self._editor.save()

    def save_as(self) -> bool:
        """Prompt for a new path and save the editor buffer."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return False
        return self._editor.save_as()

    def reload(self) -> None:
        """Re-read the file from disk, discarding unsaved changes."""
        if self._editor.current_file_path:
            self._editor.load_from_file(self._editor.current_file_path)

    def find(self, text: str) -> bool:
        """Find the first occurrence of *text* from the current position."""
        if not text:
            return False
        return self._editor.findFirst(text, False, False, False, False)

    def replace(self, find_text: str, replace_text: str) -> bool:
        """Find and replace the first occurrence of *find_text*."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return False
        if not find_text:
            return False
        found = self._editor.findFirst(find_text, False, False, False, False)
        if found:
            self._editor.replace(replace_text)
            return True
        return False

    def replace_all(self, find_text: str, replace_text: str) -> int:
        """Replace every occurrence of *find_text* with *replace_text*."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return 0
        if not find_text:
            return 0
        if find_text == replace_text:
            return 0

        count = 0
        safety_limit = max(self._editor.lines() * 2000, 50000)
        self._editor.setCursorPosition(0, 0)

        while count < safety_limit:
            if not self._editor.findFirst(find_text, False, False, False, False):
                break
            match_pos = self._editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS)
            self._editor.replace(replace_text)
            count += 1
            after_pos = self._editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS)
            if after_pos <= match_pos:
                self._editor.SendScintilla(QsciScintilla.SCI_CHARRIGHT)

        if count >= safety_limit:
            logger.warning(
                "replace_all: safety limit (%d) reached for find_text=%r",
                safety_limit,
                find_text,
            )
        return count

    def show_find_widget(self) -> None:
        """Placeholder for future find-widget integration."""
        pass

    def zoom_in(self) -> None:
        """Increase the editor zoom level."""
        self._editor.zoomIn()

    def zoom_out(self) -> None:
        """Decrease the editor zoom level."""
        self._editor.zoomOut()

    def reset_zoom(self) -> None:
        """Reset the editor zoom to the default level."""
        self._editor.zoomTo(0)

    def get_text(self) -> str:
        """Return the full text buffer as a string."""
        return self._editor.text()

    def set_text(self, text: str) -> None:
        """Replace the entire text buffer."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        self._editor.setText(text)

    def append_text(self, text: str) -> None:
        """Append *text* to the end of the buffer."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        self._editor.append(text)

    def insert_text(self, text: str) -> None:
        """Insert *text* at the current cursor position."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        line, col = self._editor.getCursorPosition()
        self._editor.insertAt(text, line, col)

    def clear(self) -> None:
        """Clear the entire text buffer."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        self._editor.clear()

    def is_dirty(self) -> bool:
        """Return ``True`` if the buffer has been modified since last save."""
        return self._editor.isModified()

    def set_dirty(self, dirty: bool) -> None:
        """Manually set the dirty (modified) flag."""
        self._editor.setModified(dirty)

    def file_path(self) -> Optional[str]:
        """Return the canonical file path, or ``None`` for untitled buffers."""
        return getattr(self._editor, "current_file_path", None)

    def set_file_path(self, path: str) -> None:
        """Update the canonical file path."""
        self._editor.current_file_path = path

    def eol_mode(self) -> int:
        """Return the end-of-line mode constant."""
        return self._editor.eolMode()

    def indentation_width(self) -> int:
        """Return the indentation width in spaces."""
        return self._editor.indentationWidth()

    def uses_tabs(self) -> bool:
        """Return ``True`` when tabs are used for indentation."""
        return self._editor.indentationsUseTabs()

    def set_indentation(self, width: int, use_tabs: bool) -> None:
        """Apply an indentation width and tab policy to the buffer."""
        width = max(1, int(width))
        self._editor.setIndentationWidth(width)
        self._editor.setTabWidth(width)
        self._editor.setIndentationsUseTabs(bool(use_tabs))

    def lines(self) -> int:
        """Return the total number of lines in the buffer."""
        return self._editor.lines()

    def format_code(self) -> None:
        """Delegate formatting to the active language provider."""
        if getattr(self._editor, "isReadOnly", lambda: False)():
            return
        if hasattr(self._editor, "format_current_file"):
            self._editor.format_current_file()

    def fold_region(
        self,
        start_line: int,
        end_line: int,
        kind: str = "block",
    ) -> Optional[FoldRegion]:
        """Register a single fold region on this editor."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is None:
            logger.debug("fold_region: no FoldManager on editor")
            return None
        return fm.register_fold_region(start_line, end_line, kind)

    def apply_folds(self, regions: List[FoldRegion]) -> None:
        """Bulk-apply fold regions and update the margin."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.set_fold_regions(regions)

    def collapse_all(self) -> None:
        """Collapse every registered fold region."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.collapse_all()

    def smart_collapse(self) -> None:
        """Collapse boilerplate first, everything on a second press."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is None:
            return
        pending = [
            region
            for region in fm.get_fold_regions()
            if region.kind in ("include", "import", "namespace") and not region.folded
        ]
        if pending:
            for region in pending:
                fm.collapse_region(region)
        else:
            fm.collapse_all()

    def collapse_includes(self) -> None:
        """Collapse ``"include"`` kind fold regions (C++ headers)."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.collapse_kind("include")

    def expand_all(self) -> None:
        """Expand every registered fold region."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.expand_all()

    def collapse_imports(self) -> None:
        """Collapse all ``"import"`` kind fold regions."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.collapse_kind("import")

    def collapse_classes(self) -> None:
        """Collapse all ``"class"`` kind fold regions."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.collapse_kind("class")

    def collapse_functions(self) -> None:
        """Collapse all ``"function"`` kind fold regions."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is not None:
            fm.collapse_kind("function")

    # Folding (current region)

    def expand_current(self) -> None:
        """Expand the fold region at the cursor, or all regions if none."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is None:
            return self.expand_all()
        line, _ = self._editor.getCursorPosition()
        region = fm.get_region_at_line(line)
        if region is not None:
            fm.expand_region(region)
        else:
            self.expand_all()

    def collapse_current(self) -> None:
        """Collapse the fold region at the cursor, if any."""
        fm = getattr(self._editor, "_fold_manager", None)
        if fm is None:
            return
        line, _ = self._editor.getCursorPosition()
        region = fm.get_region_at_line(line)
        if region is not None:
            fm.collapse_region(region)


def _identifier_at(text: str, col: int) -> Optional[tuple[str, int]]:
    """Return the identifier touching *col* in *text* and its start column.

    Args:
        text: One line of the buffer.
        col: 0-based column; the caret may sit just after the identifier.

    Returns:
        ``(identifier, start_column)``, or None when the caret is not on an identifier.
    """
    for match in re.finditer(r"\w+", text):
        if match.start() <= col <= match.end():
            if match.group()[0].isdigit():
                return None
            return match.group(), match.start()
    return None
