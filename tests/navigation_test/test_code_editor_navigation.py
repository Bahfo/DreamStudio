"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests for the real CodeEditor navigation pipeline.
"""

from unittest.mock import MagicMock

import pytest


class TestCodeEditorDefinitionNavigation:
    """Tests for the real CodeEditor navigation pipeline."""

    @staticmethod
    def _editor_with_provider(provider):
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.setText("value = call()\n")
        editor.current_file_path = "/workspace/test.py"
        editor.current_provider = provider
        return editor

    def test_definition_navigation_calls_provider_and_navigates(self, qapp):
        """A single definition target is opened at the returned line."""
        provider = MagicMock()
        provider.has_folding.return_value = False
        provider.has_diagnostics.return_value = False
        provider.get_definition_location.return_value = [("/workspace/other.py", 7, 3)]

        editor = self._editor_with_provider(provider)
        editor._request_async_navigation = MagicMock(return_value=False)
        editor._navigate_to_targets = MagicMock()

        editor.execute_goto_definition(2, 5)

        called_args = provider.get_definition_location.call_args
        # First attempt uses the extended signature; TypeError triggers the
        # three-argument fallback, but a MagicMock accepts any signature.
        assert called_args.args[1:3] == (2, 5)
        editor._navigate_to_targets.assert_called_once_with(
            [("/workspace/other.py", 7, 3)],
            2,
            "/workspace/test.py",
            kind="definition",
        )

    def test_definition_navigation_without_provider_is_noop(self, qapp):
        """No provider means no navigation attempt."""
        editor = self._editor_with_provider(None)
        editor._request_async_navigation = MagicMock(return_value=False)
        editor._navigate_to_targets = MagicMock()

        editor.execute_goto_definition(0, 0)

        editor._navigate_to_targets.assert_not_called()

    def test_definition_navigation_without_targets_shows_failure(self, qapp):
        """An empty provider result triggers the failure notification path."""
        provider = MagicMock()
        provider.get_definition_location.return_value = None

        editor = self._editor_with_provider(provider)
        editor._request_async_navigation = MagicMock(return_value=False)
        editor._show_navigation_failure = MagicMock()

        editor.execute_goto_definition(0, 0)

        editor._show_navigation_failure.assert_called_once()

    def test_single_target_opens_file_at_line(self, qapp):
        """_navigate_to_targets asks the tab container to open the target."""
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.setText("line\n" * 10)
        editor._parent = MagicMock()
        editor._parent.currentWidget.return_value = editor

        editor._navigate_to_targets(
            [("/workspace/other.py", 7, 3)], 0, "/workspace/test.py"
        )

        editor._parent.open_file_at_line.assert_called_once_with(
            "/workspace/other.py", 7
        )
        assert editor.getCursorPosition() == (7, 3)

    def test_same_file_same_line_target_is_ignored(self, qapp):
        """Navigating to the current line is a no-op."""
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor._parent = MagicMock()

        editor._navigate_to_targets(
            [("/workspace/test.py", 4, 0)], 4, "/workspace/test.py"
        )

        editor._parent.open_file_at_line.assert_not_called()


def _wait_for(qapp, predicate, timeout: float = 3.0) -> None:
    """Process events until *predicate* holds or *timeout* elapses.

    Args:
        qapp: Live QApplication instance.
        predicate: Condition to wait for.
        timeout: Seconds to wait.
    """
    import time

    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


class TestNavigationFailureNotices:
    """Empty navigation results are reported with the symbol and the language."""

    @staticmethod
    def _editor(provider, lang: str = "python"):
        """Return a CodeEditor with *provider* and the sync navigation path forced.

        Args:
            provider: Provider stand-in.
            lang: Language identifier of the buffer.

        Returns:
            The CodeEditor.
        """
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.setText("value = call()\n")
        editor.current_file_path = "/workspace/test.py"
        editor.current_provider = provider
        editor.current_lang = lang
        editor._request_async_navigation = MagicMock(return_value=False)
        return editor

    @staticmethod
    def _warnings(monkeypatch) -> list:
        """Capture warning notifications.

        Args:
            monkeypatch: Pytest monkeypatch fixture.

        Returns:
            A list filled with ``(title, message, source)`` tuples.
        """
        from editor.utils.notifications import notification_manager

        captured: list = []
        manager = MagicMock()
        manager.add_warning.side_effect = lambda title, message, source="": captured.append(
            (title, message, source)
        )
        monkeypatch.setattr(notification_manager, "get_notification_manager", lambda: manager)
        return captured

    def test_empty_references_are_reported(self, qapp, monkeypatch):
        """Find References with no result tells the user instead of doing nothing."""
        captured = self._warnings(monkeypatch)
        provider = MagicMock()
        provider.get_references.return_value = []
        editor = self._editor(provider)

        editor.execute_find_references(0, 9)
        _wait_for(qapp, lambda: captured)

        assert captured == [("Find References", "No references found for 'call'.", "Python")]

    def test_definition_notice_names_symbol_and_language(self, qapp, monkeypatch):
        """The notice names the symbol and comes from the buffer's language, not C++."""
        captured = self._warnings(monkeypatch)
        provider = MagicMock()
        provider.get_definition_location.return_value = None
        editor = self._editor(provider)

        editor.execute_goto_definition(0, 2)

        assert captured == [("Go to Definition", "No definition found for 'value'.", "Python")]

    def test_notice_without_symbol(self, qapp, monkeypatch):
        """Off an identifier the notice still reads naturally."""
        captured = self._warnings(monkeypatch)
        provider = MagicMock()
        provider.get_declaration_location.return_value = []
        editor = self._editor(provider)

        editor.execute_goto_declaration(0, 6)

        assert captured[0][1] == "No declaration found for the symbol under the cursor."

    def test_async_empty_references_are_reported(self, qapp, monkeypatch):
        """An empty async result is reported with the symbol recorded at request time."""
        captured = self._warnings(monkeypatch)
        editor = self._editor(MagicMock(), lang="cpp")
        editor._navigation_symbols = {"reference": "call"}

        editor._on_navigation_ready(1, "reference", [], 0, "/workspace/test.cpp")

        assert captured == [("Find References", "No references found for 'call'.", "Cpp")]


