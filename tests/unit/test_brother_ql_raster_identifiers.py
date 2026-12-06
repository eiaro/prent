"""Brother QL raster: compatibility identifiers, known versus unknown, exact matching
(TC-ID-01, TC-ID-03, TC-ID-05, TC-ID-06, TC-ID-07; BR-Q01, BR-Q02, BR-Q04, D4-1100NWB)."""

import pytest

from prent import (
    ConfigurationError,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedMediaError,
    UnsupportedModelError,
)
from prent.drivers.brother_ql_raster import (
    MEDIA_IDENTIFIERS,
    MODEL_IDENTIFIERS,
    IdentifierStatus,
    get_media,
    get_model,
    list_media,
    list_models,
    media_identifier,
    model_identifier,
)

# tusj-compatibility.md §3.5, in enumeration order.
INVENTORY_MODELS = [
    "QL-500", "QL-550", "QL-560", "QL-570", "QL-580N", "QL-600", "QL-650TD", "QL-700",
    "QL-710W", "QL-720NW", "QL-800", "QL-810W", "QL-820NWB", "QL-1050", "QL-1060N", "QL-1100",
    "QL-1100NWB", "QL-1110NWB", "QL-1115NWB",
]  # fmt: skip
INVENTORY_MEDIA = [
    "12", "18", "29", "38", "50", "54", "62", "62red", "102", "103", "17x54", "17x87", "23x23",
    "29x42", "29x90", "39x90", "39x48", "52x29", "54x29", "60x86", "62x29", "62x100", "102x51",
    "102x152", "103x164", "d12", "d24", "d58",
]  # fmt: skip

# The 12 models of the black-box reference dataset (issue #29), in inventory order.
IMPLEMENTED_MODELS = (
    "QL-550", "QL-570", "QL-580N", "QL-650TD", "QL-700", "QL-800", "QL-810W", "QL-820NWB",
    "QL-1050", "QL-1060N", "QL-1100", "QL-1110NWB",
)  # fmt: skip
# Media with resolved geometry on at least one implemented model (issue #29), in inventory
# order. Not implemented: 102, 29x42, 54x29, 60x86 (BR-C22 to BR-C25), and the undocumented
# identifiers.
IMPLEMENTED_MEDIA = (
    "12", "29", "38", "50", "54", "62", "103", "17x54", "17x87", "23x23", "29x90", "39x48",
    "52x29", "62x29", "62x100", "102x51", "102x152", "103x164", "d12", "d24", "d58",
)  # fmt: skip
UNDOCUMENTED_MEDIA = {"18": "BR-Q02", "39x90": "BR-Q02", "62red": "BR-Q04"}


def test_complete_inventory_is_retained_in_order() -> None:
    """TC-ID-07, TC-ID-06: all 19 model and 28 media identifiers, in inventory order."""
    assert [entry.identifier for entry in MODEL_IDENTIFIERS] == INVENTORY_MODELS
    assert [entry.identifier for entry in MEDIA_IDENTIFIERS] == INVENTORY_MEDIA


def test_implemented_models_and_media_are_listed_in_inventory_order() -> None:
    """TC-ID-06: deterministic enumeration of what is implemented."""
    assert tuple(model.identifier for model in list_models()) == IMPLEMENTED_MODELS
    assert tuple(item.identifier for item in list_media()) == IMPLEMENTED_MEDIA
    assert list_models() == list_models()
    assert list_media() == list_media()


def test_model_statuses_distinguish_documented_from_implemented() -> None:
    """TC-ID-07: documented identifiers are not reported as implemented."""
    statuses = {entry.identifier: entry.status for entry in MODEL_IDENTIFIERS}
    for identifier, status in statuses.items():
        if identifier in IMPLEMENTED_MODELS:
            assert status is IdentifierStatus.IMPLEMENTED
        elif identifier == "QL-1100NWB":
            assert status is IdentifierStatus.UNDOCUMENTED
        else:
            assert status is IdentifierStatus.DOCUMENTED, identifier


def test_media_statuses_distinguish_documented_from_implemented() -> None:
    """TC-ID-07: 21 implemented, 4 documented only, 3 undocumented."""
    statuses = {entry.identifier: entry.status for entry in MEDIA_IDENTIFIERS}
    for identifier, status in statuses.items():
        if identifier in IMPLEMENTED_MEDIA:
            assert status is IdentifierStatus.IMPLEMENTED
        elif identifier in UNDOCUMENTED_MEDIA:
            assert status is IdentifierStatus.UNDOCUMENTED
        else:
            assert status is IdentifierStatus.DOCUMENTED, identifier
    counts = [entry.status for entry in MEDIA_IDENTIFIERS]
    assert counts.count(IdentifierStatus.IMPLEMENTED) == 21
    assert counts.count(IdentifierStatus.DOCUMENTED) == 4


