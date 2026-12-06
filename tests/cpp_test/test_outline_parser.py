"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

C/C++ File Outline: the lexical outline parser lists namespaces, types, functions, members,
aliases and macros with correct nesting and lines, tolerates mid-edit code, and is wired into the
outline backend through the C++ provider.
"""

from __future__ import annotations

import glob
import random
import textwrap
import time

import pytest

from editor.Ironica.plugins.cpp.outline_parser import parse_cpp_outline
from editor.Ironica.plugins.cpp.provider import CppProvider
from editor.utils.file_properties.outline import (
    OutlineNode,
    SymbolKind,
    build_outline,
    get_parser,
    register_parser,
    unregister_parser,
)


def _outline(source: str):
    """Parse dedented *source*."""
    return parse_cpp_outline(textwrap.dedent(source).lstrip("\n"))


def _find(node: OutlineNode, name: str) -> OutlineNode:
    """Return the first descendant of *node* called *name*."""
    for child in node.children:
        if child.name == name:
            return child
        try:
            return _find(child, name)
        except LookupError:
            continue
    raise LookupError(name)


def _names(node: OutlineNode) -> list[str]:
    """Return the names of *node*'s direct children."""
    return [child.name for child in node.children]


class TestScopesAndTypes:
    """Namespaces, classes, structs, unions and enums nest correctly."""

    def test_namespace_class_and_members_nest(self):
        """Members sit under their class, the class under its namespace."""
        result = _outline(
            """
            namespace app::core {
            class Widget : public Base {
            public:
                Widget();
                ~Widget();
                int size() const;
            private:
                int size_ = 0;
            };
            }
            """
        )
        assert not result.parse_failed
        namespace = result.root.children[0]
        assert (namespace.name, namespace.kind) == ("app::core", SymbolKind.NAMESPACE)
        widget = namespace.children[0]
        assert (widget.name, widget.kind, widget.detail) == ("Widget", SymbolKind.CLASS, "class")
        assert _names(widget) == ["Widget", "~Widget", "size", "size_"]
        assert [c.kind for c in widget.children] == [
            SymbolKind.METHOD,
            SymbolKind.METHOD,
            SymbolKind.METHOD,
            SymbolKind.VARIABLE,
        ]
        assert _find(widget, "size").detail == "() const"

    def test_lines_are_zero_based_and_span_bodies(self):
        """``line_start``/``line_end`` are 0-based and cover the whole body."""
        result = _outline(
            """
            // header
            struct Point {
                int x;
            };

            int add(int a,
                    int b) {
                return a + b;
            }
            """
        )
        point = _find(result.root, "Point")
        assert (point.line_start, point.line_end) == (1, 3)
        add = _find(result.root, "add")
        assert (add.kind, add.line_start, add.line_end) == (SymbolKind.FUNCTION, 5, 8)
        assert add.detail == "(int a, int b)"

    def test_enums_list_their_enumerators(self):
        """Scoped and plain enums are ENUM nodes with ENUM_MEMBER children."""
        result = _outline(
            """
            enum class Color : unsigned char { Red, Green = 2, Blue };
            enum Mode { MODE_A = 1 << 0, MODE_B = 1 << 1 };
            """
        )
        color = _find(result.root, "Color")
        assert (color.kind, color.detail) == (SymbolKind.ENUM, "enum class")
        assert _names(color) == ["Red", "Green", "Blue"]
        assert all(c.kind == SymbolKind.ENUM_MEMBER for c in color.children)
        assert _names(_find(result.root, "Mode")) == ["MODE_A", "MODE_B"]

    def test_anonymous_namespace_and_nested_types(self):
        """Anonymous namespaces and nested structs/unions are named sensibly."""
        result = _outline(
            """
            namespace {
            void hidden() {}
            }
            struct Outer {
                struct Inner { int x; };
                union { int i; float f; };
            };
            """
        )
        assert _names(result.root) == ["(anonymous namespace)", "Outer"]
        assert _names(_find(result.root, "(anonymous namespace)")) == ["hidden"]
        assert _names(_find(result.root, "Outer")) == ["Inner", "(anonymous union)"]

    def test_templates_and_specializations(self):
        """Template classes, specializations and out-of-line members are named fully."""
        result = _outline(
            """
            template <typename T, int N = 3>
            class Box {
                T get() const { return value; }
                T value;
            };
            template <>
            struct hash<Box<int>> {};
            template <typename T>
            T Box<T>::get() const { return value; }
            """
        )
        box = _find(result.root, "Box")
        assert box.detail == "template class"
        assert _names(box) == ["get", "value"]
        assert "hash<Box<int>>" in _names(result.root)
        method = _find(result.root, "Box<T>::get")
        assert method.kind == SymbolKind.METHOD

    def test_forward_declarations_are_skipped_without_eating_the_next_symbol(self):
        """``class Foo;`` adds nothing and the following declaration still appears."""
        result = _outline("class Foo;\nstruct Bar;\nint after();\n")
        assert _names(result.root) == ["after"]


