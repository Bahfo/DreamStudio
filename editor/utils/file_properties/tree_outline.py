"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
File Outline panel for DreamStudio.
"""

from editor import *
from editor.utils.resource_path import resource_path
from editor.utils.panel_shell import PanelShell
from editor.utils.file_properties.outline import (
    OutlineNode,
    OutlineResult,
    SymbolKind,
)

_ASSETS_DIR = Path(resource_path("assets/editor"))
_MENU_ICONS_DIR = Path(resource_path("assets/menus"))

_KIND_FILTERS: dict[str, frozenset[SymbolKind]] = {
    "classes": frozenset({SymbolKind.CLASS}),
    "methods": frozenset({SymbolKind.METHOD, SymbolKind.FUNCTION}),
    "variables": frozenset({SymbolKind.VARIABLE, SymbolKind.CONSTANT}),
}

_TOOL_BUTTON_QSS = """
QPushButton { background-color: transparent; border: none; border-radius: 3px; }
QPushButton:hover { background-color: rgba(128, 128, 128, 0.25); }
QPushButton:checked { background-color: rgba(128, 128, 128, 0.45); }
"""


class _OutlineTreeWidget(QTreeWidget):
    """QTreeWidget that clears selection when clicked on empty space."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("border: none;")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        item = self.itemAt(event.pos())
        if item is None:
            self.clearSelection()
            self.setCurrentItem(None)
        super().mousePressEvent(event)


