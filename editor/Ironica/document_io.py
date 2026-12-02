"""
(C) COPYRIGHT 2026 Gizmo Microsystems - All Rights Reserved.

Reads and writes editor documents while preserving their on-disk format (encoding, byte-order mark and
line endings) and writes them atomically so a crash mid-save can never truncate the user's file.
"""

from __future__ import annotations

import locale
import os
import stat
import tempfile
from dataclasses import dataclass, replace

EOL_LF = "\n"
EOL_CRLF = "\r\n"
EOL_CR = "\r"

_UTF8_BOM = b"\xef\xbb\xbf"


@dataclass(frozen=True)
class DocumentFormat:
    """On-disk format of a text document.

    Attributes:
        encoding: Codec used to decode the file (``utf-8-sig`` means a UTF-8 BOM is present).
        eol: Dominant line ending of the file (``"\\n"``, ``"\\r\\n"`` or ``"\\r"``).
        lossy: True when the bytes could only be decoded with replacement characters.
    """

    encoding: str = "utf-8"
    eol: str = EOL_LF
    lossy: bool = False

    @property
    def has_bom(self) -> bool:
        """Return whether the file starts with a UTF-8 byte-order mark.

        Returns:
            True for the ``utf-8-sig`` encoding.
        """
        return self.encoding.lower().replace("_", "-") == "utf-8-sig"


def detect_eol(text: str, default: str = EOL_LF) -> str:
    """Return the dominant line ending of *text*.

    Args:
        text: Decoded document text with untranslated line endings.
        default: Line ending reported when *text* has none.

    Returns:
        One of ``EOL_LF``, ``EOL_CRLF`` or ``EOL_CR``.
    """
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if crlf == lf == cr == 0:
        return default
    if crlf >= lf and crlf >= cr:
        return EOL_CRLF
    if cr > lf:
        return EOL_CR
    return EOL_LF


def _platform_encoding() -> str:
    """Return the locale's preferred encoding name.

    Returns:
        The encoding name, defaulting to ``utf-8``.
    """
    try:
        return locale.getpreferredencoding(False) or "utf-8"
    except Exception:
        return "utf-8"


def decode_document(raw: bytes, default_eol: str = EOL_LF) -> tuple[str, DocumentFormat]:
    """Decode *raw* bytes without translating line endings.

    The fallback order is fixed: ``utf-8`` -> ``utf-8-sig`` -> platform default -> ``utf-8`` with
    replacement characters. Decoding never raises.

    Args:
        raw: File contents.
        default_eol: Line ending reported for files without any line break.

    Returns:
        The decoded text and the detected document format.
    """
    candidates = ["utf-8-sig" if raw.startswith(_UTF8_BOM) else "utf-8"]
    candidates.append("utf-8-sig")
    candidates.append(_platform_encoding())

    for encoding in candidates:
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        return text, DocumentFormat(encoding=encoding, eol=detect_eol(text, default_eol))

    text = raw.decode("utf-8", errors="replace")
    return text, DocumentFormat(encoding="utf-8", eol=detect_eol(text, default_eol), lossy=True)


def read_document(path: str, default_eol: str = EOL_LF) -> tuple[str, DocumentFormat]:
    """Read and decode the document at *path*.

    Args:
        path: File to read.
        default_eol: Line ending reported for files without any line break.

    Returns:
        The decoded text and the detected document format.
    """
    with open(path, "rb") as handle:
        raw = handle.read()
    return decode_document(raw, default_eol)


def encode_document(text: str, fmt: DocumentFormat) -> tuple[bytes, DocumentFormat]:
    """Encode *text* using *fmt*, falling back to UTF-8 when the text does not fit the codec.

    Args:
        text: Document text exactly as it must be written (line endings untouched).
        fmt: The document's on-disk format.

    Returns:
        The encoded bytes and the format that was actually used.
    """
    try:
        return text.encode(fmt.encoding), fmt
    except (UnicodeEncodeError, LookupError):
        fallback = "utf-8-sig" if fmt.has_bom else "utf-8"
        return text.encode(fallback), replace(fmt, encoding=fallback)


def _can_replace_atomically(target: str) -> bool:
    """Return whether *target* can be swapped by rename without changing its identity.

    Args:
        target: Real (symlink-resolved) path of the file being saved.

    Returns:
        False for hard-linked files or files owned by another user, which must be written in place.
    """
    try:
        info = os.stat(target)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
        return False
    getuid = getattr(os, "getuid", None)
    return getuid is None or info.st_uid == getuid()


def _write_in_place(target: str, data: bytes) -> None:
    """Overwrite *target* directly.

    Args:
        target: File to write.
        data: Bytes to store.
    """
    with open(target, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def atomic_write_bytes(path: str, data: bytes) -> None:
    """Write *data* to *path* so readers see either the old or the new content, never a partial file.

    Symlinks are followed (the link itself is preserved) and the original permission bits are kept.

    Args:
        path: Destination file.
        data: Bytes to store.

    Raises:
        OSError: When neither the atomic nor the in-place write succeeds.
    """
    target = os.path.realpath(path)
    if not _can_replace_atomically(target):
        _write_in_place(target, data)
        return

    directory = os.path.dirname(target) or "."
    try:
        fd, temp_path = tempfile.mkstemp(
            prefix=f".{os.path.basename(target)}.", suffix=".dstmp", dir=directory
        )
    except OSError:
        _write_in_place(target, data)
        return

    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_path, stat.S_IMODE(os.stat(target).st_mode))
        except FileNotFoundError:
            umask = os.umask(0)
            os.umask(umask)
            os.chmod(temp_path, 0o666 & ~umask)
        try:
            os.replace(temp_path, target)
        except PermissionError:
            # NOTE: On Windows another process (antivirus, indexer, an editor) may hold the file
            # open without delete sharing, which blocks the rename; write in place instead.
            _write_in_place(target, data)
            os.unlink(temp_path)
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def write_document(path: str, text: str, fmt: DocumentFormat) -> DocumentFormat:
    """Encode *text* with *fmt* and write it atomically to *path*.

    Args:
        path: Destination file.
        text: Document text exactly as it must be written.
        fmt: The document's on-disk format.

    Returns:
        The format actually written (it differs from *fmt* only after an encoding fallback).
    """
    data, used = encode_document(text, fmt)
    atomic_write_bytes(path, data)
    return replace(used, lossy=False)
