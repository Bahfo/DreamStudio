"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Commit history graph for the DreamStudio Source Control panel: lane layout of the commit DAG and the
delegate painting connected lanes, commit nodes, branch badges and commit summaries.
"""

from editor import *

from editor.utils.git_control.commit_popup import CommitPopupController, build_commit_info

GRAPH_ROLE = Qt.ItemDataRole.UserRole + 1
INFO_ROLE = Qt.ItemDataRole.UserRole + 2
REF_ROLE = Qt.ItemDataRole.UserRole + 3


class _Lane:
    """One vertical track of the graph waiting for the commit ``sha``.

    Attributes:
        sha: Hash of the commit this lane leads to.
        color: Index into the delegate's lane palette.
    """

    __slots__ = ("sha", "color")

    def __init__(self, sha: str, color: int) -> None:
        self.sha = sha
        self.color = color


def compute_commit_graph(commits: list, head_sha: Optional[str] = None) -> list[dict]:
    """Lay out the commit DAG as one row per commit with connected lane segments.

    Commits must be ordered so that every child precedes its parents (newest first, as ``git log
    --date-order`` yields them). Every row describes three segment families, all expressed in lane
    columns:

    * ``top_edges``: ``(from_column, color)`` from the row top down to the commit node.
    * ``through``: ``(from_column, to_column, color)`` passing the row from top to bottom.
    * ``bottom_edges``: ``(to_column, color)`` from the commit node down to the row bottom.

    The lane list is compacted after every row so no empty columns survive, which keeps the
    segments of consecutive rows meeting at the same x coordinate.

    Args:
        commits: GitPython commits, children before parents.
        head_sha: Hash of the checked-out commit, flagged with ``is_head``.

    Returns:
        One mapping per commit with ``lane``, ``color``, ``top_edges``, ``through``,
        ``bottom_edges``, ``max_lanes``, ``is_head``, ``sha``, ``message``, ``author`` and ``info``.
    """
    if not commits:
        return []

    lanes: list[_Lane] = []
    results: list[dict] = []
    next_color = 0
    overall_max = 1

    for commit in commits:
        info = build_commit_info(commit)
        sha = info["sha"]
        parents = info["parents"]

        hits = [lane for lane in lanes if lane.sha == sha]
        if hits:
            node_column = lanes.index(hits[0])
            color = hits[0].color
        else:
            node_column = len(lanes)
            color = next_color
            next_color += 1

        passing = [lane for lane in lanes if lane.sha != sha]
        continuation: Optional[_Lane] = None
        if parents and not any(lane.sha == parents[0] for lane in passing):
            continuation = _Lane(parents[0], color)

        after: list[_Lane] = []
        for lane in lanes:
            if lane.sha != sha:
                after.append(lane)
            elif lane is hits[0] and continuation is not None:
                after.append(continuation)
        if not hits and continuation is not None:
            after.append(continuation)

        targets: list[_Lane] = []
        if parents:
            if continuation is not None:
                targets.append(continuation)
            else:
                targets.append(next(lane for lane in after if lane.sha == parents[0]))
        if continuation is not None:
            insert_at = after.index(continuation) + 1
        else:
            insert_at = min(node_column, len(after))
        for parent_sha in parents[1:]:
            existing = next((lane for lane in after if lane.sha == parent_sha), None)
            if existing is not None:
                if existing not in targets:
                    targets.append(existing)
                continue
            fresh = _Lane(parent_sha, next_color)
            next_color += 1
            after.insert(insert_at, fresh)
            insert_at += 1
            targets.append(fresh)

        top_edges = [(lanes.index(lane), lane.color) for lane in hits]
        through = [(lanes.index(lane), after.index(lane), lane.color) for lane in passing]
        bottom_edges = [(after.index(lane), lane.color) for lane in targets]

        width = max(len(lanes), len(after), node_column + 1)
        overall_max = max(overall_max, width)
        lanes = after

        results.append(
            {
                "lane": node_column,
                "color": color,
                "top_edges": top_edges,
                "through": through,
                "bottom_edges": bottom_edges,
                "is_head": bool(head_sha) and sha == head_sha,
                "sha": sha,
                "message": info["summary"],
                "author": info["author"],
                "info": info,
            }
        )

    for row in results:
        row["max_lanes"] = overall_max
    return results


class GitGraphDelegate(QStyledItemDelegate):
    """Paints one commit row: lane segments, the commit node, a branch badge and the summary.

    Attributes:
        lane_width: Horizontal distance between two lane columns.
        padding_left: Space before the first lane column.
        row_height: Fixed height of a commit row.
        lane_colors: Palette cycled through by lane color indices.
    """

    LINE_WIDTH = 2.0
    NODE_RADIUS = 4.0
    MAX_GRAPH_LANES = 12

    def __init__(self, parent: Optional[QObject] = None) -> None:
        """Create the delegate with its default geometry and palette.

        Args:
            parent: Owning object, normally the tree view.
        """
        super().__init__(parent)
        self.lane_width = 14
        self.padding_left = 8
        self.row_height = 24
        self.lane_colors = [
            QColor("#3B82F6"),
            QColor("#EF4444"),
            QColor("#10B981"),
            QColor("#F59E0B"),
            QColor("#8B5CF6"),
            QColor("#EC4899"),
            QColor("#06B6D4"),
            QColor("#84CC16"),
        ]

    def lane_x(self, rect: QRect, column: int) -> float:
        """Return the x coordinate of the centre of lane *column* inside *rect*.

        Args:
            rect: Row rectangle.
            column: Lane column index.

        Returns:
            The x coordinate in viewport pixels.
        """
        return rect.x() + self.padding_left + column * self.lane_width + self.lane_width / 2

    def graph_width(self, max_lanes: int) -> int:
        """Return the pixel width reserved for *max_lanes* lane columns.

        Args:
            max_lanes: Number of lane columns of the widest row.

        Returns:
            Width in pixels, including the left padding.
        """
        visible = max(1, min(int(max_lanes), self.MAX_GRAPH_LANES))
        return self.padding_left + visible * self.lane_width

    def _color(self, index: int) -> QColor:
        return self.lane_colors[index % len(self.lane_colors)]

    def _segment(self, painter: QPainter, x1: float, y1: float, x2: float, y2: float, color: int):
        pen = QPen(self._color(color), self.LINE_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if abs(x1 - x2) < 0.5:
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
            return
        path = QPainterPath(QPointF(x1, y1))
        middle = (y1 + y2) / 2
        path.cubicTo(QPointF(x1, middle), QPointF(x2, middle), QPointF(x2, y2))
        painter.drawPath(path)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        """Paint the commit row at *index*.

        Args:
            painter: Active painter of the viewport.
            option: Style options of the row.
            index: Model index of the row.
        """
        row = index.data(GRAPH_ROLE)
        if not isinstance(row, dict):
            super().paint(painter, option, index)
            return

        background = QStyleOptionViewItem(option)
        self.initStyleOption(background, index)
        background.text = ""
        widget = background.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, background, painter, widget)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect
        top = float(rect.top())
        bottom = float(rect.top() + rect.height())
        center = top + rect.height() / 2
        graph_right = rect.x() + self.graph_width(row.get("max_lanes", 1))
        painter.setClipRect(QRectF(rect.x(), top, graph_right - rect.x(), rect.height()))

        node_x = self.lane_x(rect, row["lane"])
        for from_column, to_column, color in row.get("through", []):
            self._segment(
                painter, self.lane_x(rect, from_column), top, self.lane_x(rect, to_column), bottom, color
            )
        for from_column, color in row.get("top_edges", []):
            self._segment(painter, self.lane_x(rect, from_column), top, node_x, center, color)
        for to_column, color in row.get("bottom_edges", []):
            self._segment(painter, node_x, center, self.lane_x(rect, to_column), bottom, color)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        base = option.palette.color(QPalette.ColorRole.Base)
        node_color = self._color(row.get("color", 0))
        radius = self.NODE_RADIUS
        if row.get("is_head"):
            painter.setPen(QPen(node_color, 2.0))
            painter.setBrush(QBrush(base))
            painter.drawEllipse(QPointF(node_x, center), radius + 1, radius + 1)
        else:
            painter.setPen(QPen(base, 1.5))
            painter.setBrush(QBrush(node_color))
            painter.drawEllipse(QPointF(node_x, center), radius, radius)
        painter.setClipping(False)

        self._paint_text(painter, option, index, row, graph_right + 6, selected)
        painter.restore()

    def _paint_text(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex,
        row: dict,
        left: float,
        selected: bool,
    ) -> None:
        rect = option.rect
        right = rect.right() - 6
        text_color = option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        dim = QColor(text_color)
        if not selected:
            base = option.palette.color(QPalette.ColorRole.Base)
            dim = QColor(
                (text_color.red() + base.red()) // 2,
                (text_color.green() + base.green()) // 2,
                (text_color.blue() + base.blue()) // 2,
            )
        metrics = QFontMetrics(option.font)
        painter.setFont(option.font)
        x = float(left)

        ref = index.data(REF_ROLE)
        if ref:
            badge_text = metrics.elidedText(str(ref), Qt.TextElideMode.ElideRight, 120)
            badge_w = metrics.horizontalAdvance(badge_text) + 10
            badge_h = metrics.height() + 2
            badge = QRectF(x, rect.top() + (rect.height() - badge_h) / 2, badge_w, badge_h)
            accent = self._color(row.get("color", 0))
            fill = QColor(accent)
            fill.setAlpha(60)
            painter.setPen(QPen(accent, 1))
            painter.setBrush(fill)
            painter.drawRoundedRect(badge, 3, 3)
            painter.setPen(text_color)
            painter.drawText(badge, int(Qt.AlignmentFlag.AlignCenter), badge_text)
            x += badge_w + 6

        message = row.get("message") or "(no message)"
        author = row.get("author") or ""
        available = right - x
        author_w = metrics.horizontalAdvance(author) if author else 0
        show_author = bool(author) and available - author_w - 12 >= 80
        message_room = available - (author_w + 12 if show_author else 0)
        if message_room <= 8:
            return
        text_rect = QRectF(x, rect.top(), message_room, rect.height())
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        painter.setPen(text_color)
        painter.drawText(
            text_rect, flags, metrics.elidedText(message, Qt.TextElideMode.ElideRight, int(message_room))
        )
        if show_author:
            painter.setPen(dim)
            author_rect = QRectF(right - author_w, rect.top(), author_w, rect.height())
            painter.drawText(
                author_rect, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), author
            )

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        """Return the fixed row size so lane segments of adjacent rows meet.

        Args:
            option: Style options of the row.
            index: Model index of the row.

        Returns:
            The row size hint.
        """
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), self.row_height)


class GitGraph(QWidget):
    """History graph view of the Source Control panel.

    Attributes:
        tree_view: The view painting one commit per row.
        model: Item model holding the rows.
        popup_controller: Hover card controller shared with the history table design.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        """Build the view and its hover card.

        Args:
            parent: Owning widget.
        """
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tree_view = QTreeView(self)
        self.tree_view.setObjectName("GitGraphTreeView")
        self.tree_view.setIndentation(0)
        self.tree_view.setRootIsDecorated(False)
        self.tree_view.setHeaderHidden(True)
        self.tree_view.setUniformRowHeights(True)
        self.tree_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree_view.setItemDelegate(GitGraphDelegate(self.tree_view))
        layout.addWidget(self.tree_view)

        self.model = QStandardItemModel(self)
        self.tree_view.setModel(self.model)
        self.popup_controller = CommitPopupController(self.tree_view, self._info_for_index)

    @staticmethod
    def _info_for_index(index: QModelIndex) -> Optional[dict]:
        info = index.data(INFO_ROLE)
        return info if isinstance(info, dict) else None

    def set_repo_root(self, repo_root: str) -> None:
        """Set the repository the hover card computes line statistics in.

        Args:
            repo_root: Working directory of the repository.
        """
        self.popup_controller.set_repo_root(repo_root)

    def set_commits(self, processed_commits: list, branch: str = "") -> None:
        """Replace the rows with the output of :func:`compute_commit_graph`.

        Args:
            processed_commits: Row mappings produced by :func:`compute_commit_graph`.
            branch: Name of the checked-out branch, shown as a badge on the HEAD row.
        """
        self.popup_controller.hide_popup()
        self.model.clear()
        for row in processed_commits:
            item = QStandardItem()
            item.setEditable(False)
            item.setData(row, GRAPH_ROLE)
            item.setData(row.get("info"), INFO_ROLE)
            item.setData(row.get("message", ""), Qt.ItemDataRole.DisplayRole)
            if row.get("is_head") and branch:
                item.setData(branch, REF_ROLE)
            self.model.appendRow(item)
