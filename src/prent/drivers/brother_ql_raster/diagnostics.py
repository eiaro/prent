"""Brother QL raster orientation diagnostics for hardware verification BR-HW01 (issue #23).

Two original, asymmetric test patterns are generated here, as logical rows (one byte per
printable column, 1 black, 0 white). A :class:`DiagnosticPayload` encodes one of them with the
production encoder (:func:`~prent.drivers.brother_ql_raster.job.encode_raster_job`) under an
explicitly named orientation hypothesis. Nothing is sent: a maintainer transmits a payload
once, by hand, as described in ``docs/archive/brother-ql/hardware-investigations.md``.

``BR-HW01-ORI-1`` (orientation; media with equal left and right pin margins, that is ``62``)
    Equal margins put the print area on the same pins under either margin hypothesis, so this
    label is on the tape whatever the hypothesis. Features, from the first-fed end
    (rows are in feed order):

    - a 3-dot frame around the whole printable area (printable-area alignment);
    - a large "F" in the corner of logical column 0 and row 0 (logical left and right, and
      feed direction: the letter is chiral, so a mirrored print shows a mirrored "F");
    - a single block of three whole bytes at the first-byte end of the print area and two
      such blocks at the last-byte end (first and last raster bytes; whole bytes do not
      depend on the bit order);
    - a byte ruler: alternate whole bytes black and white;
    - a comb of data value ``80h`` in every whole byte, then a comb of ``01h`` (MSB and LSB
      positions, read against the ruler);
    - a diagonal hatch: row *r* sets every whole byte to ``F0h`` rotated right by
      ``r mod 8`` bits; the stripes lean towards the last-byte end if the printer takes the
      MSB first, and towards the first-byte end if it takes the LSB first.

    The block, ruler, comb and hatch are defined as data byte values, so their bytes are the
    same under every hypothesis; only the frame and the "F" move with the hypothesis.

``BR-HW01-ALN-1`` (alignment; any continuous media, intended for narrow tape such as ``29``)
    A 3-dot frame and an "F", sparse on purpose. On media with unequal margins the print area
    lands on the tape only under the right margin hypothesis; under the wrong one it lands on
    pins outside the tape and the label comes out blank or clipped.

Pattern design and expected observations:
``docs/archive/brother-ql/hardware-investigations.md``. The
patterns are
Prent's own; no printer library, its output or captured traffic was used.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from prent.core.exceptions import ConfigurationError, UnsupportedMediaError
from prent.core.media import MediaForm
from prent.drivers.brother_ql_raster.catalog import ResolvedCombination, resolve
from prent.drivers.brother_ql_raster.job import (
    CutterSettings,
    RasterJobSettings,
    encode_raster_job,
)
from prent.drivers.brother_ql_raster.raster import (
    RasterOrientation,
    logical_column,
    position_mask,
    print_area_start,
)

__all__ = [
    "ALIGNMENT_PATTERN",
    "ORIENTATION_PATTERN",
    "PATTERNS",
    "DiagnosticPattern",
    "DiagnosticPayload",
    "alignment_pattern",
    "diagnostic_payload",
    "orientation_pattern",
]

ORIENTATION_PATTERN = "BR-HW01-ORI-1"
"""Identifier of the orientation pattern (equal-margin media)."""

ALIGNMENT_PATTERN = "BR-HW01-ALN-1"
"""Identifier of the narrow-media alignment pattern."""

PATTERNS = (ORIENTATION_PATTERN, ALIGNMENT_PATTERN)
"""Identifiers of the available patterns."""

_FRAME = 3
_ORI_LENGTH = 400
_ALN_LENGTH = 200
# Bands of the orientation pattern, as row ranges [start, end).
_F_ORIGIN = 12
_MARKERS = (150, 190)
_RULER = (210, 240)
_MSB_COMB = (240, 260)
_LSB_COMB = (260, 280)
_HATCH = (300, 380)
_MARKER_BYTES = 3


@dataclass(frozen=True, slots=True, kw_only=True)
class DiagnosticPattern:
    """A generated test pattern: logical rows for one model, media and hypothesis.

    ``rows`` are in feed order, one byte per printable column, 1 for black and 0 for white.
    """

    identifier: str
    combination: ResolvedCombination
    orientation: RasterOrientation
    rows: tuple[bytes, ...]

    @property
    def width_dots(self) -> int:
        """Printable width: the number of columns."""
        return len(self.rows[0])

    @property
    def length_dots(self) -> int:
        """The number of raster lines."""
        return len(self.rows)


@dataclass(frozen=True, slots=True, kw_only=True)
class DiagnosticPayload:
    """A complete, explicitly identified diagnostic raster job. Never sent automatically.

    ``identifier`` names everything that decides the bytes, for example
    ``BR-HW01-ORI-1/QL-820NWB/62/H-LFM/recovery-on/cut-auto1-end/margin-35``.
    """

    identifier: str
    pattern: DiagnosticPattern
    settings: RasterJobSettings
    data: bytes

    @property
    def sha256(self) -> str:
        """SHA-256 of ``data``, in hexadecimal, for the verification record."""
        return hashlib.sha256(self.data).hexdigest()


def orientation_pattern(
    combination: ResolvedCombination, orientation: RasterOrientation
) -> DiagnosticPattern:
    """Generate ``BR-HW01-ORI-1`` for *combination* under *orientation*.

    Raises:
        UnsupportedMediaError: if the media is not continuous or its documented left and right
            pin margins differ (only ``62`` among the implemented media qualifies).
        ConfigurationError: if an argument has the wrong type.
    """
    canvas = _Canvas(combination, orientation, _ORI_LENGTH)
    layout = combination.geometry.pins
    if layout.left_margin_pins != layout.right_margin_pins:
        raise UnsupportedMediaError(
            combination.media.identifier,
            f"{ORIENTATION_PATTERN} needs media with equal left and right pin margins, so that "
            f"the margin hypothesis cannot move it off the tape; media "
            f"{combination.media.identifier!r} has {layout.left_margin_pins} and "
            f"{layout.right_margin_pins} (use {ALIGNMENT_PATTERN})",
        )
    canvas.frame()
    canvas.letter_f(_F_ORIGIN, _F_ORIGIN, 96)
    first, last = canvas.whole_bytes()
    if last - first + 1 < 4 * _MARKER_BYTES:
        raise UnsupportedMediaError(
            combination.media.identifier, f"media too narrow for {ORIENTATION_PATTERN}"
        )
    for offset in range(_MARKER_BYTES):
        canvas.byte_value(_MARKERS, first + offset, 0xFF)  # one block: first-byte end
        canvas.byte_value(_MARKERS, last - offset, 0xFF)  # two blocks: last-byte end
        canvas.byte_value(_MARKERS, last - _MARKER_BYTES - 1 - offset, 0xFF)
    for index in range(first, last + 1):
        if (index - first) % 2 == 0:
            canvas.byte_value(_RULER, index, 0xFF)
        canvas.byte_value(_MSB_COMB, index, 0x80)
        canvas.byte_value(_LSB_COMB, index, 0x01)
        for row in range(*_HATCH):
            shift = (row - _HATCH[0]) % 8
            canvas.byte_value((row, row + 1), index, _rotate_right(0xF0, shift))
    return canvas.pattern(ORIENTATION_PATTERN)


def alignment_pattern(
    combination: ResolvedCombination, orientation: RasterOrientation
) -> DiagnosticPattern:
    """Generate ``BR-HW01-ALN-1`` for *combination* under *orientation*.

    Raises:
        UnsupportedMediaError: if the media is not continuous.
        ConfigurationError: if an argument has the wrong type.
    """
    canvas = _Canvas(combination, orientation, _ALN_LENGTH)
    canvas.frame()
    size = min(96, canvas.width - 2 * _F_ORIGIN) // 4 * 4
    canvas.letter_f(_F_ORIGIN, _F_ORIGIN, size)
    return canvas.pattern(ALIGNMENT_PATTERN)


def diagnostic_payload(
    model: str,
    media: str,
    pattern: str,
    *,
    orientation: RasterOrientation,
    cutter: CutterSettings,
    printer_recovery: bool,
    margin_dots: int | None = None,
) -> DiagnosticPayload:
    """Generate one explicitly identified diagnostic job. Nothing is sent.

    *pattern* is :data:`ORIENTATION_PATTERN` or :data:`ALIGNMENT_PATTERN`. Every other
    argument is a :class:`~prent.drivers.brother_ql_raster.job.RasterJobSettings` field and is
    part of the payload's identifier.

    Raises:
        ConfigurationError: if *pattern* is unknown or an argument is invalid.
        UnknownModelError, UnsupportedModelError, UnknownMediaError, IncompatibleMediaError:
            as :func:`~prent.drivers.brother_ql_raster.resolve`.
        UnsupportedMediaError, UnsupportedCapabilityError, InvalidPrintOptionsError: if the
            pattern or the job cannot be encoded for the combination.
    """
    settings = RasterJobSettings(
        orientation=orientation,
        cutter=cutter,
        printer_recovery=printer_recovery,
        margin_dots=margin_dots,
    )
    combination = resolve(model, media)
    if pattern == ORIENTATION_PATTERN:
        generated = orientation_pattern(combination, orientation)
    elif pattern == ALIGNMENT_PATTERN:
        generated = alignment_pattern(combination, orientation)
    else:
        raise ConfigurationError(
            f"unknown diagnostic pattern {pattern!r}; known: {', '.join(PATTERNS)}"
        )
    data = encode_raster_job(combination, generated.rows, settings)
    margin = combination.model.continuous_margin_min_dots if margin_dots is None else margin_dots
    identifier = "/".join(
        (
            generated.identifier,
            combination.model.identifier,
            combination.media.identifier,
            orientation.name,
            f"recovery-{'on' if printer_recovery else 'off'}",
            _cutter_name(cutter),
            f"margin-{margin}",
        )
    )
    return DiagnosticPayload(identifier=identifier, pattern=generated, settings=settings, data=data)


def _cutter_name(cutter: CutterSettings) -> str:
    parts = [f"auto{cutter.cut_every}" if cutter.auto_cut else "noauto"]
    parts.append("end" if cutter.cut_at_end else "noend")
    return "cut-" + "-".join(parts)


def _rotate_right(value: int, shift: int) -> int:
    return ((value >> shift) | (value << (8 - shift))) & 0xFF


class _Canvas:
    """Logical rows under construction, with drawing in logical and in data-byte terms."""

    def __init__(
        self, combination: ResolvedCombination, orientation: RasterOrientation, length: int
    ) -> None:
        if not isinstance(combination, ResolvedCombination):
            raise ConfigurationError(
                f"combination must be a ResolvedCombination, got {type(combination).__name__}"
            )
        if not isinstance(orientation, RasterOrientation):
            raise ConfigurationError(
                f"an explicit RasterOrientation hypothesis is required, got {orientation!r}"
            )
        if combination.media.form is not MediaForm.CONTINUOUS:
            raise UnsupportedMediaError(
                combination.media.identifier,
                "diagnostic patterns are defined for continuous media only",
            )
        self._combination = combination
        self._orientation = orientation
        self._layout = combination.geometry.pins
        self.width = combination.printable_area.width_dots
        self._rows = [bytearray(self.width) for _ in range(length)]

    def fill(self, columns: tuple[int, int], rows: tuple[int, int]) -> None:
        """Make the logical rectangle [columns) by [rows) black."""
        start, end = columns
        for row in range(*rows):
            self._rows[row][start:end] = b"\x01" * (end - start)

    def frame(self) -> None:
        """A frame of ``_FRAME`` dots along the edges of the printable area."""
        width, length = self.width, len(self._rows)
        self.fill((0, width), (0, _FRAME))
        self.fill((0, width), (length - _FRAME, length))
        self.fill((0, _FRAME), (0, length))
        self.fill((width - _FRAME, width), (0, length))

    def letter_f(self, x: int, y: int, size: int) -> None:
        """A block "F" with its top-left corner at logical (*x*, *y*): *size* wide, 5/4 high."""
        stroke = size // 4
        self.fill((x, x + stroke), (y, y + size * 5 // 4))  # stem
        self.fill((x, x + size), (y, y + stroke))  # top bar
        self.fill((x, x + size * 3 // 4), (y + 2 * stroke, y + 3 * stroke))  # middle bar

    def whole_bytes(self) -> tuple[int, int]:
        """The first and last data byte whose eight positions are all in the print area."""
        start = print_area_start(self._layout, self._orientation)
        end = start + self._layout.print_pins
        return -(-start // 8), end // 8 - 1

    def byte_value(self, rows: tuple[int, int], index: int, value: int) -> None:
        """Make data byte *index* equal *value* in [rows), through the hypothesis."""
        for offset in range(8):
            position = 8 * index + offset
            _, mask = position_mask(position, self._orientation)
            if not value & mask:
                continue
            column = logical_column(position, self._layout, self._orientation)
            if column is None:  # pragma: no cover - whole_bytes() keeps bytes in the area
                raise ConfigurationError(f"data byte {index} is not in the print area")
            for row in range(*rows):
                self._rows[row][column] = 1

    def pattern(self, identifier: str) -> DiagnosticPattern:
        return DiagnosticPattern(
            identifier=identifier,
            combination=self._combination,
            orientation=self._orientation,
            rows=tuple(bytes(row) for row in self._rows),
        )
