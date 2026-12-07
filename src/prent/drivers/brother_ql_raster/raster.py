"""Brother QL raster lines: full-head bit packing under an explicit orientation hypothesis.

An uncompressed raster line covers every head pin: 90 data bytes for a 720-pin head, margins
included, with the margin pins blank (raster-protocol.md §3.1). A data bit of 1 prints a dot,
so a black pixel is 1 and a white pixel is 0 (§3.2). These facts are documented [M].

**How a logical image column reaches a head pin is not documented reliably** (BR-C03, BR-C12).
Three questions are open, and D4-ORI requires them to be settled by asymmetric hardware test
patterns (BR-HW01), never by choosing a value:

1. Which documented margin, "left" or "right", lies at the first data byte
   (:class:`MarginSide`).
2. Whether logical column 0 lies at the first-byte end or the last-byte end of the print area
   (:class:`LineEnd`).
3. Whether the first pin of each byte is its most or its least significant bit
   (:class:`BitOrder`).

A :class:`RasterOrientation` names one answer to all three: a *hypothesis*. Every function
that packs a line takes one explicitly; there is no default. The eight hypotheses are
:data:`ORIENTATION_HYPOTHESES`. Expected bytes computed under a hypothesis are arithmetic, not
verified Brother behaviour.

Decision D27-ORI (issue #27) settles the three questions for the 12 models whose official
driver output was observed: ``H-RLM`` reproduces that output and is the implementation rule.
The catalogue records it per model as
:attr:`~prent.drivers.brother_ql_raster.models.BrotherModel.raster_orientation` (issue #29),
and the job encoder applies it unless a hypothesis is named (issue #31). The packing functions
here still take one explicitly.

Positions on a line are counted from the first data byte: position *p* is in byte ``p // 8``,
at bit ``0x80 >> (p % 8)`` (MSB first) or ``1 << (p % 8)`` (LSB first).

Everything here is deterministic, performs no I/O and returns immutable ``bytes``. Pillow is
not imported: :func:`raster_rows` only calls methods of the prepared image it is given.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING

from prent.core.exceptions import ConfigurationError, ImageValidationError
from prent.drivers.brother_ql_raster.geometry import PinLayout

if TYPE_CHECKING:
    from prent.drivers.brother_ql_raster.models import HeadFamily
    from prent.drivers.brother_ql_raster.preparation import PreparedImage

__all__ = [
    "ORIENTATION_HYPOTHESES",
    "BitOrder",
    "LineEnd",
    "MarginSide",
    "RasterOrientation",
    "line_position",
    "logical_column",
    "orientation_hypothesis",
    "pack_raster_line",
    "position_mask",
    "print_area_start",
    "raster_rows",
]


class MarginSide(enum.StrEnum):
    """A margin as the references name it in their pin tables. Its physical side is unknown."""

    LEFT = "left"
    RIGHT = "right"


class LineEnd(enum.StrEnum):
    """An end of a raster line, by data byte order."""

    FIRST_BYTE = "first-byte"
    LAST_BYTE = "last-byte"


class BitOrder(enum.StrEnum):
    """Which bit of a data byte drives the byte's first position on the line."""

    MSB_FIRST = "msb-first"
    LSB_FIRST = "lsb-first"


