"""Print options, compression policy and threshold semantics (TC-PJ-01, TC-PJ-02, TC-PJ-03,
TC-PJ-04, TC-PJ-08, TC-IM-04, TC-IM-12; D4-CMP, D-Q05, D-Q17, D-T180)."""

from fractions import Fraction

import pytest

from prent import (
    CompressionMode,
    ConfigurationError,
    CutMode,
    InvalidPrintOptionsError,
    ModelCapabilities,
    PrintOptions,
    PrintPriority,
    Resolution,
    Support,
    Threshold,
    UnsupportedCapabilityError,
    resolve_compression,
)

# ---------------------------------------------------------------------------
# Compression (TC-PJ-04, TC-PJ-08, D4-CMP)
# ---------------------------------------------------------------------------


def test_print_priority_has_speed_and_quality() -> None:
    """Issue #39: a priority, independent of resolution."""
    assert {p.value for p in PrintPriority} == {"speed", "quality"}


def test_quality_priority_capability_defaults_to_unknown() -> None:
    caps = ModelCapabilities(
        resolution=Resolution(300, 300),
        max_print_width_dots=720,
        min_length_dots=150,
        max_length_dots=11811,
    )
    assert caps.quality_priority is Support.UNKNOWN


def test_compression_has_three_modes() -> None:
    """TC-PJ-08: disabled, preferred and required."""
    assert {m.value for m in CompressionMode} == {"disabled", "preferred", "required"}


@pytest.mark.parametrize("support", list(Support))
def test_disabled_never_compresses(support: Support) -> None:
    assert resolve_compression(CompressionMode.DISABLED, support) is False


@pytest.mark.parametrize(
    ("support", "expected"),
    [(Support.SUPPORTED, True), (Support.UNSUPPORTED, False), (Support.UNKNOWN, False)],
)
def test_preferred_falls_back_to_uncompressed(support: Support, expected: bool) -> None:
    """TC-PJ-08, TC-PJ-04: preferred compresses only where supported, else falls back."""
    assert resolve_compression(CompressionMode.PREFERRED, support) is expected


def test_required_compresses_where_supported() -> None:
    assert resolve_compression(CompressionMode.REQUIRED, Support.SUPPORTED) is True


@pytest.mark.parametrize("support", [Support.UNSUPPORTED, Support.UNKNOWN])
def test_required_is_rejected_where_not_supported(support: Support) -> None:
    """TC-PJ-08: required is rejected (before submission) where support is not established."""
    with pytest.raises(UnsupportedCapabilityError) as info:
        resolve_compression(CompressionMode.REQUIRED, support)
    assert info.value.capability == "compression"
    assert info.value.support is support


def test_resolve_compression_rejects_invalid_arguments() -> None:
    with pytest.raises(InvalidPrintOptionsError):
        resolve_compression("preferred", Support.SUPPORTED)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        resolve_compression(CompressionMode.PREFERRED, True)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Threshold (TC-IM-04, TC-IM-12)
# ---------------------------------------------------------------------------


def test_tusj_compatible_threshold_boundary_is_exact() -> None:
    """TC-IM-12, D-T180: tau = 180/255 makes L = 179 black and L = 180 white."""
    tau = Threshold.from_luminance(180)
    assert tau.value == Fraction(180, 255)
    assert tau.is_black(179)
    assert not tau.is_black(180)
    assert [level for level in range(256) if tau.is_black(level)] == list(range(180))


def test_seventy_percent_is_not_tusj_equivalent() -> None:
    """TC-IM-12: tau = 0.7 is not equivalent to 180/255; it makes L = 179 white."""
    tau = Threshold.from_float(0.7)
    assert tau.value == Fraction(7, 10)
    assert not tau.is_black(179)
    assert tau.is_black(178)
    assert tau != Threshold.from_luminance(180)


def test_threshold_comparison_is_strictly_less_than() -> None:
    """TC-IM-04: black when L/255 < tau, so a pixel exactly at tau is white."""
    half = Threshold(Fraction(1, 2))
    assert half.is_black(127)
    assert not half.is_black(128)  # 128/255 > 1/2
    assert not Threshold.from_luminance(100).is_black(100)


def test_threshold_extremes() -> None:
    assert not any(Threshold(Fraction(0)).is_black(level) for level in range(256))
    one = Threshold(Fraction(1))
    assert all(one.is_black(level) for level in range(255))
    assert not one.is_black(255)


def test_float_threshold_uses_decimal_representation() -> None:
    assert Threshold.from_float(0.5).value == Fraction(1, 2)
    assert Threshold.from_float(1).value == Fraction(1)