class TreeOutline(PanelShell):
    """Sidebar panel that renders the file outline tree."""

    TITLE_TEXT = "File Outline"

    symbol_clicked = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        self._init_icons()
        super().__init__(parent)

    def _init_icons(self) -> None:
        self._icons: dict[SymbolKind, QIcon] = {
            SymbolKind.FILE: self._load_icon("path.png"),
            SymbolKind.CLASS: self._load_icon("class.png"),
            SymbolKind.FUNCTION: self._load_icon("function.png"),
            SymbolKind.METHOD: self._load_icon("function.png"),
            SymbolKind.VARIABLE: self._load_icon("variable.png"),
            SymbolKind.CONSTANT: self._load_icon("variable.png"),
            SymbolKind.DECORATOR: self._load_icon("snippet.png"),
            SymbolKind.PROPERTY: self._load_icon("property.png"),
            SymbolKind.IMPORT: self._load_icon("module.png"),
            SymbolKind.MODULE: self._load_icon("module.png"),
            SymbolKind.NAMESPACE: self._load_icon("module.png"),
            SymbolKind.ENUM: self._load_icon("enum.png"),
            SymbolKind.ENUM_MEMBER: self._load_icon("enum.png"),
            SymbolKind.TYPE_ALIAS: self._load_icon("class.png"),
            SymbolKind.MACRO: self._load_icon("keyword.png"),
        }

    def _load_icon(self, filename: str) -> QIcon:
        path = _ASSETS_DIR / filename
        if path.exists():
            return QIcon(str(path))
        return QIcon()

    def _build_body(self) -> None:
        self._frame_layout.setContentsMargins(5, 5, 5, 5)

        self.filter_input = QLineEdit()
        self.filter_input.setFrame(False)
        self.filter_input.setPlaceholderText("Filter symbols...")
        self.filter_input.textChanged.connect(self._filter_tree)
        self._frame_layout.addWidget(self.filter_input)
        self.filter_input.setStyleSheet("""
          background-color: transparent;
          border: none;
          border-radius: 0px;
          border-bottom: 1px solid #888888;
        """)

        self.toolbox = QHBoxLayout()
        self.toolbox.setContentsMargins(0, 0, 0, 0)

        self.sort_btn = self._make_tool_button("sort.png", "Sort Alphabetically")
        self.sort_btn.toggled.connect(self._on_sort_toggled)

        self.show_class_btn = self._make_tool_button("class.png", "Show Classes Only")
        self.show_methods_btn = self._make_tool_button("method.png", "Show Methods Only")
        self.show_var_btn = self._make_tool_button("variable.png", "Show Variables Only")
        self._kind_buttons: dict[str, QPushButton] = {
            "classes": self.show_class_btn,
            "methods": self.show_methods_btn,
            "variables": self.show_var_btn,
        }
        for key, button in self._kind_buttons.items():
            button.toggled.connect(lambda checked, k=key: self._on_kind_toggled(k, checked))

        self.toolbox.addWidget(self.sort_btn)
        self.toolbox.setSpacing(3)
        self.toolbox.addWidget(self.show_class_btn)
        self.toolbox.addWidget(self.show_methods_btn)
        self.toolbox.addWidget(self.show_var_btn)
        self.toolbox.addStretch()

        self._frame_layout.addLayout(self.toolbox)

        self.outline_tree = _OutlineTreeWidget()
        self.outline_tree.setFrameShape(QFrame.Shape.NoFrame)
        self.outline_tree.setHeaderHidden(True)
        self.outline_tree.setAnimated(True)
        self.outline_tree.setIndentation(14)
        self.outline_tree.setRootIsDecorated(True)
        self.outline_tree.itemClicked.connect(self._on_item_clicked)
        self.outline_tree.itemDoubleClicked.connect(self._on_item_clicked)
        self._frame_layout.addWidget(self.outline_tree, stretch=1)

        self._current_result: Optional[OutlineResult] = None
        self._sort_alphabetically = False
        self._kind_filter: Optional[str] = None

    def _make_tool_button(self, icon_name: str, tooltip: str) -> QPushButton:
        """Create a checkable outline toolbar button.

        Args:
            icon_name: File name of the icon inside ``assets/menus``.
            tooltip: Tooltip describing the toggle.

        Returns:
            The configured button.
        """
        button = QPushButton("")
        button.setToolTip(tooltip)
        button.setIcon(QIcon(str(_MENU_ICONS_DIR / icon_name)))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(22, 22)
        button.setCheckable(True)
        button.setStyleSheet(_TOOL_BUTTON_QSS)
        return button

    def _on_sort_toggled(self, checked: bool) -> None:
        """Switch between alphabetical and source order and redraw the outline."""
        self._sort_alphabetically = checked
        self._render()

    def _on_kind_toggled(self, key: str, checked: bool) -> None:
        """Apply the exclusive kind filter *key*, or clear it when its button is unchecked."""
        if checked:
            self._kind_filter = key
            for other_key, button in self._kind_buttons.items():
                if other_key != key and button.isChecked():
                    button.blockSignals(True)
                    button.setChecked(False)
                    button.blockSignals(False)
        elif self._kind_filter == key:
            self._kind_filter = None
        self._render()

    def update_outline(self, result: Optional[OutlineResult]) -> None:
        """Populate the tree from an ``OutlineResult``.

        While the same file is mid-edit and cannot be parsed, the last good outline stays
        visible instead of the panel going blank on every syntax error.
        """
        previous = getattr(self, "_current_result", None)
        if (
            result is not None
            and getattr(result, "parse_failed", False)
            and previous is not None
            and previous.root.name == result.root.name
            and previous.root.children
        ):
            return
        self._current_result = result
        self._render()

    def _render(self) -> None:
        """Rebuild the tree from the current outline, honouring sort, kind and text filters."""
        result = getattr(self, "_current_result", None)
        tree = self.outline_tree
        animated = tree.isAnimated()
        tree.setAnimated(False)
        try:
            tree.clear()

            if result is None:
                return

            root_item = QTreeWidgetItem(tree)
            root_name = Path(result.root.name or "Outline").stem
            root_item.setText(0, root_name)
            root_item.setIcon(0, self._icons.get(SymbolKind.FILE, QIcon()))
            root_item.setData(0, Qt.ItemDataRole.UserRole + 1, SymbolKind.FILE.value)
            root_item.setToolTip(0, SymbolKind.FILE.value)
            root_item.setExpanded(True)

            kinds = _KIND_FILTERS.get(self._kind_filter) if self._kind_filter else None
            if kinds is None:
                for child in self._ordered(result.root.children):
                    self._add_node(root_item, child)
            else:
                matches = self._collect_kind(result.root.children, kinds, "")
                if self._sort_alphabetically:
                    matches.sort(key=lambda pair: pair[0].name.casefold())
                for node, container in matches:
                    self._add_leaf(root_item, node, container)

            tree.expandToDepth(1)
        finally:
            tree.setAnimated(animated)

        query = self.filter_input.text()
        if query:
            self._filter_tree(query)

    def _ordered(self, nodes: list[OutlineNode]) -> list[OutlineNode]:
        """Return *nodes* in alphabetical order when sorting is on, else in source order."""
        if not self._sort_alphabetically:
            return list(nodes)
        return sorted(nodes, key=lambda node: node.name.casefold())

    @classmethod
    def _collect_kind(
        cls, nodes: list[OutlineNode], kinds: frozenset[SymbolKind], container: str
    ) -> list[tuple[OutlineNode, str]]:
        """Collect every node of *kinds* at any depth, in source order, with its container path.

        Args:
            nodes: Nodes to search.
            kinds: Symbol kinds to keep.
            container: Dotted path of the enclosing symbols.

        Returns:
            ``(node, container)`` pairs for every matching node.
        """
        found: list[tuple[OutlineNode, str]] = []
        for node in nodes:
            if node.kind in kinds:
                found.append((node, container))
            inner = f"{container}.{node.name}" if container else node.name
            found.extend(cls._collect_kind(node.children, kinds, inner))
        return found

    def _add_leaf(self, parent_item: QTreeWidgetItem, node: OutlineNode, container: str) -> None:
        """Add *node* without its children, as used by the kind-filtered flat view."""
        item = QTreeWidgetItem(parent_item)
        item.setText(0, node.name)
        item.setIcon(0, self._icons.get(node.kind, QIcon()))
        item.setData(0, Qt.ItemDataRole.UserRole, node.line_start)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, node.kind.value)
        location = f" \u2022 in {container}" if container else ""
        item.setToolTip(0, f"Line {node.line_start + 1} \u2022 {node.kind.value}{location}")

    def clear_outline(self) -> None:
        """Clear the outline tree."""
        self._current_result = None
        self.outline_tree.clear()

    def _add_node(self, parent_item: QTreeWidgetItem, node: OutlineNode) -> None:
        """Recursively add an ``OutlineNode`` to the tree."""
        item = QTreeWidgetItem(parent_item)

        item.setText(0, node.name)
        item.setIcon(0, self._icons.get(node.kind, QIcon()))
        item.setData(0, Qt.ItemDataRole.UserRole, node.line_start)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, node.kind.value)
        item.setToolTip(0, f"Line {node.line_start + 1} \u2022 {node.kind.value}")

        for child in self._ordered(node.children):
            self._add_node(item, child)

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        """Emit the line number when a symbol is clicked."""
        line = item.data(0, Qt.ItemDataRole.UserRole)
        if line is not None:
            self.symbol_clicked.emit(int(line))

    def _filter_tree(self, text: str) -> None:
        """Show/hide items based on the filter text."""
        query = text.lower()

        def _filter(item: QTreeWidgetItem) -> bool:
            match = query in item.text(0).lower()
            child_match = False
            for i in range(item.childCount()):
                if _filter(item.child(i)):
                    child_match = True
            visible = match or child_match
            item.setHidden(not visible)
            return visible

        for i in range(self.outline_tree.topLevelItemCount()):
            _filter(self.outline_tree.topLevelItem(i))
