"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Line-editing commands bound to code-editor keyboard shortcuts
(move, duplicate, delete, comment, indent, go to line). Each
command takes the focused ``CodeEditor`` and respects read-only
and binary buffers.
"""

from __future__ import annotations

from editor import *

logger = logging.getLogger(__name__)

_HASH_SUFFIXES = frozenset(
    {
        ".py",
        ".pyw",
        ".pyi",
        ".sh",
        ".bash",
        ".zsh",
        ".yaml",
        ".yml",
        ".toml",
        ".rb",
        ".pl",
        ".cmake",
        ".cfg",
        ".ini",
        ".conf",
        ".r",
        ".jl",
        ".ps1",
        ".mk",
        ".dockerfile",
    }
)
_HTML_SUFFIXES = frozenset({".html", ".htm", ".xhtml", ".xml", ".svg", ".md", ".vue"})
_DASH_SUFFIXES = frozenset({".sql", ".lua", ".hs"})
_HASH_FILENAMES = frozenset({"makefile", "dockerfile", "cmakelists.txt", ".gitignore"})
_HASH_LANGUAGES = frozenset(
    {"python", "bash", "shell", "cmake", "yaml", "toml", "ruby", "perl"}
)
_SLASH_LANGUAGES = frozenset(
    {
        "cpp",
        "c",
        "c++",
        "javascript",
        "typescript",
        "java",
        "csharp",
        "rust",
        "go",
        "d",
        "css",
    }
)


def _is_editable(editor) -> bool:
    """Return ``True`` when *editor* accepts text edits.

    Args:
        editor: The focused code editor.

    Returns:
        Whether the buffer is writable text.
    """
    if editor is None or getattr(editor, "_binary_mode", False):
        return False
    try:
        return not editor.isReadOnly()
    except RuntimeError:
        return False


def comment_markers(editor) -> tuple[str, str]:
    """Return the line-comment prefix and suffix for the file shown in *editor*.

    Args:
        editor: The code editor.

    Returns:
        ``(prefix, suffix)`` without surrounding spaces, e.g. ``("#", "")`` or ``("<!--", "-->")``.
    """
    path = getattr(editor, "current_file_path", "") or ""
    name = os.path.basename(path).lower()
    suffix = os.path.splitext(name)[1]
    if name in _HASH_FILENAMES or suffix in _HASH_SUFFIXES:
        return "#", ""
    if suffix in _HTML_SUFFIXES:
        return "<!--", "-->"
    if suffix in _DASH_SUFFIXES:
        return "--", ""
    if suffix:
        return "//", ""
    language = str(getattr(editor, "current_lang", "") or "").lower()
    if language in _SLASH_LANGUAGES:
        return "//", ""
    if language == "html":
        return "<!--", "-->"
    return "#", ""


def _target_lines(editor) -> tuple[int, int]:
    """Return the first and last line touched by the selection, or the cursor line.

    A selection that ends at column 0 does not include that last line, matching VS Code.

    Args:
        editor: The code editor.

    Returns:
        Inclusive ``(first, last)`` line indices.
    """
    if editor.hasSelectedText():
        line_from, _, line_to, index_to = editor.getSelection()
        if line_to > line_from and index_to == 0:
            line_to -= 1
        return line_from, line_to
    line, _ = editor.getCursorPosition()
    return line, line


def _line_body(editor, line: int) -> str:
    """Return the text of *line* without its end-of-line characters.

    Args:
        editor: The code editor.
        line: Line index.

    Returns:
        The line text.
    """
    return editor.text(line).rstrip("\r\n")


def _is_commented(text: str, prefix: str, suffix: str) -> bool:
    """Return ``True`` when *text* carries the comment markers.

    Args:
        text: Line text without end-of-line characters.
        prefix: Comment prefix.
        suffix: Comment suffix, or an empty string.

    Returns:
        Whether the line is commented.
    """
    stripped = text.strip()
    if not stripped.startswith(prefix):
        return False
    return not suffix or stripped.endswith(suffix)


def _replace_line(editor, line: int, new_text: str) -> None:
    """Replace the body of *line* with *new_text*, keeping its end-of-line characters.

    Args:
        editor: The code editor.
        line: Line index.
        new_text: Replacement line body.
    """
    editor.setSelection(line, 0, line, len(_line_body(editor, line)))
    editor.replaceSelectedText(new_text)


def _comment_text(text: str, prefix: str, suffix: str, column: int) -> str:
    """Return *text* commented at *column*.

    Args:
        text: Line body.
        prefix: Comment prefix.
        suffix: Comment suffix, or an empty string.
        column: Column at which the prefix is inserted.

    Returns:
        The commented line body.
    """
    head, body = text[:column], text[column:]
    closing = f" {suffix}" if suffix else ""
    return f"{head}{prefix} {body}{closing}"


def _uncomment_text(text: str, prefix: str, suffix: str) -> str:
    """Return *text* with one level of comment markers removed.

    Args:
        text: Line body.
        prefix: Comment prefix.
        suffix: Comment suffix, or an empty string.

    Returns:
        The uncommented line body, or *text* unchanged when it is not commented.
    """
    if not _is_commented(text, prefix, suffix):
        return text
    indent = len(text) - len(text.lstrip())
    body = text[indent + len(prefix) :]
    if body.startswith(" "):
        body = body[1:]
    if suffix:
        body = body.rstrip()
        body = body[: -len(suffix)]
        if body.endswith(" "):
            body = body[:-1]
    return text[:indent] + body


def _apply_comment(editor, mode: str) -> None:
    """Comment, uncomment or toggle the target lines as one undo step.

    Args:
        editor: The code editor.
        mode: ``"add"``, ``"remove"`` or ``"toggle"``.
    """
    if not _is_editable(editor):
        return
    prefix, suffix = comment_markers(editor)
    first, last = _target_lines(editor)
    had_selection = editor.hasSelectedText()
    cursor_line, cursor_index = editor.getCursorPosition()

    bodies = {line: _line_body(editor, line) for line in range(first, last + 1)}
    code_lines = [line for line, text in bodies.items() if text.strip()]
    if not code_lines:
        if first != last:
            return
        code_lines = [first]

    if mode == "toggle":
        mode = (
            "remove"
            if all(_is_commented(bodies[line], prefix, suffix) for line in code_lines)
            else "add"
        )

    column = min(len(bodies[line]) - len(bodies[line].lstrip()) for line in code_lines)
    editor.beginUndoAction()
    try:
        for line in code_lines:
            text = bodies[line]
            if mode == "add":
                updated = _comment_text(text, prefix, suffix, column)
            else:
                updated = _uncomment_text(text, prefix, suffix)
            if updated != text:
                _replace_line(editor, line, updated)
    finally:
        editor.endUndoAction()

    if had_selection:
        editor.setSelection(first, 0, last, len(_line_body(editor, last)))
    else:
        editor.setCursorPosition(
            cursor_line, min(cursor_index, len(_line_body(editor, cursor_line)))
        )


def toggle_line_comment(editor) -> None:
    """Comment the target lines, or uncomment them when all of them are commented.

    Args:
        editor: The focused code editor.
    """
    _apply_comment(editor, "toggle")


def add_line_comment(editor) -> None:
    """Comment the selected lines, or the cursor line.

    Args:
        editor: The focused code editor.
    """
    _apply_comment(editor, "add")


def remove_line_comment(editor) -> None:
    """Uncomment the selected lines, or the cursor line.

    Args:
        editor: The focused code editor.
    """
    _apply_comment(editor, "remove")


def indent_lines(editor) -> None:
    """Indent the selected lines, or the cursor line, by one level.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    if editor.hasSelectedText():
        editor.SendScintilla(QsciScintilla.SCI_TAB)
        return
    line, index = editor.getCursorPosition()
    before = len(_line_body(editor, line))
    editor.indent(line)
    editor.setCursorPosition(line, index + len(_line_body(editor, line)) - before)


