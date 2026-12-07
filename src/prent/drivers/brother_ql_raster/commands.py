"""Brother QL raster commands as pure byte primitives (issue #23).

Each function returns the exact bytes of one documented command. Nothing here knows a model,
a media, a transport or a job: which commands a job sends, in what order and with which
values, is decided by :mod:`prent.drivers.brother_ql_raster.job`. Every function is
deterministic, performs no I/O and returns immutable ``bytes``.

Byte values come from Brother's raster references as summarised in
``docs/reference/brother-ql/raster-protocol.md`` §1.2, §2, §3 and §6 (``BRO-QL-V6`` §5 p.19-24;
``BRO-QL800-R101`` §3-4 p.25-39). Only the commands of single-colour jobs are provided:
``M`` selects no compression or TIFF (PackBits, issue #33), ``Z`` sends a blank line in TIFF
mode, and ``0C`` ends a page that is not the last (issue #37). There is no two-colour (``w``),
status-request or baud-rate primitive. Nothing here is verified on hardware.
"""

from __future__ import annotations

import enum

from prent.core.exceptions import ConfigurationError

__all__ = [
    "PRINT_INFORMATION_MEDIA_LENGTH",
    "PRINT_INFORMATION_MEDIA_TYPE",
    "PRINT_INFORMATION_MEDIA_WIDTH",
    "PRINT_INFORMATION_PRINTER_RECOVERY",
    "PRINT_INFORMATION_QUALITY_PRIORITY",
    "MediaTypeCode",
    "automatic_status_notification",
    "cut_every",
    "expanded_mode",
    "initialize",
    "invalidate",
    "margin",
    "print_information",
    "print_page",
    "print_with_feeding",
    "raster_graphics",
    "select_no_compression",
    "select_tiff_compression",
    "status_information_request",
    "switch_to_raster_mode",
    "various_mode",
    "zero_raster_graphics",
]

# ESC i z validity flags, n1 (raster-protocol.md §2).
PRINT_INFORMATION_MEDIA_TYPE = 0x02
PRINT_INFORMATION_MEDIA_WIDTH = 0x04
PRINT_INFORMATION_MEDIA_LENGTH = 0x08
PRINT_INFORMATION_QUALITY_PRIORITY = 0x40
"""Bit 6: print-quality priority; clear is speed priority (issue #39). Not valid for two-colour
printing (QL800 p.36), which this package does not encode."""
PRINT_INFORMATION_PRINTER_RECOVERY = 0x80
"""The ``printer recovery`` flag. V6 calls it "always ON" but omits it in its own example
(BR-C11): callers choose it explicitly."""

_AUTO_CUT = 0x40  # ESC i M bit 6 (raster-protocol.md §6)
_CUT_AT_END = 0x08  # ESC i K bit 3 (raster-protocol.md §6)
_RASTER_MODE = 0x01  # ESC i a 01 (raster-protocol.md §1.3)
_TIFF = 0x02  # M 02: TIFF (PackBits) compression (raster-protocol.md §1.2, §4)
_UINT32_MAX = 0xFFFF_FFFF


class MediaTypeCode(enum.IntEnum):
    """Media type byte n2 of ``ESC i z``, the same in all four references (§2)."""

    CONTINUOUS = 0x0A
    DIE_CUT = 0x0B


def invalidate(count: int) -> bytes:
    """*count* invalidate bytes (``00``), which the printer ignores (§1.1)."""
    _require_int(count, "invalidate count", 0, _UINT32_MAX)
    return bytes(count)


def initialize() -> bytes:
    """``ESC @``: reset the mode settings (§1.2)."""
    return b"\x1b\x40"


def switch_to_raster_mode() -> bytes:
    """``ESC i a 01``: select raster command mode, where the model defines it (§1.3)."""
    return bytes((0x1B, 0x69, 0x61, _RASTER_MODE))


def status_information_request() -> bytes:
    """``ESC i S``: request one 32-byte status packet (§1.2; status-and-transports.md §1).

    Not part of a raster job: the driver sends it on its own before a job, never while the
    printer is printing (§9), and to read the status without printing (issue #43).
    """
    return b"iS"


def automatic_status_notification(*, enabled: bool) -> bytes:
    """``ESC i !``: ``00`` notifies (the default), ``01`` does not (§1.2)."""
    _require_bool(enabled, "enabled")
    return bytes((0x1B, 0x69, 0x21, 0x00 if enabled else 0x01))