@dataclass(frozen=True, slots=True, kw_only=True)
class RasterOrientation:
    """One **unverified** hypothesis for mapping logical columns to raster data (BR-HW01).

    - ``first_byte_margin``: the documented margin that lies at the first data byte. The print
      area starts after that margin's pin count.
    - ``column_zero``: the end of the print area where logical column 0 (the left column of
      the prepared image, as the caller drew it) is placed.
    - ``bit_order``: the bit that drives the first position of each byte.

    :attr:`name` identifies the hypothesis in diagnostic payloads, for example ``H-LFM``
    (left margin first, column 0 at the first-byte end, MSB first).
    """

    first_byte_margin: MarginSide
    column_zero: LineEnd
    bit_order: BitOrder

    def __post_init__(self) -> None:
        if not isinstance(self.first_byte_margin, MarginSide):
            raise ConfigurationError(
                f"first_byte_margin must be a MarginSide, got {self.first_byte_margin!r}"
            )
        if not isinstance(self.column_zero, LineEnd):
            raise ConfigurationError(f"column_zero must be a LineEnd, got {self.column_zero!r}")
        if not isinstance(self.bit_order, BitOrder):
            raise ConfigurationError(f"bit_order must be a BitOrder, got {self.bit_order!r}")

    @property
    def name(self) -> str:
        """``H-`` and three letters: margin (``L``/``R``), column 0 end (``F``/``L``), bits
        (``M``/``L``)."""
        margin = "L" if self.first_byte_margin is MarginSide.LEFT else "R"
        column = "F" if self.column_zero is LineEnd.FIRST_BYTE else "L"
        bits = "M" if self.bit_order is BitOrder.MSB_FIRST else "L"
        return f"H-{margin}{column}{bits}"

    @property
    def description(self) -> str:
        """The hypothesis in words."""
        return (
            f"{self.first_byte_margin} margin at the first data byte; logical column 0 at "
            f"the {self.column_zero} end of the print area; {self.bit_order} within each byte"
        )


ORIENTATION_HYPOTHESES: tuple[RasterOrientation, ...] = tuple(
    RasterOrientation(first_byte_margin=margin, column_zero=column, bit_order=bits)
    for margin in MarginSide
    for column in LineEnd
    for bits in BitOrder
)
"""All eight hypotheses, in a fixed order. ``H-RLM`` is the implementation rule for the
catalogued models (D27-ORI); the others remain for diagnostics (BR-HW01)."""


def orientation_hypothesis(name: str) -> RasterOrientation:
    """Return the hypothesis called *name*, for example ``"H-LFM"``.

    Raises:
        ConfigurationError: if no hypothesis has that name.
    """
    for hypothesis in ORIENTATION_HYPOTHESES:
        if hypothesis.name == name:
            return hypothesis
    names = ", ".join(item.name for item in ORIENTATION_HYPOTHESES)
    raise ConfigurationError(f"unknown orientation hypothesis {name!r}; known: {names}")


def print_area_start(layout: PinLayout, orientation: RasterOrientation) -> int:
    """The line position of the print area's first-byte end under *orientation*."""
    _require_orientation(orientation)
    if orientation.first_byte_margin is MarginSide.LEFT:
        return layout.left_margin_pins
    return layout.right_margin_pins


def line_position(column: int, layout: PinLayout, orientation: RasterOrientation) -> int:
    """The line position of logical *column* under *orientation*.

    Raises:
        ConfigurationError: if *column* is not in the print area.
    """
    if type(column) is not int or not 0 <= column < layout.print_pins:
        raise ConfigurationError(
            f"column must be an int from 0 to {layout.print_pins - 1}, got {column!r}"
        )
    start = print_area_start(layout, orientation)
    if orientation.column_zero is LineEnd.FIRST_BYTE:
        return start + column
    return start + layout.print_pins - 1 - column


def logical_column(position: int, layout: PinLayout, orientation: RasterOrientation) -> int | None:
    """The logical column at line *position* under *orientation*, or ``None`` in a margin.

    The inverse of :func:`line_position`.
    """
    if type(position) is not int or not 0 <= position < layout.total_pins:
        raise ConfigurationError(
            f"position must be an int from 0 to {layout.total_pins - 1}, got {position!r}"
        )
    offset = position - print_area_start(layout, orientation)
    if not 0 <= offset < layout.print_pins:
        return None
    if orientation.column_zero is LineEnd.FIRST_BYTE:
        return offset
    return layout.print_pins - 1 - offset


