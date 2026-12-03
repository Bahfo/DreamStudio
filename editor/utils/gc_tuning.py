"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Garbage-collector tuning that keeps full collections from pausing the UI while typing.
"""

from __future__ import annotations

import gc
import logging
import time

logger = logging.getLogger(__name__)

_frozen = False


def freeze_startup_heap() -> bool:
    """Move every object alive after startup out of future garbage-collector scans.

    The IDE keeps ~150k long-lived objects (widgets, plugin tables, caches). Without this,
    every full (generation 2) collection rescans all of them and pauses every thread,
    including the UI thread, for tens of milliseconds. One collection runs first so
    startup garbage is released instead of frozen. Safe to call repeatedly; only the
    first call does any work.

    Returns:
        ``True`` when the heap was frozen by this call, ``False`` if it already was.
    """
    global _frozen
    if _frozen:
        return False
    _frozen = True
    started = time.perf_counter()
    gc.collect()
    gc.freeze()
    logger.info(
        "Froze %d startup objects in %.0f ms",
        gc.get_freeze_count(),
        (time.perf_counter() - started) * 1000.0,
    )
    return True
