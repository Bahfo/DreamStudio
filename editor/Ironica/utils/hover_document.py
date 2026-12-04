"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Structured hover documentation: parses the Markdown that language providers return for hovers
(signature block, parameter list, return type, docstring) and docstring sections (Google, reST
and NumPy styles), then renders it as a definition block plus a labelled sections table.
"""

from __future__ import annotations

import html
import keyword
import re
from dataclasses import dataclass, field
from typing import Optional

from PyQt6.QtGui import QTextDocument

_FENCE_RE = re.compile(r"\A\s*```(\w*)\n(.*?)\n```\s*", re.DOTALL)
_PARAMS_HEADER_RE = re.compile(r"^###\s+Parameters\s*\(\d+\)\s*$", re.MULTILINE)
_PY_PARAM_RE = re.compile(
    r"^-\s+\*\*(?P<name>[^*]+)\*\*\s*(?:`(?P<type>[^`]*)`)?(?:\s*=\s*`(?P<default>[^`]*)`)?\s*$"
)
_RAW_PARAM_RE = re.compile(r"^-\s+`(?P<decl>[^`]+)`\s*$")
_RETURNS_RE = re.compile(r"^\*\*Returns:\*\*\s*`(?P<type>[^`]*)`\s*$")
_NO_DOC_RE = re.compile(r"^\*(?P<kind>.+?)\s+—\s+no documentation available\.\*$")

_SECTION_ALIASES = {
    "args": "params",
    "arguments": "params",
    "parameters": "params",
    "params": "params",
    "keyword args": "params",
    "keyword arguments": "params",
    "other parameters": "params",
    "returns": "returns",
    "return": "returns",
    "yields": "yields",
    "yield": "yields",
    "raises": "raises",
    "raise": "raises",
    "exceptions": "raises",
    "attributes": "attributes",
    "example": "example",
    "examples": "example",
    "note": "note",
    "notes": "note",
    "see also": "see also",
    "warning": "warning",
    "warnings": "warning",
    "todo": "todo",
}
_SECTION_LABELS = {
    "params": "Params:",
    "returns": "Returns:",
    "yields": "Yields:",
    "raises": "Raises:",
    "attributes": "Attributes:",
    "example": "Example:",
    "note": "Note:",
    "see also": "See also:",
    "warning": "Warning:",
    "todo": "Todo:",
}
_GOOGLE_HEADER_RE = re.compile(r"^(?P<title>[A-Za-z][A-Za-z ]*?)\s*:\s*$")
_GOOGLE_ITEM_RE = re.compile(
    r"^(?P<name>\*{0,2}[\w.]+)\s*(?:\((?P<type>[^)]*)\))?\s*:\s*(?P<desc>.*)$"
)
_REST_FIELD_RE = re.compile(
    r"^:(?P<field>param|parameter|arg|argument|key|keyword|type|returns?|rtype|raises?|except|exception)"
    r"(?:\s+(?P<a>[^:]+?))?\s*:\s*(?P<desc>.*)$"
)
_NUMPY_RULE_RE = re.compile(r"^-{3,}\s*$")
_SIGNATURE_LINE_RE = re.compile(r"^[A-Za-z_][\w.]*\(.*\)\s*(->\s*.+)?$")

_CPP_KEYWORDS = frozenset(
    "auto bool break case catch char class const constexpr continue default delete do double "
    "else enum explicit extern false float for friend goto if inline int long mutable namespace "
    "new noexcept nullptr operator override private protected public register return short "
    "signed sizeof static struct switch template this throw true try typedef typename union "
    "unsigned using virtual void volatile while final".split()
)


@dataclass
class HoverParam:
    """One parameter row.

    Attributes:
        name: Parameter name (or the full declaration when the provider gives only that).
        type: Type text.
        default: Default value text.
        description: Description from the docstring.
    """

    name: str
    type: str = ""
    default: str = ""
    description: str = ""


@dataclass
class HoverDocument:
    """Hover content split into renderable parts.

    Attributes:
        name: Symbol name.
        kind: Symbol kind (``Function``, ``Class``...).
        signature: Signature code, without the fence.
        language: Signature language from the fence (``python``, ``cpp``).
        params: Parameters with types, defaults and descriptions.
        returns: Return type.
        returns_description: Return value description.
        raises: ``(exception, description)`` pairs.
        sections: Other docstring sections as ``(label, text)``.
        description: Prose description (plain docstring text).
        fallback_markdown: Markdown shown as-is when the body has no recognised structure.
    """

    name: str = ""
    kind: str = ""
    signature: str = ""
    language: str = ""
    params: list[HoverParam] = field(default_factory=list)
    returns: str = ""
    returns_description: str = ""
    raises: list[tuple[str, str]] = field(default_factory=list)
    sections: list[tuple[str, str]] = field(default_factory=list)
    description: str = ""
    fallback_markdown: Optional[str] = None


def plain_title(value: str) -> str:
    """Return a compact plain-text title from a Markdown heading.

    Args:
        value: Title Markdown.

    Returns:
        The heading text without Markdown syntax.
    """
    text = (value or "").strip()
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, count=1)
    text = re.sub(r"!\[([^]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(`{1,3})(.*?)\1", r"\2", text, flags=re.DOTALL)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"\*(.*?)\*", r"\1", text)
    text = re.sub(r"~~(.*?)~~", r"\1", text)
    return " ".join(re.sub(r"[*~]", "", text).split())


def split_name_kind(title: str) -> tuple[str, str]:
    """Split a ``Name (Kind)`` title into its parts.

    Args:
        title: Plain title.

    Returns:
        ``(name, kind)``; *kind* is empty when the title carries none.
    """
    text = (title or "").strip()
    match = re.match(r"^(.*?)\s*\(([^()]*)\)\s*$", text)
    if match:
        name, kind = match.group(1).strip(), match.group(2).strip()
        if name and kind and len(kind) <= 24:
            return name, kind
    return text, ""


def parse_hover(title_markdown: str, body_markdown: str) -> HoverDocument:
    """Parse provider hover Markdown into a :class:`HoverDocument`.

    Args:
        title_markdown: Title Markdown (``## name (Kind)``).
        body_markdown: Body Markdown.

    Returns:
        The structured document; unrecognised bodies land in ``fallback_markdown``.
    """
    name, kind = split_name_kind(plain_title(title_markdown) or "Documentation")
    doc = HoverDocument(name=name, kind=kind)
    body = (body_markdown or "").strip()

    fence = _FENCE_RE.match(body)
    if fence:
        doc.language = fence.group(1).lower()
        doc.signature = fence.group(2).strip()
        body = body[fence.end() :]

    head, sep, tail = body.partition("\n---\n")
    if not sep and body.startswith("---\n"):
        head, tail = "", body[4:]
    recognised = bool(fence)
    for raw_line in head.splitlines():
        line = raw_line.strip()
        if not line or _PARAMS_HEADER_RE.match(line):
            recognised = recognised or bool(line)
            continue
        param = _PY_PARAM_RE.match(line)
        if param:
            doc.params.append(
                HoverParam(
                    name=param.group("name").strip(),
                    type=(
                        ""
                        if (param.group("type") or "") == "any"
                        else param.group("type") or ""
                    ),
                    default=param.group("default") or "",
                )
            )
            recognised = True
            continue
        raw = _RAW_PARAM_RE.match(line)
        if raw:
            doc.params.append(HoverParam(name=raw.group("decl").strip()))
            recognised = True
            continue
        returns = _RETURNS_RE.match(line)
        if returns:
            doc.returns = returns.group("type").strip()
            recognised = True
            continue
        if _NO_DOC_RE.match(line):
            recognised = True
            continue
        if not sep:
            break
        recognised = False
        break

    if not recognised:
        doc.fallback_markdown = body_markdown or ""
        return doc

    if sep or (not head.strip() and tail):
        _apply_docstring(doc, tail.strip())
    return doc


def _apply_docstring(doc: HoverDocument, text: str) -> None:
    """Fill description and sections of *doc* from a docstring."""
    description, sections = parse_docstring(text)
    doc.description = description
    by_name = {p.name.lstrip("*"): p for p in doc.params}
    for key, entries, prose in sections:
        if key == "params":
            for name, type_text, desc in entries:
                target = by_name.get(name.lstrip("*"))
                if target is None:
                    target = HoverParam(name=name, type=type_text)
                    doc.params.append(target)
                    by_name[name.lstrip("*")] = target
                if type_text and not target.type:
                    target.type = type_text
                target.description = desc
        elif key in ("returns", "yields"):
            text_value = prose or " ".join(
                f"{n}: {d}" if d else n for n, _t, d in entries
            )
            if key == "returns" and entries and not prose:
                first_name, first_type, first_desc = entries[0]
                if first_desc and not first_type and len(entries) == 1:
                    if not doc.returns:
                        doc.returns = first_name
                    text_value = first_desc
            if key == "returns":
                doc.returns_description = text_value.strip()
            else:
                doc.sections.append((_SECTION_LABELS[key], text_value.strip()))
        elif key == "raises":
            for name, _type_text, desc in entries:
                doc.raises.append((name, desc))
            if prose and not entries:
                doc.raises.append((prose.strip(), ""))
        else:
            label = _SECTION_LABELS.get(key, key.title() + ":")
            body = prose or "\n".join(f"{n}: {d}" if d else n for n, _t, d in entries)
            doc.sections.append((label, body.strip()))


def parse_docstring(text: str) -> tuple[str, list[tuple[str, list, str]]]:
    """Split a docstring into its prose description and its sections.

    Google (``Args:`` + indented items), reST (``:param x:``) and NumPy (``Parameters`` +
    ``----------``) styles are recognised.

    Args:
        text: Docstring text.

    Returns:
        ``(description, [(section key, [(name, type, description)], prose), ...])``.
    """
    lines = (text or "").replace("\t", "    ").splitlines()
    description: list[str] = []
    sections: list[tuple[str, list, str]] = []
    rest: dict[str, list] = {"params": [], "returns": [], "raises": []}
    rest_types: dict[str, str] = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        rest_match = _REST_FIELD_RE.match(stripped)
        if rest_match:
            field_name = rest_match.group("field")
            argument = (rest_match.group("a") or "").strip()
            desc = rest_match.group("desc").strip()
            index += 1
            while (
                index < len(lines)
                and lines[index].startswith((" ", "\t"))
                and lines[index].strip()
            ):
                desc += " " + lines[index].strip()
                index += 1
            if field_name in (
                "param",
                "parameter",
                "arg",
                "argument",
                "key",
                "keyword",
            ):
                parts = argument.split()
                rest["params"].append(
                    (parts[-1] if parts else argument, " ".join(parts[:-1]), desc)
                )
            elif field_name == "type":
                rest_types[argument] = desc
            elif field_name in ("returns", "return"):
                rest["returns"].append(desc)
            elif field_name == "rtype":
                rest_types["return"] = desc
            else:
                rest["raises"].append((argument or desc, desc if argument else ""))
            continue

        header = _section_header(lines, index)
        if header is not None:
            key, skip = header
            index += skip
            entries, prose, index = _collect_section(lines, index, key)
            sections.append((key, entries, prose))
            continue
        description.append(line)
        index += 1

    if rest["params"]:
        sections.append(
            (
                "params",
                [(n, t or rest_types.get(n, ""), d) for n, t, d in rest["params"]],
                "",
            )
        )
    if rest["returns"]:
        sections.append(("returns", [], " ".join(rest["returns"])))
    if rest["raises"]:
        sections.append(("raises", rest["raises"], ""))
    return _reflow(description), sections


def _section_header(lines: list[str], index: int) -> Optional[tuple[str, int]]:
    """Return ``(section key, lines consumed)`` when *index* starts a docstring section."""
    stripped = lines[index].strip()
    google = _GOOGLE_HEADER_RE.match(stripped)
    if google:
        key = _SECTION_ALIASES.get(google.group("title").lower())
        if key:
            return key, 1
    if index + 1 < len(lines) and _NUMPY_RULE_RE.match(lines[index + 1].strip()):
        key = _SECTION_ALIASES.get(stripped.lower())
        if key:
            return key, 2
    return None


def _collect_section(lines: list[str], index: int, key: str) -> tuple[list, str, int]:
    """Read the body of one section until the next header or a dedent to column 0."""
    entries: list[list[str]] = []
    prose: list[str] = []
    item_indent: Optional[int] = None
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            if prose:
                prose.append("")
            index += 1
            continue
        indent = len(line) - len(line.lstrip())
        if _section_header(lines, index) is not None or (
            indent == 0 and key != "example" and item_indent not in (None, 0)
        ):
            break
        numpy_item = re.match(r"^(?P<name>[\w*.]+)\s+:\s+(?P<type>.+)$", stripped)
        item = (
            _GOOGLE_ITEM_RE.match(stripped)
            if key in ("params", "raises", "attributes", "returns", "yields")
            and numpy_item is None
            else None
        )
        if item is not None and (item_indent is None or indent <= item_indent):
            item_indent = indent if item_indent is None else item_indent
            entries.append(
                [
                    item.group("name"),
                    item.group("type") or "",
                    item.group("desc").strip(),
                ]
            )
        elif (
            numpy_item is not None
            and key in ("params", "attributes")
            and (item_indent is None or indent <= item_indent)
        ):
            item_indent = indent if item_indent is None else item_indent
            entries.append(
                [numpy_item.group("name"), numpy_item.group("type").strip(), ""]
            )
        elif entries and item_indent is not None and indent > item_indent:
            entries[-1][2] = (entries[-1][2] + " " + stripped).strip()
        else:
            prose.append(stripped)
        index += 1
    return [tuple(e) for e in entries], _reflow(prose), index


def is_signature_block(paragraph: str) -> bool:
    """Return ``True`` when every line of *paragraph* is a call signature (kept as code).

    Args:
        paragraph: Paragraph text.

    Returns:
        Whether the paragraph should render as monospace lines.
    """
    lines = [line.strip() for line in paragraph.strip().split("\n") if line.strip()]
    return bool(lines) and all(_SIGNATURE_LINE_RE.match(line) for line in lines)


def _reflow(lines: list[str]) -> str:
    """Join wrapped prose lines into paragraphs, keeping list items and indented lines apart."""
    paragraphs: list[list[str]] = []
    current: list[str] = []
    base_indent: Optional[int] = None
    for line in lines:
        if _SIGNATURE_LINE_RE.match(line.strip()):
            if current and not is_signature_block("".join(current)):
                paragraphs.append(current)
                current, base_indent = [], None
            current.append(("\n" if current else "") + line.strip())
            continue
        if current and is_signature_block("".join(current)):
            paragraphs.append(current)
            current, base_indent = [], None
        if not line.strip():
            if current:
                paragraphs.append(current)
            current, base_indent = [], None
            continue
        indent = len(line) - len(line.lstrip())
        text = line.strip()
        starts_item = bool(re.match(r"^([-*+•]|\d+[.)])\s", text))
        if not current:
            current, base_indent = [text], indent
        elif starts_item or (base_indent is not None and indent > base_indent):
            current.append("\n" + text)
        else:
            current.append(" " + text)
    if current:
        paragraphs.append(current)
    return "\n\n".join("".join(p).strip() for p in paragraphs).strip()


# ----------------------------------------------------------------------
# Rendering
# ----------------------------------------------------------------------


@dataclass
class HoverColors:
    """Colours used by :func:`render_hover`.

    Attributes:
        definition_bg: Background of the signature block.
        body_bg: Background of the description and sections.
        text: Body text.
        dim: Section labels and secondary text.
        link: Links.
        code: Inline code.
        rule: Separators.
        syntax: Signature colours keyed ``keyword``, ``name``, ``param``, ``type``, ``string``,
            ``number``, ``operator``, ``plain``.
    """

    definition_bg: str = "#2B2B2B"
    body_bg: str = "#3C3F41"
    text: str = "#BBBBBB"
    dim: str = "#808080"
    link: str = "#4A88C7"
    code: str = "#A9B7C6"
    rule: str = "#515151"
    syntax: dict = field(default_factory=dict)


def _span(text: str, color: str, bold: bool = False, italic: bool = False) -> str:
    """Return *text* escaped and wrapped in a coloured span."""
    style = f"color:{color};"
    if bold:
        style += " font-weight:600;"
    if italic:
        style += " font-style:italic;"
    return f'<span style="{style}">{html.escape(text)}</span>'


_SIG_TOKEN_RE = re.compile(
    r"(?P<string>\"[^\"]*\"|'[^']*')|(?P<number>\b\d[\w.]*\b)|(?P<ident>[A-Za-z_]\w*)"
    r"|(?P<space>\s+)|(?P<other>.)",
    re.DOTALL,
)


def highlight_signature(
    signature: str, name: str, language: str, colors: HoverColors
) -> str:
    """Return the signature as coloured HTML.

    Args:
        signature: Signature code.
        name: Symbol name (drawn bold in the definition colour).
        language: Fence language.
        colors: Palette.

    Returns:
        HTML with ``&nbsp;``-preserved spacing and ``<br/>`` line breaks.
    """
    syntax = colors.syntax
    plain = syntax.get("plain", colors.code)
    keywords = (
        _CPP_KEYWORDS if language in ("cpp", "c", "c++", "cxx") else set(keyword.kwlist)
    )
    out: list[str] = []
    depth = 0
    expect_type = False
    tokens = list(_SIG_TOKEN_RE.finditer(signature))
    for position, match in enumerate(tokens):
        kind = match.lastgroup
        value = match.group(0)
        if kind == "space":
            out.append(
                html.escape(value).replace("\n", "<br/>").replace("  ", "&nbsp; ")
            )
            continue
        if kind == "string":
            out.append(_span(value, syntax.get("string", plain)))
            expect_type = False
            continue
        if kind == "number":
            out.append(_span(value, syntax.get("number", plain)))
            continue
        if kind == "ident":
            following = "".join(
                t.group(0) for t in tokens[position + 1 : position + 3]
            ).lstrip()
            if value == name and not expect_type:
                out.append(_span(value, syntax.get("name", plain), bold=True))
            elif value in keywords or value in ("None", "True", "False"):
                out.append(_span(value, syntax.get("keyword", plain)))
            elif expect_type:
                out.append(_span(value, syntax.get("type", plain)))
            elif (
                depth > 0
                and following[:1] in (":", "=", ",", ")")
                and language not in ("cpp", "c", "c++", "cxx")
            ):
                out.append(_span(value, syntax.get("param", plain)))
            elif value[:1].isupper():
                out.append(_span(value, syntax.get("type", plain)))
            else:
                out.append(_span(value, plain))
            continue
        if value in "([{":
            depth += 1
        elif value in ")]}":
            depth = max(0, depth - 1)
        if value == ":" and depth > 0:
            expect_type = True
        elif value in (",", "=", ")") or (
            value == ">" and out and out[-1].endswith("-")
        ):
            expect_type = value == ">"
        out.append(_span(value, syntax.get("operator", plain)))
    return "".join(out)


def _inline(text: str, colors: HoverColors, mono_family: str) -> str:
    """Escape prose and render inline ```code```, ``**bold**``, ``*italic*`` and line breaks."""
    escaped = html.escape(text)
    escaped = re.sub(
        r"``?([^`]+?)``?",
        lambda m: f"<span style=\"font-family:'{mono_family}'; color:{colors.code};\">{m.group(1)}</span>",
        escaped,
    )
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(
        r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", escaped
    )
    return escaped.replace("\n", "<br/>")


def markdown_fragment(markdown: str) -> str:
    """Return the ``<body>`` contents of Qt's HTML rendering of *markdown*.

    Args:
        markdown: Markdown text.

    Returns:
        An HTML fragment.
    """
    document = QTextDocument()
    document.setMarkdown(markdown or "")
    rendered = document.toHtml()
    match = re.search(r"<body[^>]*>(.*)</body>", rendered, re.DOTALL)
    return match.group(1) if match else html.escape(markdown or "")


def render_hover(doc: HoverDocument, colors: HoverColors, mono_family: str) -> str:
    """Render *doc* as the HTML shown in the documentation popup.

    Args:
        doc: Parsed hover.
        colors: Palette.
        mono_family: Installed monospace family for code.

    Returns:
        A complete HTML document.
    """
    syntax = colors.syntax
    mono = f"font-family:'{mono_family}';"
    if doc.signature:
        definition = highlight_signature(doc.signature, doc.name, doc.language, colors)
    else:
        definition = _span(
            doc.name or "Documentation", syntax.get("name", colors.code), bold=True
        )

    parts = [
        f'<html><body style="color:{colors.text}; background-color:{colors.body_bg};">',
        f'<table width="100%" cellspacing="0" cellpadding="9" bgcolor="{colors.definition_bg}">'
        f'<tr><td style="{mono} white-space:pre-wrap;">{definition}</td></tr></table>',
        '<table width="100%" cellspacing="0" cellpadding="9"><tr><td>',
    ]

    if doc.fallback_markdown is not None:
        parts.append(markdown_fragment(doc.fallback_markdown))
    else:
        if doc.description:
            for paragraph in doc.description.split("\n\n"):
                if is_signature_block(paragraph):
                    code = html.escape(paragraph.strip()).replace("\n", "<br/>")
                    parts.append(
                        f'<p style="margin-top:0px; margin-bottom:8px; {mono} '
                        f'color:{colors.code};">{code}</p>'
                    )
                    continue
                parts.append(
                    f'<p style="margin-top:0px; margin-bottom:8px;">'
                    f"{_inline(paragraph, colors, mono_family)}</p>"
                )
        rows = _section_rows(doc, colors, mono_family)
        if rows:
            parts.append(
                '<table cellspacing="0" cellpadding="2" style="margin-top:2px;">'
                + "".join(rows)
                + "</table>"
            )
        if not doc.description and not rows:
            kind = (doc.kind or "symbol").lower()
            parts.append(
                _span(
                    f"No documentation available for this {kind}.",
                    colors.dim,
                    italic=True,
                )
            )

    parts.append("</td></tr></table></body></html>")
    return "".join(parts)


def _code_span(text: str, color: str, mono_family: str) -> str:
    """Return *text* escaped in the monospace family and *color*."""
    return (
        f"<span style=\"font-family:'{mono_family}'; color:{color};\">"
        f"{html.escape(text)}</span>"
    )


def _section_rows(
    doc: HoverDocument, colors: HoverColors, mono_family: str
) -> list[str]:
    """Return the ``<tr>`` rows of the labelled sections table."""
    syntax = colors.syntax

    def row(label: str, value_html: str) -> str:
        return (
            f'<tr><td valign="top" style="color:{colors.dim}; padding-right:14px;">'
            f'{html.escape(label)}</td><td valign="top">{value_html}</td></tr>'
        )

    rows: list[str] = []
    if doc.params:
        items = []
        for param in doc.params:
            text = _code_span(param.name, syntax.get("param", colors.code), mono_family)
            if param.type:
                text += " " + _code_span(
                    param.type, syntax.get("type", colors.code), mono_family
                )
            if param.default:
                text += _code_span(f" = {param.default}", colors.dim, mono_family)
            if param.description:
                text += f" – {_inline(param.description, colors, mono_family)}"
            items.append(text)
        rows.append(row("Params:", "<br/>".join(items)))
    if doc.returns or doc.returns_description:
        value = ""
        if doc.returns:
            value = _code_span(
                doc.returns, syntax.get("type", colors.code), mono_family
            )
        if doc.returns_description:
            value += (" – " if value else "") + _inline(
                doc.returns_description, colors, mono_family
            )
        rows.append(row("Returns:", value))
    if doc.raises:
        items = []
        for exc, desc in doc.raises:
            text = _code_span(exc, syntax.get("type", colors.code), mono_family)
            if desc:
                text += f" – {_inline(desc, colors, mono_family)}"
            items.append(text)
        rows.append(row("Raises:", "<br/>".join(items)))
    for label, text in doc.sections:
        if text:
            rows.append(row(label, _inline(text, colors, mono_family)))
    return rows
