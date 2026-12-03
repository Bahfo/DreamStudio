"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Tests that hover details carry parameter types, defaults and return types from real Jedi.
"""

from __future__ import annotations

import pytest

from editor.Ironica.plugins.python.domain_models import PythonContext
from editor.Ironica.plugins.python.jedi_adapter import (
    JediAdapter,
    _return_annotation,
    _split_rendered_param,
)

_SOURCE = (
    "def greet(name: str, times: int = 2, *rest: str, sep=lambda x: x, **extra) -> list[str]:\n"
    '    """Return greetings."""\n'
    "    return [name] * times\n"
    "\n"
    "greet\n"
)


class TestRenderedParameterSplitting:
    """Jedi's ``name: type=default`` text is split without breaking nested syntax."""

    @pytest.mark.parametrize(
        ("rendered", "expected"),
        [
            ("a: int", ("a", "int", None)),
            ('b: dict[str, int]={"k": 1}', ("b", "dict[str, int]", '{"k": 1}')),
            ("*args: str", ("*args", "str", None)),
            ("c=lambda x: x", ("c", None, "lambda x: x")),
            ('d: "Q"="a=b"', ("d", '"Q"', '"a=b"')),
            ("**kw", ("**kw", None, None)),
            ("", ("", None, None)),
        ],
    )
    def test_split(self, rendered, expected):
        """Annotation and default are taken at top level only."""
        assert _split_rendered_param(rendered) == expected

    @pytest.mark.parametrize(
        ("rendered", "expected"),
        [
            ("f(a: int, b=3) -> list[int]", "list[int]"),
            ('m(self, x: float=1.5) -> "K"', '"K"'),
            ('g(a=")")', None),
            ("CONSTANT = 42", None),
        ],
    )
    def test_return_annotation(self, rendered, expected):
        """The return type follows the closing parenthesis of the parameter list."""
        assert _return_annotation(rendered) == expected


class TestRealJediHover:
    """Hover over a real function reports its full typed signature."""

    def test_parameters_and_return_type_are_filled(self):
        """Types, defaults and the return annotation reach the hover model."""
        context = PythonContext(source_code=_SOURCE, line=5, column=2)

        details = JediAdapter().get_hover(context)

        assert details is not None
        assert details.name == "greet"
        assert details.return_type == "list[str]"
        assert [(p.name, p.type_hint, p.default_value) for p in details.parameters] == [
            ("name", "str", None),
            ("times", "int", "2"),
            ("rest", "str", None),
            ("sep", None, "lambda x: x"),
            ("extra", None, None),
        ]
