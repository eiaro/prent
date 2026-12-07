"""Brother QL raster image preparation (issue #21; TC-IM-01 to TC-IM-03, TC-IM-05, TC-IM-06,
TC-IM-08, TC-IM-12).

Input images are synthetic. Expected sizes are the documented dot values typed from
docs/archive/brother-ql/model-and-media-investigation.md and docs/user/api.md, not read from the
implementation:
printable widths 106, 306, 413, 554, 590, 696 and 696 dots, the 62x29 printable length of 271
dots, and continuous lengths of 150 to 11811 dots on both models. Nothing here touches
hardware. Padding is centred as Tusj does today (TC-IM-05): top = missing // 2, the odd row at
the bottom; the expected splits below are worked out by hand.
"""

from __future__ import annotations

from fractions import Fraction

import pytest
from PIL import Image

from prent import (
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    JobGeometry,
    Threshold,
)
from prent.drivers.brother_ql_raster import (
    PreparedImage,
    ResolvedCombination,
    get_model,
    prepare_image,
    resolve,
)
from prent.imaging import BLACK, DEFAULT_THRESHOLD, WHITE

MODELS = ("QL-700", "QL-820NWB")
CONTINUOUS = {"12": 106, "29": 306, "38": 413, "50": 554, "54": 590, "62": 696}
DIE_CUT = {"62x29": (696, 271)}
MIN_LENGTH = 150
MAX_LENGTH = 11811

COMBINATIONS = [(model, media) for model in MODELS for media in (*CONTINUOUS, *DIE_CUT)]
CONTINUOUS_COMBINATIONS = [(model, media) for model in MODELS for media in CONTINUOUS]
DIE_CUT_COMBINATIONS = [(model, media) for model in MODELS for media in DIE_CUT]


def documented_size(media: str, length: int = MIN_LENGTH) -> tuple[int, int]:
    if media in DIE_CUT:
        return DIE_CUT[media]
    return CONTINUOUS[media], length


def pixels(image: Image.Image) -> bytes:
    """One byte per pixel, row by row: 0 for black, 255 for white."""
    return image.convert("L").tobytes()


def striped(size: tuple[int, int]) -> Image.Image:
    """An RGB image whose rows cycle through grey levels 0, 60, ..., 240 (row y: (y % 5) * 60)."""
    width, height = size
    rows = bytes(((y % 5) * 60) for y in range(height) for _ in range(width))
    return Image.frombytes("L", size, rows).convert("RGB")


def striped_expected(size: tuple[int, int], first_white: int) -> bytes:
    width, height = size
    return bytes(
        BLACK if (y % 5) * 60 < first_white else WHITE for y in range(height) for _ in range(width)
    )


# ---------------------------------------------------------------------------
# Accepted geometry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
def test_documented_size_is_prepared_unchanged(model: str, media: str) -> None:
    """TC-IM-01, TC-IM-03: an image of the documented size keeps its size, without padding."""
    size = documented_size(media, length=MIN_LENGTH)
    prepared = prepare_image(striped(size), resolve(model, media))
    assert (prepared.width_dots, prepared.length_dots) == size
    assert prepared.content_length_dots == size[1]
    assert prepared.padding_dots == 0
    assert prepared.geometry == JobGeometry(width_dots=size[0], length_dots=size[1])
    assert prepared.to_image().size == size
    assert (prepared.model, prepared.media) == (model, media)


@pytest.mark.parametrize(("model", "media"), CONTINUOUS_COMBINATIONS)
@pytest.mark.parametrize("length", [MIN_LENGTH, MIN_LENGTH + 1, 1000, MAX_LENGTH])
def test_continuous_lengths_within_the_model_range_are_kept(
    model: str, media: str, length: int
) -> None:
    """TC-IM-03, TC-MD-04: 150 to 11811 dots are accepted as they are."""
    prepared = prepare_image(
        Image.new("1", (CONTINUOUS[media], length), WHITE), resolve(model, media)
    )
    assert prepared.length_dots == length
    assert prepared.padding_dots == 0


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
@pytest.mark.parametrize(
    "threshold", [DEFAULT_THRESHOLD, Threshold.from_luminance(180)], ids=["1/2", "180/255"]
)
def test_pixels_follow_the_threshold_rule(model: str, media: str, threshold: Threshold) -> None:
    """TC-IM-04, TC-IM-12: the prepared content is the thresholded input, row for row."""
    first_white = 128 if threshold is DEFAULT_THRESHOLD else 180
    size = documented_size(media, length=200)
    prepared = prepare_image(striped(size), resolve(model, media), threshold=threshold)
    assert prepared.threshold is threshold
    assert pixels(prepared.to_image()) == striped_expected(size, first_white)


