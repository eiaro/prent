"""Brother QL raster: model/media compatibility under D7-Q05 (TC-MD-06, TC-ID-07, TC-ID-08;
BR-Q05).

Expected dispositions are typed here from docs/protocols/brother/models-and-media.md §3 and §4,
independently of the package data.
"""

import pytest

from prent import (
    IncompatibleMediaError,
    Support,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedModelError,
    require_media_compatible,
)
from prent.drivers.brother_ql_raster import (
    MEDIA_IDENTIFIERS,
    MediaDocumentation,
    Unresolved,
    get_model,
    media_support,
    resolve,
)

ALL_MEDIA = [entry.identifier for entry in MEDIA_IDENTIFIERS]

V6_720_DOCUMENTED = {
    "12", "29", "38", "50", "54", "62", "17x54", "17x87", "23x23", "29x90", "39x48", "52x29",
    "62x29", "62x100", "d12", "d24", "d58",
}  # fmt: skip
V6_1296_DOCUMENTED = V6_720_DOCUMENTED | {"102", "102x51", "102x152"}
R101_720_DOCUMENTED = V6_720_DOCUMENTED | {"29x42", "54x29", "60x86"}
R100_1296_DOCUMENTED = V6_720_DOCUMENTED | {
    "102", "103", "29x42", "60x86", "102x51", "102x152", "103x164",
}  # fmt: skip
V6_720_EXCLUDED = {"102", "102x51", "102x152"}

# Documented media whose raster geometry follows the drivers' output (D29-OEM).
V6_1296_OBSERVED = {"102": "BR-C25"}
R101_720_OBSERVED = {"29x42": "BR-C24", "54x29": "BR-C22", "60x86": "BR-C23"}
R100_1296_OBSERVED = {
    "62": "BR-C02", "62x29": "BR-C02", "62x100": "BR-C02", "23x23": "BR-C04", "102": "BR-C25",
    "29x42": "BR-C24", "60x86": "BR-C23",
}  # fmt: skip

Documentation = tuple[set[str], set[str], dict[str, str]]
V6_720: Documentation = (V6_720_DOCUMENTED, V6_720_EXCLUDED, {})
V6_1296: Documentation = (V6_1296_DOCUMENTED, set(), V6_1296_OBSERVED)
R101_720: Documentation = (R101_720_DOCUMENTED, set(), R101_720_OBSERVED)
R100_1296: Documentation = (R100_1296_DOCUMENTED, set(), R100_1296_OBSERVED)

# models-and-media.md §1, §4: documented, excluded and driver-geometry media per model.
EXPECTED_DOCUMENTATION: dict[str, Documentation] = {
    "QL-550": V6_720,
    "QL-570": V6_720,
    "QL-580N": V6_720,
    "QL-650TD": V6_720,
    "QL-700": V6_720,
    "QL-1050": V6_1296,
    "QL-1060N": V6_1296,
    "QL-800": R101_720,
    "QL-810W": R101_720,
    "QL-820NWB": R101_720,
    "QL-1100": R100_1296,
    "QL-1110NWB": R100_1296,
}
MODELS = list(EXPECTED_DOCUMENTATION)
SUPPORTED_COUNTS = {
    **dict.fromkeys(("QL-550", "QL-570", "QL-580N", "QL-650TD", "QL-700"), 17),
    **dict.fromkeys(("QL-1050", "QL-1060N", "QL-800", "QL-810W", "QL-820NWB"), 20),
    **dict.fromkeys(("QL-1100", "QL-1110NWB"), 24),
}


def _expected_support(model: str, media: str) -> Support:
    documented, excluded, _ = EXPECTED_DOCUMENTATION[model]
    if media in excluded:
        return Support.UNSUPPORTED
    if media in documented:
        return Support.SUPPORTED
    return Support.UNKNOWN


@pytest.mark.parametrize("model", MODELS)
def test_media_documentation_per_model(model: str) -> None:
    """models-and-media §3: documented, excluded and not documented for every identifier."""
    documented, excluded, _ = EXPECTED_DOCUMENTATION[model]
    brother_model = get_model(model)
    for media in ALL_MEDIA:
        if media in excluded:
            expected = MediaDocumentation.EXCLUDED
        elif media in documented:
            expected = MediaDocumentation.DOCUMENTED
        else:
            expected = MediaDocumentation.NOT_DOCUMENTED
        assert brother_model.media_documentation(media) is expected, media


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("media", ALL_MEDIA)
def test_disposition_of_every_known_media(model: str, media: str) -> None:
    """TC-ID-07, TC-MD-06: an explicit disposition for each of the 28 media per model;
    SUPPORTED exactly when the combination resolves."""
    expected = _expected_support(model, media)
    assert media_support(model, media) is expected
    if expected is Support.SUPPORTED:
        combination = resolve(model, media)
        assert combination.model.identifier == model
        assert combination.media.identifier == media
        require_media_compatible(model=model, media=media, support=media_support(model, media))
    else:
        with pytest.raises(IncompatibleMediaError) as caught:
            resolve(model, media)
        assert caught.value.support is expected
        assert caught.value.media == media
        assert caught.value.model == model
        assert caught.value.__notes__


