"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for EditorAPI editing commands: line and selection duplication (last line,
CRLF), indentation that follows the editor's settings, language-aware comments, and syntactic
expand selection.
"""

import pytest
from PyQt6.Qsci import QsciScintilla

from editor.Ironica.api import EditorAPI


def _api(qapp, text: str, file_path: str = "", eol=None):
    """Return an EditorAPI over a real Scintilla widget holding *text*.

    Args:
        qapp: Live QApplication instance.
        text: Initial buffer text.
        file_path: File name used to pick comment markers.
        eol: Optional end-of-line mode.

    Returns:
        ``(api, editor)``.
    """
    editor = QsciScintilla()
    if eol is not None:
        editor.setEolMode(eol)
    editor.setText(text)
    editor.current_file_path = file_path
    return EditorAPI(editor), editor


class TestDuplicate:
    """Duplicate Line and Duplicate Selection."""

    @pytest.mark.parametrize(
        "text, line, expected",
        [
            ("one\ntwo", 0, "one\none\ntwo"),
            ("one\ntwo", 1, "one\ntwo\ntwo"),
            ("one\ntwo\n", 1, "one\ntwo\ntwo\n"),
        ],
    )
    def test_duplicate_line_adds_no_blank_line(self, qapp, text, line, expected):
        """The copy lands directly below, also on the last line."""
        api, editor = _api(qapp, text)
        editor.setCursorPosition(line, 1)

        api.duplicate_line()

        assert editor.text() == expected
        assert editor.getCursorPosition() == (line + 1, 1)

    def test_duplicate_line_keeps_crlf(self, qapp):
        """A CRLF document gets a CRLF copy, never a bare LF."""
        api, editor = _api(qapp, "a\r\nb\r\n", eol=QsciScintilla.EolMode.EolWindows)
        editor.setCursorPosition(0, 0)

        api.duplicate_line()

        assert editor.text() == "a\r\na\r\nb\r\n"

    def test_duplicate_selection_inserts_after_it(self, qapp):
        """A mid-line selection is copied in place, not onto a new line."""
        api, editor = _api(qapp, "x = foo(bar)")
        editor.setSelection(0, 4, 0, 7)

        api.duplicate_selection()

        assert editor.text() == "x = foofoo(bar)"

    def test_duplicate_selection_on_the_last_line(self, qapp):
        """Whole-line selections on the last line duplicate cleanly."""
        api, editor = _api(qapp, "one\ntwo")
        editor.setSelection(1, 0, 1, 3)

        api.duplicate_selection()

        assert editor.text() == "one\ntwotwo"

    def test_read_only_editor_is_untouched(self, qapp):
        """Duplication never edits a read-only buffer."""
        api, editor = _api(qapp, "one")
        editor.setReadOnly(True)
        editor.setSelection(0, 0, 0, 3)

        api.duplicate_line()
        api.duplicate_selection()

        assert editor.text() == "one"


class TestIndent:
    """Indent and unindent follow the editor's indentation settings."""

    def test_indent_without_selection_uses_tabs_when_configured(self, qapp):
        """A tab-indented buffer gets a tab, not four spaces."""
        api, editor = _api(qapp, "x\n")
        editor.setIndentationsUseTabs(True)
        editor.setTabWidth(4)
        editor.setCursorPosition(0, 1)

        api.indent()

        assert editor.text(0) == "\tx\n"
        assert editor.getCursorPosition() == (0, 2)

    def test_indent_without_selection_uses_the_width(self, qapp):
        """A two-space setting indents by two spaces and round-trips through unindent."""
        api, editor = _api(qapp, "x\n")
        editor.setIndentationsUseTabs(False)
        editor.setIndentationWidth(2)
        editor.setCursorPosition(0, 0)

        api.indent()
        assert editor.text(0) == "  x\n"

        api.unindent()
        assert editor.text(0) == "x\n"