def outdent_lines(editor) -> None:
    """Outdent the selected lines, or the cursor line, by one level.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    if editor.hasSelectedText():
        editor.SendScintilla(QsciScintilla.SCI_BACKTAB)
        return
    line, index = editor.getCursorPosition()
    before = len(_line_body(editor, line))
    editor.unindent(line)
    removed = before - len(_line_body(editor, line))
    editor.setCursorPosition(line, max(0, index - removed))


def duplicate_lines(editor) -> None:
    """Duplicate the selection, or the cursor line when nothing is selected.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    if editor.hasSelectedText():
        editor.SendScintilla(QsciScintilla.SCI_SELECTIONDUPLICATE)
        return
    editor.SendScintilla(QsciScintilla.SCI_LINEDUPLICATE)
    line, index = editor.getCursorPosition()
    editor.setCursorPosition(line + 1, index)


def move_lines_up(editor) -> None:
    """Move the selected lines, or the cursor line, up by one line.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    editor.SendScintilla(QsciScintilla.SCI_MOVESELECTEDLINESUP)


def move_lines_down(editor) -> None:
    """Move the selected lines, or the cursor line, down by one line.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    editor.SendScintilla(QsciScintilla.SCI_MOVESELECTEDLINESDOWN)


def delete_lines(editor) -> None:
    """Delete every line touched by the selection, or the cursor line.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    first, last = _target_lines(editor)
    _, index = editor.getCursorPosition()
    editor.beginUndoAction()
    try:
        if last + 1 < editor.lines():
            editor.setSelection(first, 0, last + 1, 0)
        elif first > 0:
            editor.setSelection(
                first - 1,
                len(_line_body(editor, first - 1)),
                last,
                len(_line_body(editor, last)),
            )
        else:
            editor.setSelection(first, 0, last, len(_line_body(editor, last)))
        editor.removeSelectedText()
    finally:
        editor.endUndoAction()
    line = min(first, max(0, editor.lines() - 1))
    editor.setCursorPosition(line, min(index, len(_line_body(editor, line))))


def _leading_whitespace(text: str) -> str:
    """Return the indentation prefix of *text*.

    Args:
        text: Line body.

    Returns:
        The leading spaces and tabs.
    """
    return text[: len(text) - len(text.lstrip(" \t"))]


def insert_line_below(editor) -> None:
    """Open a new line below the cursor line with the same indentation.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    line, _ = editor.getCursorPosition()
    text = _line_body(editor, line)
    indent = _leading_whitespace(text)
    editor.beginUndoAction()
    try:
        editor.insertAt("\n" + indent, line, len(text))
    finally:
        editor.endUndoAction()
    editor.setCursorPosition(line + 1, len(indent))