class TestBackgroundReferences:
    """Without an async manager, references are searched off the GUI thread."""

    @staticmethod
    def _editor(provider):
        """Return a CodeEditor with *provider* and no async navigation manager.

        Args:
            provider: Provider stand-in.

        Returns:
            The CodeEditor.
        """
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.setText("value = call()\n")
        editor.current_file_path = "/workspace/test.py"
        editor.current_provider = provider
        editor._request_async_navigation = MagicMock(return_value=False)
        editor._navigate_to_targets = MagicMock()
        return editor

    def test_references_run_on_a_worker_thread(self, qapp):
        """The provider is called off the GUI thread and the result opens on the GUI thread."""
        import threading

        threads = []

        class Provider:
            def get_references(self, text, line, col, file_path=None, project_root=None):
                threads.append(threading.current_thread() is threading.main_thread())
                return [("/workspace/other.py", 3, 1)]

        editor = self._editor(Provider())

        editor.execute_find_references(0, 9)
        _wait_for(qapp, lambda: editor._navigate_to_targets.called)

        assert threads == [False]
        editor._navigate_to_targets.assert_called_once_with(
            [("/workspace/other.py", 3, 1)], 0, "/workspace/test.py", kind="reference"
        )

    def test_superseded_request_is_dropped(self, qapp):
        """Only the newest of two overlapping searches is applied."""
        import threading

        release = threading.Event()

        class Provider:
            def get_references(self, text, line, col, file_path=None, project_root=None):
                if col == 0:
                    release.wait(2)
                    return [("/workspace/stale.py", 0, 0)]
                return [("/workspace/fresh.py", 1, 1)]

        editor = self._editor(Provider())

        editor.execute_find_references(0, 0)
        editor.execute_find_references(0, 9)
        _wait_for(qapp, lambda: editor._navigate_to_targets.called)
        release.set()
        _wait_for(qapp, lambda: editor._navigate_to_targets.call_count > 1, timeout=0.5)

        editor._navigate_to_targets.assert_called_once_with(
            [("/workspace/fresh.py", 1, 1)], 0, "/workspace/test.py", kind="reference"
        )

    def test_definition_stays_synchronous(self, qapp):
        """Definition lookups are answered inline (Jedi caches them)."""
        provider = MagicMock()
        provider.get_definition_location.return_value = [("/workspace/other.py", 7, 3)]
        editor = self._editor(provider)

        editor.execute_goto_definition(0, 9)

        editor._navigate_to_targets.assert_called_once()


