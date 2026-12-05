"""Brother QL raster: model capabilities, protocol parameters, physical media and printable
geometry, with the manufacturer-reference arithmetic (TC-MD-01, TC-MD-02, TC-MD-03, TC-MD-04,
TC-MD-05; D4-FEED, BR-C07, BR-C03).

Expected values are the documented dot counts in docs/protocols/brother/models-and-media.md
§2 and §6, typed here independently of the package data.
"""

from fractions import Fraction

import pytest

from prent import (
    Color,
    MediaForm,
    ModelProfile,
    PrintableArea,
    PrintTarget,
    Resolution,
    Rounding,
    Support,
    dots_to_mm,
    mm_to_dots,
)
from prent.drivers.brother_ql_raster import (
    DRIVER_IDENTIFIER,
    MediaGeometry,
    Unresolved,
    get_media,
    get_model,
    list_media,
    list_models,
    resolve,
)

MODELS = ("QL-700", "QL-820NWB")

# models-and-media.md §6.2 (720-pin head) and §6.3: tape width, width offset,
# pins left / print / right, label length, length offset.
CONTINUOUS = {
    "12": (142, 18, (585, 106, 29)),
    "29": (342, 18, (408, 306, 6)),
    "38": (449, 18, (295, 413, 12)),
    "50": (590, 18, (154, 554, 12)),
    "54": (636, 23, (130, 590, 0)),
    "62": (732, 18, (12, 696, 12)),
}
NOMINAL_WIDTH_MM = {"12": 12, "29": 29, "38": 38, "50": 50, "54": 54, "62": 62, "62x29": 62}


def _geometry(model: str, media: str) -> MediaGeometry:
    return resolve(model, media).geometry


# ---------------------------------------------------------------------------
# Model capabilities
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("model", MODELS)
def test_resolution_is_standard_300_dpi(model: str) -> None:
    """TC-MD-03: 300 x 300 dpi; the 600 dpi mode is out of scope."""
    assert get_model(model).capabilities.resolution == Resolution(300, 300)


@pytest.mark.parametrize("model", MODELS)
def test_continuous_length_limits(model: str) -> None:
    """TC-MD-04: 150 to 11811 dots (V6 §3.2.4 p.10; QL800 §2.3.4 p.20-21)."""
    capabilities = get_model(model).capabilities
    assert capabilities.min_length_dots == 150
    assert capabilities.max_length_dots == 11811


@pytest.mark.parametrize("model", MODELS)
def test_head_width_and_raster_line(model: str) -> None:
    """720-pin head, 90 data bytes per uncompressed raster line; 90 x 8 = 720."""
    brother_model = get_model(model)
    assert brother_model.family.head_pins == 720
    assert brother_model.family.raster_line_bytes == 90
    assert brother_model.family.raster_line_bytes * 8 == brother_model.family.head_pins
    assert brother_model.capabilities.max_print_width_dots == brother_model.family.head_pins


def test_model_families_and_references() -> None:
    assert get_model("QL-700").family.name == "V6-720"
    assert get_model("QL-700").family.reference == "BRO-QL-V6"
    assert get_model("QL-820NWB").family.name == "R101-720"
    assert get_model("QL-820NWB").family.reference == "BRO-QL800-R101"


def test_ql_700_capabilities() -> None:
    """QL-700: no compression and no two-colour command in BRO-QL-V6; cutter and status
    documented."""
    capabilities = get_model("QL-700").capabilities
    assert capabilities.continuous_media is Support.SUPPORTED
    assert capabilities.die_cut_media is Support.SUPPORTED
    assert capabilities.automatic_cutting is Support.SUPPORTED
    assert capabilities.compression is Support.UNSUPPORTED
    assert capabilities.two_color is Support.UNSUPPORTED
    assert capabilities.status_reporting is Support.SUPPORTED


def test_ql_820nwb_capabilities() -> None:
    """QL-820NWB: compression documented; two-colour left UNKNOWN while BR-Q04 is open."""
    capabilities = get_model("QL-820NWB").capabilities
    assert capabilities.continuous_media is Support.SUPPORTED
    assert capabilities.die_cut_media is Support.SUPPORTED
    assert capabilities.automatic_cutting is Support.SUPPORTED
    assert capabilities.compression is Support.SUPPORTED
    assert capabilities.two_color is Support.UNKNOWN
    assert not capabilities.two_color.is_supported
    assert capabilities.status_reporting is Support.SUPPORTED


@pytest.mark.parametrize("model", MODELS)
def test_continuous_feed_margin_range(model: str) -> None:
    """TC-MD-02, D4-FEED: the continuous margin is 35 to 1500 dots; 35 dots = 3 mm."""
    brother_model = get_model(model)
    assert brother_model.continuous_margin_min_dots == 35
    assert brother_model.continuous_margin_max_dots == 1500
    assert round(dots_to_mm(35, 300), 2) == 2.96
    assert round(dots_to_mm(1500, 300), 1) == 127.0


def test_die_cut_feed_margin_is_zero_on_ql_820nwb() -> None:
    """TC-MD-02, D4-FEED: the die-cut margin command value is 0 (QL800 §2.3.3 p.20)."""
    assert get_model("QL-820NWB").die_cut_margin_dots == 0


def test_die_cut_feed_margin_on_ql_700_stays_unresolved() -> None:
    """BR-C07: the V6 die-cut margin exception is not turned into an invented value."""
    margin = get_model("QL-700").die_cut_margin_dots
    assert isinstance(margin, Unresolved)
    assert margin == Unresolved(finding="BR-C07", verification="BR-HW10")


