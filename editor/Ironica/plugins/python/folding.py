"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Python-specific folding logic for DreamStudio.
"""

from __future__ import annotations

import logging
import re
from typing import List

logger = logging.getLogger(__name__)

from editor.Ironica.utils.folding import FoldRegion

_RE_IMPORT = re.compile(r"^\s*(?:from\s+\S+\s+)?import\s+")
_RE_CLASS = re.compile(r"^\s*class\s+\w+")
_RE_DEF = re.compile(r"^\s*(?:async\s+)?def\s+\w+")
_RE_CONTROL = re.compile(
    r"^\s*(?:async\s+)?(?:if|elif|else|for|while|try|except|finally|with|match|case)(?!\w)"
)
_RE_DECORATOR = re.compile(r"^\s*@\w+")
_RE_ANY_HEADER = re.compile(
    r"^[ \t]*(?:async\s+)?(?:import|from|class|def|if|elif|else|for|while|try|except|finally"
    r"|with|match|case)(?!\w)",
    re.MULTILINE,
)
_RE_BLANK = re.compile(r"^\s*$")
_RE_COMMENT = re.compile(r"^\s*#")


def _indent_level(line: str) -> int:
    """Return the number of leading spaces in *line*."""
    count = 0
    for ch in line:
        if ch == " ":
            count += 1
        elif ch == "\t":
            count += 4
        else:
            break
    return count


def _is_block_header(line: str) -> str | None:
    """Classify *line* as a block header."""
    if _RE_IMPORT.match(line):
        return "import"
    if _RE_CLASS.match(line):
        return "class"
    if _RE_DEF.match(line):
        return "function"
    if _RE_CONTROL.match(line):
        return "block"
    return None


def _header_end_line(
    lines: List[str], start: int, is_inside_string: List[bool]
) -> int | None:
    """Return the line that closes the ``def``/``class`` header starting at *start*.

    Args:
        lines: Source lines.
        start: Index of the header line.
        is_inside_string: Per-line flag marking multi-line string content.

    Returns:
        The index of the line ending the header with ``:``, or ``None`` when the
        statement is a one-liner (``class E(Exception): pass``) or never closes.
    """
    depth = 0
    for idx in range(start, len(lines)):
        if idx > start and is_inside_string[idx]:
            continue
        code = lines[idx].split("#")[0]
        depth += sum(code.count(ch) for ch in "([{")
        depth -= sum(code.count(ch) for ch in ")]}")
        if depth > 0:
            continue
        return idx if code.rstrip().endswith(":") else None
    return None


def compute_fold_regions(text: str) -> List[FoldRegion]:
    """Parse Python source *text* and return a list of fold regions."""
    if not text:
        return []
    if not _RE_ANY_HEADER.search(text):
        return []

    lines = text.split("\n")
    total = len(lines)
    regions: List[FoldRegion] = []

    is_inside_string = [False] * total
    in_triple_double = False
    in_triple_single = False

    for idx, line in enumerate(lines):
        line_code = (
            line if (in_triple_double or in_triple_single) else line.split("#")[0]
        )

        if in_triple_double:
            is_inside_string[idx] = True
            if '"""' in line_code:
                in_triple_double = False
        elif in_triple_single:
            is_inside_string[idx] = True
            if "'''" in line_code:
                in_triple_single = False
        else:
            td_pos = line_code.find('"""')
            ts_pos = line_code.find("'''")
            if td_pos != -1 and (ts_pos == -1 or td_pos < ts_pos):
                if line_code.count('"""') % 2 != 0:
                    in_triple_double = True
            elif ts_pos != -1 and (td_pos == -1 or ts_pos < td_pos):
                if line_code.count("'''") % 2 != 0:
                    in_triple_single = True

    indents = [0] * total
    raw_indents = [_indent_level(line) for line in lines]
    is_blank = [False] * total
    is_comment = [False] * total
    for idx, line in enumerate(lines):
        if is_inside_string[idx]:
            continue
        if _RE_BLANK.match(line):
            is_blank[idx] = True
            continue
        if _RE_COMMENT.match(line):
            is_comment[idx] = True
        indents[idx] = raw_indents[idx]

    # NOTE: Next significant (non-blank/comment) line per index; string
    next_significant = [-1] * total
    nxt = -1
    for idx in range(total - 1, -1, -1):
        next_significant[idx] = nxt
        if is_inside_string[idx] or (not is_blank[idx] and not is_comment[idx]):
            nxt = idx

    # ── Step 3: Scan through layout and compute regions ──
    i = 0
    while i < total:
        if is_inside_string[i]:
            i += 1
            continue

        line = lines[i]
        header_kind = _is_block_header(line)

        if header_kind is None:
            i += 1
            continue

        decorator_start = i
        k = i - 1
        while k >= 0:
            if is_inside_string[k]:
                break
            prev_line = lines[k]
            if _RE_DECORATOR.match(prev_line):
                decorator_start = k
                k -= 1
            elif _RE_BLANK.match(prev_line) or _RE_COMMENT.match(prev_line):
                k -= 1
            else:
                break

        header_indent = raw_indents[i]
        start_line = decorator_start

        if header_kind == "import":
            end_line = i
            j = i + 1
            while j < total:
                if is_inside_string[j]:
                    break
                next_line = lines[j]
                next_indent = raw_indents[j]

                if next_indent >= header_indent and _RE_IMPORT.match(next_line):
                    end_line = j
                    j += 1
                    continue

                if next_indent > header_indent and (
                    _RE_BLANK.match(next_line) or _RE_COMMENT.match(next_line)
                ):
                    end_line = j
                    j += 1
                    continue
                break

            if end_line > start_line:
                regions.append(
                    FoldRegion(start_line=start_line, end_line=end_line, kind="import")
                )
            i = j

        elif header_kind in ("class", "function", "block"):
            colon_line = _header_end_line(lines, i, is_inside_string)
            if colon_line is None:
                i += 1
                continue

            body_search_start = colon_line + 1
            end_line = start_line

            j = body_search_start
            while j < total:
                if is_inside_string[j]:
                    end_line = j
                    j += 1
                    continue

                next_indent = raw_indents[j]

                if next_indent > header_indent:
                    end_line = j
                    j += 1
                    continue

                if is_blank[j] or is_comment[j]:
                    sig = next_significant[j]
                    has_more_body = sig != -1 and (
                        is_inside_string[sig] or indents[sig] > header_indent
                    )
                    if has_more_body:
                        end_line = j
                        j += 1
                        continue
                break

            if end_line > start_line:
                regions.append(
                    FoldRegion(
                        start_line=start_line, end_line=end_line, kind=header_kind
                    )
                )
            i = i + 1
        else:
            i += 1

    regions.sort(key=lambda r: r.start_line)
    return regions


def _apply_import_fold_text(editor, regions: List[FoldRegion]) -> None:
    """Enable the fold display-text feature and tag import folds with a count."""
    setup = getattr(editor, "_setup_folding_display_text", None)
    if setup is not None:
        setup()

    set_text = getattr(editor, "set_custom_import_fold_text", None)
    if set_text is None:
        return

    for region in regions:
        if region.kind != "import":
            continue
        import_count = region.end_line - region.start_line + 1
        set_text(region.start_line, import_count)
