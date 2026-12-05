"""Three-state capabilities and model profiles (TC-ID-01, TC-MD-03, TC-MD-04, TC-PJ-03,
TC-ST-08; AGENTS.md §9)."""

import dataclasses

import pytest

from prent import (
    ConfigurationError,
    ModelCapabilities,
    ModelProfile,
    Resolution,
    Support,
    UnsupportedCapabilityError,
    require_supported,
)

RES = Resolution(300, 300)


def make_capabilities(**overrides: object) -> ModelCapabilities:
    values: dict[str, object] = {
        "resolution": RES,
        "max_print_width_dots": 720,
        "min_length_dots": 150,
        "max_length_dots": 11811,
    }
    values.update(overrides)
    return ModelCapabilities(**values)  # type: ignore[arg-type]


def test_support_has_three_distinct_states() -> None:
    assert {s.value for s in Support} == {"supported", "unsupported", "unknown"}


def test_only_supported_is_supported() -> None:
    """AGENTS.md §9: unknown is never represented as supported."""
    assert Support.SUPPORTED.is_supported
    assert not Support.UNSUPPORTED.is_supported
    assert not Support.UNKNOWN.is_supported


def test_capabilities_default_to_unknown() -> None:
    """AGENTS.md §9: a capability a driver does not state is unknown, not supported."""
    caps = make_capabilities()
    support_fields = [f.name for f in dataclasses.fields(caps) if isinstance(f.default, Support)]
    assert support_fields  # guard against the list silently becoming empty
    for name in support_fields:
        assert getattr(caps, name) is Support.UNKNOWN


def test_every_support_field_is_validated() -> None:
    caps = make_capabilities()
    for f in dataclasses.fields(caps):
        if isinstance(f.default, Support):
            with pytest.raises(ConfigurationError, match=f.name):
                make_capabilities(**{f.name: True})


def test_capabilities_expose_resolution_and_length_limits() -> None:
    """TC-MD-03, TC-MD-04: resolution and min/max length in dots."""
    caps = make_capabilities(status_reporting=Support.SUPPORTED)
    assert caps.resolution == RES
    assert (caps.min_length_dots, caps.max_length_dots) == (150, 11811)
    assert caps.status_reporting is Support.SUPPORTED  # TC-ST-08


@pytest.mark.parametrize(
    "overrides",
    [
        {"resolution": 300},
        {"max_print_width_dots": 0},
        {"min_length_dots": 0},
        {"max_length_dots": -1},
        {"min_length_dots": 200, "max_length_dots": 100},
        {"min_length_dots": 1.5},
    ],
)
def test_invalid_capabilities_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        make_capabilities(**overrides)


def test_capabilities_are_immutable() -> None:
    caps = make_capabilities()
    with pytest.raises(dataclasses.FrozenInstanceError):
        caps.compression = Support.SUPPORTED  # type: ignore[misc]


def test_require_supported_accepts_supported() -> None:
    require_supported(Support.SUPPORTED, capability="automatic cutting")


@pytest.mark.parametrize("support", [Support.UNSUPPORTED, Support.UNKNOWN])
def test_require_supported_rejects_unsupported_and_unknown(support: Support) -> None:
    """TC-PJ-03: a cut on a model without (known) cutter support is rejected, not ignored."""
    with pytest.raises(UnsupportedCapabilityError) as info:
        require_supported(support, capability="automatic cutting")
    assert info.value.support is support
    assert info.value.capability == "automatic cutting"


def test_unsupported_and_unknown_messages_differ() -> None:
    with pytest.raises(UnsupportedCapabilityError, match="is not supported"):
        require_supported(Support.UNSUPPORTED, capability="compression")
    with pytest.raises(UnsupportedCapabilityError, match="not known to be supported"):
        require_supported(Support.UNKNOWN, capability="compression")


def test_require_supported_rejects_non_support_values() -> None:
    with pytest.raises(ConfigurationError):
        require_supported(True, capability="compression")  # type: ignore[arg-type]


def test_model_profile_keeps_identifier_exactly() -> None:
    """TC-ID-01: identifiers are kept in their existing spelling and compared case-sensitively."""
    profile = ModelProfile("QL-820NWB", make_capabilities())
    assert profile.identifier == "QL-820NWB"
    assert profile != ModelProfile("ql-820nwb", make_capabilities())


@pytest.mark.parametrize("identifier", ["", " QL-700", "QL 700", "QL-700\n", 700])
def test_model_profile_rejects_invalid_identifier(identifier: object) -> None:
    with pytest.raises(ConfigurationError):
        ModelProfile(identifier, make_capabilities())  # type: ignore[arg-type]


def test_model_profile_requires_capabilities() -> None:
    with pytest.raises(ConfigurationError):
        ModelProfile("QL-700", None)  # type: ignore[arg-type]
