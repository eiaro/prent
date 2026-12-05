"""Physical media and the model/media compatibility rule (TC-ID-03, TC-ID-08, TC-MD-01,
TC-MD-06; BR-Q05 decision)."""

from fractions import Fraction

import pytest

from prent import (
    Color,
    ConfigurationError,
    IncompatibleMediaError,
    Media,
    MediaForm,
    Support,
    UnsupportedMediaError,
    require_media_compatible,
)


def test_continuous_media_has_no_fixed_length() -> None:
    """TC-MD-01: identifier, physical width in mm, endless form."""
    media = Media(identifier="62", form=MediaForm.CONTINUOUS, width_mm=62)
    assert media.identifier == "62"
    assert media.width_mm == 62
    assert media.length_mm is None
    assert media.is_continuous
    assert not media.form.has_fixed_length
    assert media.colors == (Color.BLACK,)


def test_die_cut_media_has_fixed_length() -> None:
    """TC-MD-01: die-cut label length in mm."""
    media = Media(identifier="62x29", form=MediaForm.DIE_CUT, width_mm=62, length_mm=29)
    assert media.length_mm == 29
    assert not media.is_continuous
    assert media.form.has_fixed_length


def test_round_media_is_round() -> None:
    media = Media(identifier="d24", form=MediaForm.ROUND, width_mm=24, length_mm=24)
    assert media.form.has_fixed_length
    with pytest.raises(ConfigurationError, match="equal"):
        Media(identifier="d24", form=MediaForm.ROUND, width_mm=24, length_mm=25)


def test_two_colour_media() -> None:
    """TC-MD-01: two-colour capability of the media."""
    media = Media(
        identifier="62red",
        form=MediaForm.CONTINUOUS,
        width_mm=62,
        colors=(Color.BLACK, Color.RED),
    )
    assert media.is_multicolor


def test_float_millimetres_are_stored_exactly() -> None:
    media = Media(identifier="x", form=MediaForm.CONTINUOUS, width_mm=61.98)
    assert media.width_mm == Fraction(6198, 100)


def test_identifier_forms_are_kept_exactly() -> None:
    """TC-ID-03: width, width x length and colour-suffix forms are compared exactly."""
    for identifier in ("62", "62x29", "62red", "d12"):
        assert Media(identifier=identifier, form=MediaForm.CONTINUOUS, width_mm=1).identifier == (
            identifier
        )
    assert Media(identifier="62red", form=MediaForm.CONTINUOUS, width_mm=62) != Media(
        identifier="62RED", form=MediaForm.CONTINUOUS, width_mm=62
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"identifier": "", "form": MediaForm.CONTINUOUS, "width_mm": 62},
        {"identifier": "62", "form": "continuous", "width_mm": 62},
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": 0},
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": -62},
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": float("nan")},
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": 62, "length_mm": 29},
        {"identifier": "62x29", "form": MediaForm.DIE_CUT, "width_mm": 62},
        {"identifier": "62x29", "form": MediaForm.DIE_CUT, "width_mm": 62, "length_mm": 0},
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": 62, "colors": ()},
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": 62, "colors": ["black"]},
        {
            "identifier": "62",
            "form": MediaForm.CONTINUOUS,
            "width_mm": 62,
            "colors": (Color.BLACK, Color.BLACK),
        },
        {"identifier": "62", "form": MediaForm.CONTINUOUS, "width_mm": 62, "colors": ("red",)},
    ],
)
def test_invalid_media_is_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        Media(**kwargs)  # type: ignore[arg-type]


def test_media_is_immutable() -> None:
    media = Media(identifier="62", form=MediaForm.CONTINUOUS, width_mm=62)
    with pytest.raises(AttributeError):
        media.width_mm = Fraction(29)  # type: ignore[misc]


def test_supported_combination_is_accepted() -> None:
    """BR-Q05: supported model/media combinations are accepted."""
    require_media_compatible(model="QL-700", media="62", support=Support.SUPPORTED)


def test_unsupported_combination_is_rejected() -> None:
    """BR-Q05, TC-MD-06: unsupported combinations are rejected."""
    with pytest.raises(IncompatibleMediaError) as info:
        require_media_compatible(model="QL-700", media="102", support=Support.UNSUPPORTED)
    assert info.value.support is Support.UNSUPPORTED
    assert (info.value.model, info.value.media) == ("QL-700", "102")
    assert "is not supported on" in str(info.value)


def test_unknown_combination_is_rejected_by_default() -> None:
    """BR-Q05, TC-ID-08: unknown combinations are rejected, distinguishably from unsupported."""
    with pytest.raises(IncompatibleMediaError) as info:
        require_media_compatible(model="QL-820NWB", media="102", support=Support.UNKNOWN)
    assert info.value.support is Support.UNKNOWN
    assert "has not been verified" in str(info.value)


def test_incompatible_media_is_an_unsupported_media_error() -> None:
    """TC-ID-05, TC-ID-08: callers can catch all media problems or only incompatibility."""
    assert issubclass(IncompatibleMediaError, UnsupportedMediaError)


def test_compatibility_rule_rejects_non_support_values() -> None:
    with pytest.raises(ConfigurationError):
        require_media_compatible(model="QL-700", media="62", support=True)  # type: ignore[arg-type]
