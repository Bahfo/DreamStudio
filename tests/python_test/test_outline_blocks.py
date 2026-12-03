"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for outline symbols inside conditional blocks, import origins and syntax-error handling.
"""

from __future__ import annotations

import pytest

from editor.Ironica.plugins.python.outline_parser import parse_python_outline
from editor.utils.file_properties.outline import (
    SymbolKind,
    build_outline,
    register_parser,
    unregister_parser,
)


def _names(source: str) -> list[str]:
    """Return the top-level outline names for *source*."""
    return [child.name for child in parse_python_outline(source).root.children]


class TestConditionalBlocks:
    """Definitions guarded by ``if``/``try``/``with`` are real symbols."""

    def test_type_checking_imports_are_listed(self):
        """``if TYPE_CHECKING:`` imports appear in the outline."""
        source = "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from x import Y\n"

        assert _names(source) == ["TYPE_CHECKING", "Y"]

    def test_try_except_fallback_imports_are_listed(self):
        """Both branches of an optional-import ``try`` are shown in source order."""
        source = "try:\n    import ujson\nexcept ImportError:\n    import json\n"

        assert _names(source) == ["ujson", "json"]

    def test_main_guard_function_is_listed(self):
        """A function defined under ``if __name__ == '__main__':`` is a module symbol."""
        source = 'if __name__ == "__main__":\n    def main():\n        pass\n'

        node = parse_python_outline(source).root.children[0]
        assert (node.name, node.kind) == ("main", SymbolKind.FUNCTION)

    def test_conditional_methods_stay_under_their_class(self):
        """Methods in ``if``/``else`` inside a class are class members."""
        source = (
            "class K:\n"
            "    if True:\n"
            "        def a(self): pass\n"
            "    else:\n"
            "        def b(self): pass\n"
        )

        klass = parse_python_outline(source).root.children[0]
        assert [child.name for child in klass.children] == ["a", "b"]

    def test_function_bodies_are_not_opened(self):
        """Helpers defined inside a function body are local, not outline symbols."""
        source = "def top():\n    if 1:\n        def inner():\n            pass\n"

        assert _names(source) == ["top"]


class TestImportOrigin:
    """From-imports record the module they come from."""

    def test_from_import_keeps_module_in_detail(self):
        """``from os import path, sep`` shows ``from os`` as detail."""
        node = parse_python_outline("from os import path, sep\n").root.children[0]

        assert (node.name, node.detail) == ("path, sep", "from os")

    def test_relative_import_keeps_its_dots(self):
        """Relative imports keep the leading dots of their package."""
        node = parse_python_outline("from ..pkg import mod\n").root.children[0]

        assert node.detail == "from ..pkg"


class TestSyntaxErrors:
    """A syntax error is reported distinctly from an empty file."""

    def test_syntax_error_sets_parse_failed(self):
        """The parser flags a failed parse (children stay empty)."""
        result = parse_python_outline("def f(:\n")

        assert result.parse_failed is True
        assert result.root.children == []

    def test_valid_source_is_not_flagged(self):
        """A file without symbols is a successful parse."""
        assert parse_python_outline("# just a comment\n").parse_failed is False


class TestBuildOutlineNaming:
    """The outline root is named after the caller's file, not a shared default."""

    def test_caller_filename_overrides_parser_root_name(self):
        """A parser that pre-fills a stale name cannot mislabel another editor's file."""

        def stale_parser(source: str):
            result = parse_python_outline(source)
            result.root.name = "/somewhere/else.py"
            return result

        register_parser("outline-naming-test", stale_parser)
        try:
            result = build_outline("x = 1\n", "outline-naming-test", filename="/real/file.py")
        finally:
            unregister_parser("outline-naming-test")

        assert result.root.name == "/real/file.py"


@pytest.fixture
def python_outline():
    """Register the Python outline parser for the duration of a test."""
    from editor.utils.file_properties.outline import get_parser

    previous = get_parser("python")
    register_parser("python", parse_python_outline)
    yield
    if previous is not None:
        register_parser("python", previous)
    else:
        unregister_parser("python")


@pytest.mark.usefixtures("python_outline")
class TestPanelKeepsLastGoodOutline:
    """The outline panel does not go blank while the current file is mid-edit."""

    def test_failed_parse_of_same_file_keeps_tree(self, qapp):
        """A syntax error keeps the last good symbols for that file."""
        from editor.utils.file_properties.tree_outline import TreeOutline

        panel = TreeOutline()
        good = build_outline("def f():\n    pass\n", "python", filename="/p/a.py")
        broken = build_outline("def f(:\n", "python", filename="/p/a.py")
        panel.update_outline(good)

        panel.update_outline(broken)

        root = panel.outline_tree.topLevelItem(0)
        assert root.child(0).text(0) == "f"

    def test_failed_parse_of_another_file_is_shown(self, qapp):
        """Switching to a different broken file does not show the old file's symbols."""
        from editor.utils.file_properties.tree_outline import TreeOutline

        panel = TreeOutline()
        panel.update_outline(build_outline("def f():\n    pass\n", "python", filename="/p/a.py"))

        panel.update_outline(build_outline("def g(:\n", "python", filename="/p/b.py"))

        root = panel.outline_tree.topLevelItem(0)
        assert root.text(0) == "b"
        assert root.childCount() == 0