class TestFunctionsAndMembers:
    """Functions, methods, operators and constructors."""

    def test_operators_constructors_and_pure_virtuals(self):
        """Operators, conversions, initializer lists and ``= 0``/``= default`` are methods."""
        result = _outline(
            """
            class Value {
            public:
                Value() : a_{1}, b_(2) {}
                explicit Value(int v);
                virtual void reset() = 0;
                Value(const Value&) = default;
                bool operator==(const Value& other) const;
                Value& operator()(int);
                operator bool() const noexcept;
            private:
                int a_;
                int b_;
            };
            """
        )
        value = _find(result.root, "Value")
        assert _names(value) == [
            "Value",
            "Value",
            "reset",
            "Value",
            "operator==",
            "operator()",
            "operator bool",
            "a_",
            "b_",
        ]

    def test_out_of_line_definitions_are_methods(self):
        """``Type::member`` definitions at namespace scope are METHOD nodes."""
        result = _outline(
            """
            void Engine::start() {}
            Engine::~Engine() = default;
            static int helper() { return 1; }
            """
        )
        kinds = {c.name: c.kind for c in result.root.children}
        assert kinds == {
            "Engine::start": SymbolKind.METHOD,
            "Engine::~Engine": SymbolKind.METHOD,
            "helper": SymbolKind.FUNCTION,
        }

    def test_function_bodies_are_not_opened(self):
        """Locals, lambdas and nested braces inside bodies do not leak into the outline."""
        result = _outline(
            """
            int run() {
                int local = 0;
                auto f = [](int x) { return x; };
                struct Local { int y; };
                if (local) { return 1; }
                return f(local);
            }
            int after = 0;
            """
        )
        assert _names(result.root) == ["run", "after"]
        assert result.root.children[0].children == []

    def test_qt_macros_do_not_break_the_class(self):
        """``Q_OBJECT``, ``Q_PROPERTY`` and ``signals:`` sections are handled."""
        result = _outline(
            """
            class Panel : public QWidget {
                Q_OBJECT
                Q_PROPERTY(int size READ size)
            public:
                int size() const;
            signals:
                void changed(int);
            };
            Q_DECLARE_METATYPE(Panel*)
            int tail();
            """
        )
        assert _names(_find(result.root, "Panel")) == ["size", "changed"]
        assert "tail" in _names(result.root)


class TestVariablesAliasesMacros:
    """Variables, constants, type aliases and macros."""

    def test_variables_and_constants(self):
        """Declarator lists, initializers, brace-init and constants are classified."""
        result = _outline(
            """
            constexpr int kLimit = 10;
            static const double kRatio = 0.5;
            std::map<int, std::vector<int>> registry;
            int a = 1, b{2}, c;
            const char* name = "x{";
            std::string s("hello");
            auto lambda = [](int x) { return x * 2; };
            int (*fp)(int, int);
            """
        )
        kinds = {c.name: c.kind for c in result.root.children}
        assert kinds == {
            "kLimit": SymbolKind.CONSTANT,
            "kRatio": SymbolKind.CONSTANT,
            "registry": SymbolKind.VARIABLE,
            "a": SymbolKind.VARIABLE,
            "b": SymbolKind.VARIABLE,
            "c": SymbolKind.VARIABLE,
            "name": SymbolKind.VARIABLE,
            "s": SymbolKind.VARIABLE,
            "lambda": SymbolKind.VARIABLE,
            "fp": SymbolKind.VARIABLE,
        }
        assert _find(result.root, "registry").detail == "std::map<int, std::vector<int>>"
        assert _find(result.root, "fp").detail == "int (*fp)(int, int)"

    def test_type_aliases(self):
        """``using``, ``typedef`` and ``typedef struct {...} Name`` produce types."""
        result = _outline(
            """
            using Callback = std::function<void(int)>;
            typedef unsigned long ulong_t;
            typedef void (*handler_t)(int);
            typedef struct { int x, y; } Point;
            using namespace std;
            """
        )
        assert _names(result.root) == ["Callback", "ulong_t", "handler_t", "Point"]
        assert _find(result.root, "Callback").kind == SymbolKind.TYPE_ALIAS
        assert _find(result.root, "Callback").detail == "std::function<void(int)>"
        assert _find(result.root, "Point").kind == SymbolKind.CLASS
        assert _names(_find(result.root, "Point")) == ["x", "y"]

    def test_macros_and_include_guards(self):
        """``#define`` symbols are listed; include guards and ``#include`` are not."""
        result = _outline(
            """
            #ifndef ENGINE_H
            #define ENGINE_H
            #include <vector>
            #define VERSION 3
            #define MAX(a, b) ((a) > (b) ? (a) : (b))
            int f();
            #endif
            """
        )
        assert _names(result.root) == ["VERSION", "MAX", "f"]
        assert _find(result.root, "VERSION").kind == SymbolKind.MACRO
        assert _find(result.root, "VERSION").detail == "3"
        assert _find(result.root, "MAX").detail == "(a, b)"


