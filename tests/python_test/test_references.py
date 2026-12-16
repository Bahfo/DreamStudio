"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Python Find References through the real provider and Jedi: usages across project files, the
current file listed first, 0-based positions, the no-symbol cases, and unsaved buffers.
"""

from pathlib import Path

import pytest

from editor.Ironica.language_engine import IN_BUFFER_PATH
from editor.Ironica.plugins.python.provider import create_provider


@pytest.fixture(scope="module")
def project(tmp_path_factory) -> Path:
    """Create a two-file project: ``pkg/util.py`` defines ``helper``, ``main.py`` uses it.

    Args:
        tmp_path_factory: Pytest factory for a scratch directory.

    Returns:
        The project root.
    """
    root = Path(tmp_path_factory.mktemp("refs"))
    (root / "pkg").mkdir()
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "util.py").write_text(
        "def helper(x):\n    return x\n\n\nvalue = helper(1)\n", encoding="utf-8"
    )
    (root / "main.py").write_text(
        "from pkg.util import helper\n\nprint(helper(2))\n", encoding="utf-8"
    )
    return root


@pytest.fixture(scope="module")
def provider():
    """Return a real Python language provider.

    Returns:
        The provider instance.
    """
    return create_provider()


def _references(provider, project: Path, name: str, line: int, col: int) -> list:
    """Ask for references in *name* at ``line``/``col`` (0-based).

    Args:
        provider: The Python provider.
        project: Project root.
        name: File inside the project.
        line: 0-based line.
        col: 0-based column.

    Returns:
        The provider's ``(file_path, line, col)`` list.
    """
    path = project / name
    return provider.get_references(
        path.read_text(encoding="utf-8"), line, col, str(path), str(project)
    )


class TestPythonReferences:
    """Jedi-backed references."""

    def test_capability_is_advertised(self, provider) -> None:
        """The Python provider declares references, so the menus enable them."""
        assert provider.supports_references() is True

    def test_definition_and_usages_across_files(self, provider, project) -> None:
        """The definition, the local call, the import and the remote call are all found."""
        util = str(project / "pkg" / "util.py")
        main = str(project / "main.py")

        result = _references(provider, project, "pkg/util.py", 0, 5)

        assert result == [(util, 0, 4), (util, 4, 8), (main, 0, 21), (main, 2, 6)]

    def test_current_file_comes_first(self, provider, project) -> None:
        """Asked from ``main.py``, its own usages are listed before the other file's."""
        main = str(project / "main.py")

        result = _references(provider, project, "main.py", 2, 8)

        assert [path for path, _line, _col in result[:2]] == [main, main]
        assert len(result) == 4

    @pytest.mark.parametrize("line, col", [(1, 6), (3, 0)])
    def test_no_symbol_returns_empty(self, provider, project, line, col) -> None:
        """A keyword or a blank line has no references."""
        assert _references(provider, project, "pkg/util.py", line, col) == []

    def test_empty_buffer(self, provider) -> None:
        """An empty buffer is answered without asking Jedi."""
        assert provider.get_references("", 0, 0) == []


class TestUnsavedBufferReferences:
    """References and definitions in a tab that was never saved (no file path)."""

    SOURCE = "def greet(name):\n    return name\n\n\ngreet(1)\ngreet(2)\n"

    def test_usages_in_the_buffer_are_found(self) -> None:
        """In-buffer usages come back marked ``IN_BUFFER_PATH`` instead of being dropped."""
        provider = create_provider()

        result = provider.get_references(self.SOURCE, 0, 5)

        assert result == [
            (IN_BUFFER_PATH, 0, 4),
            (IN_BUFFER_PATH, 4, 0),
            (IN_BUFFER_PATH, 5, 0),
        ]

    def test_definition_in_the_buffer_is_found(self) -> None:
        """Go to Definition from a call lands on the ``def`` line of the same buffer."""
        provider = create_provider()

        assert provider.get_definition_location(self.SOURCE, 4, 1) == (
            IN_BUFFER_PATH,
            0,
            4,
        )

    def test_saved_file_keeps_its_path(self, project) -> None:
        """A saved file's own usages keep the real path, never the in-buffer marker."""
        provider = create_provider()
        util = str(project / "pkg" / "util.py")

        result = _references(provider, project, "pkg/util.py", 0, 5)

        assert all(path and path != IN_BUFFER_PATH for path, _line, _col in result)
        assert result[0][0] == util


class TestBackgroundNavigation:
    """Python navigation never runs on the GUI thread."""

    def test_every_kind_runs_in_the_background(self) -> None:
        """Jedi's global lock would otherwise let Find References freeze Go to Definition."""
        from editor.Ironica.code_editor import CodeEditor

        kinds = CodeEditor._background_kinds(create_provider())

        assert kinds == frozenset(
            {"definition", "declaration", "implementation", "reference"}
        )
