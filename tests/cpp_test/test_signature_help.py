"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

C/C++ signature help through the real provider and libclang overload candidates: overload lists,
default arguments, the active argument, member and constructor calls, and non-call parentheses.
"""

from pathlib import Path

import pytest

from editor.Ironica.plugins.cpp.intellisense.engine import overload_signature

pytest.importorskip("clang.cindex")

_SOURCE = """\
int add(int a, int b);
double add(double x, double y, double z = 0);
struct Shape {
    Shape(int sides);
    void scale(const char *label, int factor);
};
int main() {
    Shape s(3); s.scale("é→x", 2);
    add(1.0, 2.0, 3.0);
    if (s.scale("a", 1), true) {}
    return 0;
}
"""


@pytest.fixture(scope="module")
def provider_and_path(tmp_path_factory):
    """Return a C++ provider and a sample file on disk.

    Args:
        tmp_path_factory: Pytest factory for a scratch directory.

    Returns:
        ``(provider, file_path)``.
    """
    from editor.Ironica.plugins.cpp.provider import CppProvider

    path = Path(tmp_path_factory.mktemp("sig")) / "sample.cpp"
    path.write_text(_SOURCE, encoding="utf-8")
    return CppProvider(), str(path)


def _at(provider_and_path, line: int, needle: str):
    """Ask for signature help with the caret just after *needle* on *line*.

    Args:
        provider_and_path: ``(provider, file_path)``.
        line: 0-based line.
        needle: Text the caret follows.

    Returns:
        The SignatureHelp, or None.
    """
    provider, path = provider_and_path
    text = _SOURCE
    column = text.split("\n")[line].index(needle) + len(needle)
    return provider.get_signature_help(text, line, column, file_path=path)


def _params(signature) -> list[str]:
    """Return the parameter texts of *signature*.

    Args:
        signature: A SignatureInformation.

    Returns:
        Each parameter's text.
    """
    return [signature.label[start:end] for start, end in signature.parameters]


class TestCppSignatureHelp:
    """libclang-backed signature help."""

    def test_capability_is_advertised(self, provider_and_path) -> None:
        """The C++ provider declares signature help."""
        assert provider_and_path[0].supports_signature_help() is True

    def test_all_viable_overloads_at_the_first_argument(
        self, provider_and_path
    ) -> None:
        """Both ``add`` overloads are offered while the first argument is typed."""
        result = _at(provider_and_path, 8, "add(1.0")
        assert result is not None
        labels = {signature.label for signature in result.signatures}
        assert "int add(int a, int b)" in labels
        assert "double add(double x, double y, double z = 0)" in labels
        assert result.active_parameter == 0

    def test_default_argument_and_active_parameter(self, provider_and_path) -> None:
        """At the third argument only the three-parameter overload remains."""
        result = _at(provider_and_path, 8, "add(1.0, 2.0, ")
        assert result is not None
        signature = result.signatures[0]
        assert _params(signature) == ["double x", "double y", "double z = 0"]
        assert result.active_parameter == 2

    def test_member_call_after_non_ascii_text(self, provider_and_path) -> None:
        """Member calls resolve; earlier non-ASCII text does not shift the column."""
        result = _at(provider_and_path, 7, 's.scale("é→x", ')
        assert result is not None
        assert _params(result.signatures[0]) == ["const char *label", "int factor"]
        assert result.active_parameter == 1

    def test_constructor_call(self, provider_and_path) -> None:
        """A direct-initialisation constructor call lists the constructors."""
        result = _at(provider_and_path, 7, "Shape s(")
        assert result is not None
        assert any(_params(sig) == ["int sides"] for sig in result.signatures)

    def test_statement_parentheses_return_none(self, provider_and_path) -> None:
        """``if (`` is not a call."""
        assert _at(provider_and_path, 9, "if (") is None


class _Chunk:
    """Minimal stand-in for a libclang completion chunk."""

    class _Kind:
        """Kind holder exposing ``name``."""

        def __init__(self, name: str) -> None:
            """Store the kind name."""
            self.name = name

    def __init__(self, kind: str, spelling: str = "", nested=None) -> None:
        """Create a chunk.

        Args:
            kind: Chunk kind name.
            spelling: Chunk text.
            nested: Child chunks of an ``Optional`` chunk.
        """
        self.kind = self._Kind(kind)
        self.spelling = spelling
        self.string = nested or []


class TestOverloadRendering:
    """Completion chunks become a label with exact parameter spans."""

    def test_nested_optional_chunks(self) -> None:
        """Default arguments inside nested optional chunks become parameters."""
        chunks = [
            _Chunk("ResultType", "void"),
            _Chunk("Text", "draw"),
            _Chunk("LeftParen", "("),
            _Chunk("Placeholder", "int x"),
            _Chunk(
                "Optional",
                nested=[
                    _Chunk("Comma", ", "),
                    _Chunk("CurrentParameter", "int y = 0"),
                    _Chunk(
                        "Optional",
                        nested=[
                            _Chunk("Comma", ", "),
                            _Chunk("Placeholder", "bool z = false"),
                        ],
                    ),
                ],
            ),
            _Chunk("RightParen", ")"),
        ]
        label, spans, active = overload_signature(chunks)
        assert label == "void draw(int x, int y = 0, bool z = false)"
        assert [label[start:end] for start, end in spans] == [
            "int x",
            "int y = 0",
            "bool z = false",
        ]
        assert active == 1
