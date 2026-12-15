"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for editor navigation: the per-tab facade delegation.
"""

from unittest.mock import MagicMock

import pytest


class TestEditorAPINavigationDelegation:
    """EditorAPI navigation methods must invoke their matching handler."""

    @staticmethod
    def _api():
        from editor.Ironica.api import EditorAPI

        editor = MagicMock()
        editor.isReadOnly.return_value = False
        return EditorAPI(editor), editor

    def test_goto_definition_delegates_to_definition_handler(self):
        """goto_definition calls execute_goto_definition."""
        api, editor = self._api()

        api.goto_definition(4, 2)

        editor.execute_goto_definition.assert_called_once_with(4, 2)

    def test_goto_declaration_delegates_to_declaration_handler(self):
        """Contract gap: goto_declaration must not reuse the definition handler."""
        api, editor = self._api()

        api.goto_declaration(4, 2)

        editor.execute_goto_definition.assert_not_called()
        editor.execute_goto_declaration.assert_called_once_with(4, 2)

    def test_goto_implementation_delegates_to_implementation_handler(self):
        """Contract gap: goto_implementation must use its own handler."""
        api, editor = self._api()

        api.goto_implementation(4, 2)

        editor.execute_goto_definition.assert_not_called()
        editor.execute_goto_implementation.assert_called_once_with(4, 2)

    @pytest.mark.parametrize(
        "method_name",
        [
            "goto_usage",
            "goto_reference",
            "find_usages",
            "goto_implementation_file",
        ],
    )
    def test_documented_navigation_methods_exist(self, qapp, method_name):
        """Contract gap: methods documented in editor-model.md are missing."""
        from PyQt6.Qsci import QsciScintilla

        from editor.Ironica.api import EditorAPI

        api = EditorAPI(QsciScintilla())

        assert hasattr(
            api, method_name
        ), f"EditorAPI.{method_name} is documented but not implemented"


class TestEditorAPIExtendedNavigation:
    """References, next usage and companion-file navigation through the facade."""

    @staticmethod
    def _mock_api():
        """Return an EditorAPI over a mock editor.

        Returns:
            ``(api, editor)``.
        """
        from editor.Ironica.api import EditorAPI

        editor = MagicMock()
        return EditorAPI(editor), editor

    @staticmethod
    def _real_api(qapp, text: str):
        """Return an EditorAPI over a real Scintilla widget holding *text*.

        Args:
            qapp: Live QApplication instance.
            text: Initial buffer text.

        Returns:
            ``(api, editor)``.
        """
        from PyQt6.Qsci import QsciScintilla

        from editor.Ironica.api import EditorAPI

        editor = QsciScintilla()
        editor.setText(text)
        return EditorAPI(editor), editor

    def test_goto_reference_delegates_to_references_handler(self):
        """goto_reference calls execute_find_references with the position."""
        api, editor = self._mock_api()

        api.goto_reference(4, 2)

        editor.execute_find_references.assert_called_once_with(4, 2)

    def test_goto_usage_cycles_whole_word_matches(self, qapp):
        """Usages are visited in order, skip longer names, and wrap around."""
        api, editor = self._real_api(
            qapp, "count = 1\ncounter = count + 1\nprint(count)\n"
        )
        editor.setCursorPosition(0, 2)

        assert api.goto_usage() is True
        assert editor.getSelection() == (1, 10, 1, 15)
        assert api.goto_usage() is True
        assert editor.getSelection() == (2, 6, 2, 11)
        assert api.goto_usage() is True
        assert editor.getSelection() == (0, 0, 0, 5)

    def test_goto_usage_finds_an_earlier_match_on_the_same_line(self, qapp):
        """Wrapping reaches an occurrence left of the cursor on the starting line."""
        api, editor = self._real_api(qapp, "x = x + 1")
        editor.setCursorPosition(0, 4)

        assert api.goto_usage() is True
        assert editor.getSelection() == (0, 0, 0, 1)

    @pytest.mark.parametrize(
        "text, col",
        [("single = 1", 2), ("value = 42", 8), ("a  +  b", 3)],
    )
    def test_goto_usage_without_another_usage(self, qapp, text, col):
        """A lone identifier, a number, or whitespace leaves the cursor in place."""
        api, editor = self._real_api(qapp, text)
        editor.setCursorPosition(0, col)

        assert api.goto_usage() is False
        assert not editor.hasSelectedText()
        assert editor.getCursorPosition() == (0, col)

    def test_goto_implementation_file_delegates(self):
        """goto_implementation_file starts the editor's companion lookup."""
        api, editor = self._mock_api()
        editor.execute_goto_implementation_file.return_value = True

        assert api.goto_implementation_file() is True
        editor.execute_goto_implementation_file.assert_called_once_with()

    def test_goto_implementation_file_without_handler(self, qapp):
        """A plain Scintilla widget has no companion lookup."""
        api, _editor = self._real_api(qapp, "")

        assert api.goto_implementation_file() is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
