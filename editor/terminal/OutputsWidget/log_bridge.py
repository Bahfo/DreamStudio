"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Bridges the IDE's Python logging records into the Outputs widget.

Log records may be emitted from worker threads, so the bridge converts them
into a queued Qt signal and batches them on a short timer before touching the
GUI. This keeps heavy ``logger.debug`` traffic from blocking the event loop.
"""

from editor import *

ENGINE_SOURCE = "DreamStudio Engine"

_FLUSH_INTERVAL_MS = 100
_ENGINE_LOG_LEVEL = logging.INFO

_LEVEL_TO_OUTPUT = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warning",
    logging.ERROR: "error",
    logging.CRITICAL: "error",
}


class _OutputLogHandler(logging.Handler):
    """Logging handler that forwards records to the GUI log bridge."""

    def __init__(self, bridge):
        super().__init__(level=_ENGINE_LOG_LEVEL)
        self._bridge = bridge
        self.setFormatter(
            logging.Formatter(
                "[%(asctime)s] %(levelname)-8s %(name)s: %(message)s",
                datefmt="%H:%M:%S",
            )
        )

    def emit(self, record) -> None:
        """Format *record* and hand it to the bridge without blocking."""
        try:
            level = _LEVEL_TO_OUTPUT.get(record.levelno, "info")
            self._bridge.record_ready.emit(self.format(record), level)
        except Exception:
            self.handleError(record)


class OutputLogBridge(QObject):
    """Coalesces log records and appends them to an OutputWidget."""

    record_ready = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self._widget_ref = None
        self._pending: list[tuple[str, str]] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_FLUSH_INTERVAL_MS)
        self._timer.timeout.connect(self._flush)
        self.record_ready.connect(self._on_record)

    def attach(self, widget) -> None:
        """Point the bridge at *widget*, the active Outputs view."""
        self._widget_ref = weakref.ref(widget)
        try:
            widget.destroyed.connect(self._on_widget_destroyed)
        except Exception:
            pass

    def _on_widget_destroyed(self, obj=None) -> None:
        current = self._widget_ref() if self._widget_ref is not None else None
        if current is None or obj is current:
            self._widget_ref = None

    def _on_record(self, text: str, level: str) -> None:
        self._pending.append((text, level))
        if not self._timer.isActive():
            self._timer.start()

    def _flush(self) -> None:
        widget = self._widget_ref() if self._widget_ref is not None else None
        if widget is None:
            self._pending.clear()
            return

        pending, self._pending = self._pending, []
        run_level = None
        run: list[str] = []
        try:
            for text, level in pending:
                if run and level != run_level:
                    widget.append_text(
                        "\n".join(run) + "\n", source=ENGINE_SOURCE, level=run_level
                    )
                    run = []
                run_level = level
                run.append(text)
            if run:
                widget.append_text(
                    "\n".join(run) + "\n", source=ENGINE_SOURCE, level=run_level
                )
        except RuntimeError:
            self._widget_ref = None


_bridge: OutputLogBridge | None = None
_handler: _OutputLogHandler | None = None


def install_output_log_bridge(widget) -> OutputLogBridge:
    """Attach *widget* to the singleton bridge, installing it once.

    Args:
        widget: The OutputWidget that should receive engine log lines.

    Returns:
        The shared bridge instance.
    """
    global _bridge, _handler
    if _bridge is None:
        _bridge = OutputLogBridge()
    if _handler is None:
        _handler = _OutputLogHandler(_bridge)
        root = logging.getLogger()
        root.addHandler(_handler)
        # ``logger.info`` calls in the IDE are only forwarded when the root
        # logger lets INFO through. Startup normally sets DEBUG, but keep the
        # engine route useful in embedded/test launches where the default
        # WARNING level would otherwise hide every informational message.
        if root.getEffectiveLevel() > _ENGINE_LOG_LEVEL:
            root.setLevel(_ENGINE_LOG_LEVEL)
    _bridge.attach(widget)
    return _bridge
