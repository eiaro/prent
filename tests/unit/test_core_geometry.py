"""Resolution and physical/raster dimension conversion (TC-MD-03, TC-MD-05; AGENTS.md §10)."""

from fractions import Fraction

import pytest

from prent import (
    MM_PER_INCH,
    ConfigurationError,
    PrintableArea,
    Resolution,
    Rounding,
    dots_to_mm,
    mm_to_dots,
)


def test_mm_per_inch_is_exact() -> None:
    assert Fraction(254, 10) == MM_PER_INCH


def test_resolution_axes_are_independent() -> None:
    """TC-MD-03: horizontal and vertical resolution may differ."""
    res = Resolution(horizontal_dpi=300, vertical_dpi=600)
    assert res.width_mm_to_dots(25.4, rounding=Rounding.HALF_UP) == 300
    assert res.length_mm_to_dots(25.4, rounding=Rounding.HALF_UP) == 600
    assert res.width_dots_to_mm(300) == pytest.approx(25.4)
    assert res.length_dots_to_mm(600) == pytest.approx(25.4)


@pytest.mark.parametrize("dpi", [0, -300, 300.0, True, "300"])
def test_resolution_rejects_invalid_dpi(dpi: object) -> None:
    with pytest.raises(ConfigurationError):
        Resolution(dpi, 300)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        Resolution(300, dpi)  # type: ignore[arg-type]


def test_resolution_is_immutable() -> None:
    res = Resolution(300, 300)
    with pytest.raises(AttributeError):
        res.horizontal_dpi = 600  # type: ignore[misc]


def test_no_global_dpi_assumption() -> None:
    """AGENTS.md §10: conversion uses the given resolution, not 300 dpi."""
    assert mm_to_dots(25.4, 203, rounding=Rounding.FLOOR) == 203
    assert mm_to_dots(25.4, 600, rounding=Rounding.FLOOR) == 600


@pytest.mark.parametrize(
    ("rounding", "expected"),
    [(Rounding.FLOOR, 295), (Rounding.CEILING, 296), (Rounding.HALF_UP, 295)],
)
def test_mm_to_dots_rounding_rules(rounding: Rounding, expected: int) -> None:
    """TC-MD-05: 25 mm at 300 dpi is 295.27... dots; the rounding rule is explicit."""
    assert mm_to_dots(25, 300, rounding=rounding) == expected


def test_half_up_rounds_exact_halves_up() -> None:
    # 0.127 mm at 300 dpi is exactly 1.5 dots.
    assert mm_to_dots(Fraction(127, 1000), 300, rounding=Rounding.HALF_UP) == 2
    assert mm_to_dots(Fraction(127, 1000), 300, rounding=Rounding.FLOOR) == 1


@pytest.mark.parametrize("rounding", list(Rounding))
def test_float_millimetres_are_decimal_not_binary(rounding: Rounding) -> None:
    """25.4 mm is exactly 300 dots: no binary floating-point error under any rounding rule."""
    assert mm_to_dots(25.4, 300, rounding=rounding) == 300
    assert mm_to_dots(12.7, 300, rounding=rounding) == 150


def test_dots_to_mm_is_exact_ratio() -> None:
    """TC-MD-03: 696 dots at 300 dpi is 58.928 mm (no display rounding applied)."""
    assert dots_to_mm(696, 300) == pytest.approx(58.928)
    assert dots_to_mm(0, 300) == 0.0


@pytest.mark.parametrize("mm", [-1, float("nan"), float("inf"), "62", True, None])
def test_mm_to_dots_rejects_invalid_millimetres(mm: object) -> None:
    with pytest.raises(ConfigurationError):
        mm_to_dots(mm, 300, rounding=Rounding.FLOOR)  # type: ignore[arg-type]


def test_mm_to_dots_requires_rounding_rule() -> None:
    with pytest.raises(ConfigurationError):
        mm_to_dots(10, 300, rounding="floor")  # type: ignore[arg-type]


@pytest.mark.parametrize(("dots", "dpi"), [(-1, 300), (1, 0), (1.0, 300), (1, True)])
def test_dots_to_mm_rejects_invalid_values(dots: object, dpi: object) -> None:
    with pytest.raises(ConfigurationError):
        dots_to_mm(dots, dpi)  # type: ignore[arg-type]


def test_printable_area_continuous_and_fixed_length() -> None:
    """TC-MD-01: printable width in dots, and printable length in dots for die-cut media."""
    assert PrintableArea(696).length_dots is None
    assert PrintableArea(696, 271) == PrintableArea(width_dots=696, length_dots=271)


@pytest.mark.parametrize(("width", "length"), [(0, None), (696, 0), (-1, None), (696.0, None)])
def test_printable_area_rejects_non_positive_dimensions(width: object, length: object) -> None:
    with pytest.raises(ConfigurationError):
        PrintableArea(width, length)  # type: ignore[arg-type]
