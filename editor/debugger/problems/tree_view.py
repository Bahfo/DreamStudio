"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tree presentation of the Problems panel: file groups, problem rows, summary label and row activation.
"""

from editor import *

from editor.analysis.types import Problem, ProblemSeverity
from editor.debugger.problems.classify import _count_severities, icon_asset_for
from editor.debugger.problems.constants import _EMPTY_DETAIL
from editor.debugger.problems.tree_widget import ROLE_SECONDARY
from editor.utils.explorer.icons import DreamStudioIconProvider

_ICON_PROVIDER: Optional[DreamStudioIconProvider] = None


class ProblemsTreeMixin:
    """
    Tree presentation for ``ProblemsWidget``: groups diagnostics by file, builds rows with
    their icons, refreshes single groups incrementally and updates the summary label.
    """

    def _populate_table(self, result: dict) -> None:
        """Legacy dict-based population (kept for existing tests)."""
        problems: List[Problem] = []
        for err in result.get("errors", []):
            data = dict(err)
            data.setdefault("severity", ProblemSeverity.ERROR.value)
            try:
                problems.append(Problem.from_dict(data))
            except Exception:
                continue
        for warn in result.get("warnings", []):
            data = dict(warn)
            data.setdefault("severity", ProblemSeverity.WARNING.value)
            try:
                problems.append(Problem.from_dict(data))
            except Exception:
                continue
        self.set_problems(problems)

    def _rebuild(self) -> None:
        """Group problems by file and repopulate the tree."""
        self._tree.clear()
        self._group_items = {}
        visible = self._visible_problems()
        if not visible:
            self._update_summary()
            try:
                skipped = getattr(self, "_skipped_files", 0) or 0
                provider_issues = list(getattr(self, "_provider_errors", []) or [])
                if provider_issues:
                    self._empty_label.setText(
                        "No problems, but some providers failed to run."
                    )
                    self._show_provider_status()
                elif skipped and not self._problems:
                    self._empty_label.setText(
                        f"No problems. Skipped {skipped} file(s)."
                    )
                elif not self._problems:
                    self._empty_label.setText("No problems have been detected.")
                else:
                    self._empty_label.setText("No problems match the current filters.")
                    total = len(self._problems)
                    self._empty_detail.setText(
                        f"Clear the filters to see all {total} "
                        f"diagnostic{'s' if total != 1 else ''}."
                    )
                if not self._problems or provider_issues:
                    self._empty_detail.setText(_EMPTY_DETAIL)
            except Exception:
                pass
            self._stack.setCurrentIndex(1)
            return

        self._stack.setCurrentIndex(0)
        grouped: Dict[str, List[Problem]] = {}
        for prob in visible:
            key = prob.file_path or "<unknown>"
            grouped.setdefault(key, []).append(prob)

        for file_path in sorted(grouped.keys(), key=lambda p: p.lower()):
            items = grouped[file_path]
            items.sort(key=lambda p: (p.line, p.column, p.severity.value))
            self._add_file_group(file_path, items)

        self._tree.expandAll()
        self._update_summary()

    def _group_key(self, index: int) -> str:
        """Return the lowercased file path of the top-level row at *index*."""
        try:
            item = self._tree.topLevelItem(index)
            data = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else ""
            return str(data or "").lower()
        except Exception:
            return ""

    def _remove_file_group(self, file_path: str) -> None:
        """Remove one file group from the tree without touching the rest."""
        header = self._group_items.pop(file_path, None)
        if header is None:
            return
        try:
            row = self._tree.indexOfTopLevelItem(header)
            if row >= 0:
                self._tree.takeTopLevelItem(row)
        except Exception:
            pass

    def _refresh_file_group(self, path: str) -> None:
        """Rebuild only the file group for *path*, preserving UI state."""
        items = [
            prob
            for prob in self._store.problems_for(path)
            if self._passes_filters(prob)
        ]
        old = self._group_items.get(path)
        expanded = True
        if old is not None:
            try:
                expanded = old.isExpanded()
            except Exception:
                pass
            self._remove_file_group(path)
        if not items:
            return
        items.sort(key=lambda prob: (prob.line, prob.column, prob.severity.value))
        header = self._build_file_group(path, items)
        try:
            header.setExpanded(bool(expanded))
        except Exception:
            pass
        key = (path or "").lower()
        lo, hi = 0, self._tree.topLevelItemCount()
        while lo < hi:
            mid = (lo + hi) // 2
            if self._group_key(mid) < key:
                lo = mid + 1
            else:
                hi = mid
        self._tree.insertTopLevelItem(lo, header)
        self._group_items[path] = header

    def _add_file_group(self, file_path: str, problems: List[Problem]) -> None:
        """Create a collapsible file header with *problems* as children."""
        header = self._build_file_group(file_path, problems)
        self._tree.addTopLevelItem(header)
        self._group_items[file_path] = header

    def _file_icon_for(self, file_path: str) -> QIcon:
        """Return the explorer file-type icon of *file_path* (Python, C/C++ header, ...).

        Icons are resolved through the explorer's ``DreamStudioIconProvider`` and cached per file
        name, so ``.py``, ``.h``, ``.hpp``, ``CMakeLists.txt`` and friends match the solution
        explorer.

        Args:
            file_path: Path of the file a diagnostic group belongs to.

        Returns:
            The file-type icon, or a null icon when none can be resolved.
        """
        global _ICON_PROVIDER
        key = os.path.basename(file_path or "").lower()
        if not key:
            return QIcon()
        icon = self._file_icons.get(key)
        if icon is None:
            try:
                if _ICON_PROVIDER is None:
                    _ICON_PROVIDER = DreamStudioIconProvider()
                icon = _ICON_PROVIDER.icon(QFileInfo(file_path))
            except Exception:
                icon = QIcon()
            self._file_icons[key] = icon
        return icon

    def _build_file_group(
        self, file_path: str, problems: List[Problem]
    ) -> QTreeWidgetItem:
        """Build (without attaching) a file header with *problems* as children."""
        errors = sum(1 for p in problems if p.severity == ProblemSeverity.ERROR)
        warnings = sum(1 for p in problems if p.severity == ProblemSeverity.WARNING)
        checks = sum(1 for p in problems if p.severity == ProblemSeverity.CHECK)
        typos = sum(1 for p in problems if p.severity == ProblemSeverity.TYPO)

        basename = os.path.basename(file_path) or file_path
        header = QTreeWidgetItem()
        header.setExpanded(True)
        header.setData(0, Qt.ItemDataRole.UserRole, file_path)
        file_icon = self._file_icon_for(file_path)
        if not file_icon.isNull():
            header.setIcon(0, file_icon)

        header.setText(0, basename)
        count_parts: List[str] = []
        if errors:
            count_parts.append(f"{errors} error{'s' if errors != 1 else ''}")
        if warnings:
            count_parts.append(f"{warnings} warning{'s' if warnings != 1 else ''}")
        if checks:
            count_parts.append(f"{checks} check{'s' if checks != 1 else ''}")
        if typos:
            count_parts.append(f"{typos} typo{'s' if typos != 1 else ''}")
        if not count_parts:
            count_parts.append(f"{len(problems)}")
        header.setText(1, "  \u00b7  ".join(count_parts))
        header.setData(0, ROLE_SECONDARY, self._folder_hint(file_path))
        font = header.font(0)
        font.setBold(True)
        header.setFont(0, font)
        muted = QBrush(self._tree.get_secondary_color())
        header.setForeground(1, muted)
        header.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.setData(0, Qt.ItemDataRole.UserRole + 1, "file-header")

        for prob in problems:
            child = QTreeWidgetItem(header)
            icon = self._icon_for(prob)
            if icon and not icon.isNull():
                child.setIcon(0, icon)
            label = prob.message
            if prob.code:
                label = f"[{prob.code}] {label}"
            child.setText(0, label)
            loc = f"{prob.line}:{prob.column}" if prob.column else f"{prob.line}"
            child.setText(1, loc)
            child.setForeground(1, muted)
            child.setTextAlignment(
                1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            child.setData(0, Qt.ItemDataRole.UserRole, prob)
            child.setData(0, Qt.ItemDataRole.UserRole + 1, "problem-row")
        return header

    def _update_summary(self) -> None:
        """Refresh the header summary label and publish counts."""
        errors, warnings, checks = self.problem_counts()
        self._sync_language_buttons()
        if not self._problems:
            self._summary_label.setText(self._filter_hint("No problems"))
            self.countsChanged.emit(0, 0, 0)
            return
        scoped = (
            self._visible_problems() if self.has_active_filters() else self._problems
        )
        shown_errors, shown_warnings, shown_checks, typos = _count_severities(scoped)
        parts: List[str] = []
        if shown_errors:
            parts.append(f"{shown_errors} Error{'s' if shown_errors != 1 else ''}")
        if shown_warnings:
            parts.append(
                f"{shown_warnings} Warning{'s' if shown_warnings != 1 else ''}"
            )
        if shown_checks:
            parts.append(f"{shown_checks} Check{'s' if shown_checks != 1 else ''}")
        if typos:
            parts.append(f"{typos} Typo{'s' if typos != 1 else ''}")
        if not parts:
            parts.append(f"{len(scoped)} Problems")
        total = len(scoped)
        files = len({p.file_path for p in scoped})
        self._summary_label.setText(
            self._filter_hint(
                f"{'  •  '.join(parts)}  —  {total} in "
                f"{files} file{'s' if files != 1 else ''}"
            )
        )
        self.countsChanged.emit(errors, warnings, checks)

    def _icon_for(self, problem: Problem) -> QIcon:
        """Return the icon representing *problem*'s type.

        The severity decides the icon family; a category icon may only refine
        it when the category belongs to the very same severity. An error is
        therefore never painted with the spelling or the information icon.

        Args:
            problem: Diagnostic to classify.

        Returns:
            The icon that represents the diagnostic.
        """
        asset = icon_asset_for(problem)
        icon = self._asset_icons.get(asset)
        if icon is not None and not icon.isNull():
            return icon
        return self._icons.get(ProblemSeverity.ERROR) or QIcon()

    def _folder_hint(self, file_path: str) -> str:
        """Return the folder of *file_path*, relative to the scanned workspace when inside it.

        Args:
            file_path: Path of a diagnosed file.

        Returns:
            The folder shown after the file name (empty for the workspace root itself).
        """
        folder = os.path.dirname(file_path or "")
        root = getattr(self, "_scan_root", "") or ""
        if root and folder:
            try:
                relative = os.path.relpath(folder, root)
            except ValueError:
                relative = folder
            if not relative.startswith(".."):
                return "" if relative == "." else relative
        return folder

    def _show_details_for(self, item: Optional[QTreeWidgetItem]) -> None:
        """Show the diagnostic (or the file's diagnostics) under *item* in the message pane.

        Args:
            item: The selected tree row, or ``None``.
        """
        details = getattr(self, "_details", None)
        if details is None or item is None:
            return
        prob = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(prob, Problem):
            details.show_problem(prob)
            return
        problems = [
            item.child(i).data(0, Qt.ItemDataRole.UserRole) for i in range(item.childCount())
        ]
        problems = [p for p in problems if isinstance(p, Problem)]
        if isinstance(prob, str) and problems:
            details.show_file(prob, problems)

    def _on_current_item_changed(
        self, current: Optional[QTreeWidgetItem], _previous: Optional[QTreeWidgetItem]
    ) -> None:
        """Follow keyboard navigation in the message pane."""
        self._show_details_for(current)

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        """Show the clicked row in the message pane and open a diagnostic's location."""
        self._show_details_for(item)
        prob = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(prob, Problem):
            self.problemClicked.emit(prob)
            self.problemActivated.emit(prob)

    def _on_item_activated(self, item: QTreeWidgetItem, column: int) -> None:
        """Handle double-click / activation on a diagnostic row."""
        prob = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(prob, Problem):
            self.problemActivated.emit(prob)
            self.problemClicked.emit(prob)
