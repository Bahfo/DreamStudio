"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Regression tests for the File Outline toolbar: alphabetical sorting and the exclusive
classes / methods / variables filters.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.regression]


def _outline():
    """Build a small outline with nested classes, methods, functions and variables.

    Returns:
        An ``OutlineResult`` describing a fake ``sample.py``.
    """
    from editor.utils.file_properties.outline import OutlineNode, OutlineResult, SymbolKind

    zeta = OutlineNode(
        "Zeta",
        SymbolKind.CLASS,
        line_start=0,
        children=[
            OutlineNode("run", SymbolKind.METHOD, line_start=1),
            OutlineNode("count", SymbolKind.VARIABLE, line_start=2),
            OutlineNode("Inner", SymbolKind.CLASS, line_start=3,
                        children=[OutlineNode("build", SymbolKind.METHOD, line_start=4)]),
            OutlineNode("apply", SymbolKind.METHOD, line_start=5),
        ],
    )
    root = OutlineNode(
        "sample.py",
        SymbolKind.FILE,
        children=[
            zeta,
            OutlineNode("MAX_SIZE", SymbolKind.CONSTANT, line_start=7),
            OutlineNode("helper", SymbolKind.FUNCTION, line_start=8),
            OutlineNode("Alpha", SymbolKind.CLASS, line_start=10),
            OutlineNode("os", SymbolKind.IMPORT, line_start=12),
        ],
    )
    return OutlineResult(root=root)


@pytest.fixture
def panel(qapp):
    """Return a ``TreeOutline`` showing the sample outline."""
    from editor.utils.file_properties.tree_outline import TreeOutline

    widget = TreeOutline()
    widget.update_outline(_outline())
    yield widget
    widget.deleteLater()


def _names(item) -> list[str]:
    """Return the texts of *item*'s direct children."""
    return [item.child(i).text(0) for i in range(item.childCount())]


def _root(panel):
    """Return the file node of the outline tree."""
    return panel.outline_tree.topLevelItem(0)


class TestDefaultView:
    """Without toggles the outline keeps its source order and nesting."""

    def test_buttons_are_checkable_toggles(self, panel) -> None:
        """Every toolbar button is a toggle that starts unchecked."""
        for button in (panel.sort_btn, panel.show_class_btn, panel.show_methods_btn, panel.show_var_btn):
            assert button.isCheckable()
            assert not button.isChecked()

    def test_source_order_is_kept(self, panel) -> None:
        """Top-level and nested symbols appear in source order."""
        assert _names(_root(panel)) == ["Zeta", "MAX_SIZE", "helper", "Alpha", "os"]
        assert _names(_root(panel).child(0)) == ["run", "count", "Inner", "apply"]


class TestSortAlphabetically:
    """The sort toggle orders every level by name, case-insensitively."""

    def test_sort_orders_every_level(self, panel) -> None:
        """Both the top level and class members are sorted."""
        panel.sort_btn.click()

        assert _names(_root(panel)) == ["Alpha", "helper", "MAX_SIZE", "os", "Zeta"]
        zeta = _root(panel).child(4)
        assert _names(zeta) == ["apply", "count", "Inner", "run"]

    def test_unsorting_restores_source_order(self, panel) -> None:
        """Toggling sort off returns to source order."""
        panel.sort_btn.click()
        panel.sort_btn.click()

        assert _names(_root(panel)) == ["Zeta", "MAX_SIZE", "helper", "Alpha", "os"]

    def test_sort_survives_outline_refresh(self, panel) -> None:
        """A new outline from the parser is rendered sorted too."""
        panel.sort_btn.click()
        panel.update_outline(_outline())

        assert _names(_root(panel)) == ["Alpha", "helper", "MAX_SIZE", "os", "Zeta"]


class TestKindFilters:
    """Each kind toggle shows only that kind of symbol, at any nesting depth."""

    def test_classes_only(self, panel) -> None:
        """Only classes, including nested ones, are shown."""
        panel.show_class_btn.click()

        assert _names(_root(panel)) == ["Zeta", "Inner", "Alpha"]
        assert all(_root(panel).child(i).childCount() == 0 for i in range(3))

    def test_methods_only(self, panel) -> None:
        """Methods and functions are shown without their enclosing classes."""
        panel.show_methods_btn.click()

        assert _names(_root(panel)) == ["run", "build", "apply", "helper"]
        assert "in Zeta.Inner" in _root(panel).child(1).toolTip(0)

    def test_variables_only(self, panel) -> None:
        """Variables and constants are shown."""
        panel.show_var_btn.click()

        assert _names(_root(panel)) == ["count", "MAX_SIZE"]

    def test_filters_are_exclusive(self, panel) -> None:
        """Selecting another kind unchecks the previous one."""
        panel.show_class_btn.click()
        panel.show_var_btn.click()

        assert not panel.show_class_btn.isChecked()
        assert panel.show_var_btn.isChecked()
        assert _names(_root(panel)) == ["count", "MAX_SIZE"]

    def test_unchecking_filter_restores_full_tree(self, panel) -> None:
        """Clicking the active kind again shows every symbol."""
        panel.show_methods_btn.click()
        panel.show_methods_btn.click()

        assert _names(_root(panel)) == ["Zeta", "MAX_SIZE", "helper", "Alpha", "os"]

    def test_filter_combines_with_sort(self, panel) -> None:
        """A kind filter is sorted when sorting is on."""
        panel.sort_btn.click()
        panel.show_methods_btn.click()

        assert _names(_root(panel)) == ["apply", "build", "helper", "run"]

    def test_filtered_item_navigates_to_its_line(self, panel) -> None:
        """Clicking a filtered symbol still emits its source line."""
        emitted: list[int] = []
        panel.symbol_clicked.connect(emitted.append)
        panel.show_methods_btn.click()

        panel._on_item_clicked(_root(panel).child(1), 0)

        assert emitted == [4]

    def test_text_filter_is_reapplied(self, panel) -> None:
        """The search box keeps filtering after the view is rebuilt."""
        panel.filter_input.setText("ap")
        panel.show_methods_btn.click()

        root = _root(panel)
        visible = [root.child(i).text(0) for i in range(root.childCount()) if not root.child(i).isHidden()]
        assert visible == ["apply"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