def position_mask(position: int, orientation: RasterOrientation) -> tuple[int, int]:
    """The data byte index and bit mask of line *position* under *orientation*."""
    _require_orientation(orientation)
    if type(position) is not int or position < 0:
        raise ConfigurationError(f"position must be a non-negative int, got {position!r}")
    index, bit = divmod(position, 8)
    if orientation.bit_order is BitOrder.MSB_FIRST:
        return index, 0x80 >> bit
    return index, 1 << bit


# One logical row has one byte per column: 1 for black, 0 for white.
_ROW_TO_ASCII = bytes.maketrans(b"\x00\x01", b"01")
_REVERSED_BITS = bytes(int(f"{value:08b}"[::-1], 2) for value in range(256))
# A mode "1" image converted to "L" has only 0 (black) and 255 (white). Anything else is
# marked 2 and rejected: the encoder never thresholds again.
_L_TO_ROW = bytes(1 if value == 0 else 0 if value == 255 else 2 for value in range(256))


def pack_raster_line(
    row: bytes, *, layout: PinLayout, family: HeadFamily, orientation: RasterOrientation
) -> bytes:
    """Pack one logical row into the uncompressed data of one full-head raster line.

    *row* has one byte per printable column, 1 for black and 0 for white, in logical column
    order. The result has ``family.raster_line_bytes`` bytes. The print area is placed under
    *orientation*; every margin pin is 0.

    Raises:
        ConfigurationError: if *layout* does not fill *family*'s head, the head is not a whole
            number of bytes, or *orientation* is not a ``RasterOrientation``.
        ImageValidationError: if *row* is not ``bytes`` of the printable width containing only
            0 and 1.
    """
    _require_orientation(orientation)
    head_pins = family.head_pins
    if head_pins != 8 * family.raster_line_bytes or layout.total_pins != head_pins:
        raise ConfigurationError(
            f"pin layout {layout} does not fill the {head_pins}-pin head of {family.name} "
            f"({family.raster_line_bytes} bytes per line)"
        )
    supplied: object = row
    if type(supplied) is not bytes or len(row) != layout.print_pins:
        raise ImageValidationError(
            f"a raster row must be bytes of length {layout.print_pins}, got "
            f"{type(supplied).__name__}"
            + (f" of length {len(row)}" if type(supplied) is bytes else "")
        )
    if row.translate(None, b"\x00\x01"):
        raise ImageValidationError("a raster row may contain only 0 (white) and 1 (black)")
    bits = row.translate(_ROW_TO_ASCII)
    if orientation.column_zero is LineEnd.LAST_BYTE:
        bits = bits[::-1]
    start = print_area_start(layout, orientation)
    line = b"0" * start + bits + b"0" * (head_pins - start - layout.print_pins)
    data = int(line, 2).to_bytes(family.raster_line_bytes, "big")
    if orientation.bit_order is BitOrder.LSB_FIRST:
        data = data.translate(_REVERSED_BITS)
    return data


def raster_rows(prepared: PreparedImage) -> tuple[bytes, ...]:
    """The logical rows of *prepared*, in feed order: one byte per column, 1 black, 0 white.

    The prepared monochrome content is read as it is: no thresholding, padding, resizing or
    rotation. *prepared* is not changed (it hands out a copy of its pixels).

    Raises:
        ImageValidationError: if the pixels are not exactly black and white.
    """
    width, length = prepared.width_dots, prepared.length_dots
    levels = prepared.to_image().convert("L").tobytes()
    if len(levels) != width * length:
        raise ImageValidationError("the prepared image has an unexpected pixel layout")
    rows = tuple(levels[y * width : (y + 1) * width].translate(_L_TO_ROW) for y in range(length))
    if any(b"\x02" in row for row in rows):
        raise ImageValidationError("the prepared image is not purely black and white")
    return rows


def _require_orientation(orientation: object) -> None:
    if not isinstance(orientation, RasterOrientation):
        raise ConfigurationError(
            "an explicit RasterOrientation hypothesis is required (BR-HW01; there is no "
            f"default orientation), got {orientation!r}"
        )