class TestNavigationGenerations:
    """One generation counter: the newest navigation request wins, whatever path it took."""

    @staticmethod
    def _editor(provider):
        """Return a CodeEditor with *provider* and no async navigation manager.

        Args:
            provider: Provider stand-in.

        Returns:
            The CodeEditor.
        """
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.setText("value = call()\n")
        editor.current_file_path = "/workspace/test.py"
        editor.current_provider = provider
        editor._request_async_navigation = MagicMock(return_value=False)
        editor._navigate_to_targets = MagicMock()
        return editor

    def test_inline_definition_supersedes_pending_references(self, qapp):
        """A slow references search does not pop up over a later Go to Definition jump."""
        import threading

        release = threading.Event()

        class Provider:
            def get_references(
                self, text, line, col, file_path=None, project_root=None
            ):
                release.wait(2)
                return [("/workspace/stale.py", 0, 0), ("/workspace/stale.py", 1, 0)]

            def get_definition_location(
                self, text, line, col, file_path=None, project_root=None
            ):
                return [("/workspace/def.py", 4, 2)]

        editor = self._editor(Provider())

        editor.execute_find_references(0, 9)
        editor.execute_goto_definition(0, 9)
        release.set()
        _wait_for(qapp, lambda: editor._navigate_to_targets.call_count > 1, timeout=0.5)

        editor._navigate_to_targets.assert_called_once_with(
            [("/workspace/def.py", 4, 2)], 0, "/workspace/test.py", kind="definition"
        )

    def test_stale_async_result_is_dropped(self, qapp):
        """An async-manager result for an older request is ignored."""
        editor = self._editor(MagicMock())
        editor._navigation_generation = 1
        editor._navigation_symbols = {"reference": "call"}
        editor._async_navigation_generations = {"reference": 1}
        editor._navigation_generation = 2

        editor._on_navigation_ready(1, "reference", [("/workspace/a.cpp", 3, 0)], 0, "")

        editor._navigate_to_targets.assert_not_called()

    def test_current_async_result_is_applied(self, qapp):
        """The newest async-manager result is opened."""
        editor = self._editor(MagicMock())
        editor._navigation_generation = 3
        editor._navigation_symbols = {"definition": "call"}
        editor._async_navigation_generations = {"definition": 3}

        editor._on_navigation_ready(
            1, "definition", [("/workspace/a.cpp", 3, 0)], 0, ""
        )

        editor._navigate_to_targets.assert_called_once()

    def test_async_request_records_its_generation(self, qapp):
        """Requests through the async manager are stamped with the request's generation."""
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.setText("value = call()\n")
        provider = MagicMock()
        manager = MagicMock()
        manager.provider = provider
        manager.request.return_value = True
        editor.current_provider = provider
        editor._navigation_manager = manager

        editor.execute_goto_definition(0, 9)

        assert editor._async_navigation_generations["definition"] == (
            editor._navigation_generation
        )

    def test_provider_can_move_every_kind_off_the_gui_thread(self, qapp):
        """A provider declaring ``background_navigation`` has definitions resolved on a worker."""
        import threading

        threads = []

        class Provider:
            background_navigation = frozenset({"definition"})

            def get_definition_location(
                self, text, line, col, file_path=None, project_root=None
            ):
                threads.append(threading.current_thread() is threading.main_thread())
                return [("/workspace/other.py", 3, 1)]

        editor = self._editor(Provider())

        editor.execute_goto_definition(0, 9)
        _wait_for(qapp, lambda: editor._navigate_to_targets.called)

        assert threads == [False]

    def test_header_switch_result_is_dropped_after_a_newer_jump(
        self, qapp, monkeypatch
    ):
        """A companion lookup finishing after a later navigation does not open a tab."""
        editor = self._editor(MagicMock())
        editor.current_file_path = "/workspace/a.cpp"
        editor.current_provider.supports_alternate_file.return_value = True
        lookup = MagicMock()
        editor._alternate_file_lookup = lookup
        editor._open_implementation_file = MagicMock()

        assert editor.execute_goto_implementation_file() is True
        deliver = lookup.request.call_args.args[3]
        editor.execute_goto_definition(0, 9)
        deliver("/workspace/a.cpp", "/workspace/a.h")

        editor._open_implementation_file.assert_not_called()