class TestLexicalRobustness:
    """Comments, literals, preprocessor branches and C files."""

    def test_braces_in_comments_and_literals_are_ignored(self):
        """Braces in strings, chars, raw strings and comments never change nesting."""
        result = _outline(
            """
            const char* a = "{";
            char b = '{';
            const char* c = R"x( { )x";
            /* { */ // {
            int after = 1;
            """
        )
        assert not result.parse_failed
        assert _names(result.root) == ["a", "b", "c", "after"]

    def test_only_the_first_live_preprocessor_branch_is_read(self):
        """``#if 0`` is skipped and ``#else`` branches do not unbalance braces."""
        result = _outline(
            """
            #if 0
            void dead() {
            #else
            void alive() {
            #endif
            }
            #ifdef WINDOWS
            int platform() {
            #else
            int platform(int) {
            #endif
                return 0;
            }
            """
        )
        assert not result.parse_failed
        assert _names(result.root) == ["alive", "platform"]

    def test_extern_c_blocks_are_transparent(self):
        """Declarations inside ``extern "C" { }`` appear at the enclosing level."""
        result = _outline('extern "C" {\nint c_api(void);\n}\nint after;\n')
        assert not result.parse_failed
        assert _names(result.root) == ["c_api", "after"]

    def test_plain_c_file(self):
        """A C file with structs, typedefs, globals and K&R-free functions is outlined."""
        result = _outline(
            """
            #include <stdio.h>
            struct node { int value; struct node* next; };
            typedef struct node node_t;
            static int counter = 0;
            int main(void) {
                printf("%d\\n", counter);
                return 0;
            }
            """
        )
        assert _names(result.root) == ["node", "node_t", "counter", "main"]

    def test_unbalanced_braces_flag_parse_failed_but_keep_symbols(self):
        """Mid-edit code is flagged so the panel keeps its last good outline."""
        unclosed = _outline("int a;\nvoid f() {\n  if (x) {\n\nint b;\n")
        assert unclosed.parse_failed
        assert _names(unclosed.root)[:2] == ["a", "f"]
        stray = _outline("int a;\n}\nint b;\n")
        assert stray.parse_failed
        assert _names(stray.root) == ["a", "b"]

    def test_empty_source(self):
        """Empty and whitespace-only sources give an empty, successful outline."""
        for source in ("", "   \n\t\n"):
            result = parse_cpp_outline(source)
            assert result.root.children == []
            assert not result.parse_failed

    def test_never_raises_on_truncated_real_headers(self):
        """Randomly truncated system headers (mid-edit shapes) never raise."""
        paths = glob.glob("/usr/include/c++/*/bits/stl_vector.h") + glob.glob(
            "/usr/include/stdio.h"
        )
        if not paths:
            pytest.skip("no system C/C++ headers available")
        rng = random.Random(1234)
        for path in paths[:2]:
            source = open(path, encoding="utf-8", errors="replace").read()
            for _ in range(60):
                cut = rng.randrange(len(source))
                end = rng.randrange(cut, min(len(source), cut + 4000) + 1)
                parse_cpp_outline(source[:cut] + source[end:])

    def test_real_header_is_outlined_quickly(self):
        """``std::vector``'s header yields its class and members well under a second."""
        paths = glob.glob("/usr/include/c++/*/bits/stl_vector.h")
        if not paths:
            pytest.skip("libstdc++ headers not installed")
        source = open(paths[0], encoding="utf-8", errors="replace").read()
        started = time.perf_counter()
        result = parse_cpp_outline(source)
        elapsed = time.perf_counter() - started
        assert not result.parse_failed
        vector = _find(result.root, "vector")
        assert vector.kind == SymbolKind.CLASS
        assert {"push_back", "size", "reserve"} <= set(_names(vector))
        assert elapsed < 1.0, f"outline took {elapsed:.2f}s"


class TestProviderIntegration:
    """The C++ provider exposes the parser to the outline backend."""

    def test_provider_supplies_outlines(self):
        """``has_outline`` is true and ``get_outline`` returns the parsed tree."""
        provider = CppProvider()
        assert provider.has_outline() is True
        result = provider.get_outline("int main() { return 0; }\n")
        assert _names(result.root) == ["main"]
        assert result.language == "cpp"

    def test_build_outline_uses_the_cpp_parser(self):
        """Registered like at startup, ``build_outline`` names the root after the file."""
        previous = get_parser("cpp")
        register_parser("cpp", CppProvider().get_outline)
        try:
            result = build_outline("struct S { int x; };\n", "cpp", filename="/w/shapes.h")
            assert result.root.name == "/w/shapes.h"
            assert _names(result.root) == ["S"]
        finally:
            if previous is None:
                unregister_parser("cpp")
            else:
                register_parser("cpp", previous)