@pytest.mark.parametrize("media", ["12", "29", "38", "50", "54", "62", "62x29"])
@pytest.mark.parametrize("model", ["QL-700", "QL-820NWB"])
def test_initial_media_are_supported_on_both_models(model: str, media: str) -> None:
    """TC-ID-04 (subset): the seven initial media on both Tusj hardware targets."""
    assert media_support(model, media) is Support.SUPPORTED


@pytest.mark.parametrize("model", MODELS)
def test_supported_combination_counts(model: str) -> None:
    """Issue #29: 233 supported combinations over the 12 models."""
    supported = [m for m in ALL_MEDIA if media_support(model, m) is Support.SUPPORTED]
    assert len(supported) == SUPPORTED_COUNTS[model]
    assert sum(SUPPORTED_COUNTS.values()) == 233


@pytest.mark.parametrize("model", MODELS)
def test_driver_geometry_is_recorded_with_its_finding(model: str) -> None:
    """D29-OEM: media whose raster geometry follows the drivers are supported, and the family
    names the finding that records the documented value."""
    _, _, observed = EXPECTED_DOCUMENTATION[model]
    assert dict(get_model(model).family.observed_geometry) == observed
    for media in observed:
        assert media_support(model, media) is Support.SUPPORTED


@pytest.mark.parametrize(
    ("model", "media", "pins"),
    [
        ("QL-1100", "62", (544, 696, 56)),  # BR-C02: documented 544 / 696 / 44
        ("QL-1110NWB", "62x29", (544, 696, 56)),  # BR-C02: documented 554 / 696 / 56
        ("QL-1100", "23x23", (976, 236, 84)),  # BR-C04: documented 975 / 236 / 85
        ("QL-820NWB", "54x29", (54, 596, 70)),  # BR-C22: documented 59 / 602 / 59
        ("QL-1050", "102", (76, 1146, 74)),  # BR-C25: documented 76 / 1164 / 56
    ],
)
def test_driver_pin_layouts(model: str, media: str, pins: tuple[int, int, int]) -> None:
    layout = resolve(model, media).geometry.pins
    assert (layout.left_margin_pins, layout.print_pins, layout.right_margin_pins) == pins


@pytest.mark.parametrize("model", ["QL-1050", "QL-1060N"])
@pytest.mark.parametrize("media", ["103", "103x164"])
def test_103_mm_media_stay_unknown_on_v6_1296(model: str, media: str) -> None:
    """BR-C26: V6 does not list 103 mm media; the drivers offering them does not document
    them (D27-NOINFER)."""
    assert get_model(model).media_documentation(media) is MediaDocumentation.NOT_DOCUMENTED
    assert media_support(model, media) is Support.UNKNOWN


def test_ql_700_with_102_mm_media_is_unsupported() -> None:
    """V6 states 102 mm media are only for QL-1050/1060N (R-19)."""
    with pytest.raises(IncompatibleMediaError, match="is not supported on") as caught:
        resolve("QL-700", "102")
    assert caught.value.support is Support.UNSUPPORTED
    assert any("BRO-QL-V6" in note for note in caught.value.__notes__)


def test_ql_820nwb_with_102_mm_media_is_unknown() -> None:
    """QL800 does not list 102 mm media: unknown, and rejected (D7-Q05, R-19)."""
    with pytest.raises(IncompatibleMediaError, match="has not been verified") as caught:
        resolve("QL-820NWB", "102")
    assert caught.value.support is Support.UNKNOWN
    assert any("D7-Q05" in note for note in caught.value.__notes__)


@pytest.mark.parametrize("model", ["QL-700", "QL-820NWB"])
@pytest.mark.parametrize("media", ["18", "39x90", "62red"])
def test_undocumented_media_are_rejected_as_unknown(model: str, media: str) -> None:
    """BR-Q02, BR-Q04: no alias, no two-colour geometry; rejected, not unknown identifiers."""
    with pytest.raises(IncompatibleMediaError) as caught:
        resolve(model, media)
    assert caught.value.support is Support.UNKNOWN


def test_media_the_reference_does_not_identify_is_rejected_with_reason() -> None:
    """BR-C26: driver output alone never identifies a media for a model (D27-NOINFER)."""
    with pytest.raises(IncompatibleMediaError) as caught:
        resolve("QL-1060N", "103x164")
    assert caught.value.support is Support.UNKNOWN
    assert any("does not list" in note for note in caught.value.__notes__)


def test_ql_700_die_cut_combination_keeps_feed_unresolved() -> None:
    """The documented geometry of QL-700 + 62x29 is available; its feed value is not (BR-C07)."""
    combination = resolve("QL-700", "62x29")
    assert combination.printable_area.length_dots == 271
    assert isinstance(combination.model.die_cut_margin_dots, Unresolved)


def test_resolution_order_model_before_media() -> None:
    """TC-ID-05, TC-ID-08: model errors come first; unknown media are distinct from
    incompatible media."""
    with pytest.raises(UnknownModelError):
        resolve("QL-9000", "63")
    with pytest.raises(UnsupportedModelError):
        resolve("QL-500", "62")
    with pytest.raises(UnknownMediaError):
        resolve("QL-700", "63")
    with pytest.raises(UnknownMediaError):
        media_support("QL-820NWB", "63")
    with pytest.raises(IncompatibleMediaError):
        resolve("QL-700", "102")


def test_lookups_are_deterministic() -> None:
    """Constant data: repeated resolution gives equal results (no hardware, no state)."""
    assert resolve("QL-820NWB", "62") == resolve("QL-820NWB", "62")
