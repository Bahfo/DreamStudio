"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.
Python ctypes wrapper around the native ELF inspector shared library.
"""

from __future__ import annotations

import ctypes
import pathlib
from dataclasses import dataclass
from typing import List, Optional, Tuple

logger = __import__("logging").getLogger(__name__)


class ElfHeaderInfo(ctypes.Structure):
    """Mirror of C ``ElfHeaderInfo``."""

    _fields_ = [
        ("elf_class", ctypes.c_uint8),
        ("elf_data", ctypes.c_uint8),
        ("type", ctypes.c_uint16),
        ("machine", ctypes.c_uint16),
        ("entry", ctypes.c_uint64),
        ("program_header_offset", ctypes.c_uint64),
        ("section_header_offset", ctypes.c_uint64),
        ("program_header_count", ctypes.c_uint16),
        ("section_header_count", ctypes.c_uint16),
        ("section_name_string_table_index", ctypes.c_uint16),
    ]


class ElfSectionInfo(ctypes.Structure):
    """Mirror of C ``ElfSectionInfo`` (size 40 on x86-64)."""

    _fields_ = [
        ("name_offset", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("address", ctypes.c_uint64),
        ("offset", ctypes.c_uint64),
        ("size", ctypes.c_uint64),
        ("flags", ctypes.c_uint64),
    ]


def _library_filenames() -> List[str]:
    """Return the inspector library file names for the running platform.

    Returns:
        ``inspector.dll`` on Windows, ``libinspector.dylib`` on macOS, ``libinspector.so`` on
        Linux, followed by the legacy ``binary_inspector`` names.
    """
    from editor.utils.platform_support import shared_library_filenames

    return shared_library_filenames("inspector") + shared_library_filenames("binary_inspector")


def _library_dirs() -> List[pathlib.Path]:
    """Return the directories searched for the inspector library, most specific first.

    Returns:
        Bundle directories (frozen builds) followed by the source-tree build directories.
    """
    import sys

    this = pathlib.Path(__file__).resolve()
    try:
        project_root = this.parents[3]
    except IndexError:
        project_root = this.parent

    dirs: List[pathlib.Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        base = pathlib.Path(meipass)
        dirs += [
            base / "native" / "build" / "lib",
            base / "hex-editor" / "build",
            base / "editor" / "Ironica" / "inspector",
            base,
        ]
    dirs += [
        project_root / "native" / "build" / "lib",
        project_root / "hex-editor" / "build",
        # Multi-config generators (Visual Studio) place outputs in a per-configuration folder.
        project_root / "native" / "build" / "lib" / "Release",
        project_root / "hex-editor" / "build" / "Release",
        this.parent,
    ]
    return dirs


def _find_library() -> pathlib.Path:
    """Locate the native inspector library relative to the project/package.

    Returns:
        Path of the first existing library file.

    Raises:
        FileNotFoundError: When no build of the library is present (the feature then degrades).
    """
    candidates = [folder / name for folder in _library_dirs() for name in _library_filenames()]
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(
        "Could not locate the inspector library. Searched: "
        + ", ".join(str(c) for c in candidates)
    )


def _load_lib() -> ctypes.CDLL:
    path = _find_library()
    try:
        lib = ctypes.CDLL(str(path))
        logger.debug("Loaded inspector library from %s", path)
        return lib
    except OSError as exc:
        raise OSError(f"Failed to load inspector library {path}: {exc}") from exc


@dataclass(frozen=True)
class ElfHeader:
    """Python representation of ELF header fields."""

    elf_class: int
    elf_data: int
    type: int
    machine: int
    entry: int
    program_header_offset: int
    section_header_offset: int
    program_header_count: int
    section_header_count: int
    section_name_string_table_index: int

    class_name: str = ""
    data_name: str = ""
    type_name: str = ""
    machine_name: str = ""


@dataclass(frozen=True)
class ElfSection:
    """Python representation of ELF section entry."""

    index: int
    name: str
    name_offset: int
    type: int
    type_name: str
    address: int
    offset: int
    size: int
    flags: int
    flags_name: str


class Inspector:
    """Single abstraction over the native ELF inspector."""

    def __init__(self) -> None:
        self._lib = _load_lib()
        self._configure()

    def _configure(self) -> None:
        lib = self._lib
        lib.binary_file_open.argtypes = [ctypes.c_char_p]
        lib.binary_file_open.restype = ctypes.c_void_p

        lib.binary_file_close.argtypes = [ctypes.c_void_p]
        lib.binary_file_close.restype = None

        lib.binary_file_read_elf_header.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ElfHeaderInfo),
        ]
        lib.binary_file_read_elf_header.restype = ctypes.c_int

        lib.binary_file_get_section_count.argtypes = [ctypes.POINTER(ElfHeaderInfo)]
        lib.binary_file_get_section_count.restype = ctypes.c_size_t

        lib.binary_file_read_section.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ElfHeaderInfo),
            ctypes.c_uint16,
            ctypes.POINTER(ElfSectionInfo),
        ]
        lib.binary_file_read_section.restype = ctypes.c_int

        lib.binary_file_read_section_name.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ElfHeaderInfo),
            ctypes.POINTER(ElfSectionInfo),
        ]
        lib.binary_file_read_section_name.restype = ctypes.c_void_p

        lib.elf_class_name.argtypes = [ctypes.c_uint8]
        lib.elf_class_name.restype = ctypes.c_char_p

        lib.elf_data_name.argtypes = [ctypes.c_uint8]
        lib.elf_data_name.restype = ctypes.c_char_p

        lib.elf_machine_name.argtypes = [ctypes.c_uint16]
        lib.elf_machine_name.restype = ctypes.c_char_p

        lib.elf_type_name.argtypes = [ctypes.c_uint16]
        lib.elf_type_name.restype = ctypes.c_char_p

        lib.elf_section_type_name.argtypes = [ctypes.c_uint32]
        lib.elf_section_type_name.restype = ctypes.c_char_p

        lib.elf_section_flags_name.argtypes = [ctypes.c_uint64]
        lib.elf_section_flags_name.restype = ctypes.c_char_p

        lib.inspector_version.argtypes = []
        lib.inspector_version.restype = ctypes.c_char_p

        lib.inspector_free.argtypes = [ctypes.c_void_p]
        lib.inspector_free.restype = None

    @staticmethod
    def _decode(c_bytes: Optional[bytes]) -> str:
        if c_bytes is None:
            return "Unknown"
        try:
            return c_bytes.decode("utf-8", errors="replace")
        except Exception:
            return str(c_bytes)

    def version(self) -> str:
        """Return inspector version string."""
        val = self._lib.inspector_version()
        return self._decode(val)

    def elf_class_name(self, elf_class: int) -> str:
        return self._decode(self._lib.elf_class_name(elf_class))

    def elf_data_name(self, elf_data: int) -> str:
        return self._decode(self._lib.elf_data_name(elf_data))

    def elf_machine_name(self, machine: int) -> str:
        return self._decode(self._lib.elf_machine_name(machine))

    def elf_type_name(self, etype: int) -> str:
        return self._decode(self._lib.elf_type_name(etype))

    def elf_section_type_name(self, stype: int) -> str:
        return self._decode(self._lib.elf_section_type_name(stype))

    def elf_section_flags_name(self, flags: int) -> str:
        return self._decode(self._lib.elf_section_flags_name(flags))

    def open(self, path: str) -> ctypes.c_void_p:
        """Open binary file, returning opaque handle or None on failure."""
        if not path:
            return None
        bpath = path.encode("utf-8")
        handle = self._lib.binary_file_open(bpath)
        return handle if handle else None

    def close(self, handle: ctypes.c_void_p) -> None:
        """Safely close native file handle."""
        if handle:
            try:
                self._lib.binary_file_close(handle)
            except Exception as exc:
                logger.debug("binary_file_close failed: %s", exc)

    def read_header(self, handle: ctypes.c_void_p) -> Optional[ElfHeader]:
        """Read ELF header via native code."""
        if not handle:
            return None
        raw = ElfHeaderInfo()
        rc = self._lib.binary_file_read_elf_header(handle, ctypes.byref(raw))
        if rc != 1:
            return None
        return ElfHeader(
            elf_class=int(raw.elf_class),
            elf_data=int(raw.elf_data),
            type=int(raw.type),
            machine=int(raw.machine),
            entry=int(raw.entry),
            program_header_offset=int(raw.program_header_offset),
            section_header_offset=int(raw.section_header_offset),
            program_header_count=int(raw.program_header_count),
            section_header_count=int(raw.section_header_count),
            section_name_string_table_index=int(raw.section_name_string_table_index),
            class_name=self.elf_class_name(int(raw.elf_class)),
            data_name=self.elf_data_name(int(raw.elf_data)),
            type_name=self.elf_type_name(int(raw.type)),
            machine_name=self.elf_machine_name(int(raw.machine)),
        )

    def read_sections(
        self, handle: ctypes.c_void_p, header: ElfHeader
    ) -> List[ElfSection]:
        """Read all sections for *header*."""
        if not handle or header is None:
            return []
        raw_header = ElfHeaderInfo(
            elf_class=header.elf_class,
            elf_data=header.elf_data,
            type=header.type,
            machine=header.machine,
            entry=header.entry,
            program_header_offset=header.program_header_offset,
            section_header_offset=header.section_header_offset,
            program_header_count=header.program_header_count,
            section_header_count=header.section_header_count,
            section_name_string_table_index=header.section_name_string_table_index,
        )
        count = int(self._lib.binary_file_get_section_count(ctypes.byref(raw_header)))
        sections: List[ElfSection] = []
        for idx in range(count):
            raw_sec = ElfSectionInfo()
            rc = self._lib.binary_file_read_section(
                handle, ctypes.byref(raw_header), idx, ctypes.byref(raw_sec)
            )
            if rc != 1:
                continue
            name_ptr = self._lib.binary_file_read_section_name(
                handle, ctypes.byref(raw_header), ctypes.byref(raw_sec)
            )
            name = ""
            if name_ptr:
                try:
                    name = ctypes.string_at(name_ptr).decode("utf-8", errors="replace")
                except Exception:
                    name = ""
                try:
                    self._lib.inspector_free(name_ptr)
                except Exception:
                    pass
            sections.append(
                ElfSection(
                    index=idx,
                    name=name,
                    name_offset=int(raw_sec.name_offset),
                    type=int(raw_sec.type),
                    type_name=self.elf_section_type_name(int(raw_sec.type)),
                    address=int(raw_sec.address),
                    offset=int(raw_sec.offset),
                    size=int(raw_sec.size),
                    flags=int(raw_sec.flags),
                    flags_name=self.elf_section_flags_name(int(raw_sec.flags)),
                )
            )
        return sections

    def inspect(self, path: str) -> Tuple[Optional[ElfHeader], List[ElfSection], str]:
        """High-level helper:"""
        handle = None
        try:
            handle = self.open(path)
            if not handle:
                return None, [], f"Cannot open file: {path}"
            hdr = self.read_header(handle)
            if hdr is None:
                return None, [], "Not an ELF file or malformed header"
            secs = self.read_sections(handle, hdr)
            return hdr, secs, ""
        except Exception as exc:
            logger.debug("inspect failed for %s: %s", path, exc)
            return None, [], str(exc)
        finally:
            if handle:
                self.close(handle)

    def is_elf(self, path: str) -> bool:
        """Quick ELF magic check without full parsing."""
        try:
            with open(path, "rb") as f:
                magic = f.read(4)
                if magic != b"\x7fELF":
                    return False
        except Exception:
            return False
        hdr, _, err = self.inspect(path)
        return hdr is not None and err == ""


_singleton: Optional[Inspector] = None


def get_inspector() -> Inspector:
    """Return process-wide singleton :class:`Inspector`."""
    global _singleton
    if _singleton is None:
        _singleton = Inspector()
    return _singleton
