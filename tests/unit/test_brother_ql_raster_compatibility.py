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

# Documented media whose geometry stays unresolved, per family (findings.md §1).
V6_1296_UNRESOLVED = {"102": "BR-C25"}
R101_720_UNRESOLVED = {"29x42": "BR-C24", "54x29": "BR-C22", "60x86": "BR-C23"}
R100_1296_UNRESOLVED = {
    "62": "BR-C02", "62x29": "BR-C02", "62x100": "BR-C02", "23x23": "BR-C04", "102": "BR-C25",
    "29x42": "BR-C24", "60x86": "BR-C23",
}  # fmt: skip

Documentation = tuple[set[str], set[str], dict[str, str]]
V6_720: Documentation = (V6_720_DOCUMENTED, V6_720_EXCLUDED, {})
V6_1296: Documentation = (V6_1296_DOCUMENTED, set(), V6_1296_UNRESOLVED)
R101_720: Documentation = (R101_720_DOCUMENTED, set(), R101_720_UNRESOLVED)
R100_1296: Documentation = (R100_1296_DOCUMENTED, set(), R100_1296_UNRESOLVED)

# models-and-media.md §1, §4: documented, excluded and unresolved media per model.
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
    "QL-1050": 19,
    "QL-1060N": 19,
    **{model: 17 for model in MODELS if model not in ("QL-1050", "QL-1060N")},
}


def _expected_support(model: str, media: str) -> Support:
    documented, excluded, unresolved = EXPECTED_DOCUMENTATION[model]
    if media in excluded:
        return Support.UNSUPPORTED
    if media in documented and media not in unresolved:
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
    """Issue #29: 208 supported combinations over the 12 models."""
    supported = [m for m in ALL_MEDIA if media_support(model, m) is Support.SUPPORTED]
    assert len(supported) == SUPPORTED_COUNTS[model]
    assert sum(SUPPORTED_COUNTS.values()) == 208


@pytest.mark.parametrize("model", MODELS)
def test_unresolved_geometry_is_rejected_as_unknown_naming_the_finding(model: str) -> None:
    """D4-CONF: documented media with conflicting geometry stay unknown, distinguishable from
    excluded (unsupported) media and from unimplemented ones by the finding in the note."""
    _, _, unresolved = EXPECTED_DOCUMENTATION[model]
    for media, finding in unresolved.items():
        assert get_model(model).media_documentation(media) is MediaDocumentation.DOCUMENTED
        with pytest.raises(IncompatibleMediaError) as caught:
            resolve(model, media)
        assert caught.value.support is Support.UNKNOWN
        assert any(finding in note and "unresolved" in note for note in caught.value.__notes__)


@pytest.mark.parametrize("model", ["QL-1100", "QL-1110NWB"])
@pytest.mark.parametrize("media", ["62", "62x29", "62x100", "23x23"])
def test_ql_1100_family_keeps_br_c02_and_br_c04_unresolved(model: str, media: str) -> None:
    """D27-C02: the V6-1296 geometry is not substituted for the QL1100 values."""
    assert media_support(model, media) is Support.UNKNOWN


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


def test_documented_but_unresolved_media_is_rejected_with_reason() -> None:
    """A combination is not accepted merely because specification data exists."""
    assert get_model("QL-820NWB").media_documentation("54x29") is MediaDocumentation.DOCUMENTED
    with pytest.raises(IncompatibleMediaError) as caught:
        resolve("QL-820NWB", "54x29")
    assert caught.value.support is Support.UNKNOWN
    assert any("BR-C22" in note for note in caught.value.__notes__)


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
