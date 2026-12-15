"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Precompiled-header support for the C++ plugin.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time

logger = logging.getLogger("DreamStudio.Cpp.Pch")

try:
    from editor.utils.solution.paths import (
        CPP_PCH_FILENAME as PCH_FILENAME,
    )
    from editor.utils.solution.paths import (
        CPP_PCH_KEY_FILENAME as PCH_KEY_FILENAME,
    )
except Exception:
    PCH_FILENAME = "stable.pch"
    PCH_KEY_FILENAME = "stable.pch.key"

PCH_STUB_FILENAME = "stable_stub.h"

_INCLUDE_RE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*([<"])([^>"]+)[>"]', re.M)
_MAX_INCLUDES = 200
_MAX_STUB_BYTES = 32768


def _cpp_dir(root: str, ensure: bool = False) -> str:
    """Return the ``.ds/cpp`` directory for *root*.

    Args:
        root: Workspace root.
        ensure: Create the directory (and its ``.ds/.gitignore``) when missing.

    Returns:
        The absolute directory path.
    """
    from editor.utils.solution.paths import cpp_dir

    return cpp_dir(root, ensure=ensure)


def harvest_includes(files: list) -> list:
    """Collect raw ``(open_char, path)`` includes from *files*."""
    found: set = set()
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                head = handle.read(_MAX_STUB_BYTES)
        except OSError:
            continue
        for match in _INCLUDE_RE.finditer(head):
            found.add((match.group(1), match.group(2).strip()))
            if len(found) >= _MAX_INCLUDES:
                break
        if len(found) >= _MAX_INCLUDES:
            break
    # NOTE: plain lists (not tuples) so the key round-trips through JSON
    return [[open_char, path] for open_char, path in sorted(found)]


def _base_flags(root: str) -> list:
    """Return the normalized base flags the PCH is built and keyed with."""
    from editor.utils.solution.paths import compile_flags_path

    try:
        from . import args as cpp_args

        base = (
            list(cpp_args._DEFAULTS)
            + cpp_args.resource_args()
            + cpp_args._system_include_args()
        )
    except Exception:
        base = ["-x", "c++", "-std=c++20"]
    try:
        flags_path = compile_flags_path(root)
        if os.path.isfile(flags_path):
            with open(flags_path, encoding="utf-8") as handle:
                for line in handle.read().splitlines():
                    line = line.strip()
                    if line and not line.startswith("#"):
                        base.append(line)
    except OSError as exc:
        logger.debug("pch base flags skipped: %s", exc)
    return base


#: Flags that change how code is parsed; a PCH built with different ones is rejected by clang.
_SEMANTIC_PREFIXES = ("-std=", "-D", "-U", "-f", "-m")
_SEMANTIC_PAIRED = frozenset({"-x", "-D", "-U", "-include", "-imacros", "-target", "--target"})

#: How long a freshness verdict for one root is reused (args are rebuilt per keystroke).
_FRESHNESS_TTL_SECONDS = 2.0

#: Do not rebuild the same root more often than this, so rapid saves do not churn.
_MIN_REBUILD_SECONDS = 30

_freshness_cache: dict = {}


def semantic_flags(flags: list) -> list:
    """Return the subset of *flags* that a precompiled header must match.

    Args:
        flags: Full compiler arguments.

    Returns:
        Language, standard, macro and forced-include flags in their original order.
    """
    picked: list = []
    index = 0
    items = list(flags or [])
    while index < len(items):
        flag = str(items[index])
        if flag == "-include-pch":
            index += 2
            continue
        if flag in _SEMANTIC_PAIRED and index + 1 < len(items):
            picked.extend([flag, str(items[index + 1])])
            index += 2
            continue
        if flag.startswith(_SEMANTIC_PREFIXES) and not flag.startswith("-include-pch"):
            picked.append(flag)
        index += 1
    return picked


def _flags_digest(flags: list, includes: list) -> str:
    """Return the sha1 digest of semantic *flags* and *includes* used in PCH keys."""
    digest = hashlib.sha1()
    digest.update(json.dumps(semantic_flags(flags)).encode("utf-8"))
    digest.update(json.dumps(includes, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


def _read_key(root: str) -> dict | None:
    """Read the stored PCH key for *root*, or ``None`` when absent."""
    try:
        with open(
            os.path.join(_cpp_dir(root), PCH_KEY_FILENAME), encoding="utf-8"
        ) as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _pch_path(root: str) -> str:
    """Return the absolute PCH path for *root*."""
    return os.path.join(_cpp_dir(root), PCH_FILENAME)


def _deps_unchanged(deps: dict) -> bool:
    """Return whether every recorded header still has its recorded mtime."""
    for path, mtime_ns in (deps or {}).items():
        try:
            if os.stat(path).st_mtime_ns != int(mtime_ns):
                return False
        except (OSError, TypeError, ValueError):
            return False
    return True


def _is_fresh(root: str, stored: dict) -> bool:
    """Return whether the PCH for *root* still matches its headers (briefly cached)."""
    now = time.monotonic()
    stamp = (stored.get("built_at"), os.path.getmtime(_pch_path(root)))
    cached = _freshness_cache.get(root)
    if cached is not None and cached[0] == stamp and now - cached[1] < _FRESHNESS_TTL_SECONDS:
        return cached[2]
    fresh = _deps_unchanged(stored.get("deps") or {})
    _freshness_cache[root] = (stamp, now, fresh)
    return fresh


def is_valid(root: str, flags: list | None = None) -> bool:
    """Return whether *root*'s PCH exists, is fresh, and matches *flags*.

    Args:
        root: Solution root that owns the PCH.
        flags: Caller's compiler flags; ``None`` skips the flag comparison.

    Returns:
        ``True`` when the PCH can be used.
    """
    try:
        stored = _read_key(root)
        if stored is None or not stored.get("built_at"):
            return False
        if not os.path.isfile(_pch_path(root)):
            return False
        if flags is not None and semantic_flags(flags) != stored.get("semantic"):
            return False
        return _is_fresh(root, stored)
    except Exception as exc:
        logger.debug("pch validation failed: %s", exc)
        return False


def include_args(root: str | None, flags: list | None = None, caller_std: str | None = None) -> list:
    """Return ``-include-pch`` args when *root*'s PCH is usable for a TU with *flags*.

    Args:
        root: Solution root, or ``None``.
        flags: The caller's full flags (preferred; checked against the PCH's own).
        caller_std: Legacy ``-std=`` hint used only when *flags* is not given.

    Returns:
        ``["-include-pch", path]`` or an empty list.
    """
    try:
        if not root:
            return []
        if flags is None and caller_std is not None:
            stored = _read_key(root) or {}
            if caller_std not in (stored.get("semantic") or []):
                return []
        if not is_valid(root, flags):
            return []
        return ["-include-pch", _pch_path(root)]
    except Exception as exc:
        logger.debug("pch args skipped: %s", exc)
        return []


def _representative_flags(root: str, files: list) -> list:
    """Return the flags of the first C++ source, which the PCH is built to match."""
    from . import args as cpp_args

    for path in files:
        if cpp_args.is_c_source(path):
            continue
        if os.path.splitext(path)[1].lower() in (".h", ".hh", ".hpp", ".hxx", ".inl", ".ipp", ".tpp"):
            continue
        return cpp_args.args_for_file(path, "", solution_root=root, include_pch=False)
    return _base_flags(root)


def ensure_for_root(root: str, files: list) -> bool:
    """Build (or keep) the PCH for *root* from the includes used by *files*.

    Args:
        root: Solution root.
        files: Project source files.

    Returns:
        ``True`` when a usable PCH exists afterwards.
    """
    try:
        if not root or not os.path.isdir(root):
            return False
        includes = harvest_includes(files)
        if not includes:
            return False
        flags = _representative_flags(root, files)
        stored = _read_key(root)
        if stored is not None and os.path.isfile(_pch_path(root)):
            same_config = stored.get("flags") == _flags_digest(flags, includes)
            if same_config and _deps_unchanged(stored.get("deps") or {}):
                return True
            if time.time() - float(stored.get("built_at", 0.0)) < _MIN_REBUILD_SECONDS:
                return False
        return _build(root, includes, flags)
    except Exception as exc:
        logger.debug("pch ensure failed: %s", exc)
        return False


def _build(root: str, includes: list, flags: list) -> bool:
    """Parse the stub header with *flags* and save the PCH for *root*."""
    try:
        from clang.cindex import Index, TranslationUnit
    except Exception as exc:
        logger.debug("pch skipped, libclang unavailable: %s", exc)
        return False
    if not hasattr(TranslationUnit, "save"):
        logger.debug("pch skipped, serializer unavailable")
        return False
    directory = _cpp_dir(root)
    try:
        _cpp_dir(root, ensure=True)
    except OSError as exc:
        logger.debug("pch skipped, cannot create %s: %s", directory, exc)
        return False
    stub_path = os.path.join(directory, PCH_STUB_FILENAME)
    lines = []
    for open_char, path in includes:
        if open_char == '"':
            candidate = path if os.path.isabs(path) else os.path.join(root, path)
            if not os.path.isfile(candidate):
                continue
            lines.append(f'#include "{candidate}"')
        else:
            lines.append(f"#include <{path}>")
    if not lines:
        return False
    try:
        with open(stub_path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError as exc:
        logger.debug("pch stub skipped: %s", exc)
        return False
    build_flags = _strip_pch(flags)
    try:
        tu = Index.create().parse(
            stub_path,
            args=build_flags,
            options=TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD,
        )
        tu.save(_pch_path(root))
    except Exception as exc:
        logger.warning("pch build failed: %s", exc)
        return False
    if not os.path.isfile(_pch_path(root)):
        return False
    key = {
        "flags": _flags_digest(build_flags, includes),
        "semantic": semantic_flags(build_flags),
        "includes": includes,
        "deps": _project_dependencies(tu, root),
        "built_at": time.time(),
    }
    try:
        tmp_path = os.path.join(directory, PCH_KEY_FILENAME + ".tmp")
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(key, handle, indent=2, sort_keys=True)
        os.replace(tmp_path, os.path.join(directory, PCH_KEY_FILENAME))
    except OSError as exc:
        logger.debug("pch key skipped: %s", exc)
        return False
    _freshness_cache.pop(root, None)
    logger.info("pch built: %d includes at %s", len(lines), _pch_path(root))
    return True


def _project_dependencies(tu, root: str) -> dict:
    """Return ``{header: mtime_ns}`` for project headers the PCH really includes."""
    anchor = os.path.normcase(os.path.abspath(root)) + os.sep
    deps: dict = {}
    try:
        for inclusion in tu.get_includes():
            name = getattr(getattr(inclusion, "include", None), "name", "") or ""
            absolute = os.path.abspath(name)
            if not os.path.normcase(absolute).startswith(anchor):
                continue
            try:
                deps[absolute] = os.stat(absolute).st_mtime_ns
            except OSError:
                continue
    except Exception as exc:
        logger.debug("pch dependency scan failed: %s", exc)
    return deps


def _strip_pch(flags: list) -> list:
    """Return *flags* without any ``-include-pch`` argument."""
    stripped: list = []
    index = 0
    items = list(flags or [])
    while index < len(items):
        flag = items[index]
        if flag == "-include-pch":
            index += 2
            continue
        if isinstance(flag, str) and flag.startswith("-include-pch"):
            index += 1
            continue
        stripped.append(flag)
        index += 1
    return stripped


def is_pch_failure(tu) -> bool:
    """Return whether *tu* was poisoned by an unusable precompiled header.

    Args:
        tu: A parsed libclang translation unit.

    Returns:
        ``True`` when clang reported a fatal PCH mismatch or staleness.
    """
    try:
        for diagnostic in tu.diagnostics:
            if int(getattr(diagnostic, "severity", 0)) < 3:
                continue
            text = (getattr(diagnostic, "spelling", "") or "").lower()
            if "precompiled" in text or "pch" in text or "ast file" in text:
                return True
    except Exception:
        return False
    return False


def parse_with_pch_fallback(index, path: str, args: list, **kwargs):
    """Parse *path*, retrying without ``-include-pch`` when the PCH is unusable.

    libclang either raises ``TranslationUnitLoadError`` or returns a translation unit with
    a fatal PCH diagnostic when the precompiled header does not match; both are retried.

    Args:
        index: A ``clang.cindex.Index``.
        path: File to parse.
        args: Compiler arguments, possibly containing ``-include-pch``.
        **kwargs: Extra keyword arguments for ``Index.parse`` (``unsaved_files``, ``options``).

    Returns:
        The translation unit.

    Raises:
        clang.cindex.TranslationUnitLoadError: When parsing fails even without the PCH.
    """
    uses_pch = any(str(flag).startswith("-include-pch") for flag in args)
    try:
        tu = index.parse(path, args=list(args), **kwargs)
    except Exception:
        if not uses_pch:
            raise
        logger.info("Precompiled header rejected for %s; parsing without it", path)
        return index.parse(path, args=_strip_pch(args), **kwargs)
    if uses_pch and is_pch_failure(tu):
        logger.info("Precompiled header rejected for %s; parsing without it", path)
        return index.parse(path, args=_strip_pch(args), **kwargs)
    return tu


__all__ = [
    "PCH_FILENAME",
    "PCH_KEY_FILENAME",
    "ensure_for_root",
    "harvest_includes",
    "include_args",
    "is_pch_failure",
    "parse_with_pch_fallback",
    "is_valid",
    "semantic_flags",
]