def insert_line_above(editor) -> None:
    """Open a new line above the cursor line with the same indentation.

    Args:
        editor: The focused code editor.
    """
    if not _is_editable(editor):
        return
    line, _ = editor.getCursorPosition()
    indent = _leading_whitespace(_line_body(editor, line))
    editor.beginUndoAction()
    try:
        editor.insertAt(indent + "\n", line, 0)
    finally:
        editor.endUndoAction()
    editor.setCursorPosition(line, len(indent))


def select_line(editor) -> None:
    """Select the cursor line, or extend a line selection by one more line.

    Args:
        editor: The focused code editor.
    """
    if editor is None:
        return
    total = editor.lines()
    if editor.hasSelectedText():
        start, _, line_to, _ = editor.getSelection()
        end = line_to + 1
    else:
        start, _ = editor.getCursorPosition()
        end = start + 1
    if end < total:
        editor.setSelection(start, 0, end, 0)
    else:
        last = total - 1
        editor.setSelection(start, 0, last, len(_line_body(editor, last)))


def copy_file_path(editor) -> None:
    """Copy the absolute path of the file shown in *editor* to the clipboard.

    Args:
        editor: The focused code editor.
    """
    path = getattr(editor, "current_file_path", "") or ""
    if path:
        QApplication.clipboard().setText(os.path.abspath(path))


def go_to_line(editor, line_number: Optional[int] = None) -> None:
    """Move the cursor to a 1-based line number, asking for it when not given.

    Args:
        editor: The focused code editor.
        line_number: Target line (1-based); ``None`` opens an input dialog.
    """
    if editor is None:
        return
    total = max(1, editor.lines())
    if line_number is None:
        current, _ = editor.getCursorPosition()
        value, accepted = QInputDialog.getInt(
            editor.window(),
            "Go to Line",
            f"Line number (1 - {total}):",
            current + 1,
            1,
            total,
        )
        if not accepted:
            return
        line_number = value
    target = max(0, min(int(line_number), total) - 1)
    editor.setCursorPosition(target, 0)
    editor.ensureLineVisible(target)
    editor.setFocus()


EDITOR_COMMANDS = {
    "toggle_line_comment": toggle_line_comment,
    "add_line_comment": add_line_comment,
    "remove_line_comment": remove_line_comment,
    "indent_lines": indent_lines,
    "outdent_lines": outdent_lines,
    "duplicate_lines": duplicate_lines,
    "move_lines_up": move_lines_up,
    "move_lines_down": move_lines_down,
    "delete_lines": delete_lines,
    "insert_line_below": insert_line_below,
    "insert_line_above": insert_line_above,
    "select_line": select_line,
    "copy_file_path": copy_file_path,
    "go_to_line": go_to_line,
}