class TestComments:
    """EditorAPI comments use the file's language markers."""

    @pytest.mark.parametrize(
        "file_path, expected",
        [("main.cpp", "// int x;"), ("style.css", "// int x;"), ("run.py", "# int x;")],
    )
    def test_comment_line_uses_language_markers(self, qapp, file_path, expected):
        """C-family files get ``//``; Python gets ``#``."""
        api, editor = _api(qapp, "int x;", file_path)
        editor.setCursorPosition(0, 2)

        api.comment_line()

        assert editor.text() == expected

    def test_uncomment_line_round_trips(self, qapp):
        """Uncommenting restores the original C++ line."""
        api, editor = _api(qapp, "    int x;", "main.cpp")
        editor.setCursorPosition(0, 6)

        api.comment_line()
        assert editor.text() == "    // int x;"
        api.uncomment_line()
        assert editor.text() == "    int x;"

    def test_comment_line_ignores_a_multi_line_selection(self, qapp):
        """Comment Current Line touches only the cursor line."""
        api, editor = _api(qapp, "a\nb\nc", "main.cpp")
        editor.setSelection(0, 0, 2, 1)

        api.comment_line()

        assert editor.text() == "a\nb\n// c"

    def test_comment_selection_and_uncomment(self, qapp):
        """Selected lines are commented at a shared column and uncommented again."""
        api, editor = _api(qapp, "a\n  b\nc", "main.cpp")
        editor.setSelection(0, 0, 1, 3)

        api.comment()
        assert editor.text() == "// a\n//   b\nc"

        editor.setSelection(0, 0, 1, 7)
        api.uncomment()
        assert editor.text() == "a\n  b\nc"


class TestExpandSelection:
    """Expand Selection grows one syntactic step at a time."""

    def test_steps_from_word_to_line(self, qapp):
        """identifier -> contents -> brackets -> call -> statement -> whole line."""
        api, editor = _api(qapp, '    x = foo.bar(baz, "q(x)")')
        editor.setCursorPosition(0, 17)

        steps = []
        for _ in range(7):
            api.expand_selection()
            steps.append(editor.selectedText())

        assert steps == [
            "baz",
            'baz, "q(x)"',
            '(baz, "q(x)")',
            'foo.bar(baz, "q(x)")',
            'x = foo.bar(baz, "q(x)")',
            '    x = foo.bar(baz, "q(x)")',
            '    x = foo.bar(baz, "q(x)")',
        ]

    def test_string_contents_before_the_string(self, qapp):
        """Inside a string the contents come before the quoted literal, also with non-ASCII."""
        api, editor = _api(qapp, 'é = "ü→x"')
        editor.setCursorPosition(0, 6)

        api.expand_selection()
        assert editor.selectedText() == "ü"
        api.expand_selection()
        assert editor.selectedText() == "ü→x"
        api.expand_selection()
        assert editor.selectedText() == '"ü→x"'

    def test_dotted_name_after_identifier(self, qapp):
        """``bar`` grows to ``foo.bar`` before reaching the statement."""
        api, editor = _api(qapp, "foo.bar = 1")
        editor.setCursorPosition(0, 5)

        api.expand_selection()
        assert editor.selectedText() == "bar"
        api.expand_selection()
        assert editor.selectedText() == "foo.bar"

    def test_unclosed_quote_does_not_hide_brackets(self, qapp):
        """An apostrophe in prose leaves later brackets usable."""
        api, editor = _api(qapp, "don't call(it)")
        editor.setCursorPosition(0, 12)

        api.expand_selection()
        api.expand_selection()
        assert editor.selectedText() == "(it)"

    def test_multi_line_selection_is_unchanged(self, qapp):
        """A selection over several lines stays as it is."""
        api, editor = _api(qapp, "a\nb")
        editor.setSelection(0, 0, 1, 1)

        api.expand_selection()

        assert editor.getSelection() == (0, 0, 1, 1)


