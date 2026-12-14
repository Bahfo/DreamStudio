"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Isolated Problems view for DreamStudio: the ``ProblemsWidget`` panel, its header and layout.
"""

from editor import *

from editor.analysis.diagnostic_store import DiagnosticStore
from editor.analysis.types import Problem, ProblemSeverity
from editor.debugger.problems.classify import (
    _count_severities,
    _load_icon,
    _normalize_problems,
)
from editor.debugger.problems.constants import (
    ALL_LANGUAGES,
    CATEGORY_ICONS,
    LANGUAGE_FILTER_BUTTONS,
    SEVERITY_FILTER_BUTTONS,
    SEVERITY_GROUPS,
    SEVERITY_ICONS,
    _EMPTY_DETAIL,
    _FILTER_ICON_SIZE,
    _HEADER_HEIGHT,
    _NAME_FILTER_DEBOUNCE_MS,
    _SIDE_BUTTON_SIZE,
    _SIDE_ICON_SIZE,
)
from editor.debugger.problems.details import ProblemDetailsView
from editor.debugger.problems.filters import ProblemsFiltersMixin
from editor.debugger.problems.live import ProblemsLiveMixin
from editor.debugger.problems.painting import ProblemsPaintingMixin
from editor.debugger.problems.scanning import ProblemsScanningMixin
from editor.debugger.problems.tree_view import ProblemsTreeMixin
from editor.debugger.problems.tree_widget import ProblemsTree
from editor.utils.resource_path import resource_path


class ProblemsWidget(
    ProblemsFiltersMixin,
    ProblemsTreeMixin,
    ProblemsScanningMixin,
    ProblemsLiveMixin,
    ProblemsPaintingMixin,
    QWidget,
):
    """Visual Studio-style Problems panel grouped by file."""

    problemActivated = pyqtSignal(object)
    problemClicked = pyqtSignal(object)
    countsChanged = pyqtSignal(int, int, int)
    providerError = pyqtSignal(str)
    indexing_started = pyqtSignal(int)
    indexing_progress = pyqtSignal(int, int)
    indexing_finished = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ProblemsWidget")
        self._problems: List[Problem] = []
        self._asset_icons: Dict[str, QIcon] = {
            asset: _load_icon(asset) for asset in set(SEVERITY_ICONS.values())
        }
        self._icons: Dict[ProblemSeverity, QIcon] = {
            severity: self._asset_icons[asset]
            for severity, asset in SEVERITY_ICONS.items()
        }
        self._category_icons: Dict[str, QIcon] = {
            category: self._asset_icons[asset]
            for category, asset in CATEGORY_ICONS.items()
        }
        self._file_icons: Dict[str, QIcon] = {}
        self._enabled_groups: set = set(SEVERITY_GROUPS)
        self._underlined_groups: set = set(SEVERITY_GROUPS)
        self._language_filter: str = ALL_LANGUAGES
        self._name_filter: str = ""
        self._scan_root: str = ""
        self._scan_gen: int = 0
        self._live_gen: int = 0
        self._pending_index: Optional[tuple] = None
        self._index_queue: List[tuple] = []
        self._queued_paths: set = set()
        self._file_stamps: Dict[str, tuple] = {}
        self._provider_errors: List[str] = []
        self._provider_notes: List[str] = []
        self._store = DiagnosticStore(self)
        self._store.changed.connect(self._on_store_changed)
        self._group_items: Dict[str, QTreeWidgetItem] = {}
        self._skipped_files: int = 0
        self._scan_busy: bool = False
        self._live_busy: bool = False
        self._semantic_busy: bool = False
        self._index_incremental: bool = False
        self._indexing_active: bool = False
        self._index_total: int = 0
        self._index_done: int = 0
        self._provider_gen: Optional[int] = None
        self._providers_done: bool = True
        self._scan_timer = None
        self._live_timer = None
        self._watch_timer = None
        self._index_thread = None
        self._batch_thread = None
        self._live_thread = None
        self._provider_thread = None
        self._tracked_tabs = None
        self._live_editor = None
        self._dirty_signal_editors: List = []
        self._setup_ui()
        self.clear()
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop_scanning)

    def _setup_ui(self) -> None:
        """Build the header bar, the side tool strip and the tree | message split."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())

        self.main_layout = QHBoxLayout()
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        self._side_bar = QFrame(self)
        self._side_bar.setObjectName("ProblemsSideBar")
        self._side_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.left_side_panel = QVBoxLayout(self._side_bar)
        self.left_side_panel.setContentsMargins(3, 4, 3, 4)
        self.left_side_panel.setSpacing(2)

        self._btn_refresh = self._side_button(
            "assets/menus/restart.png", "Rescan Workspace"
        )
        self._btn_refresh.clicked.connect(self.analyze_workspace)
        self._btn_expand = self._side_button("assets/menus/expand.png", "Expand All")
        self._btn_expand.clicked.connect(self.expand_all)
        self._btn_collapse = self._side_button(
            "assets/menus/collapse.png", "Collapse All"
        )
        self._btn_collapse.clicked.connect(self.collapse_all)
        self._btn_clear = self._side_button("assets/menus/trash.png", "Clear")
        self._btn_clear.clicked.connect(self.clear)
        self._side_separator()

        self._language_buttons: Dict[str, QToolButton] = {}
        for attribute, language, icon_path, title in LANGUAGE_FILTER_BUTTONS:
            button = self._side_button(icon_path, f"Show Only {title} Diagnostics")
            button.setObjectName(f"ProblemsLanguageFilter_{language}")
            button.setCheckable(True)
            button.setProperty("problemsToggle", True)
            button.setProperty("language", language)
            button.clicked.connect(
                lambda checked, lang=language: self._on_language_button_clicked(
                    lang, checked
                )
            )
            setattr(self, attribute, button)
            self._language_buttons[language] = button

        self.left_side_panel.addStretch()

        self._stack = QStackedWidget(self)
        self._stack.setObjectName("ProblemsStack")
        self._details = ProblemDetailsView(self)

        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.setObjectName("ProblemsSplitter")
        self._splitter.setHandleWidth(1)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.addWidget(self._stack)
        self._splitter.addWidget(self._details)
        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 1)
        self._splitter_balanced = False

        self.main_layout.addWidget(self._side_bar)
        self.main_layout.addWidget(self._splitter, 1)

        layout.addLayout(self.main_layout, 1)

        self._tree = ProblemsTree(self)
        self._tree.setObjectName("ProblemsTree")
        self._tree.setColumnCount(2)
        self._tree.setHeaderHidden(True)
        self._tree.setRootIsDecorated(True)
        self._tree.setAnimated(True)
        self._tree.setIndentation(16)
        self._tree.setUniformRowHeights(True)
        self._tree.setFrameShape(QFrame.Shape.NoFrame)
        self._tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._tree.setExpandsOnDoubleClick(True)
        self._tree.setAlternatingRowColors(False)
        hdr = self._tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._tree.itemClicked.connect(self._on_item_clicked)
        self._tree.itemDoubleClicked.connect(self._on_item_activated)
        self._tree.currentItemChanged.connect(self._on_current_item_changed)
        self._stack.addWidget(self._tree)

        empty = QWidget(self)
        empty.setObjectName("ProblemsEmptyPage")
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(16, 32, 16, 32)
        empty_layout.setSpacing(6)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label = QLabel("No problems have been detected.", empty)
        self._empty_label.setObjectName("ProblemsEmptyLabel")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setWordWrap(True)
        empty_layout.addWidget(self._empty_label)
        self._empty_detail = QLabel(_EMPTY_DETAIL, empty)
        self._empty_detail.setObjectName("ProblemsEmptyDetail")
        self._empty_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_detail.setWordWrap(True)
        empty_layout.addWidget(self._empty_detail)
        self._stack.addWidget(empty)

    def _side_separator(self) -> None:
        """Append a thin horizontal rule between groups of the side tool strip."""
        rule = QFrame(self._side_bar)
        rule.setObjectName("ProblemsSideSeparator")
        rule.setFrameShape(QFrame.Shape.NoFrame)
        rule.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rule.setFixedHeight(1)
        self.left_side_panel.addSpacing(3)
        self.left_side_panel.addWidget(rule)
        self.left_side_panel.addSpacing(3)

    def details_view(self) -> ProblemDetailsView:
        """
        Return the message pane shown next to the tree.

        Returns:
            The ``ProblemDetailsView``.
        """
        return self._details

    def balance_split(self) -> None:
        """Give the tree and the message pane one half of the width each."""
        total = max(2, self._splitter.width())
        self._splitter.setSizes([total // 2, total - total // 2])
        self._splitter_balanced = True

    def resizeEvent(self, event) -> None:
        """
        Split the width evenly between the tree and the message pane on the first real layout.

        Args:
            event: The resize event.
        """
        super().resizeEvent(event)
        if not self._splitter_balanced and self._splitter.width() > 2:
            self.balance_split()

    def _build_header(self) -> QFrame:
        """
        Build the header: summary and name filter on the left, severity buttons on the right.

        Returns:
            The header frame.
        """
        header = QFrame(self)
        header.setObjectName("ProblemsHeader")
        h_layout = QHBoxLayout(header)
        header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        header.setFixedHeight(_HEADER_HEIGHT)
        h_layout.setContentsMargins(10, 0, 6, 0)
        h_layout.setSpacing(6)

        self._summary_label = QLabel("No problems", header)
        self._summary_label.setObjectName("ProblemsSummaryLabel")
        h_layout.addWidget(self._summary_label)

        h_layout.addSpacing(12)

        self._name_filter_edit = QLineEdit(header)
        self._name_filter_edit.setObjectName("ProblemsNameFilter")
        self._name_filter_edit.setPlaceholderText("Filter by name…")
        self._name_filter_edit.setToolTip(
            "Name — show diagnostics whose file name, message or code contains this text"
        )
        self._name_filter_edit.setClearButtonEnabled(True)
        self._name_filter_edit.addAction(
            QIcon(resource_path("assets/menus/find.png")),
            QLineEdit.ActionPosition.LeadingPosition,
        )
        self._name_filter_edit.setMinimumWidth(180)
        self._name_filter_edit.setMaximumWidth(300)
        self._name_filter_edit.setFixedHeight(_HEADER_HEIGHT - 8)
        self._name_filter_timer = QTimer(self)
        self._name_filter_timer.setSingleShot(True)
        self._name_filter_timer.setInterval(_NAME_FILTER_DEBOUNCE_MS)
        self._name_filter_timer.timeout.connect(
            lambda: self.set_name_filter(self._name_filter_edit.text())
        )
        self._name_filter_edit.textChanged.connect(
            lambda _text: self._name_filter_timer.start()
        )
        h_layout.addWidget(self._name_filter_edit)

        h_layout.addStretch(1)

        self._severity_buttons: Dict[str, QToolButton] = {}
        self._severity_button_group = QButtonGroup(header)
        self._severity_button_group.setExclusive(True)
        for group, asset, tooltip in SEVERITY_FILTER_BUTTONS:
            button = QToolButton(header)
            button.setObjectName(f"ProblemsSeverityFilter_{group}")
            button.setProperty("problemsToggle", True)
            button.setProperty("severityGroup", group)
            button.setToolTip(tooltip)
            button.setIcon(_load_icon(asset))
            button.setIconSize(QSize(_FILTER_ICON_SIZE, _FILTER_ICON_SIZE))
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda _checked, g=group: self._on_severity_button_clicked(g)
            )
            self._severity_button_group.addButton(button)
            self._severity_buttons[group] = button
            h_layout.addWidget(button)
        return header

    def _side_button(self, icon_path: str, tooltip: str) -> QToolButton:
        """
        Create an icon-only tool button and append it to the left side panel.

        Args:
            icon_path: Asset path of the button icon.
            tooltip: Tooltip describing the action.

        Returns:
            The created button.
        """
        button = QToolButton(self)
        button.setObjectName("ProblemsSideButton")
        button.setProperty("problemsSideButton", True)
        button.setToolTip(tooltip)
        button.setIcon(QIcon(resource_path(icon_path)))
        button.setIconSize(QSize(_SIDE_ICON_SIZE, _SIDE_ICON_SIZE))
        button.setFixedSize(QSize(_SIDE_BUTTON_SIZE, _SIDE_BUTTON_SIZE))
        self.left_side_panel.addWidget(button)
        return button

    def set_problems(
        self, problems: Iterable[Union[Problem, dict]], skipped: int = 0
    ) -> None:
        """Replace the current diagnostics with *problems*."""
        self._problems = _normalize_problems(problems)
        self._skipped_files = int(skipped or 0)
        self._enabled_groups = set(SEVERITY_GROUPS)
        self._sync_severity_buttons()
        self._store.set_paths(self._problems)
        self._render_all()

    def add_problem(self, problem: Union[Problem, dict]) -> None:
        """Append a single *problem* and rebuild."""
        normalized = _normalize_problems([problem])
        if normalized:
            self._problems.extend(normalized)
            self._rebuild()

    def clear(self) -> None:
        """Remove all diagnostics and show the empty state."""
        self._store.clear_results()
        self._problems = []
        details = getattr(self, "_details", None)
        if details is not None:
            details.clear()
        self._rebuild()
        self._repaint_open_editors()

    def _show_analysis_error(self, detail: str) -> None:
        """Surface scan failure distinctly from a clean result."""
        self._problems = []
        try:
            self._tree.clear()
        except Exception:
            pass
        try:
            self._empty_label.setText(f"Analysis failed: {detail or 'unknown error'}")
        except Exception:
            pass
        try:
            self._stack.setCurrentIndex(1)
        except Exception:
            pass
        try:
            self._summary_label.setText("Analysis failed")
        except Exception:
            pass

    def get_problems(self) -> List[Problem]:
        """Return a copy of the current diagnostics."""
        return list(self._problems)

    def problem_count(self) -> int:
        """Return the total number of diagnostics."""
        return len(self._problems)

    def problem_counts(self) -> tuple:
        """Return current ``(errors, warnings, checks)`` counts."""
        errors, warnings, checks, _typos = _count_severities(self._problems)
        return errors, warnings, checks

    def expand_all(self) -> None:
        """Expand every file group."""
        self._tree.expandAll()

    def collapse_all(self) -> None:
        """Collapse every file group."""
        self._tree.collapseAll()

    def closeEvent(self, event) -> None:
        """Drain scanner workers when the panel is closed as a top-level window."""
        self.stop_scanning()
        super().closeEvent(event)