def print_information(
    *,
    media_type: MediaTypeCode,
    width_mm: int,
    length_mm: int,
    raster_lines: int,
    first_page: bool,
    flags: int,
) -> bytes:
    """``ESC i z n1 … n10``: the print information of one page (§2).

    *flags* is n1, a combination of the ``PRINT_INFORMATION_*`` constants. *raster_lines* is
    written as a 32-bit little-endian count (n5 to n8). n9 is 0 on the first page and 1 on the
    following pages; n10 is 0.

    Raises:
        ConfigurationError: if a value does not fit its field or *flags* has an undefined bit.
    """
    if not isinstance(media_type, MediaTypeCode):
        raise ConfigurationError(f"media_type must be a MediaTypeCode, got {media_type!r}")
    _require_int(width_mm, "width_mm", 0, 0xFF)
    _require_int(length_mm, "length_mm", 0, 0xFF)
    _require_int(raster_lines, "raster_lines", 1, _UINT32_MAX)
    _require_bool(first_page, "first_page")
    known = (
        PRINT_INFORMATION_MEDIA_TYPE
        | PRINT_INFORMATION_MEDIA_WIDTH
        | PRINT_INFORMATION_MEDIA_LENGTH
        | PRINT_INFORMATION_QUALITY_PRIORITY
        | PRINT_INFORMATION_PRINTER_RECOVERY
    )
    _require_int(flags, "flags", 0, 0xFF)
    if flags & ~known:
        raise ConfigurationError(f"undefined print information flags: {flags & ~known:#04x}")
    return (
        bytes((0x1B, 0x69, 0x7A, flags, media_type, width_mm, length_mm))
        + raster_lines.to_bytes(4, "little")
        + bytes((0 if first_page else 1, 0))
    )


def various_mode(*, auto_cut: bool) -> bytes:
    """``ESC i M``: auto cut on (``40h``) or off (``00h``) (§6)."""
    _require_bool(auto_cut, "auto_cut")
    return bytes((0x1B, 0x69, 0x4D, _AUTO_CUT if auto_cut else 0x00))


def cut_every(labels: int) -> bytes:
    """``ESC i A n``: with auto cut on, cut after every *labels* labels, 1 to 255 (§6)."""
    _require_int(labels, "labels", 1, 0xFF)
    return bytes((0x1B, 0x69, 0x41, labels))


def expanded_mode(*, cut_at_end: bool) -> bytes:
    """``ESC i K``: cut at end (``08h``) on or off; high resolution and two-colour off (§6)."""
    _require_bool(cut_at_end, "cut_at_end")
    return bytes((0x1B, 0x69, 0x4B, _CUT_AT_END if cut_at_end else 0x00))


def margin(dots: int) -> bytes:
    """``ESC i d n1 n2``: the feed margin in dots, ``n1 + 256 * n2`` (§1.2).

    Only the field's range is checked here; the model's documented range is checked by the
    job encoder.
    """
    _require_int(dots, "margin", 0, 0xFFFF)
    return bytes((0x1B, 0x69, 0x64)) + dots.to_bytes(2, "little")


def select_no_compression() -> bytes:
    """``M 00``: select no compression for the raster lines that follow (§1.2, §4).

    ``M`` marks no default value, and ``ESC @`` is documented only to "initialize mode
    settings", so the printer's compression mode after initialisation is not established
    (P25-CMP). Send this only to a model whose reference defines ``M``.
    """
    return bytes((0x4D, 0x00))


def select_tiff_compression() -> bytes:
    """``M 02``: select TIFF (PackBits) compression for the raster lines that follow (§1.2, §4).

    Send this only to a model whose reference documents TIFF compression (§4.3).
    """
    return bytes((0x4D, _TIFF))


def raster_graphics(data: bytes) -> bytes:
    """``g 00 n d1 … dn``: one raster line of *data*, 1 to 255 bytes (§3.1).

    Without compression, *data* is the full head width in bytes; in TIFF mode it is the
    compressed line (§4.1).
    """
    if type(data) is not bytes:
        raise ConfigurationError(f"raster data must be bytes, got {type(data).__name__}")
    _require_int(len(data), "raster data length", 1, 0xFF)
    return bytes((0x67, 0x00, len(data))) + data


def zero_raster_graphics() -> bytes:
    """``Z``: one blank raster line (§1.2, §4.1).

    Defined in every reference except for QL-800, and in the newer references valid only in
    TIFF compression mode: send it only after ``M 02``.
    """
    return b"Z"


def print_page() -> bytes:
    """``0C``: print the page and end it; sent after every page except the last (§1, §8)."""
    return b""


def print_with_feeding() -> bytes:
    """``1A``: print the last page and feed (§1)."""
    return b"\x1a"


def _require_int(value: object, name: str, minimum: int, maximum: int) -> None:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ConfigurationError(
            f"{name} must be an int from {minimum} to {maximum}, got {value!r}"
        )


def _require_bool(value: object, name: str) -> None:
    if type(value) is not bool:
        raise ConfigurationError(f"{name} must be a bool, got {value!r}")
