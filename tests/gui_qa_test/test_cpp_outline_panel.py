"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

File Outline for C/C++ in the live IDE: opening a C++ or C file fills the outline panel with its
symbols, clicking a symbol moves the editor to it, and edits refresh the outline.
"""

from pathlib import Path

import pytest

from harness import assert_alive, code_editor, pump, pump_until

pytestmark = [pytest.mark.gui, pytest.mark.e2e]

CPP_SOURCE = """\
#include <vector>
#define LIMIT 8

namespace shapes {

struct Point {
    int x;
    int y;
};

class Polygon {
public:
    explicit Polygon(int sides);
    double area() const;
private:
    std::vector<Point> points_;
};

double Polygon::area() const {
    return 0.0;
}

}  // namespace shapes
"""

C_SOURCE = """\
#include <stdio.h>
typedef struct { int r, g, b; } color_t;
static int counter = 0;
int main(void) {
    return counter;
}
"""


def _open_with_outline(qapp, window, workspace: Path, name: str, source: str):
    """Write *source* to *name*, open it and show the File Outline panel.

    Returns:
        ``(editor, outline_panel)``.
    """
    path = workspace / name
    path.write_text(source, encoding="utf-8")
    tabs = window.hero_window._text_editor_center.tabs
    tabs.open_file_by_path(str(path))
    pump(qapp, 300)
    editor = code_editor(tabs.currentWidget())
    window.hero_window._vertical_menus_api.activate_panel("file_outline")
    outline = window.hero_window._file_outline
    assert pump_until(
        qapp, lambda: outline.outline_tree.topLevelItemCount() > 0, 4000
    ), f"outline stayed empty for {name}"
    return editor, outline


def _tree(item) -> list:
    """Return ``[(name, kind, [children...]), ...]`` below *item*."""
    rows = []
    for index in range(item.childCount()):
        child = item.child(index)
        rows.append((child.text(0), child.data(0, 0x0100 + 1), _tree(child)))
    return rows


class TestCppOutlinePanel:
    """C and C++ files get a File Outline."""

    def test_cpp_file_symbols_fill_the_panel(self, qapp, qa_window, sample_tree):
        """Namespaces, types, members and out-of-line methods appear with their kinds."""
        editor, outline = _open_with_outline(
            qapp, qa_window, sample_tree, "shapes.cpp", CPP_SOURCE
        )
        root = outline.outline_tree.topLevelItem(0)
        assert root.text(0) == "shapes"
        assert _tree(root) == [
            ("LIMIT", "macro", []),
            (
                "shapes",
                "namespace",
                [
                    ("Point", "class", [("x", "variable", []), ("y", "variable", [])]),
                    (
                        "Polygon",
                        "class",
                        [
                            ("Polygon", "method", []),
                            ("area", "method", []),
                            ("points_", "variable", []),
                        ],
                    ),
                    ("Polygon::area", "method", []),
                ],
            ),
        ]
        assert not root.child(1).icon(0).isNull(), "namespace has no icon"
        assert_alive(qapp, qa_window)

    def test_c_file_is_outlined(self, qapp, qa_window, sample_tree):
        """A ``.c`` file (registered under the C/C++ plugin) is outlined too."""
        _editor, outline = _open_with_outline(qapp, qa_window, sample_tree, "main.c", C_SOURCE)
        root = outline.outline_tree.topLevelItem(0)
        assert [(name, kind) for name, kind, _children in _tree(root)] == [
            ("color_t", "class"),
            ("counter", "variable"),
            ("main", "function"),
        ]

    def test_clicking_a_symbol_moves_the_cursor(self, qapp, qa_window, sample_tree):
        """Clicking ``Polygon::area`` puts the editor cursor on its definition line."""
        editor, outline = _open_with_outline(
            qapp, qa_window, sample_tree, "shapes.cpp", CPP_SOURCE
        )
        root = outline.outline_tree.topLevelItem(0)
        method = root.child(1).child(2)
        assert method.text(0) == "Polygon::area"
        outline.outline_tree.itemClicked.emit(method, 0)
        pump(qapp, 50)
        assert editor.getCursorPosition()[0] == CPP_SOURCE.splitlines().index(
            "double Polygon::area() const {"
        )

    def test_edits_refresh_the_outline(self, qapp, qa_window, sample_tree):
        """Adding a function shows it after the debounce; mid-edit text keeps the outline."""
        editor, outline = _open_with_outline(
            qapp, qa_window, sample_tree, "shapes.cpp", CPP_SOURCE
        )
        editor.append("\nint added_later() { return 1; }\n")

        def top_names():
            root = outline.outline_tree.topLevelItem(0)
            return [root.child(i).text(0) for i in range(root.childCount())] if root else []

        assert pump_until(qapp, lambda: "added_later" in top_names(), 4000)
        editor.append("\nvoid half_typed() {\n")
        pump(qapp, 800)
        assert "added_later" in top_names(), "a mid-edit file blanked the outline"
