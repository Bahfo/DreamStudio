"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Filters of the Problems panel: severity groups, language and name filters and their header controls.
"""

from editor import *

from editor.analysis.types import Problem, ProblemSeverity
from editor.debugger.problems.classify import _group_of, _groups_of_severities, language_of, language_title
from editor.debugger.problems.constants import (
    ALL_LANGUAGES,
    LANGUAGE_FILTER_BUTTONS,
    OTHER_LANGUAGE,
    SEVERITY_FILTER_ALL,
    SEVERITY_GROUPS,
    _GROUP_TITLES,
    _HINT_SEPARATOR,
)


class ProblemsFiltersMixin:
    """
    Filtering for ``ProblemsWidget``: severity groups, language and name filters, and keeping
    the header filter buttons in sync with them.
    """

    def _visible_problems(self) -> List[Problem]:
        """Return the problems that pass the severity, language and name filters."""
        return [p for p in self._problems if self._passes_filters(p)]

    def _passes_filters(self, problem: Problem) -> bool:
        """Return ``True`` when *problem* passes every active filter.

        Args:
            problem: The diagnostic to test.

        Returns:
            Whether the problem is listed in the tree.
        """
        if _group_of(problem.severity) not in self._enabled_groups:
            return False
        if (
            self._language_filter
            and language_of(problem.file_path) != self._language_filter
        ):
            return False
        query = self._name_filter
        if query:
            haystacks = (
                os.path.basename(problem.file_path or ""),
                problem.message or "",
                problem.code or "",
            )
            if not any(query in text.lower() for text in haystacks):
                return False
        return True

    def has_active_filters(self) -> bool:
        """Return ``True`` when any severity, language or name filter hides diagnostics."""
        return bool(
            self._enabled_groups != set(SEVERITY_GROUPS)
            or self._language_filter
            or self._name_filter
        )

    def language_filter(self) -> str:
        """Return the language id the tree is narrowed to (``ALL_LANGUAGES`` for none)."""
        return self._language_filter

    def set_language_filter(self, language: str) -> None:
        """Show only diagnostics of files in *language*.

        Args:
            language: A language id, ``OTHER_LANGUAGE`` for unrecognised files, or
                ``ALL_LANGUAGES`` to clear the filter.
        """
        language = str(language or ALL_LANGUAGES)
        if language == self._language_filter:
            return
        self._language_filter = language
        self._rebuild()

    def available_languages(self) -> List[tuple]:
        """Return ``(language_id, title, count)`` for every language with diagnostics.

        Returns:
            Languages sorted by title; unrecognised files are grouped under ``OTHER_LANGUAGE``.
        """
        counts: Dict[str, int] = {}
        for problem in self._problems:
            language = language_of(problem.file_path)
            counts[language] = counts.get(language, 0) + 1
        rows = [(lang, language_title(lang), count) for lang, count in counts.items()]
        rows.sort(key=lambda row: (row[0] == OTHER_LANGUAGE, row[1].lower()))
        return rows

    def name_filter(self) -> str:
        """Return the active name filter text (lowercased)."""
        return self._name_filter

    def set_name_filter(self, text: str) -> None:
        """Show only diagnostics whose file name, message or code contains *text*.

        Args:
            text: Case-insensitive filter text; empty clears the filter.
        """
        query = str(text or "").strip().lower()
        edit = getattr(self, "_name_filter_edit", None)
        if edit is not None and edit.text().strip().lower() != query:
            edit.blockSignals(True)
            edit.setText(str(text or "").strip())
            edit.blockSignals(False)
        if query == self._name_filter:
            return
        self._name_filter = query
        self._rebuild()

    def clear_filters(self) -> None:
        """Remove the severity, language and name filters."""
        self._language_filter = ALL_LANGUAGES
        self._name_filter = ""
        edit = getattr(self, "_name_filter_edit", None)
        if edit is not None:
            edit.blockSignals(True)
            edit.clear()
            edit.blockSignals(False)
        self.show_all_groups()

    def enabled_groups(self) -> frozenset:
        """Return the severity groups currently listed in the tree."""
        return frozenset(self._enabled_groups)

    def is_group_enabled(self, group: str) -> bool:
        """Return ``True`` when *group* rows are shown in the tree."""
        return self._group_name(group) in self._enabled_groups

    def set_enabled_groups(self, groups: Iterable[str]) -> None:
        """Show rows only for *groups* (unknown names are ignored)."""
        wanted = {self._group_name(group) for group in groups or ()}
        self._enabled_groups = wanted & set(SEVERITY_GROUPS)
        self._rebuild()
        self._sync_severity_buttons()

    def set_group_enabled(self, group: str, enabled: bool) -> None:
        """Enable or hide *group* rows in the tree."""
        name = self._group_name(group)
        if not name:
            return
        groups = set(self._enabled_groups)
        if enabled:
            groups.add(name)
        else:
            groups.discard(name)
        self.set_enabled_groups(groups)

    def filter_by_severity(self, severities: Iterable[ProblemSeverity]) -> None:
        """Show only diagnostics whose severity is in *severities*."""
        self.set_enabled_groups(_groups_of_severities(severities or ()))

    def show_group(self, group: str) -> None:
        """Show only the diagnostics belonging to the named severity *group*."""
        name = self._group_name(group)
        if not name:
            self.show_all_groups()
            return
        self.set_enabled_groups({name})

    def show_all_groups(self) -> None:
        """Clear the severity-group filter and show every diagnostic."""
        self.set_enabled_groups(SEVERITY_GROUPS)

    def filter_group(self) -> str:
        """Return the single visible group, or ``""`` when not narrowed to one."""
        enabled = self._enabled_groups
        if len(enabled) == 1:
            return next(iter(enabled))
        return ""

    @staticmethod
    def severity_groups() -> tuple:
        """Return every severity group the panel knows, in display order."""
        return tuple(SEVERITY_GROUPS)

    @staticmethod
    def _group_name(group: object) -> str:
        """Normalize *group* to a known severity-group name (``""`` if unknown)."""
        name = str(group or "").strip().lower()
        return name if name in SEVERITY_GROUPS else ""

    def _sync_severity_buttons(self) -> None:
        """Check the header severity button matching the enabled groups.

        Every group enabled checks "All"; a single group checks its button; any other mix (set
        through the status-bar menu) leaves every button unchecked.
        """
        buttons = getattr(self, "_severity_buttons", None)
        if not buttons:
            return
        enabled = self._enabled_groups
        if enabled == set(SEVERITY_GROUPS):
            target = SEVERITY_FILTER_ALL
        elif len(enabled) == 1:
            target = next(iter(enabled))
        else:
            target = ""
        group = self._severity_button_group
        group.setExclusive(False)
        try:
            for name, button in buttons.items():
                button.setChecked(name == target)
        finally:
            group.setExclusive(True)

    def _on_severity_button_clicked(self, group: str) -> None:
        """Apply the severity group of a clicked header button.

        Args:
            group: A severity-group name, or ``SEVERITY_FILTER_ALL``.
        """
        if group == SEVERITY_FILTER_ALL:
            self.show_all_groups()
        else:
            self.set_enabled_groups({group})

    def _sync_language_buttons(self) -> None:
        """Check the side-panel language button of the active filter and refresh the counts."""
        buttons = getattr(self, "_language_buttons", None)
        if not buttons:
            return
        counts = {language: count for language, _title, count in self.available_languages()}
        for language, button in buttons.items():
            button.setChecked(language == self._language_filter)
            title = next(
                (entry[3] for entry in LANGUAGE_FILTER_BUTTONS if entry[1] == language),
                language_title(language),
            )
            count = counts.get(language, 0)
            action = "Show All Languages" if button.isChecked() else f"Show Only {title} Diagnostics"
            button.setToolTip(f"{action} ({count} in {title} files)")

    def _on_language_button_clicked(self, language: str, checked: bool) -> None:
        """Narrow the tree to *language*, or clear the language filter when unchecked.

        Args:
            language: Language id of the clicked side-panel button.
            checked: The button's new checked state.
        """
        self.set_language_filter(language if checked else ALL_LANGUAGES)
        self._sync_language_buttons()

    def _filter_hint(self, text: str) -> str:
        """Prefix *text* with the active severity, language and name filters, if any."""
        parts: List[str] = []
        group = self.filter_group()
        if group and self._enabled_groups != set(SEVERITY_GROUPS):
            parts.append(_GROUP_TITLES.get(group, group))
        if self._language_filter:
            parts.append(language_title(self._language_filter))
        if self._name_filter:
            parts.append(f"\u201c{self._name_filter}\u201d")
        if not parts:
            return text
        return f"{_HINT_SEPARATOR.join(parts)}: {text}"