class TestReplace:
    """Find, replace and replace-all on the facade."""

    def test_replace_all_is_one_undo_step(self, qapp):
        """A single undo reverts every replacement."""
        api, editor = _api(qapp, "a a a")

        assert api.replace_all("a", "aa") == 3
        assert editor.text() == "aa aa aa"
        editor.undo()
        assert editor.text() == "a a a"

    def test_replace_all_is_case_sensitive_by_default(self, qapp):
        """``cat`` does not replace ``Cat`` unless asked to ignore case."""
        api, editor = _api(qapp, "cat Cat")

        assert api.replace_all("cat", "dog") == 1
        assert editor.text() == "dog Cat"

        editor.setText("cat Cat")
        assert api.replace_all("cat", "dog", case_sensitive=False) == 2
        assert editor.text() == "dog dog"

    def test_replace_all_whole_word(self, qapp):
        """Whole-word mode leaves longer words alone."""
        api, editor = _api(qapp, "cat cats")

        assert api.replace_all("cat", "dog", whole_word=True) == 1
        assert editor.text() == "dog cats"

    def test_replace_all_without_match_keeps_cursor(self, qapp):
        """No match changes nothing and leaves the cursor where it was."""
        api, editor = _api(qapp, "one\ntwo")
        editor.setCursorPosition(1, 2)

        assert api.replace_all("zzz", "y") == 0
        assert editor.text() == "one\ntwo"
        assert editor.getCursorPosition() == (1, 2)

    def test_replace_next_occurrence(self, qapp):
        """``replace`` changes only the next case-matching occurrence."""
        api, editor = _api(qapp, "Cat cat cat")
        editor.setCursorPosition(0, 0)

        assert api.replace("cat", "dog") is True
        assert editor.text() == "Cat dog cat"

    def test_find_then_replace_changes_the_found_match(self, qapp):
        """``replace`` after ``find`` changes the occurrence ``find`` selected, not the next."""
        api, editor = _api(qapp, "cat cat cat")
        editor.setCursorPosition(0, 0)

        assert api.find("cat") is True
        assert api.replace("cat", "dog") is True
        assert editor.text() == "dog cat cat"
        assert api.replace("cat", "dog") is True
        assert editor.text() == "dog dog cat"

    def test_selection_of_other_text_is_not_replaced(self, qapp):
        """A selection that is not an occurrence is left alone; the next match is replaced."""
        api, editor = _api(qapp, "bird cat")
        editor.setSelection(0, 0, 0, 4)

        assert api.replace("cat", "dog") is True
        assert editor.text() == "bird dog"

    def test_selected_match_respects_case(self, qapp):
        """A selected ``Cat`` is not a case-sensitive occurrence of ``cat``."""
        api, editor = _api(qapp, "Cat cat")
        editor.setSelection(0, 0, 0, 3)

        assert api.replace("cat", "dog") is True
        assert editor.text() == "Cat dog"

        editor.setText("Cat cat")
        editor.setSelection(0, 0, 0, 3)
        assert api.replace("cat", "dog", case_sensitive=False) is True
        assert editor.text() == "dog cat"

    def test_selected_match_respects_whole_word(self, qapp):
        """A selected ``cat`` inside ``cats`` is skipped in whole-word mode."""
        api, editor = _api(qapp, "cats cat")
        editor.setSelection(0, 0, 0, 3)

        assert api.replace("cat", "dog", whole_word=True) is True
        assert editor.text() == "cats dog"

    def test_read_only_is_untouched(self, qapp):
        """Replacing never edits a read-only buffer."""
        api, editor = _api(qapp, "a a")
        editor.setReadOnly(True)

        assert api.replace_all("a", "b") == 0
        assert api.replace("a", "b") is False
        assert editor.text() == "a a"


class TestCaseConversion:
    """Upper/lower case keep the converted text selected."""

    def test_uppercase_keeps_selection(self, qapp):
        """The converted text stays selected, so commands can be chained."""
        api, editor = _api(qapp, "abc def")
        editor.setSelection(0, 0, 0, 3)

        api.uppercase()

        assert editor.text() == "ABC def"
        assert editor.getSelection() == (0, 0, 0, 3)

    def test_length_change_is_reselected(self, qapp):
        """``ß`` becomes ``SS``; the whole result is selected."""
        api, editor = _api(qapp, "straße x")
        editor.setSelection(0, 0, 0, 6)

        api.uppercase()
        assert editor.selectedText() == "STRASSE"
        api.lowercase()
        assert editor.selectedText() == "strasse"


class TestShowFindWidget:
    """``show_find_widget`` opens the window's Find/Replace panel."""

    def test_without_a_window_panel(self, qapp):
        """A bare widget has no panel to open."""
        api, _editor = _api(qapp, "x")

        assert api.show_find_widget() is False

    def test_panel_is_shown_and_seeded(self, qapp, monkeypatch):
        """The panel opens with a single-line selection as the search term."""
        from unittest.mock import MagicMock

        api, editor = _api(qapp, "needle haystack\nnext")
        panel = MagicMock()
        window = MagicMock()
        window._ensure_search_widget.return_value = panel
        monkeypatch.setattr(editor, "window", lambda: window)
        editor.setSelection(0, 0, 0, 6)

        assert api.show_find_widget() is True
        panel.search_input.setText.assert_called_once_with("needle")
        panel._show.assert_called_once_with()

    def test_multi_line_selection_is_not_seeded(self, qapp, monkeypatch):
        """A multi-line selection is not pasted into the one-line search field."""
        from unittest.mock import MagicMock

        api, editor = _api(qapp, "a\nb")
        panel = MagicMock()
        window = MagicMock()
        window._ensure_search_widget.return_value = panel
        monkeypatch.setattr(editor, "window", lambda: window)
        editor.setSelection(0, 0, 1, 1)

        api.show_find_widget()

        panel.search_input.setText.assert_not_called()
        panel._show.assert_called_once_with()
