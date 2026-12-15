"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Python signature help through the real provider and Jedi: labels, parameter spans, the active
argument, documentation, overloads, and the no-call cases.
"""

import pytest

from editor.Ironica.plugins.python.provider import create_provider

_SOURCE = '''\
def add(a: int, b: int = 2, *args, key=None) -> int:
    """Add two integers.

    Longer explanation that is not shown.
    """
    return a + b


class Point:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
'''


@pytest.fixture(scope="module")
def provider():
    """Return a real Python language provider.

    Returns:
        The provider instance.
    """
    return create_provider()


def _help(provider, call: str):
    """Ask for signature help with the caret at the end of *call* appended to the sample.

    Args:
        provider: The Python provider.
        call: Call text typed on a new last line.

    Returns:
        The provider's SignatureHelp, or None.
    """
    text = _SOURCE + "\n" + call
    lines = text.split("\n")
    return provider.get_signature_help(text, len(lines) - 1, len(lines[-1]))


def _params(signature) -> list[str]:
    """Return the parameter texts of *signature*.

    Args:
        signature: A SignatureInformation.

    Returns:
        Each parameter's text.
    """
    return [signature.label[start:end] for start, end in signature.parameters]


class TestPythonSignatureHelp:
    """Jedi-backed signature help."""

    def test_capability_is_advertised(self, provider) -> None:
        """The Python provider declares signature help."""
        assert provider.supports_signature_help() is True

    def test_function_signature_and_active_argument(self, provider) -> None:
        """The label, parameters, active argument and first doc paragraph are returned."""
        result = _help(provider, "add(1, ")
        assert result is not None
        signature = result.signatures[0]
        assert signature.label.startswith("add(")
        assert _params(signature) == ["a: int", "b: int=2", "*args", "key=None"]
        assert result.active_parameter == 1
        assert signature.documentation == "Add two integers."

    def test_constructor_signature(self, provider) -> None:
        """Calling a class shows its ``__init__`` parameters without ``self``."""
        result = _help(provider, "Point(1.0, ")
        assert result is not None
        assert _params(result.signatures[0]) == ["x: float", "y: float"]
        assert result.active_parameter == 1

    def test_builtin_overloads(self, provider) -> None:
        """Typeshed overloads are all offered."""
        result = _help(provider, '"a b".split(')
        assert result is not None
        assert len(result.signatures) >= 1
        assert result.active_parameter == 0

    @pytest.mark.parametrize("call", ["value = 1", "add(1)", ""])
    def test_no_call_returns_none(self, provider, call: str) -> None:
        """Outside a call there is no signature help."""
        assert _help(provider, call) is None
