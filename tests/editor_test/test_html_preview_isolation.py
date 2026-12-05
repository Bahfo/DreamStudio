"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

HTML preview isolation tests: a previewed workspace page is untrusted content and must not be able to
read other local files. The page runs in a real QtWebEngine instance inside a child process, so the
check exercises Chromium's actual policy and cannot disturb the shared test ``QApplication``.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

_RUNNER = textwrap.dedent(
    """
    import sys
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import QApplication

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401  (must precede the app)

    app = QApplication(sys.argv)
    from editor.Ironica.supportive.web_browser import WebViewer

    viewer = WebViewer(sys.argv[1])

    def check():
        title = viewer.browser.page().title()
        if title.startswith(("read:", "blocked")):
            print("RESULT", title, flush=True)
            app.quit()

    timer = QTimer()
    timer.timeout.connect(check)
    timer.start(100)
    QTimer.singleShot(20000, lambda: (print("RESULT timeout", flush=True), app.quit()))
    app.exec()
    """
)


def _preview_title(page: Path, tmp_path: Path) -> str:
    """Open *page* in the preview widget in a child process and return the title it settles on."""
    runner = tmp_path / "run_preview.py"
    runner.write_text(_RUNNER, encoding="utf-8")
    env = {
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": str(_PROJECT_ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(tmp_path),
        "PATH": "/usr/bin:/bin",
    }
    result = subprocess.run(
        [sys.executable, str(runner), str(page)],
        cwd=_PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    for line in result.stdout.splitlines():
        if line.startswith("RESULT "):
            return line[len("RESULT ") :]
    pytest.fail(f"the preview never reported a result:\n{result.stdout}\n{result.stderr[-2000:]}")


@pytest.mark.skipif(sys.platform == "win32", reason="blocked: file URL layout differs on Windows")
class TestHtmlPreviewIsolation:
    """Previewed pages cannot read other local files."""

    def test_page_cannot_fetch_other_local_files(self, tmp_path: Path) -> None:
        """``fetch('file:///…')`` from a previewed page is refused."""
        secret = tmp_path / "secret.txt"
        secret.write_text("TOPSECRET", encoding="utf-8")
        page = tmp_path / "page.html"
        page.write_text(
            "<html><head><title>start</title></head><body><script>"
            f"fetch({secret.as_uri()!r}).then(r => r.text())"
            ".then(t => { document.title = 'read:' + t.trim(); })"
            ".catch(() => { document.title = 'blocked'; });"
            "</script></body></html>",
            encoding="utf-8",
        )

        assert _preview_title(page, tmp_path) == "blocked"

    def test_page_still_runs_its_own_scripts(self, tmp_path: Path) -> None:
        """Hardening keeps JavaScript working for the page itself."""
        page = tmp_path / "page.html"
        page.write_text(
            "<html><head><title>start</title></head><body>"
            "<script>document.title = 'blocked-not:' + (1 + 1);</script></body></html>",
            encoding="utf-8",
        )

        assert _preview_title(page, tmp_path) == "blocked-not:2"


def test_preview_settings_are_restricted(qapp) -> None:
    """The preview page has local-file and window/clipboard access switched off."""
    from PyQt6.QtWebEngineCore import QWebEngineSettings

    from editor.Ironica.supportive.web_browser import harden_preview_settings

    class _Recorder:
        def __init__(self) -> None:
            self.values: dict = {}

        def setAttribute(self, name, enabled) -> None:  # noqa: N802 - mirrors the Qt API
            self.values[name] = enabled

    recorder = _Recorder()
    harden_preview_settings(recorder)

    attribute = QWebEngineSettings.WebAttribute
    assert recorder.values[attribute.LocalContentCanAccessFileUrls] is False
    assert recorder.values[attribute.LocalContentCanAccessRemoteUrls] is False
    assert recorder.values[attribute.JavascriptCanOpenWindows] is False
    assert recorder.values[attribute.JavascriptCanAccessClipboard] is False