def test_tusj_compatible_threshold_on_a_696_dot_gradient() -> None:
    """TC-IM-12: a 0-255 gradient at 696 dots, τ = 180/255: black exactly where L < 180."""
    levels = [x * 255 // 695 for x in range(696)]
    image = Image.frombytes("L", (696, MIN_LENGTH), bytes(levels * MIN_LENGTH)).convert("RGB")
    prepared = prepare_image(
        image, resolve("QL-820NWB", "62"), threshold=Threshold.from_luminance(180)
    )
    row = [BLACK if level < 180 else WHITE for level in levels]
    assert pixels(prepared.to_image()) == bytes(row * MIN_LENGTH)


def test_ql_700_die_cut_is_prepared() -> None:
    """QL-700 die-cut preparation follows the documented geometry (D19-GEO, D21-GEO)."""
    prepared = prepare_image(Image.new("L", (696, 271), 0), resolve("QL-700", "62x29"))
    assert prepared.geometry == JobGeometry(width_dots=696, length_dots=271)
    assert set(pixels(prepared.to_image())) == {BLACK}


# ---------------------------------------------------------------------------
# Minimum-length padding (TC-IM-05): centred, the odd row at the bottom
# ---------------------------------------------------------------------------

# (input length, top rows, bottom rows) for the 150-dot minimum, worked out by hand.
SHORT = [
    pytest.param(1, 74, 75, id="1: 149 missing, odd"),
    pytest.param(2, 74, 74, id="2: 148 missing, even"),
    pytest.param(75, 37, 38, id="75: 75 missing, odd"),
    pytest.param(100, 25, 25, id="100: 50 missing, even"),
    pytest.param(MIN_LENGTH - 1, 0, 1, id="149: 1 missing, to the bottom"),
    pytest.param(MIN_LENGTH - 2, 1, 1, id="148: 2 missing, even"),
]


@pytest.mark.parametrize(("model", "media"), CONTINUOUS_COMBINATIONS)
@pytest.mark.parametrize(("length", "top", "bottom"), SHORT)
def test_short_continuous_labels_are_centred_in_white_padding(
    model: str, media: str, length: int, top: int, bottom: int
) -> None:
    width = CONTINUOUS[media]
    prepared = prepare_image(Image.new("L", (width, length), 0), resolve(model, media))
    assert prepared.length_dots == MIN_LENGTH
    assert prepared.content_length_dots == length
    assert prepared.padding_dots == top + bottom == MIN_LENGTH - length
    assert (prepared.top_padding_dots, prepared.bottom_padding_dots) == (top, bottom)
    assert prepared.geometry == JobGeometry(width_dots=width, length_dots=MIN_LENGTH)
    assert pixels(prepared.to_image()) == bytes(
        [WHITE] * (width * top) + [BLACK] * (width * length) + [WHITE] * (width * bottom)
    )


def test_padding_keeps_row_order_and_content() -> None:
    size = (106, 10)  # 140 rows missing: 70 above, 70 below
    prepared = prepare_image(striped(size), resolve("QL-700", "12"))
    white_rows = bytes([WHITE] * 106 * 70)
    assert pixels(prepared.to_image()) == white_rows + striped_expected(size, 128) + white_rows


def test_odd_padding_puts_the_extra_row_at_the_bottom() -> None:
    size = (306, 149 - 2 * 30)  # 89 rows; 61 missing: 30 above, 31 below
    prepared = prepare_image(striped(size), resolve("QL-820NWB", "29"))
    assert (prepared.top_padding_dots, prepared.bottom_padding_dots) == (30, 31)
    above, below = bytes([WHITE] * 306 * 30), bytes([WHITE] * 306 * 31)
    assert pixels(prepared.to_image()) == above + striped_expected(size, 128) + below


@pytest.mark.parametrize(("model", "media"), CONTINUOUS_COMBINATIONS)
def test_input_already_padded_by_tusj_is_unchanged(model: str, media: str) -> None:
    """Tusj today centres a short label in 150 rows itself; Prent must not move it again."""
    width = CONTINUOUS[media]
    content = Image.new("L", (width, 20), 0)
    tusj_padded = Image.new("L", (width, MIN_LENGTH), 255)
    tusj_padded.paste(content, (0, 65))  # 130 missing: 65 above, 65 below
    before = tusj_padded.tobytes()
    prepared = prepare_image(tusj_padded, resolve(model, media))
    assert prepared.length_dots == MIN_LENGTH
    assert prepared.padding_dots == prepared.top_padding_dots == 0
    assert prepared.bottom_padding_dots == 0
    assert pixels(prepared.to_image()) == bytes(
        [WHITE] * (width * 65) + [BLACK] * (width * 20) + [WHITE] * (width * 65)
    )
    assert tusj_padded.tobytes() == before


def test_padded_preview_is_consistent_and_independent_of_the_input() -> None:
    """TC-IM-06, TC-IM-08: every preview equals the prepared content; the input never changes."""
    image = striped((696, 31))  # 119 missing: 59 above, 60 below
    before = (image.mode, image.size, image.tobytes())
    prepared = prepare_image(image, resolve("QL-820NWB", "62"))
    assert (image.mode, image.size, image.tobytes()) == before
    expected = (
        bytes([WHITE] * 696 * 59) + striped_expected((696, 31), 128) + bytes([WHITE] * 696 * 60)
    )
    first = prepared.to_image()
    assert pixels(first) == expected
    first.paste(0, (0, 0, 696, 150))  # draw over a preview copy
    image.paste((255, 255, 255), (0, 0, 696, 31))  # and over the original input
    assert pixels(prepared.to_image()) == expected
    again = prepare_image(striped((696, 31)), resolve("QL-820NWB", "62"))
    assert again.to_image().tobytes() == prepared.to_image().tobytes()


def test_padding_follows_the_model_minimum() -> None:
    """The minimum comes from the model profile, not from a constant."""
    for model in MODELS:
        assert get_model(model).capabilities.min_length_dots == MIN_LENGTH
        assert get_model(model).capabilities.max_length_dots == MAX_LENGTH


# ---------------------------------------------------------------------------
# Rejected geometry (TC-IM-03): never resized, cropped or rotated
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
@pytest.mark.parametrize("delta", [-1, 1])
def test_width_must_equal_the_printable_width(model: str, media: str, delta: int) -> None:
    width, length = documented_size(media)
    with pytest.raises(ImageValidationError, match="printable width") as caught:
        prepare_image(Image.new("L", (width + delta, length), 255), resolve(model, media))
    assert f"({width} dots)" in str(caught.value)


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
def test_head_width_is_not_a_printable_width(model: str, media: str) -> None:
    """D19-GEO: 720 (the head's pins) and 732 (the tape width) are rejected."""
    _, length = documented_size(media)
    for width in (720, 732):
        with pytest.raises(ImageValidationError, match="printable width"):
            prepare_image(Image.new("L", (width, length), 255), resolve(model, media))


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
def test_rotated_image_is_rejected_not_rotated(model: str, media: str) -> None:
    """TC-IM-02: an image in the wrong orientation is not rotated to fit."""
    width, _ = documented_size(media)
    with pytest.raises(ImageValidationError, match="printable width"):
        prepare_image(Image.new("L", (MIN_LENGTH + 7, width), 255), resolve(model, media))


@pytest.mark.parametrize(("model", "media"), DIE_CUT_COMBINATIONS)
@pytest.mark.parametrize("length", [1, MIN_LENGTH, 270, 272, 341])
def test_die_cut_length_must_equal_the_printable_length(
    model: str, media: str, length: int
) -> None:
    """Die-cut images are not padded or cropped; 341 is the label length, not the printable one."""
    width, printable = DIE_CUT[media]
    with pytest.raises(ImageValidationError, match="printable length") as caught:
        prepare_image(Image.new("L", (width, length), 255), resolve(model, media))
    assert f"({printable} dots)" in str(caught.value)


@pytest.mark.parametrize(("model", "media"), CONTINUOUS_COMBINATIONS)
def test_continuous_labels_over_the_maximum_are_rejected(model: str, media: str) -> None:
    with pytest.raises(ImageValidationError, match="maximum continuous length") as caught:
        prepare_image(
            Image.new("1", (CONTINUOUS[media], MAX_LENGTH + 1), WHITE), resolve(model, media)
        )
    assert f"({MAX_LENGTH} dots)" in str(caught.value)


def test_geometry_is_checked_before_conversion() -> None:
    """A wrongly sized image in an unsupported mode reports the mode first, then the size."""
    with pytest.raises(ImageValidationError, match="not supported"):
        prepare_image(Image.new("CMYK", (5, 5)), resolve("QL-700", "62"))
    with pytest.raises(ImageValidationError, match="printable width"):
        prepare_image(Image.new("L", (5, 5)), resolve("QL-700", "62"))


def test_invalid_arguments() -> None:
    combination = resolve("QL-700", "62")
    with pytest.raises(ImageValidationError, match=r"PIL\.Image\.Image"):
        prepare_image(b"not an image", combination)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError, match="ResolvedCombination"):
        prepare_image(Image.new("L", (696, 150)), ("QL-700", "62"))  # type: ignore[arg-type]
    with pytest.raises(InvalidPrintOptionsError, match="Threshold"):
        prepare_image(
            Image.new("L", (696, 150)),
            combination,
            threshold=Fraction(1, 2),  # type: ignore[arg-type]
        )


