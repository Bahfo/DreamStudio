"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Compile database generator for the DreamStudio CMake plugin.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import subprocess

from editor.utils.solution.paths import (
    COMPILE_COMMANDS_FILENAME,
    COMPILE_FLAGS_FILENAME,
    cpp_dir,
)

from .scanner import CmakeModel
from editor.utils.platform_support import hidden_console_kwargs

logger = logging.getLogger("DreamStudio.CMake.Generator")

_pkg_cache: dict = {}


def _pkg_cflags(package: str) -> list:
    """Query ``pkg-config --cflags`` for *package*, cached per process."""
    key = str(package).strip()
    if not key:
        return []
    if key in _pkg_cache:
        return list(_pkg_cache[key])
    flags: list = []
    try:
        proc = subprocess.run(
            ["pkg-config", "--cflags", key],
            capture_output=True,
            timeout=10,
            **hidden_console_kwargs(),
        )
    except Exception:
        pass
    else:
        if proc.returncode == 0:
            flags = shlex.split(proc.stdout.decode(errors="replace").strip())
    _pkg_cache[key] = flags
    return list(flags)


def _probe_compiler() -> str:
    """Return the first available C++ compiler driver name."""
    for candidate in ("c++", "clang++", "g++"):
        if shutil.which(candidate):
            return candidate
    return "c++"


def _model_flags(model: CmakeModel) -> tuple[list, list, list]:
    """Derive ``(std_flags, include_flags, define_flags)`` for *model*."""
    std_flags: list = []
    standard = (model.cxx_standard or "").strip()
    if standard and standard[0].isdigit():
        std_flags = [f"-std=c++{standard}"]
    include_flags: list = []
    for directory in model.include_dirs:
        if directory and os.path.isdir(directory):
            include_flags += ["-I", directory]
    extra_flags: list = []
    defines: list = list(model.definitions)
    for package in model.packages:
        for flag in _pkg_cflags(package):
            if flag.startswith("-I"):
                if flag not in extra_flags and flag[2:] not in include_flags:
                    extra_flags.append(flag)
            elif flag.startswith("-D"):
                if flag not in defines:
                    defines.append(flag)
            elif flag and flag not in extra_flags:
                extra_flags.append(flag)
    return std_flags, include_flags, extra_flags + defines


def _target_flags(model: CmakeModel, target) -> list:
    """Return include/define/option flags for one target."""
    flags: list = []
    for directory in target.include_dirs:
        if directory and os.path.isdir(directory):
            flags += ["-I", directory]
    flags += list(target.definitions)
    flags += list(target.compile_options)
    flags += list(model.compile_options)
    return flags


def _dedupe_flags(flags: list) -> list:
    """Remove repeated flags while preserving order (path pairs included)."""
    result: list = []
    seen: set = set()
    index = 0
    while index < len(flags):
        if flags[index] == "-I" and index + 1 < len(flags):
            pair = ("-I", flags[index + 1])
            index += 2
            if pair in seen:
                continue
            seen.add(pair)
            result.extend(pair)
            continue
        value = flags[index]
        index += 1
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _entries_for_model(model: CmakeModel, compiler: str) -> list:
    """Build compile database entries for one CMake model."""
    std_flags, include_flags, extra_flags = _model_flags(model)
    entries: list = []
    seen: set = set()
    for target in model.targets:
        target_flags = _target_flags(model, target)
        for source in target.sources:
            if source in seen:
                continue
            seen.add(source)
            arguments = _dedupe_flags(
                [compiler] + std_flags + include_flags + target_flags + extra_flags
            ) + [source]
            entries.append(
                {
                    "directory": model.root or os.path.abspath(model.root),
                    "file": source,
                    "arguments": arguments,
                }
            )
    return entries


def _atomic_write_text(path: str, content: str) -> bool:
    """Write *content* to *path* atomically; skip when unchanged."""
    try:
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                if handle.read() == content:
                    return False
        tmp_path = path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
        return True
    except OSError as exc:
        logger.warning("cmake generate skipped %s: %s", path, exc)
        return False


def generate_many(root: str, models: list) -> dict:
    """Write a merged compile database for several CMake projects.

    Args:
        root: Solution root that owns the ``.ds`` artefact directory.
        models: Scanned :class:`CmakeModel` instances to merge.

    Returns:
        A dict describing the generated paths and entry count.
    """
    directory = cpp_dir(root, ensure=True)
    commands_path = os.path.join(directory, COMPILE_COMMANDS_FILENAME)
    flags_path = os.path.join(directory, COMPILE_FLAGS_FILENAME)
    compiler = _probe_compiler()

    entries: list = []
    seen: set = set()
    include_flags: list = []
    std_flags: list = []
    extra_flags: list = []
    for model in models:
        if model is None:
            continue
        model_std, model_include, model_extra = _model_flags(model)
        for flag in model_std:
            if flag not in std_flags:
                std_flags.append(flag)
        for index in range(0, len(model_include), 2):
            pair = model_include[index : index + 2]
            if len(pair) == 2 and pair not in [
                include_flags[i : i + 2] for i in range(0, len(include_flags), 2)
            ]:
                include_flags.extend(pair)
        for flag in model_extra:
            if flag not in extra_flags:
                extra_flags.append(flag)
        for entry in _entries_for_model(model, compiler):
            source = entry["file"]
            if source in seen:
                continue
            seen.add(source)
            entries.append(entry)

    entries.sort(key=lambda item: str(item.get("file", "")).lower())
    commands_content = json.dumps(entries, indent=2) + "\n"
    _atomic_write_text(commands_path, commands_content)

    flag_lines: list = list(std_flags)
    for index in range(0, len(include_flags), 2):
        pair = include_flags[index : index + 2]
        flag_lines.append("".join(pair) if len(pair) == 2 else pair[0])
    flag_lines += extra_flags
    _atomic_write_text(flags_path, "\n".join(flag_lines) + "\n")

    logger.info(
        "cmake database generated: %d entries at %s", len(entries), commands_path
    )
    return {
        "compile_commands": commands_path,
        "compile_flags": flags_path,
        "entries": len(entries),
    }


def generate(root: str, model: CmakeModel) -> dict:
    """Write the compile database and flags file for *model*.

    Args:
        root: Solution root that owns the ``.ds`` artefact directory.
        model: Scanned :class:`CmakeModel`.

    Returns:
        A dict describing the generated paths and entry count.
    """
    return generate_many(root, [model])


__all__ = ["generate", "generate_many"]