# ---------------------------------------------------------------------------
# Physical media
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("media", ["12", "29", "38", "50", "54", "62"])
def test_continuous_media_physical_definition(media: str) -> None:
    """TC-MD-01: nominal width in mm, endless, black only."""
    definition = get_media(media)
    assert definition.form is MediaForm.CONTINUOUS
    assert definition.width_mm == NOMINAL_WIDTH_MM[media]
    assert definition.length_mm is None
    assert definition.colors == (Color.BLACK,)


def test_die_cut_media_physical_definition() -> None:
    """TC-MD-01: 62 mm x 29 mm die-cut label."""
    definition = get_media("62x29")
    assert definition.form is MediaForm.DIE_CUT
    assert definition.width_mm == 62
    assert definition.length_mm == 29
    assert not definition.is_multicolor


def test_media_are_monochrome() -> None:
    """Two-colour output is deferred (BR-Q04)."""
    assert all(item.colors == (Color.BLACK,) for item in list_media())


# ---------------------------------------------------------------------------
# Printable geometry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("media", list(CONTINUOUS))
def test_continuous_geometry(model: str, media: str) -> None:
    """TC-MD-01, TC-MD-05: documented dot values per head family."""
    tape_width, width_offset, (left, printable, right) = CONTINUOUS[media]
    geometry = _geometry(model, media)
    assert geometry.tape_width_dots == tape_width
    assert geometry.width_offset_dots == width_offset
    assert (geometry.pins.left_margin_pins, geometry.pins.print_pins) == (left, printable)
    assert geometry.pins.right_margin_pins == right
    assert geometry.printable_area == PrintableArea(width_dots=printable)
    assert geometry.label_length_dots is None
    assert geometry.length_offset_dots is None


@pytest.mark.parametrize("model", MODELS)
def test_die_cut_geometry(model: str) -> None:
    """TC-MD-01: 62x29 printable 696 x 271, label 732 x 341, offsets 18 and 35."""
    geometry = _geometry(model, "62x29")
    assert geometry.printable_area == PrintableArea(width_dots=696, length_dots=271)
    assert geometry.tape_width_dots == 732
    assert geometry.width_offset_dots == 18
    assert geometry.label_length_dots == 341
    assert geometry.length_offset_dots == 35
    assert (geometry.pins.left_margin_pins, geometry.pins.print_pins) == (12, 696)
    assert geometry.pins.right_margin_pins == 12


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("media", list(NOMINAL_WIDTH_MM))
def test_reference_arithmetic_is_consistent(model: str, media: str) -> None:
    """Pins sum to the head width; the print area is the printable width; the tape is the
    printable width plus both width offsets; die-cut labels are the printable length plus
    both length offsets (models-and-media §6.2, §6.3)."""
    brother_model = get_model(model)
    geometry = _geometry(model, media)
    area = geometry.printable_area
    assert geometry.pins.total_pins == brother_model.family.head_pins
    assert geometry.pins.print_pins == area.width_dots
    assert geometry.tape_width_dots == area.width_dots + 2 * geometry.width_offset_dots
    if geometry.label_length_dots is not None:
        assert geometry.length_offset_dots is not None
        assert area.length_dots is not None
        assert geometry.label_length_dots == area.length_dots + 2 * geometry.length_offset_dots


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("media", list(NOMINAL_WIDTH_MM))
def test_head_width_is_not_printable_width(model: str, media: str) -> None:
    """The printable width is per media and narrower than the 720-pin head."""
    assert _geometry(model, media).printable_area.width_dots < get_model(model).family.head_pins


def test_dot_to_millimetre_arithmetic_matches_the_references() -> None:
    """TC-MD-05: documented dots, converted with dots x 25.4 / 300 (models-and-media §6.1)."""
    assert round(dots_to_mm(696, 300), 2) == 58.93  # 62 mm printable width, "58.9 mm"
    assert round(dots_to_mm(732, 300), 2) == 61.98  # 62 mm tape width as given in V6
    assert dots_to_mm(150, 300) == 12.7  # minimum length, exact
    assert round((236 + 2 * 35) * 25.4 / 300, 2) == 25.91  # findings.md §4 example
    # The documented maximum 11811 dots is 1000 mm truncated (exactly 11811.02).
    assert mm_to_dots(1000, 300, rounding=Rounding.FLOOR) == 11811
    assert Fraction(1000 * 300) / Fraction(254, 10) > 11811


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("media", list(NOMINAL_WIDTH_MM))
def test_geometry_fits_the_core_print_target(model: str, media: str) -> None:
    """The documented geometry is valid for the core PrintTarget (TC-MD-01, TC-MD-03)."""
    combination = resolve(model, media)
    target = PrintTarget(
        driver=DRIVER_IDENTIFIER,
        model=combination.model.profile,
        media=combination.media,
        printable_area=combination.printable_area,
    )
    assert isinstance(target.model, ModelProfile)
    assert target.printable_area.width_dots <= target.model.capabilities.max_print_width_dots


def test_models_and_media_are_immutable() -> None:
    model = list_models()[0]
    with pytest.raises(AttributeError):
        model.die_cut_margin_dots = 0  # type: ignore[misc]
    with pytest.raises(TypeError):
        model.family.media_geometry["62"] = model.family.media_geometry["12"]  # type: ignore[index]