# ---------------------------------------------------------------------------
# Integrity, immutability, determinism (TC-IM-06, TC-IM-08)
# ---------------------------------------------------------------------------


def test_original_image_is_unchanged_and_later_changes_do_not_reach_the_prepared_image() -> None:
    image = Image.new("RGBA", (696, 20), (0, 0, 0, 255))
    image.info["transparency"] = 3
    before = (image.mode, image.size, image.tobytes(), dict(image.info))
    prepared = prepare_image(image, resolve("QL-820NWB", "62"))
    assert (image.mode, image.size, image.tobytes(), dict(image.info)) == before
    snapshot = pixels(prepared.to_image())
    image.paste((255, 255, 255, 255), (0, 0, 696, 20))
    assert pixels(prepared.to_image()) == snapshot


def test_to_image_returns_an_independent_copy_each_time() -> None:
    prepared = prepare_image(Image.new("L", (696, 271), 255), resolve("QL-700", "62x29"))
    first = prepared.to_image()
    second = prepared.to_image()
    assert first is not second
    assert first.mode == "1"
    first.putpixel((0, 0), BLACK)
    assert prepared.to_image().getpixel((0, 0)) == WHITE
    assert second.getpixel((0, 0)) == WHITE


def test_preparation_is_deterministic() -> None:
    """TC-IM-06: identical inputs give identical prepared content and geometry."""
    image = striped((590, 40))
    combination = resolve("QL-820NWB", "54")
    first = prepare_image(image, combination, threshold=Threshold.from_luminance(180))
    second = prepare_image(image.copy(), combination, threshold=Threshold.from_luminance(180))
    assert first.to_image().tobytes() == second.to_image().tobytes()
    assert first.geometry == second.geometry
    assert first.padding_dots == second.padding_dots