class TestReferenceEdgeCases:
    """Find References results that hold nothing but the symbol itself, and unsaved buffers."""

    @staticmethod
    def _warnings(monkeypatch) -> list:
        """Capture warning notifications.

        Args:
            monkeypatch: Pytest monkeypatch fixture.

        Returns:
            A list filled with ``(title, message, source)`` tuples.
        """
        from editor.utils.notifications import notification_manager

        captured: list = []
        manager = MagicMock()
        manager.add_warning.side_effect = (
            lambda title, message, source="": captured.append((title, message, source))
        )
        monkeypatch.setattr(
            notification_manager, "get_notification_manager", lambda: manager
        )
        return captured

    def test_unused_symbol_is_reported(self, qapp, monkeypatch):
        """Only the definition under the cursor means the symbol is unused; the user is told."""
        from editor.Ironica.code_editor import CodeEditor

        captured = self._warnings(monkeypatch)
        editor = CodeEditor(None)
        editor.setText("def unused():\n    pass\n")
        editor.current_file_path = "/workspace/test.py"
        editor.current_lang = "python"
        editor._navigate_to_targets = MagicMock()

        editor._finish_navigation(
            "reference",
            [("/workspace/test.py", 0, 4)],
            0,
            "unused",
            "/workspace/test.py",
        )

        editor._navigate_to_targets.assert_not_called()
        assert captured == [
            (
                "Find References",
                "No usages found for 'unused' other than its definition.",
                "Python",
            )
        ]

    def test_used_symbol_still_navigates(self, qapp):
        """A usage elsewhere is opened as before."""
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor._navigate_to_targets = MagicMock()
        targets = [("/workspace/test.py", 0, 4), ("/workspace/test.py", 5, 0)]

        editor._finish_navigation("reference", targets, 0, "f", "/workspace/test.py")

        editor._navigate_to_targets.assert_called_once()

    def test_unsaved_buffer_target_moves_the_caret(self, qapp):
        """An ``IN_BUFFER_PATH`` target is a position in this unsaved buffer."""
        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.language_engine import IN_BUFFER_PATH

        editor = CodeEditor(None)
        editor.setText("def f():\n    pass\n\nf()\n")
        editor.current_file_path = None
        editor._parent = MagicMock()

        editor._navigate_to_targets([(IN_BUFFER_PATH, 0, 4)], 3, None)

        assert editor.getCursorPosition() == (0, 4)
        editor._parent.open_file_at_line.assert_not_called()

    def test_unsaved_buffer_unused_symbol_is_reported(self, qapp, monkeypatch):
        """The unused-symbol check works without a file path."""
        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.language_engine import IN_BUFFER_PATH

        captured = self._warnings(monkeypatch)
        editor = CodeEditor(None)
        editor.current_file_path = None
        editor._navigate_to_targets = MagicMock()

        editor._finish_navigation("reference", [(IN_BUFFER_PATH, 2, 0)], 2, "g", None)

        editor._navigate_to_targets.assert_not_called()
        assert len(captured) == 1

    def test_in_buffer_marker_maps_to_the_saved_file(self, qapp):
        """For a saved buffer the in-buffer marker resolves to the buffer's own file."""
        from editor.Ironica.code_editor import CodeEditor
        from editor.Ironica.language_engine import IN_BUFFER_PATH

        editor = CodeEditor(None)
        editor.current_file_path = "/workspace/test.py"

        assert editor.normalize_targets([(IN_BUFFER_PATH, 1, 2)]) == [
            ("/workspace/test.py", 1, 2)
        ]

    def test_path_less_target_is_still_dropped(self, qapp):
        """An empty path (a definition with no source file) is not mistaken for this buffer."""
        from editor.Ironica.code_editor import CodeEditor

        editor = CodeEditor(None)
        editor.current_file_path = None
        editor._parent = MagicMock()
        editor.setText("x\n")

        assert editor.normalize_targets([("", 1, 2), (None, 1, 2)]) == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