def test_model_references_match_the_reference_families() -> None:
    """Each documented model names the Brother reference that covers it (models-and-media §2)."""
    references = {entry.identifier: entry.references for entry in MODEL_IDENTIFIERS}
    assert references["QL-700"] == ("BRO-QL-V6",)
    assert references["QL-820NWB"] == ("BRO-QL800-R101",)
    assert references["QL-600"] == ("BRO-QL600-R102",)
    assert references["QL-1115NWB"] == ("BRO-QL1100-R100",)
    for entry in MODEL_IDENTIFIERS:
        if entry.status is IdentifierStatus.UNDOCUMENTED:
            assert entry.references == ()
        else:
            assert len(entry.references) == 1, entry.identifier


def test_undocumented_identifiers_name_their_open_finding() -> None:
    """BR-Q01, BR-Q02, BR-Q04: no alias is invented for QL-1100NWB, 18 or 39x90."""
    assert model_identifier("QL-1100NWB").finding == "BR-Q01"
    assert model_identifier("QL-1100NWB").references == ()
    for identifier, finding in UNDOCUMENTED_MEDIA.items():
        entry = media_identifier(identifier)
        assert entry.finding == finding
        assert entry.references == ()
    for entry in (*MODEL_IDENTIFIERS, *MEDIA_IDENTIFIERS):
        if entry.status is not IdentifierStatus.UNDOCUMENTED:
            assert entry.finding is None
            assert entry.references


@pytest.mark.parametrize("identifier", IMPLEMENTED_MODELS)
def test_implemented_model_lookup(identifier: str) -> None:
    """TC-ID-01: exact identifier lookup."""
    assert get_model(identifier).identifier == identifier


@pytest.mark.parametrize("identifier", ["QL-9000", "ql-700", "QL-700 ", " QL-700", "QL700", ""])
def test_unknown_models_are_rejected(identifier: str) -> None:
    """TC-ID-01, TC-ID-05: exact, case-sensitive; unknown names raise UnknownModelError."""
    with pytest.raises(UnknownModelError):
        get_model(identifier)
    with pytest.raises(UnknownModelError):
        model_identifier(identifier)


@pytest.mark.parametrize(
    "identifier", [name for name in INVENTORY_MODELS if name not in IMPLEMENTED_MODELS]
)
def test_known_models_that_are_not_implemented_are_not_unknown(identifier: str) -> None:
    """TC-ID-07: a known but unimplemented model is UnsupportedModelError, never unknown."""
    with pytest.raises(UnsupportedModelError) as caught:
        get_model(identifier)
    assert not isinstance(caught.value, UnknownModelError)
    assert caught.value.model == identifier
    assert "not implemented" in str(caught.value) or "no manufacturer reference" in str(
        caught.value
    )


def test_ql_1100nwb_is_not_aliased() -> None:
    """D4-1100NWB: no mapping to QL-1100 or QL-1110NWB."""
    with pytest.raises(UnsupportedModelError, match="BR-Q01"):
        get_model("QL-1100NWB")


@pytest.mark.parametrize("identifier", IMPLEMENTED_MEDIA)
def test_implemented_media_lookup(identifier: str) -> None:
    """TC-ID-03: exact identifier lookup."""
    assert get_media(identifier).identifier == identifier


@pytest.mark.parametrize("identifier", ["63", "62X29", "62 ", "62x029", "D12", "62Red", ""])
def test_unknown_media_are_rejected(identifier: str) -> None:
    """TC-ID-03, TC-ID-05: exact, case-sensitive; unknown names raise UnknownMediaError."""
    with pytest.raises(UnknownMediaError):
        get_media(identifier)
    with pytest.raises(UnknownMediaError):
        media_identifier(identifier)


@pytest.mark.parametrize(
    "identifier", [name for name in INVENTORY_MEDIA if name not in IMPLEMENTED_MEDIA]
)
def test_known_media_that_are_not_implemented_are_not_unknown(identifier: str) -> None:
    """TC-ID-07: a known but unimplemented media is UnsupportedMediaError, never unknown."""
    with pytest.raises(UnsupportedMediaError) as caught:
        get_media(identifier)
    assert not isinstance(caught.value, UnknownMediaError)
    assert caught.value.media == identifier


@pytest.mark.parametrize("value", [None, 62, b"62", ("62",)])
def test_non_string_identifiers_are_configuration_errors(value: object) -> None:
    with pytest.raises(ConfigurationError):
        get_model(value)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        get_media(value)  # type: ignore[arg-type]