def test_prepared_image_is_read_only() -> None:
    prepared = prepare_image(Image.new("L", (306, MIN_LENGTH), 255), resolve("QL-700", "29"))
    with pytest.raises(AttributeError):
        prepared.threshold = DEFAULT_THRESHOLD  # type: ignore[misc]
    with pytest.raises(AttributeError):
        prepared._image = Image.new("1", (306, MIN_LENGTH))
    with pytest.raises(AttributeError):
        del prepared._image
    assert "QL-700" in repr(prepared)
    assert "padding_dots=0 (top 0, bottom 0)" in repr(prepared)


def test_prepared_image_combination_is_the_resolved_one() -> None:
    combination = resolve("QL-820NWB", "62x29")
    prepared = prepare_image(Image.new("L", (696, 271), 255), combination)
    assert prepared.combination is combination
    assert isinstance(prepared.combination, ResolvedCombination)


# ---------------------------------------------------------------------------
# PreparedImage construction checks
# ---------------------------------------------------------------------------


def test_prepared_image_constructor_copies_and_validates() -> None:
    combination = resolve("QL-700", "62")
    content = Image.new("1", (696, MIN_LENGTH), WHITE)
    prepared = PreparedImage(
        combination=combination,
        threshold=DEFAULT_THRESHOLD,
        content_length_dots=MIN_LENGTH,
        image=content,
    )
    content.putpixel((0, 0), BLACK)
    assert prepared.to_image().getpixel((0, 0)) == WHITE


@pytest.mark.parametrize(
    ("image", "content_length", "match"),
    [
        (Image.new("L", (696, MIN_LENGTH)), MIN_LENGTH, "mode '1'"),
        (Image.new("1", (695, MIN_LENGTH)), MIN_LENGTH, "inconsistent"),
        (Image.new("1", (696, MIN_LENGTH)), MIN_LENGTH + 1, "inconsistent"),
        (Image.new("1", (696, MIN_LENGTH)), 0, "inconsistent"),
        (Image.new("1", (696, MIN_LENGTH)), 10.0, "inconsistent"),
    ],
)
def test_prepared_image_constructor_rejects_inconsistent_values(
    image: Image.Image, content_length: object, match: str
) -> None:
    with pytest.raises(ConfigurationError, match=match):
        PreparedImage(
            combination=resolve("QL-700", "62"),
            threshold=DEFAULT_THRESHOLD,
            content_length_dots=content_length,  # type: ignore[arg-type]
            image=image,
        )


def test_prepared_image_constructor_rejects_wrong_types() -> None:
    image = Image.new("1", (696, MIN_LENGTH))
    with pytest.raises(ConfigurationError, match="ResolvedCombination"):
        PreparedImage(
            combination=None,  # type: ignore[arg-type]
            threshold=DEFAULT_THRESHOLD,
            content_length_dots=MIN_LENGTH,
            image=image,
        )
    with pytest.raises(ConfigurationError, match="Threshold"):
        PreparedImage(
            combination=resolve("QL-700", "62"),
            threshold=0.5,  # type: ignore[arg-type]
            content_length_dots=MIN_LENGTH,
            image=image,
        )
