"""Resolution and conversion between physical (millimetre) and raster (dot) dimensions.

Axis convention used throughout Prent:

- **horizontal**: across the print head, the label's *width*;
- **vertical**: along the feed direction, the label's *length*.

There is no global DPI. Every conversion takes an explicit resolution and an explicit
rounding rule (AGENTS.md §10).
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass
from fractions import Fraction

from prent.core._validation import require_enum, require_int, to_fraction
from prent.core.exceptions import ConfigurationError

__all__ = [
    "MM_PER_INCH",
    "PrintableArea",
    "Resolution",
    "Rounding",
    "dots_to_mm",
    "mm_to_dots",
]

MM_PER_INCH = Fraction(254, 10)
"""Exactly 25.4 millimetres per inch."""


class Rounding(enum.StrEnum):
    """How a fractional dot count is rounded to an integer."""

    FLOOR = "floor"
    """Round down. Never exceeds the physical size."""

    CEILING = "ceiling"
    """Round up. Never falls short of the physical size."""

    HALF_UP = "half_up"
    """Round to the nearest integer; exact halves round up."""

    def apply(self, value: Fraction) -> int:
        """Round an exact non-negative fraction according to this rule."""
        if self is Rounding.FLOOR:
            return math.floor(value)
        if self is Rounding.CEILING:
            return math.ceil(value)
        return math.floor(value + Fraction(1, 2))


@dataclass(frozen=True, slots=True)
class Resolution:
    """Printer resolution in dots per inch, independently per axis.

    ``horizontal_dpi`` is across the print head (label width); ``vertical_dpi`` is along the
    feed (label length). A model with a high-resolution mode that only changes the feed
    direction has, for example, ``Resolution(300, 600)``.

    Raises:
        ConfigurationError: if either value is not a positive integer.
    """

    horizontal_dpi: int
    vertical_dpi: int

    def __post_init__(self) -> None:
        require_int(self.horizontal_dpi, name="horizontal_dpi", minimum=1, error=ConfigurationError)
        require_int(self.vertical_dpi, name="vertical_dpi", minimum=1, error=ConfigurationError)

    def width_mm_to_dots(self, mm: int | float | Fraction, *, rounding: Rounding) -> int:
        """Convert a width (across the head) in millimetres to dots."""
        return mm_to_dots(mm, self.horizontal_dpi, rounding=rounding)

    def length_mm_to_dots(self, mm: int | float | Fraction, *, rounding: Rounding) -> int:
        """Convert a length (along the feed) in millimetres to dots."""
        return mm_to_dots(mm, self.vertical_dpi, rounding=rounding)

    def width_dots_to_mm(self, dots: int) -> float:
        """Convert a width (across the head) in dots to millimetres."""
        return dots_to_mm(dots, self.horizontal_dpi)

    def length_dots_to_mm(self, dots: int) -> float:
        """Convert a length (along the feed) in dots to millimetres."""
        return dots_to_mm(dots, self.vertical_dpi)


def mm_to_dots(mm: int | float | Fraction, dpi: int, *, rounding: Rounding) -> int:
    """Convert millimetres to dots at *dpi*, rounding as specified.

    The calculation is exact (``mm * dpi / 25.4`` in rational arithmetic) before rounding. A
    ``float`` is interpreted by its shortest decimal representation, so ``25.4`` mm is exactly
    300 dots at 300 dpi with every rounding rule.

    Raises:
        ConfigurationError: if *mm* is negative or not finite, *dpi* is not a positive integer
            or *rounding* is not a :class:`Rounding`.
    """
    value = to_fraction(mm, name="millimetres", error=ConfigurationError)
    if value < 0:
        raise ConfigurationError(f"millimetres must not be negative, got {mm!r}")
    require_int(dpi, name="dpi", minimum=1, error=ConfigurationError)
    require_enum(rounding, Rounding, name="rounding", error=ConfigurationError)
    return rounding.apply(value * dpi / MM_PER_INCH)


def dots_to_mm(dots: int, dpi: int) -> float:
    """Convert dots to millimetres at *dpi* (``dots * 25.4 / dpi``), without rounding.

    Callers that display millimetres choose their own display rounding.

    Raises:
        ConfigurationError: if *dots* is negative or *dpi* is not a positive integer.
    """
    require_int(dots, name="dots", minimum=0, error=ConfigurationError)
    require_int(dpi, name="dpi", minimum=1, error=ConfigurationError)
    return float(dots * MM_PER_INCH / dpi)


@dataclass(frozen=True, slots=True)
class PrintableArea:
    """The raster area, in dots, that a model can print on a given media.

    Printable dimensions depend on the model as well as on the media, so a driver provides
    this per model and media combination, from documented dot values rather than by
    recomputing millimetres (TC-MD-03, TC-MD-05).

    ``length_dots`` is ``None`` for continuous media, whose length is set by the job.

    Raises:
        ConfigurationError: if a dimension is not a positive integer.
    """

    width_dots: int
    length_dots: int | None = None

    def __post_init__(self) -> None:
        require_int(self.width_dots, name="width_dots", minimum=1, error=ConfigurationError)
        if self.length_dots is not None:
            require_int(self.length_dots, name="length_dots", minimum=1, error=ConfigurationError)
