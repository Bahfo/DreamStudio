"""
(C) COPYRIGHT - 2026 Gizmo Microsystems Cooperation - All Rights Reserved
Background module for searching files across the inner repository for DreamStudio.
"""

from editor import *

_SEARCHABLE_SUFFIXES = (
    ".py",
    ".pyi",
    ".js",
    ".ts",
    ".c",
    ".cpp",
    ".h",
    ".java",
    ".go",
    ".rs",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".md",
    ".txt",
    ".html",
    ".css",
)


#: Characters a file-name glob may contain; anything else (spaces, slashes, operators) means
#: the query is text to search for.
_FILE_GLOB_CHARS = re.compile(r"^[\w.\-*?\[\]!]+$")


def is_glob_query(query: str, is_regex: bool = False) -> bool:
    """Tell whether *query* reads as a file-name glob rather than a text search.

    A glob is a single file-name-like word with a ``*`` wildcard, or with ``?`` next to an
    extension dot: ``*.py``, ``test_*``, ``main.?pp``. Text such as ``/*``, ``a * b`` or
    ``what?`` is searched for literally.

    Args:
        query: The raw query typed by the user.
        is_regex: Regular-expression mode, in which ``*`` and ``?`` are regex operators.

    Returns:
        True when the query is a file-name glob and regex mode is off.
    """
    if is_regex or not _FILE_GLOB_CHARS.match(query):
        return False
    return "*" in query or ("?" in query and "." in query)


def regex_compile_query(
    query: str, is_regex: bool = False, is_ignore_case: bool = False
) -> re.Pattern:
    """Compile *query* into the pattern matching the search mode the user chose.

    A glob query compiles into a full-match file-name pattern; an invalid regex falls back to a
    literal search.

    Args:
        query: The raw query typed by the user.
        is_regex: Treat the query as a regular expression.
        is_ignore_case: Match without regard to case.

    Returns:
        The compiled pattern.
    """
    flags = re.IGNORECASE if is_ignore_case else 0
    try:
        if is_regex:
            return re.compile(query, flags)
        if is_glob_query(query):
            return re.compile(fnmatch.translate(query), flags)
        return re.compile(re.escape(query), flags)
    except re.error:
        return re.compile(re.escape(query), flags)


def search_file(file_path: Path | str, compiled_regex: re.Pattern) -> list[dict]:
    """Collect every line of *file_path* that matches *compiled_regex*.

    Args:
        file_path: File to scan; unreadable files yield no matches.
        compiled_regex: Pattern searched in each line.

    Returns:
        One ``{"file", "line", "text"}`` entry per matching line (1-based line numbers).
    """
    matches = []

    try:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as file:
            for line_num, line in enumerate(file, 1):
                if compiled_regex.search(line):
                    matches.append(
                        {"file": str(file_path), "line": line_num, "text": line.strip()}
                    )
    except (OSError, PermissionError):
        pass
    return matches


def _search_roots(root_dir: str, scope_dirs: Optional[list[str]]) -> list[Path]:
    """Resolve the directories a search walks.

    Args:
        root_dir: Workspace root.
        scope_dirs: Optional absolute or root-relative directories restricting the search.

    Returns:
        The existing directories to walk.
    """
    if not scope_dirs:
        candidates = [Path(root_dir)]
    else:
        candidates = [
            Path(sd) if Path(sd).is_absolute() else Path(root_dir) / sd
            for sd in scope_dirs
        ]
    return [root for root in candidates if root.exists()]


def _walk_files(roots: list[Path]) -> Iterator[Path]:
    """Yield every file below *roots*, skipping the default excluded directories.

    Args:
        roots: Directories to walk.

    Returns:
        An iterator over file paths.
    """
    from editor.utils.solution.paths import DEFAULT_EXCLUDES

    ignore_dirs = set(DEFAULT_EXCLUDES)
    for root_target in roots:
        for root, dirs, files in os.walk(root_target):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for file in files:
                yield Path(root) / file


def execute_search(
    root_dir: str,
    query: str,
    scope_dirs: Optional[list[str]] = None,
    is_regex: bool = False,
    is_ignore_case: bool = False,
) -> list[dict]:
    """Search the workspace for *query*.

    A plain or regex query matches lines inside source/text files. A glob query (see
    ``is_glob_query``) matches file names instead and returns one entry per file, with ``line``
    set to 0 and ``text`` holding the file name; when no file name matches, the glob is
    searched for as literal text.

    Args:
        root_dir: Workspace root.
        query: The text, regex or glob to search for; an empty query matches nothing.
        scope_dirs: Optional absolute or root-relative directories restricting the search.
        is_regex: Treat the query as a regular expression.
        is_ignore_case: Match without regard to case.

    Returns:
        A list of ``{"file", "line", "text"}`` match entries.
    """
    if not query:
        return []

    compiled_pattern = regex_compile_query(query, is_regex, is_ignore_case)
    roots = _search_roots(root_dir, scope_dirs)

    if is_glob_query(query, is_regex):
        named = [
            {"file": str(path), "line": 0, "text": path.name}
            for path in _walk_files(roots)
            if compiled_pattern.match(path.name)
        ]
        if named:
            return named
        flags = re.IGNORECASE if is_ignore_case else 0
        compiled_pattern = re.compile(re.escape(query), flags)

    target_files = [
        path for path in _walk_files(roots) if path.name.endswith(_SEARCHABLE_SUFFIXES)
    ]
    results = []

    with concurrent.futures.ThreadPoolExecutor() as executor:
        futures = [
            executor.submit(search_file, f, compiled_pattern) for f in target_files
        ]

        for future in concurrent.futures.as_completed(futures):
            try:
                res = future.result()
            except Exception:
                continue
            if res:
                results.extend(res)

    return results