@pytest.mark.parametrize("value", [Fraction(-1, 10), Fraction(11, 10)])
def test_threshold_out_of_range_is_rejected(value: Fraction) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        Threshold(value)


@pytest.mark.parametrize("value", [0.5, 1, "0.5", None])
def test_threshold_constructor_requires_fraction(value: object) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        Threshold(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [-0.1, 1.5, float("nan"), float("inf"), True, "0.5"])
def test_threshold_from_float_rejects_invalid_values(value: object) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        Threshold.from_float(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("level", [-1, 256, 180.0, True])
def test_threshold_from_luminance_rejects_invalid_levels(level: object) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        Threshold.from_luminance(level)  # type: ignore[arg-type]


@pytest.mark.parametrize("luminance", [-1, 256, 1.0, False])
def test_is_black_rejects_invalid_luminance(luminance: object) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        Threshold.from_luminance(180).is_black(luminance)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Print options (TC-PJ-01, TC-PJ-02, TC-PJ-03)
# ---------------------------------------------------------------------------


def test_print_option_defaults() -> None:
    options = PrintOptions()
    assert options.copies == 1
    assert options.cut is CutMode.NONE
    assert options.compression is CompressionMode.PREFERRED
    assert options.threshold == Threshold(Fraction(1, 2))
    assert options.priority is PrintPriority.SPEED
    assert options.cut_interval is None
    assert options.feed_margin_dots is None


def test_options_added_in_issue_41_keep_existing_calls_unchanged() -> None:
    """Issue #41: priority, cut interval and feed margin are additive, with defaults that keep
    every existing PrintOptions call valid and equal to before."""
    assert PrintOptions(copies=2, cut=CutMode.EACH_LABEL) == PrintOptions(
        copies=2,
        cut=CutMode.EACH_LABEL,
        priority=PrintPriority.SPEED,
        cut_interval=None,
        feed_margin_dots=None,
    )


def test_cut_modes() -> None:
    assert {m.value for m in CutMode} == {"none", "each_label", "interval", "end_of_job"}


def test_interval_cut_needs_an_interval() -> None:
    options = PrintOptions(cut=CutMode.INTERVAL, cut_interval=3)
    assert options.cut_interval == 3
    with pytest.raises(InvalidPrintOptionsError, match="requires cut_interval"):
        PrintOptions(cut=CutMode.INTERVAL)


@pytest.mark.parametrize("cut", [CutMode.NONE, CutMode.EACH_LABEL, CutMode.END_OF_JOB])
def test_cut_interval_is_rejected_without_interval_mode(cut: CutMode) -> None:
    with pytest.raises(InvalidPrintOptionsError, match="only used with cut mode 'interval'"):
        PrintOptions(cut=cut, cut_interval=2)


def test_quality_priority_and_feed_margin_are_expressible() -> None:
    options = PrintOptions(priority=PrintPriority.QUALITY, feed_margin_dots=0)
    assert options.priority is PrintPriority.QUALITY
    assert options.feed_margin_dots == 0


def test_tusj_style_options_are_expressible() -> None:
    """TC-PJ-01, TC-PJ-02, TC-PJ-08, TC-IM-12: copies, cut after each label, preferred
    compression and tau = 180/255."""
    options = PrintOptions(
        copies=50,
        cut=CutMode.EACH_LABEL,
        compression=CompressionMode.PREFERRED,
        threshold=Threshold.from_luminance(180),
    )
    assert options.copies == 50
    assert options.cut is CutMode.EACH_LABEL


@pytest.mark.parametrize(
    "kwargs",
    [
        {"copies": 0},
        {"copies": -1},
        {"copies": 1.0},
        {"copies": True},
        {"cut": "each_label"},
        {"cut": True},
        {"compression": "preferred"},
        {"threshold": 0.7},
        {"threshold": Fraction(7, 10)},
        {"priority": "quality"},
        {"priority": None},
        {"cut": CutMode.INTERVAL, "cut_interval": 0},
        {"cut": CutMode.INTERVAL, "cut_interval": 2.0},
        {"cut": CutMode.INTERVAL, "cut_interval": True},
        {"feed_margin_dots": -1},
        {"feed_margin_dots": 35.0},
        {"feed_margin_dots": True},
    ],
)
def test_invalid_print_options_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        PrintOptions(**kwargs)  # type: ignore[arg-type]


def test_print_options_are_immutable() -> None:
    options = PrintOptions()
    with pytest.raises(AttributeError):
        options.copies = 2  # type: ignore[misc]
