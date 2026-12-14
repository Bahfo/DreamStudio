"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Editor painting of the Problems panel: squiggles, hover labels and per-group underlining.
"""

from editor import *

from editor.analysis.diagnostic_store import path_key
from editor.analysis.types import ProblemSeverity
from editor.debugger.problems.classify import _group_of, _hover_text, severity_color
from editor.debugger.problems.constants import DIAGNOSTICS_OWNER, DIAGNOSTICS_OWNER_ATTR, SEVERITY_GROUPS


class ProblemsPaintingMixin:
    """
    Editor painting for ``ProblemsWidget``: paints the stored diagnostics into open editors and
    controls which severity groups are underlined.
    """

    def underlined_groups(self) -> frozenset:
        """Return the severity groups currently underlined in editors."""
        return frozenset(self._underlined_groups)

    def is_group_underlined(self, group: str) -> bool:
        """Return ``True`` when *group* is underlined in editors."""
        return self._group_name(group) in self._underlined_groups

    def set_underlined_groups(self, groups: Iterable[str]) -> None:
        """Underline only *groups* in editors and repaint the open ones."""
        wanted = {self._group_name(group) for group in groups or ()}
        self._underlined_groups = wanted & set(SEVERITY_GROUPS)
        self._repaint_open_editors()

    def set_group_underlined(self, group: str, underlined: bool) -> None:
        """Turn editor underlining on or off for *group*."""
        name = self._group_name(group)
        if not name:
            return
        groups = set(self._underlined_groups)
        if underlined:
            groups.add(name)
        else:
            groups.discard(name)
        self.set_underlined_groups(groups)

    def underline_all_groups(self) -> None:
        """Underline every severity group in the code editor."""
        self.set_underlined_groups(SEVERITY_GROUPS)

    def reset_display_options(self) -> None:
        """Restore the defaults:"""
        self._underlined_groups = set(SEVERITY_GROUPS)
        self._repaint_open_editors()
        self.clear_filters()

    def _is_underlined(self, severity: ProblemSeverity) -> bool:
        """Return ``True`` when *severity* should be squiggled in editors."""
        return _group_of(severity) in self._underlined_groups

    def problems_for(self, path: str) -> list:
        """Return the visible diagnostics for *path*."""
        if not path:
            return []
        return self._store.problems_for(path)

    def _repaint_open_editors(self) -> None:
        """Paint cached diagnostics into every open editor by file path."""
        try:
            tabs = getattr(self, "_tracked_tabs", None)
            if tabs is None:
                return
            by_path: Dict[str, list] = {}
            for prob in self._problems:
                by_path.setdefault(prob.file_path, []).append(prob)
            count = tabs.count()
        except Exception:
            return
        for index in range(count):
            try:
                editor = self._unwrap_editor(tabs.widget(index))
            except Exception:
                continue
            if editor is None:
                continue
            path = getattr(editor, "current_file_path", "") or ""
            self._paint_editor(editor, by_path.get(path, []))

    def _repaint_paths(self, by_path: Dict[str, list]) -> None:
        """Repaint only the open editors whose path is in *by_path*."""
        painted: List[int] = []
        try:
            tabs = getattr(self, "_tracked_tabs", None)
            count = tabs.count() if tabs is not None else 0
        except Exception:
            count = 0
        for index in range(count):
            try:
                editor = self._unwrap_editor(tabs.widget(index))
                if editor is None:
                    continue
                path = path_key(getattr(editor, "current_file_path", "") or "")
                if path in by_path:
                    if self._awaiting_live_result(path):
                        continue
                    painted.append(id(editor))
                    self._paint_editor(editor, by_path[path])
            except Exception:
                continue
        live = getattr(self, "_live_editor", None)
        if live is not None and id(live) not in painted:
            try:
                path = path_key(getattr(live, "current_file_path", "") or "")
                if path in by_path and not self._awaiting_live_result(path):
                    self._paint_editor(live, by_path[path])
            except Exception:
                pass

    @staticmethod
    def _claim_editor(editor) -> None:
        """Mark *editor* as painted by this panel (single squiggle owner)."""
        try:
            setattr(editor, DIAGNOSTICS_OWNER_ATTR, DIAGNOSTICS_OWNER)
        except Exception:
            pass

    def _paint_editor(self, editor, problems: list) -> None:
        """Paint squiggle indicators for *problems* into *editor*."""
        try:
            self._claim_editor(editor)
            setter = getattr(editor, "set_diagnostic_ranges", None)
            if setter is None:
                setter = getattr(editor, "set_diagnostics", None)
            clearer = getattr(editor, "clear_diagnostics", None)
            if setter is None or clearer is None:
                return
            from editor.analysis.providers import is_deemphasized

            ranges = []
            muted = []
            underlined = self.underlined_groups()
            for problem in problems or []:
                start_line, start_col, end_line, end_col = problem.range_0based
                if is_deemphasized(problem):
                    muted.append((start_line, start_col, end_line, end_col))
                    continue
                if _group_of(problem.severity) not in underlined:
                    continue
                ranges.append(
                    (
                        start_line,
                        start_col,
                        end_line,
                        end_col,
                        severity_color(problem.severity),
                        problem.severity,
                    )
                )
            setter(ranges)
            muter = getattr(editor, "set_deemphasized_ranges", None)
            if muter is not None:
                muter(muted)
            labeller = getattr(editor, "set_diagnostic_labels", None)
            if labeller is not None:
                labels = []
                for problem in problems or []:
                    start_line, start_col, end_line, end_col = problem.range_0based
                    labels.append(
                        {
                            "start_line": start_line,
                            "start_col": start_col,
                            "end_line": end_line,
                            "end_col": end_col,
                            "text": _hover_text(problem),
                            "message": problem.message or "",
                            "severity": getattr(problem.severity, "value", problem.severity),
                            "code": problem.code or "",
                            "source": problem.source or "",
                        }
                    )
                labeller(labels)
        except Exception:
            pass
