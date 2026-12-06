"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

C/C++ outline parser for the File Outline panel. A fast lexical parser (no libclang, no include
resolution) that lists namespaces, classes, structs, unions, enums, functions, methods, fields,
global variables, type aliases and macros, and stays usable while the file is mid-edit.
"""

from __future__ import annotations

import bisect
import re
from typing import Optional

from editor.utils.file_properties.outline import OutlineNode, OutlineResult, SymbolKind

LANGUAGE = "cpp"

# NOTE: whitespace is folded into the next match, and ``#`` can only start a directive in
# C/C++ outside literals and comments, so no line-start anchor is needed.
_TOKEN_RE = re.compile(
    r"""
    \s*(?:
     (?P<pp>\#(?:\\\r?\n|[^\n])*)
    |(?P<lc>//(?:\\\r?\n|[^\n])*)
    |(?P<bc>/\*.*?(?:\*/|\Z))
    |(?P<raw>(?:u8|[uUL])?R"(?P<delim>[^()\\\s"]{0,16})\(.*?\)(?P=delim)")
    |(?P<str>(?:u8|[uUL])?"(?:\\.|[^"\\\n])*"?)
    |(?P<chr>(?:u8|[uUL])?'(?:\\.|[^'\\\n])*'?)
    |(?P<id>[A-Za-z_$][\w$]*)
    |(?P<num>\.?\d(?:[\w.]|'(?=\w)|(?<=[eEpP])[+-])*)
    |(?P<op>::|->|\.\.\.|[^\s])
    )""",
    re.VERBOSE | re.DOTALL,
)

_DIRECTIVE_RE = re.compile(r"[ \t]*#[ \t]*(\w+)(.*)", re.DOTALL)
_DEFINE_RE = re.compile(r"[ \t]*([A-Za-z_]\w*)(\([^)]*\))?(.*)", re.DOTALL)
_COMMENT_RE = re.compile(
    r"/\*.*?\*/|//[^\n]*|^[ \t]*#(?:\\\r?\n|[^\n])*", re.DOTALL | re.MULTILINE
)
_WS_RE = re.compile(r"\s+")
_MACRO_NAME_RE = re.compile(r"^_*[A-Z][A-Z0-9_]*$")

_SKIPPED_KINDS = frozenset({"lc", "bc"})
_LITERAL_KINDS = frozenset({"str", "chr", "raw", "num"})

_CLASS_KEYS = frozenset({"class", "struct", "union", "enum"})
_ACCESS = frozenset(
    {"public", "private", "protected", "signals", "slots", "Q_SIGNALS", "Q_SLOTS"}
)
_ATTRIBUTE_FUNCS = frozenset(
    {"__attribute__", "__declspec", "alignas", "_Alignas", "__pragma", "_Pragma"}
)
_SKIP_STATEMENT = frozenset(
    {"static_assert", "_Static_assert", "friend", "asm", "__asm__", "__asm", "module", "import"}
)
_KEYWORDS = frozenset(
    {
        "alignas", "alignof", "and", "asm", "auto", "bool", "break", "case", "catch", "char",
        "char8_t", "char16_t", "char32_t", "class", "co_await", "co_return", "co_yield",
        "concept", "const", "consteval", "constexpr", "constinit", "const_cast", "continue",
        "decltype", "default", "delete", "do", "double", "dynamic_cast", "else", "enum",
        "explicit", "export", "extern", "false", "final", "float", "for", "friend", "goto",
        "if", "inline", "int", "long", "mutable", "namespace", "new", "noexcept", "not",
        "nullptr", "operator", "or", "override", "private", "protected", "public", "register",
        "reinterpret_cast", "requires", "restrict", "return", "short", "signed", "sizeof",
        "static", "static_assert", "static_cast", "struct", "switch", "template", "this",
        "thread_local", "throw", "true", "try", "typedef", "typeid", "typename", "union",
        "unsigned", "using", "virtual", "void", "volatile", "wchar_t", "while", "_Bool",
        "_Complex", "_Atomic", "_Noreturn", "_Thread_local", "__inline", "__inline__",
        "__restrict", "__restrict__", "__extension__", "__cdecl", "__stdcall", "__fastcall",
    }
)
_NON_NAME = _KEYWORDS | _ATTRIBUTE_FUNCS | frozenset(
    {"typeof", "__typeof__", "__typeof", "_Static_assert", "__asm__", "__asm"}
)

_MAX_DETAIL = 120


class _Token:
    """One significant source token.

    Attributes:
        kind: Token class (``id``, ``op``, ``num``, ``str``, ``chr``, ``raw``).
        text: Token text.
        start: Offset of the first character.
        end: Offset past the last character.
    """

    __slots__ = ("kind", "text", "start", "end")

    def __init__(self, kind: str, text: str, start: int, end: int) -> None:
        self.kind = kind
        self.text = text
        self.start = start
        self.end = end


class _CppOutlineParser:
    """Builds an outline tree from C/C++ source.

    Attributes:
        source: The source text.
        tokens: Significant tokens, with inactive preprocessor branches removed.
        macros: ``#define`` symbols found in active code.
        failed: ``True`` once unbalanced braces were seen.
    """

    def __init__(self, source: str) -> None:
        self.source = source
        self.failed = False
        self._line_starts = [0]
        for match in re.finditer("\n", source):
            self._line_starts.append(match.end())
        self.macros: list[OutlineNode] = []
        self.tokens: list[_Token] = self._tokenize()
        self._count = len(self.tokens)

    # ------------------------------------------------------------------
    # Lexing
    # ------------------------------------------------------------------

    def _tokenize(self) -> list[_Token]:
        """Split the source into significant tokens and collect macros.

        Only the first live branch of each ``#if``/``#elif``/``#else`` chain is kept (an
        ``#if 0`` branch counts as dead), so braces split across branches stay balanced.

        Returns:
            The token list.
        """
        tokens: list[_Token] = []
        stack: list[list[bool]] = []
        active = True
        guard_candidate = ""
        source = self.source
        for match in _TOKEN_RE.finditer(source):
            kind = match.lastgroup
            if kind == "delim":
                kind = "raw"
            if kind is None or kind in _SKIPPED_KINDS:
                continue
            start, end = match.span(kind)
            if kind == "pp":
                active, guard_candidate = self._directive(
                    source[start:end], start, stack, active, guard_candidate
                )
                continue
            if active:
                tokens.append(_Token(kind, source[start:end], start, end))
        return tokens

    def _directive(
        self, text: str, start: int, stack: list, active: bool, guard: str
    ) -> tuple[bool, str]:
        """Apply one preprocessor directive.

        Args:
            text: Directive text.
            start: Offset of the directive.
            stack: ``[parent_active, branch_taken, branch_active]`` frames.
            active: Whether code is currently live.
            guard: Name tested by a directly preceding ``#ifndef`` (include-guard check).

        Returns:
            The new ``(active, guard)`` pair.
        """
        match = _DIRECTIVE_RE.match(text)
        if match is None:
            return active, ""
        name, rest = match.group(1), match.group(2).strip()
        if name in ("if", "ifdef", "ifndef"):
            dead = name == "if" and rest.split("//")[0].strip() in ("0", "(0)")
            stack.append([active, not dead, active and not dead])
            return active and not dead, rest if name == "ifndef" else ""
        if name in ("elif", "elifdef", "elifndef", "else"):
            if not stack:
                return active, ""
            frame = stack[-1]
            if frame[1]:
                frame[2] = False
            else:
                frame[1] = True
                frame[2] = frame[0]
            return frame[2], ""
        if name == "endif":
            if stack:
                return stack.pop()[0], ""
            return active, ""
        if name == "define" and active:
            self._add_macro(rest, start, guard)
        return active, ""

    def _add_macro(self, body: str, start: int, guard: str) -> None:
        """Record a ``#define`` unless it is an include guard."""
        match = _DEFINE_RE.match(body)
        if match is None:
            return
        name, params, value = match.group(1), match.group(2) or "", match.group(3).strip()
        if name == guard and not params and not value:
            return
        line = self._line(start)
        self.macros.append(
            OutlineNode(
                name=name,
                kind=SymbolKind.MACRO,
                line_start=line,
                line_end=line,
                detail=_truncate(_clean(params or value)) or "macro",
            )
        )

    # ------------------------------------------------------------------
    # Token helpers
    # ------------------------------------------------------------------

    def _line(self, offset: int) -> int:
        """Return the zero-based line containing *offset*."""
        return bisect.bisect_right(self._line_starts, offset) - 1

    def _column(self, offset: int) -> int:
        """Return the zero-based column of *offset*."""
        return offset - self._line_starts[self._line(offset)]

    def _text(self, index: int) -> str:
        """Return the text of token *index*, or ``""`` past the end."""
        return self.tokens[index].text if 0 <= index < self._count else ""

    def _kind(self, index: int) -> str:
        """Return the kind of token *index*, or ``""`` past the end."""
        return self.tokens[index].kind if 0 <= index < self._count else ""

    def _token_line(self, index: int) -> int:
        """Return the line of token *index* (the last line for indexes past the end)."""
        if index >= self._count:
            return len(self._line_starts) - 1
        return self._line(self.tokens[max(index, 0)].start)

    def _slice(self, first: int, last: int) -> str:
        """Return the cleaned source text spanning tokens ``first..last`` (inclusive)."""
        if first > last or first >= self._count:
            return ""
        last = min(last, self._count - 1)
        return _clean(self.source[self.tokens[first].start : self.tokens[last].end])

    def _skip_group(self, index: int) -> int:
        """Skip a balanced ``()``, ``[]`` or ``{}`` group starting at *index*.

        Args:
            index: Index of the opening bracket.

        Returns:
            The index after the matching closing bracket (the token count at EOF).
        """
        opener = self._text(index)
        closer = {"(": ")", "[": "]", "{": "}"}[opener]
        depth = 0
        while index < self._count:
            text = self.tokens[index].text
            if text == opener:
                depth += 1
            elif text == closer:
                depth -= 1
                if depth == 0:
                    return index + 1
            index += 1
        if opener == "{":
            self.failed = True
        return self._count

    def _skip_angles(self, index: int) -> int:
        """Skip template arguments starting at the ``<`` at *index*.

        Returns:
            The index after the matching ``>``, or the index of a hard boundary
            (``;``, ``{``, ``}``) when the brackets do not close.
        """
        depth = 0
        while index < self._count:
            text = self.tokens[index].text
            if text == "<":
                depth += 1
            elif text == ">":
                depth -= 1
                if depth == 0:
                    return index + 1
            elif text in ("(", "["):
                index = self._skip_group(index)
                continue
            elif text in (";", "{", "}"):
                return index
            index += 1
        return self._count

    def _skip_statement(self, index: int) -> int:
        """Skip to the end of the statement at *index*.

        Returns:
            The index after its ``;`` or brace body, or the index of an enclosing ``}``.
        """
        while index < self._count:
            text = self.tokens[index].text
            if text == ";":
                return index + 1
            if text == "}":
                return index
            if text == "{":
                index = self._skip_group(index)
                return index + 1 if self._text(index) == ";" else index
            if text in ("(", "["):
                index = self._skip_group(index)
                continue
            index += 1
        return self._count

    def _skip_initializer(self, index: int) -> int:
        """Skip an initializer up to the next top-level ``,`` or ``;`` (or an enclosing ``}``)."""
        while index < self._count:
            text = self.tokens[index].text
            if text in (",", ";", "}"):
                return index
            if text in ("(", "[", "{"):
                index = self._skip_group(index)
                continue
            index += 1
        return self._count

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------

    def parse(self) -> OutlineNode:
        """Parse the whole file.

        Returns:
            The file root node.
        """
        root = OutlineNode(name="", kind=SymbolKind.FILE)
        index = 0
        while index < self._count:
            index = self._parse_scope(index, root, "file")
            if index < self._count:
                self.failed = True
                index += 1
        if self.macros:
            root.children.extend(self.macros)
            root.children.sort(key=lambda node: node.line_start)
        return root

    def _parse_scope(self, index: int, parent: OutlineNode, scope: str) -> int:
        """Parse declarations until the ``}`` closing this scope.

        Args:
            index: First token of the scope body.
            parent: Node that receives the declarations.
            scope: ``file``, ``namespace`` or ``class``.

        Returns:
            The index after the closing ``}`` (at file scope: the index of a stray ``}``).
        """
        while index < self._count:
            text = self.tokens[index].text
            if text == "}":
                if scope == "file":
                    return index
                return index + 1
            if text == ";":
                index += 1
                continue
            if text in _ACCESS:
                following = index + 1
                if self._text(following) in _ACCESS:
                    following += 1
                if self._text(following) == ":":
                    index = following + 1
                    continue
            next_index = self._parse_declaration(index, parent, scope)
            index = next_index if next_index > index else index + 1
        if scope != "file":
            self.failed = True
        return self._count

    def _parse_declaration(self, index: int, parent: OutlineNode, scope: str) -> int:
        """Parse one declaration or definition starting at *index*.

        Returns:
            The index after it.
        """
        template = False
        while index < self._count:
            text = self.tokens[index].text
            if text == "template":
                if self._text(index + 1) != "<":
                    return self._skip_statement(index)
                index = self._skip_angles(index + 1)
                template = True
                continue
            if text == "export":
                index += 1
                continue
            if text == "[" and self._text(index + 1) == "[":
                index = self._skip_group(index)
                continue
            if text in _ATTRIBUTE_FUNCS and self._text(index + 1) == "(":
                index = self._skip_group(index + 1)
                continue
            break
        if index >= self._count:
            return index

        token = self.tokens[index]
        text = token.text
        if text in ("}", ";"):
            return index
        skipped = self._skip_macro_invocation(index)
        if skipped is not None:
            return skipped
        if text == "namespace" or (text == "inline" and self._text(index + 1) == "namespace"):
            return self._parse_namespace(index + (text == "inline"), parent)
        if text == "extern" and self._kind(index + 1) == "str":
            if self._text(index + 2) == "{":
                inner = "class" if scope == "class" else "namespace"
                return self._parse_scope(index + 3, parent, inner)
            return self._parse_generic(index, parent, scope)
        if text in _SKIP_STATEMENT:
            return self._skip_statement(index)
        if text == "using":
            return self._parse_using(index, parent)
        if text == "typedef":
            return self._parse_typedef(index, parent)
        if text in _CLASS_KEYS:
            parsed = self._parse_class(index, template)
            if parsed is not None:
                end, node = parsed
                if node is None:
                    return end
                parent.children.append(node)
                return end if self._text(end) == "}" else self._skip_statement(end)
        if text == "{":
            return self._skip_group(index)
        return self._parse_generic(index, parent, scope)

    def _skip_macro_invocation(self, index: int) -> Optional[int]:
        """Skip an ALL_CAPS macro used as a statement without a semicolon (``Q_OBJECT``).

        Returns:
            The index after the invocation, or ``None`` when *index* is not one.
        """
        token = self.tokens[index]
        if token.kind != "id" or not _MACRO_NAME_RE.match(token.text) or len(token.text) < 2:
            return None
        line = self._token_line(index)
        after = index + 1
        if self._text(after) == "(":
            after = self._skip_group(after)
            if self._text(after) == ";":
                return after + 1
        if after >= self._count:
            return after
        if self._token_line(after) > line and self._text(after) not in (
            "(", ";", "{", "=", ":", "::", "<", ",", ")"
        ):
            return after
        return None

    def _parse_namespace(self, index: int, parent: OutlineNode) -> int:
        """Parse ``namespace a::b { ... }`` (or an alias / anonymous namespace)."""
        cursor = index + 1
        first_name = -1
        last_name = -1
        while cursor < self._count:
            text = self.tokens[cursor].text
            if self.tokens[cursor].kind == "id" or text in ("::", "inline"):
                if self.tokens[cursor].kind == "id" and text != "inline":
                    if first_name < 0:
                        first_name = last_name = cursor
                    elif self._text(cursor - 1) == "::" and last_name == cursor - 2:
                        last_name = cursor
                cursor += 1
                continue
            if text in ("(", "[") and self._kind(cursor - 1) == "id" or (
                text == "[" and self._text(cursor + 1) == "["
            ):
                # NOTE: attribute/visibility macros, e.g. ``namespace std _GLIBCXX_VISIBILITY(x)``.
                cursor = self._skip_group(cursor)
                continue
            break
        if self._text(cursor) != "{":
            return self._skip_statement(cursor)
        name = self._slice(first_name, last_name) if first_name >= 0 else ""
        anchor = first_name if first_name >= 0 else index
        node = OutlineNode(
            name=name or "(anonymous namespace)",
            kind=SymbolKind.NAMESPACE,
            line_start=self._token_line(anchor),
            col_start=self._column(self.tokens[anchor].start),
            detail="namespace",
        )
        parent.children.append(node)
        end = self._parse_scope(cursor + 1, node, "namespace")
        node.line_end = self._token_line(end - 1)
        return end

    def _parse_class(
        self, index: int, template: bool
    ) -> Optional[tuple[int, Optional[OutlineNode]]]:
        """Parse a class/struct/union/enum definition or forward declaration at *index*.

        Args:
            index: Index of the class key.
            template: Whether a ``template <...>`` prefix was consumed.

        Returns:
            ``(index_after, node)`` (``node`` is ``None`` for a forward declaration), or
            ``None`` when the tokens are an ordinary declaration using an elaborated type.
        """
        key = self.tokens[index].text
        is_enum = key == "enum"
        cursor = index + 1
        scoped = ""
        if is_enum and self._text(cursor) in ("class", "struct"):
            scoped = self._text(cursor)
            cursor += 1
        segments: list[tuple[int, int]] = []
        while cursor < self._count:
            token = self.tokens[cursor]
            if token.text == "[" and self._text(cursor + 1) == "[":
                cursor = self._skip_group(cursor)
                continue
            if self._text(cursor + 1) == "(" and (
                token.text in _ATTRIBUTE_FUNCS or _MACRO_NAME_RE.match(token.text)
            ):
                cursor = self._skip_group(cursor + 1)
                continue
            if token.kind == "id" and token.text not in ("final", "sealed"):
                if segments and self._text(cursor - 1) == "::":
                    segments[-1] = (segments[-1][0], cursor)
                else:
                    segments.append((cursor, cursor))
                cursor += 1
                if self._text(cursor) == "<":
                    cursor = self._skip_angles(cursor)
                    segments[-1] = (segments[-1][0], cursor - 1)
                continue
            if token.text == "::":
                cursor += 1
                continue
            break
        if self._text(cursor) in ("final", "sealed"):
            cursor += 1
        if self._text(cursor) == ":":
            cursor += 1
            while cursor < self._count and self._text(cursor) not in ("{", ";", "}", "="):
                if self._text(cursor) in ("(", "["):
                    cursor = self._skip_group(cursor)
                elif self._text(cursor) == "<":
                    cursor = self._skip_angles(cursor)
                else:
                    cursor += 1
        terminator = self._text(cursor)
        if terminator == ";" and len(segments) <= 1:
            return cursor + 1, None
        if terminator != "{":
            return None

        if segments:
            first, last = segments[-1]
            name = self._slice(first, last)
            anchor = first
        else:
            name = f"(anonymous {key})"
            anchor = index
        detail = f"{key} {scoped}".strip()
        if template:
            detail = f"template {detail}"
        node = OutlineNode(
            name=name,
            kind=SymbolKind.ENUM if is_enum else SymbolKind.CLASS,
            line_start=self._token_line(anchor),
            col_start=self._column(self.tokens[anchor].start),
            detail=detail,
        )
        if is_enum:
            end = self._parse_enum_body(cursor, node)
        else:
            end = self._parse_scope(cursor + 1, node, "class")
        node.line_end = self._token_line(end - 1)
        return end, node

    def _parse_enum_body(self, index: int, node: OutlineNode) -> int:
        """Add the enumerators of the ``{`` body at *index* to *node*.

        Returns:
            The index after the closing ``}``.
        """
        cursor = index + 1
        expect_name = True
        while cursor < self._count:
            token = self.tokens[cursor]
            if token.text == "}":
                return cursor + 1
            if token.text == ",":
                expect_name = True
                cursor += 1
                continue
            if token.text in ("(", "[", "{"):
                cursor = self._skip_group(cursor)
                continue
            if expect_name and token.kind == "id":
                node.children.append(
                    OutlineNode(
                        name=token.text,
                        kind=SymbolKind.ENUM_MEMBER,
                        line_start=self._token_line(cursor),
                        line_end=self._token_line(cursor),
                        col_start=self._column(token.start),
                        detail=node.name,
                    )
                )
                expect_name = False
            cursor += 1
        self.failed = True
        return self._count

    def _parse_using(self, index: int, parent: OutlineNode) -> int:
        """Parse ``using Name = Type;`` (other ``using`` forms are skipped)."""
        name_index = index + 1
        if self._kind(name_index) == "id" and self._text(name_index) != "namespace":
            cursor = name_index + 1
            while self._text(cursor) == "[" and self._text(cursor + 1) == "[":
                cursor = self._skip_group(cursor)
            if self._text(cursor) == "=":
                end = self._skip_statement(cursor)
                type_end = end - 2 if self._text(end - 1) == ";" else end - 1
                self._add_alias(parent, name_index, self._slice(cursor + 1, type_end))
                return end
        return self._skip_statement(index)

    def _parse_typedef(self, index: int, parent: OutlineNode) -> int:
        """Parse a ``typedef``, including ``typedef struct {...} Name;``."""
        cursor = index + 1
        if self._text(cursor) in _CLASS_KEYS:
            parsed = self._parse_class(cursor, False)
            if parsed is not None and parsed[1] is not None:
                end, node = parsed
                names = self._declarator_names(end)
                if node.name.startswith("(anonymous") and names:
                    node.name = self.tokens[names[0]].text
                    names = names[1:]
                parent.children.append(node)
                for name_index in names:
                    if self.tokens[name_index].text != node.name:
                        self._add_alias(parent, name_index, node.name)
                return self._skip_statement(end)
        end = self._skip_statement(index)
        last = end - 2 if self._text(end - 1) == ";" else end - 1
        name_index = self._function_pointer_name(index + 1, last)
        if name_index >= 0:
            self._add_alias(parent, name_index, self._slice(index + 1, last))
            return end
        name_index = self._last_name(index + 1, last)
        if name_index >= 0:
            self._add_alias(parent, name_index, self._slice(index + 1, name_index - 1))
        return end

    def _declarator_names(self, index: int) -> list[int]:
        """Return the declarator names between *index* and the next ``;`` (after a body)."""
        names: list[int] = []
        cursor = index
        depth = 0
        while cursor < self._count and self._text(cursor) not in (";", "}"):
            text = self._text(cursor)
            if text in ("(", "["):
                depth += 1
            elif text in (")", "]"):
                depth -= 1
            elif depth <= 0 and self._kind(cursor) == "id" and text not in _NON_NAME:
                names.append(cursor)
            cursor += 1
        return names

    def _add_alias(self, parent: OutlineNode, name_index: int, target: str) -> None:
        """Add a type-alias node named by token *name_index*."""
        token = self.tokens[name_index]
        line = self._token_line(name_index)
        parent.children.append(
            OutlineNode(
                name=token.text,
                kind=SymbolKind.TYPE_ALIAS,
                line_start=line,
                line_end=line,
                col_start=self._column(token.start),
                detail=_truncate(target),
            )
        )

    def _function_pointer_name(self, first: int, last: int) -> int:
        """Return the name inside a ``(*name)`` declarator in ``first..last``, or ``-1``."""
        cursor = first
        while cursor <= last:
            if self._text(cursor) == "(" and self._text(cursor + 1) in ("*", "&", "^"):
                probe = cursor + 1
                while probe <= last and self._text(probe) != ")":
                    if self._kind(probe) == "id" and self._text(probe) not in _NON_NAME:
                        return probe
                    probe += 1
            cursor += 1
        return -1

    def _last_name(self, first: int, last: int) -> int:
        """Return the last top-level identifier in ``first..last`` that can be a name."""
        found = -1
        cursor = first
        while cursor <= last:
            text = self._text(cursor)
            if text in ("(", "["):
                cursor = self._skip_group(cursor)
                continue
            if text == "<" and self._kind(cursor - 1) == "id":
                cursor = self._skip_angles(cursor)
                continue
            if self._kind(cursor) == "id" and text not in _NON_NAME:
                found = cursor
            cursor += 1
        return found

    def _parse_generic(self, index: int, parent: OutlineNode, scope: str) -> int:
        """Parse a function or variable declaration starting at *index*.

        Returns:
            The index after the declaration.
        """
        segment_start = index
        type_detail = ""
        first_segment = True
        while segment_start < self._count:
            head = self._scan_head(segment_start)
            terminator_index, candidate, pointer_name = head
            terminator = self._text(terminator_index)
            if candidate is not None and pointer_name < 0 and not self._is_variable_call(
                candidate, terminator, segment_start, first_segment
            ):
                return self._finish_function(
                    parent, scope, segment_start, candidate, terminator_index
                )
            if (
                candidate is not None
                and candidate[0] == segment_start
                and _MACRO_NAME_RE.match(self.tokens[segment_start].text)
            ):
                return self._skip_statement(segment_start)
            last = terminator_index - 1
            name_index = pointer_name
            if name_index < 0:
                name_index = self._last_name(segment_start, last)
            if name_index >= 0 and (not first_segment or name_index > segment_start):
                if pointer_name >= 0:
                    type_detail = self._slice(segment_start, last)
                elif first_segment:
                    type_detail = self._slice(segment_start, name_index - 1)
                if scope in ("file", "namespace", "class"):
                    self._add_variable(parent, name_index, type_detail, segment_start, last)
            first_segment = False

            if terminator == ";":
                return terminator_index + 1
            if terminator in ("}", ""):
                return terminator_index
            cursor = terminator_index
            if terminator == "{":
                cursor = self._skip_group(cursor)
                cursor = self._skip_initializer(cursor)
            elif terminator in ("=", ":"):
                cursor = self._skip_initializer(cursor + 1)
            if self._text(cursor) == ",":
                segment_start = cursor + 1
                continue
            if self._text(cursor) == ";":
                return cursor + 1
            return cursor
        return self._count

    def _scan_head(self, index: int) -> tuple[int, Optional[tuple[int, int]], int]:
        """Scan a declarator head up to its terminator.

        Args:
            index: First token of the head.

        Returns:
            ``(terminator_index, candidate, pointer_name)``: the index of the first top-level
            ``;``, ``{``, ``}``, ``=``, ``:`` or ``,``; the ``(name_start, paren_index)`` of the
            last function-declarator candidate (or ``None``); and the name index of a
            ``(*name)`` declarator (or ``-1``).
        """
        cursor = index
        candidate: Optional[tuple[int, int]] = None
        pointer_name = -1
        angle_depth = 0
        while cursor < self._count:
            token = self.tokens[cursor]
            text = token.text
            if text == ";":
                return cursor, candidate, pointer_name
            if text in ("{", "}"):
                return cursor, candidate, pointer_name
            if angle_depth == 0 and text in ("=", ":", ","):
                return cursor, candidate, pointer_name
            if text == "operator" and angle_depth == 0:
                probe = cursor + 1
                if self._text(probe) == "(" and self._text(probe + 1) == ")":
                    probe += 2
                elif self._text(probe) == "[" and self._text(probe + 1) == "]":
                    probe += 2
                while probe < self._count and self._text(probe) not in ("(", ";", "{", "}"):
                    probe += 1
                if self._text(probe) == "(":
                    candidate = (self._qualified_start(cursor), probe)
                    cursor = self._skip_group(probe)
                    continue
                cursor = probe
                continue
            if text == "<" and angle_depth == 0 and token.kind == "op":
                if self._kind(cursor - 1) == "id" and self._text(cursor - 1) not in _NON_NAME:
                    angle_depth = 1
                    cursor += 1
                    continue
            if angle_depth:
                if text == "<":
                    angle_depth += 1
                elif text == ">":
                    angle_depth -= 1
                elif text in ("(", "["):
                    cursor = self._skip_group(cursor)
                    continue
                cursor += 1
                continue
            if text == "(":
                previous = cursor - 1
                name_end = -1
                if previous >= index:
                    prev_token = self.tokens[previous]
                    if prev_token.kind == "id" and prev_token.text not in _NON_NAME:
                        name_end = previous
                    elif prev_token.text == ">":
                        opener = self._matching_angle(previous)
                        if opener > index and self._kind(opener - 1) == "id":
                            name_end = previous
                if self._text(cursor + 1) in ("*", "&", "^") and name_end < 0:
                    inner = self._function_pointer_name(cursor, self._skip_group(cursor) - 1)
                    if inner >= 0:
                        pointer_name = inner
                elif name_end >= 0:
                    candidate = (self._qualified_start(name_end), cursor)
                cursor = self._skip_group(cursor)
                continue
            if text == "[":
                cursor = self._skip_group(cursor)
                continue
            cursor += 1
        return self._count, candidate, pointer_name

    def _matching_angle(self, index: int) -> int:
        """Return the index of the ``<`` matching the ``>`` at *index* (``-1`` if none)."""
        depth = 0
        while index >= 0:
            text = self.tokens[index].text
            if text == ">":
                depth += 1
            elif text == "<":
                depth -= 1
                if depth == 0:
                    return index
            elif text in (";", "{", "}"):
                return -1
            index -= 1
        return -1

    def _qualified_start(self, name_end: int) -> int:
        """Walk back from the name token at *name_end* over ``A<T>::B::~`` qualifiers."""
        start = name_end
        if self._text(start) == ">":
            opener = self._matching_angle(start)
            start = opener - 1 if opener > 0 else start
        while True:
            if self._text(start - 1) == "~":
                start -= 1
            if self._text(start - 1) != "::":
                break
            before = start - 2
            if self._text(before) == ">":
                opener = self._matching_angle(before)
                if opener <= 0:
                    break
                before = opener - 1
            if self._kind(before) == "id" and self._text(before) not in _NON_NAME:
                start = before
                continue
            start -= 1
            break
        return start

    def _is_variable_call(
        self, candidate: tuple[int, int], terminator: str, start: int, first: bool
    ) -> bool:
        """Return ``True`` when ``name(args)`` is a direct-initialized variable.

        ``int x(5);`` and ``std::string s("a");`` are variables, while ``int f(int);`` is
        a function declaration. A trailing ``,`` also marks a variable list.
        """
        if not first or terminator == ",":
            return True
        if terminator != ";":
            return False
        paren = candidate[1]
        first_arg = paren + 1
        if self._text(first_arg) == ")":
            return False
        return self._kind(first_arg) in _LITERAL_KINDS or self._text(first_arg) in (
            "{", "&", "-", "!", "nullptr", "true", "false", "this",
        )

    def _finish_function(
        self,
        parent: OutlineNode,
        scope: str,
        start: int,
        candidate: tuple[int, int],
        terminator_index: int,
    ) -> int:
        """Add a function node and skip its body.

        Returns:
            The index after the declaration or definition.
        """
        name_start, paren = candidate
        name = self._slice(name_start, paren - 1)
        terminator = self._text(terminator_index)
        if name_start == start and terminator == ";" and _MACRO_NAME_RE.match(
            self.tokens[name_start].text
        ) and "::" not in name:
            return terminator_index + 1
        if scope == "class" or "::" in name:
            kind = SymbolKind.METHOD
        else:
            kind = SymbolKind.FUNCTION
        node = OutlineNode(
            name=name,
            kind=kind,
            line_start=self._token_line(name_start),
            col_start=self._column(self.tokens[name_start].start),
            detail=_truncate(self._slice(paren, terminator_index - 1)),
        )
        parent.children.append(node)

        cursor = terminator_index
        if terminator == ":":
            cursor = self._skip_constructor_initializers(cursor + 1)
        elif terminator == "=":
            end = self._skip_statement(cursor)
            node.line_end = self._token_line(end - 1)
            return end
        if self._text(cursor) == "{":
            end = self._skip_group(cursor)
            node.line_end = self._token_line(end - 1)
            if self._text(end) == ";":
                end += 1
            return end
        node.line_end = self._token_line(cursor)
        if self._text(cursor) == ";":
            return cursor + 1
        return cursor

    def _skip_constructor_initializers(self, index: int) -> int:
        """Skip a constructor's member-initializer list.

        Returns:
            The index of the body's ``{`` (or of the terminator that ended the list).
        """
        cursor = index
        while cursor < self._count:
            text = self._text(cursor)
            if text in ("(", "["):
                cursor = self._skip_group(cursor)
                continue
            if text == "{":
                if self._kind(cursor - 1) == "id" or self._text(cursor - 1) == ">":
                    cursor = self._skip_group(cursor)
                    continue
                return cursor
            if text == "<" and self._kind(cursor - 1) == "id":
                cursor = self._skip_angles(cursor)
                continue
            if text in (";", "}"):
                return cursor
            cursor += 1
        return self._count

    def _add_variable(
        self, parent: OutlineNode, name_index: int, type_detail: str, start: int, last: int
    ) -> None:
        """Add a variable or constant node."""
        token = self.tokens[name_index]
        head = {self._text(i) for i in range(start, name_index)}
        is_constant = (
            "constexpr" in head
            or "constinit" in head
            or ("const" in head and "*" not in head)
            or (token.text.isupper() and len(token.text) > 1)
        )
        line = self._token_line(name_index)
        parent.children.append(
            OutlineNode(
                name=token.text,
                kind=SymbolKind.CONSTANT if is_constant else SymbolKind.VARIABLE,
                line_start=line,
                line_end=line,
                col_start=self._column(token.start),
                detail=_truncate(type_detail),
            )
        )


def _clean(text: str) -> str:
    """Remove comments and collapse whitespace in *text*."""
    return _WS_RE.sub(" ", _COMMENT_RE.sub(" ", text)).strip()


def _truncate(text: str) -> str:
    """Shorten *text* to the outline detail limit."""
    text = text.strip()
    if len(text) <= _MAX_DETAIL:
        return text
    return text[: _MAX_DETAIL - 1].rstrip() + "…"


def parse_cpp_outline(source_code: str) -> OutlineResult:
    """Parse C/C++ source into an outline tree.

    Args:
        source_code: The file contents.

    Returns:
        The outline. ``parse_failed`` is set when the braces do not balance (typically
        mid-edit), so the panel can keep showing the last good outline.
    """
    root = OutlineNode(name="", kind=SymbolKind.FILE)
    if not source_code or not source_code.strip():
        return OutlineResult(root=root, language=LANGUAGE)
    parser = _CppOutlineParser(source_code)
    root = parser.parse()
    return OutlineResult(root=root, language=LANGUAGE, parse_failed=parser.failed)
