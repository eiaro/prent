"""Monochrome conversion with Pillow (issue #21; TC-IM-04, TC-IM-06, TC-IM-11, TC-IM-12).

Every input image is generated synthetically by these tests. Expected values are derived
independently of the implementation: from the documented rule "black when L / 255 < τ", worked
out by hand for each threshold as the first luminance level that prints white, and from
compositing a black source over white, which gives exactly 255 - alpha.
"""

from __future__ import annotations

import io
from fractions import Fraction

import pytest
from PIL import Image

import prent.imaging as imaging
from prent import (
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    PrintOptions,
    Threshold,
)
from prent.imaging import (
    BLACK,
    DEFAULT_THRESHOLD,
    SUPPORTED_MODES,
    WHITE,
    centred_padding,
    check_image,
    pad_centred,
    threshold_table,
    to_monochrome,
)

LEVELS = range(256)


def ramp(mode: str = "L") -> Image.Image:
    """A 256 x 1 image whose pixel x has grey level x, in *mode*."""
    grey = Image.frombytes("L", (256, 1), bytes(LEVELS))
    return grey if mode == "L" else grey.convert(mode)


def pixels(image: Image.Image) -> bytes:
    """One byte per pixel, row by row: 0 for black, 255 for white (mode "1" or "L")."""
    return image.convert("L").tobytes() if image.mode == "1" else image.tobytes()


def expected(first_white: int) -> bytes:
    """Per-level result for a threshold whose lowest white level is *first_white*."""
    return bytes(BLACK if level < first_white else WHITE for level in LEVELS)


# (threshold, the first grey level that prints white), each worked out by hand from L / 255 < τ.
HAND_DERIVED = [
    pytest.param(Threshold(Fraction(1, 2)), 128, id="1/2: 127.5 -> L <= 127 black"),
    pytest.param(Threshold.from_luminance(180), 180, id="180/255: L <= 179 black"),
    pytest.param(Threshold.from_float(0.7), 179, id="0.7: 178.5 -> L <= 178 black"),
    pytest.param(Threshold(Fraction(0)), 0, id="0: nothing black"),
    pytest.param(Threshold(Fraction(1)), 255, id="1: everything but 255 black"),
    pytest.param(Threshold(Fraction(1, 255)), 1, id="1/255: only 0 black"),
    pytest.param(Threshold(Fraction(254, 255)), 254, id="254/255"),
    pytest.param(Threshold(Fraction(1, 3)), 85, id="1/3: 85 exactly white"),
    pytest.param(Threshold(Fraction(2, 3)), 170, id="2/3: 170 exactly white"),
]


# ---------------------------------------------------------------------------
# Threshold rule
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("threshold", "first_white"), HAND_DERIVED)
def test_threshold_table_matches_hand_derived_boundaries(
    threshold: Threshold, first_white: int
) -> None:
    """TC-IM-04: every grey level 0-255 against its independently derived value."""
    assert bytes(threshold_table(threshold)) == expected(first_white)


@pytest.mark.parametrize(("threshold", "first_white"), HAND_DERIVED)
def test_every_grey_level_is_converted_exactly(threshold: Threshold, first_white: int) -> None:
    """TC-IM-04: the converted image, not only the table, for all 256 levels."""
    result = to_monochrome(ramp(), threshold)
    assert result.mode == "1"
    assert pixels(result) == expected(first_white)


@pytest.mark.parametrize("level", LEVELS)
def test_from_luminance_makes_that_level_the_first_white_one(level: int) -> None:
    """TC-IM-04: Threshold.from_luminance(k) prints k white and k - 1 black, for every k."""
    assert pixels(to_monochrome(ramp(), Threshold.from_luminance(level))) == expected(level)


def test_tusj_threshold_180_over_255_boundary() -> None:
    """TC-IM-12, D-T180: L = 179 is black and L = 180 is white; τ = 0.7 differs at 179."""
    tusj = pixels(to_monochrome(ramp(), Threshold.from_luminance(180)))
    assert tusj[179] == BLACK
    assert tusj[180] == WHITE
    assert tusj == expected(180)
    assert pixels(to_monochrome(ramp(), Threshold.from_float(0.7)))[179] == WHITE


def test_default_threshold_is_exactly_one_half_and_matches_print_options() -> None:
    """Decision 18: the default τ is exactly 1/2, the same value as PrintOptions."""
    assert DEFAULT_THRESHOLD.value == Fraction(1, 2)
    assert PrintOptions().threshold == DEFAULT_THRESHOLD
    assert pixels(to_monochrome(ramp())) == expected(128)


def test_no_dithering_uniform_grey_gives_uniform_output() -> None:
    """TC-IM-04: a uniform grey image is all black or all white, never a pattern."""
    for level in (0, 64, 127, 128, 179, 180, 254, 255):
        result = pixels(to_monochrome(Image.new("L", (37, 23), level)))
        assert set(result) == {BLACK if level < 128 else WHITE}


def test_threshold_must_be_a_threshold() -> None:
    with pytest.raises(InvalidPrintOptionsError, match="Threshold"):
        to_monochrome(ramp(), 0.5)  # type: ignore[arg-type]
    with pytest.raises(InvalidPrintOptionsError):
        threshold_table(Fraction(1, 2))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Input modes and luminance
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["L", "RGB", "P"])
def test_grey_input_in_every_opaque_mode_gives_the_same_result(mode: str) -> None:
    """TC-IM-01, TC-IM-04: grey (g, g, g) has luminance g in RGB and palette images too."""
    image = ramp(mode)
    assert image.mode == mode
    for threshold, first_white in ((Threshold.from_luminance(180), 180), (DEFAULT_THRESHOLD, 128)):
        assert pixels(to_monochrome(image, threshold)) == expected(first_white)


def test_mode_1_input_is_thresholded_as_luminance_0_and_255() -> None:
    """Mode "1" pixels are luminance 0 or 255 and go through the same rule."""
    image = Image.frombytes("L", (4, 1), bytes([0, 255, 0, 255])).convert("1", dither=None)
    assert pixels(to_monochrome(image)) == bytes([BLACK, WHITE, BLACK, WHITE])
    assert set(pixels(to_monochrome(image, Threshold(Fraction(0))))) == {WHITE}
    assert pixels(to_monochrome(image, Threshold(Fraction(1)))) == bytes([0, 255, 0, 255])


def test_colour_input_uses_pillow_l_conversion() -> None:
    """D-Q17: colour luminance is Pillow's "L" conversion, not a channel mean or maximum.

    Pure red is about 76, green about 150 and blue about 29 under ITU-R 601-2, so with
    τ = 180/255 green is black although its maximum channel is 255, and with τ = 1/2 green is
    white although the mean of its channels (85) is below 128.
    """
    colours = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (255, 255, 255), (0, 0, 0)]
    image = Image.new("RGB", (len(colours), 1))
    for x, colour in enumerate(colours):
        image.putpixel((x, 0), colour)
    half = [BLACK, WHITE, BLACK, WHITE, WHITE, BLACK]
    tusj = [BLACK, BLACK, BLACK, WHITE, WHITE, BLACK]
    assert pixels(to_monochrome(image)) == bytes(half)
    assert pixels(to_monochrome(image, Threshold.from_luminance(180))) == bytes(tusj)
    # Equal to thresholding Pillow's own "L" image of the same input.
    assert pixels(to_monochrome(image)) == pixels(to_monochrome(image.convert("L")))


@pytest.mark.parametrize(
    "mode", ["I", "F", "I;16", "CMYK", "YCbCr", "LAB", "HSV", "RGBX", "RGBa", "La", "PA"]
)
def test_unsupported_modes_are_rejected(mode: str) -> None:
    """No undocumented conversion is applied silently."""
    with pytest.raises(ImageValidationError, match="not supported"):
        to_monochrome(Image.new(mode, (2, 2)))


def test_supported_modes_are_documented() -> None:
    assert SUPPORTED_MODES == ("1", "L", "LA", "RGB", "RGBA", "P")


@pytest.mark.parametrize("value", [None, b"\x00" * 4, "image.png", 42, [[0, 255]]])
def test_non_image_input_is_rejected(value: object) -> None:
    with pytest.raises(ImageValidationError, match=r"PIL\.Image\.Image"):
        to_monochrome(value)  # type: ignore[arg-type]


@pytest.mark.parametrize("size", [(0, 5), (5, 0), (0, 0)])
def test_empty_images_are_rejected(size: tuple[int, int]) -> None:
    with pytest.raises(ImageValidationError, match="no pixels"):
        to_monochrome(Image.new("L", size))


def test_multi_frame_images_are_rejected() -> None:
    buffer = io.BytesIO()
    first, second = Image.new("L", (4, 4), 0), Image.new("L", (4, 4), 255)
    first.save(buffer, format="GIF", save_all=True, append_images=[second])
    buffer.seek(0)
    with Image.open(buffer) as animated:
        assert getattr(animated, "n_frames", 1) == 2
        with pytest.raises(ImageValidationError, match="2 frames"):
            to_monochrome(animated)


def test_lazily_loaded_single_frame_file_is_converted() -> None:
    buffer = io.BytesIO()
    ramp().save(buffer, format="PNG")
    buffer.seek(0)
    with Image.open(buffer) as loaded:
        assert pixels(to_monochrome(loaded, Threshold.from_luminance(180))) == expected(180)


def test_corrupt_image_data_is_an_image_validation_error() -> None:
    buffer = io.BytesIO()
    Image.new("L", (64, 64), 0).save(buffer, format="PNG")
    truncated = io.BytesIO(buffer.getvalue()[:60])
    with Image.open(truncated) as broken, pytest.raises(ImageValidationError) as caught:
        to_monochrome(broken)
    assert isinstance(caught.value.__cause__, OSError | ValueError)


# ---------------------------------------------------------------------------
# Transparency (TC-IM-11)
# ---------------------------------------------------------------------------


def alpha_ramp(mode: str) -> Image.Image:
    """A 256 x 1 black image whose pixel x has alpha x, in "LA" or "RGBA"."""
    alpha = Image.frombytes("L", (256, 1), bytes(LEVELS))
    black = Image.new("L", (256, 1), 0)
    image = Image.merge("LA", (black, alpha))
    return image if mode == "LA" else image.convert("RGBA")


@pytest.mark.parametrize("mode", ["LA", "RGBA"])
@pytest.mark.parametrize(("threshold", "first_white"), HAND_DERIVED)
def test_black_with_every_alpha_is_composited_over_white(
    mode: str, threshold: Threshold, first_white: int
) -> None:
    """TC-IM-11: black at every alpha over white has luminance exactly 255 - alpha."""
    result = pixels(to_monochrome(alpha_ramp(mode), threshold))
    composited = [255 - alpha for alpha in LEVELS]
    assert result == bytes(BLACK if level < first_white else WHITE for level in composited)


@pytest.mark.parametrize("mode", ["LA", "RGBA"])
def test_fully_transparent_pixels_are_white_whatever_their_colour(mode: str) -> None:
    """TC-IM-11: transparent black prints white, even with τ = 1."""
    image = Image.new(mode, (3, 3), (0, 0) if mode == "LA" else (0, 0, 0, 0))
    assert set(pixels(to_monochrome(image, Threshold(Fraction(1))))) == {WHITE}


def test_opaque_rgba_equals_rgb() -> None:
    image = ramp("RGB")
    assert pixels(to_monochrome(image.convert("RGBA"), Threshold.from_luminance(180))) == pixels(
        to_monochrome(image, Threshold.from_luminance(180))
    )


def test_palette_with_transparent_index_is_composited() -> None:
    """A palette image whose transparent index is black prints that index white."""
    image = Image.new("P", (3, 1))
    image.putpalette([0, 0, 0, 0, 0, 0, 255, 255, 255])
    for x, index in enumerate((0, 1, 2)):
        image.putpixel((x, 0), index)
    image.info["transparency"] = 0
    assert pixels(to_monochrome(image)) == bytes([WHITE, BLACK, WHITE])


def test_palette_with_per_index_alpha_bytes_is_composited() -> None:
    image = Image.new("P", (3, 1))
    image.putpalette([0, 0, 0] * 3)
    for x in range(3):
        image.putpixel((x, 0), x)
    image.info["transparency"] = bytes([0, 255, 100])  # alpha per index: 255 - alpha = 255, 0, 155
    assert pixels(to_monochrome(image)) == bytes([WHITE, BLACK, WHITE])
    assert pixels(to_monochrome(image, Threshold.from_luminance(180))) == bytes(
        [WHITE, BLACK, BLACK]
    )


def test_palette_with_rgba_palette_is_composited() -> None:
    image = Image.new("P", (2, 1))
    image.putpalette([0, 0, 0, 0, 0, 0, 0, 255], "RGBA")
    image.putpixel((1, 0), 1)
    assert pixels(to_monochrome(image)) == bytes([WHITE, BLACK])


@pytest.mark.parametrize(
    ("mode", "colour"), [("L", 0), ("RGB", (0, 0, 0)), ("1", 0)], ids=["L", "RGB", "1"]
)
def test_transparency_key_on_opaque_modes_is_composited(mode: str, colour: object) -> None:
    """A single transparent colour in image.info (PNG tRNS) prints white."""
    image = Image.new(mode, (2, 1), WHITE if mode != "RGB" else (255, 255, 255))
    image.putpixel((0, 0), colour)  # type: ignore[arg-type]
    image.info["transparency"] = colour
    assert pixels(to_monochrome(image, Threshold(Fraction(1)))) == bytes([WHITE, WHITE])
    del image.info["transparency"]
    assert pixels(to_monochrome(image)) == bytes([BLACK, WHITE])


# ---------------------------------------------------------------------------
# Result, immutability and determinism (TC-IM-06)
# ---------------------------------------------------------------------------


def sample(mode: str) -> Image.Image:
    """A synthetic input in *mode*; L and P inputs also carry a transparency key."""
    if mode in ("LA", "RGBA"):
        return alpha_ramp(mode)
    image = ramp().convert(mode)
    if mode in ("L", "P"):
        image.info["transparency"] = 7
    return image


@pytest.mark.parametrize("mode", SUPPORTED_MODES)
def test_input_image_is_never_modified(mode: str) -> None:
    image = sample(mode)
    before = (image.mode, image.size, image.tobytes(), dict(image.info))
    result = to_monochrome(image, Threshold.from_luminance(180))
    assert result is not image
    assert (image.mode, image.size, image.tobytes(), dict(image.info)) == before


@pytest.mark.parametrize("mode", SUPPORTED_MODES)
def test_result_is_a_new_mode_1_image_of_the_same_size_without_metadata(mode: str) -> None:
    image = Image.new("L", (13, 7), 90).convert(mode)
    image.info["dpi"] = (300, 300)
    result = to_monochrome(image)
    assert result is not image
    assert result.mode == "1"
    assert result.size == (13, 7)
    assert result.info == {}


def test_result_shares_no_pixels_with_a_mode_1_input() -> None:
    image = Image.new("1", (8, 2), WHITE)
    result = to_monochrome(image)
    image.putpixel((0, 0), BLACK)
    assert pixels(result) == bytes([WHITE] * 16)
    result.putpixel((1, 1), BLACK)
    assert image.getpixel((1, 1)) == WHITE


def test_conversion_is_deterministic() -> None:
    """TC-IM-06: identical inputs give identical pixels."""
    image = Image.new("RGBA", (64, 32))
    for x in range(64):
        for y in range(32):
            image.putpixel((x, y), ((x * 37) % 256, (y * 91) % 256, (x * y) % 256, (x + y) % 256))
    first = to_monochrome(image, Threshold.from_luminance(180))
    second = to_monochrome(image.copy(), Threshold.from_luminance(180))
    assert first.tobytes() == second.tobytes()


def test_check_image_returns_the_same_object() -> None:
    image = ramp()
    assert check_image(image) is image


# ---------------------------------------------------------------------------
# Padding
# ---------------------------------------------------------------------------


# (content rows, padded length, top, bottom), worked out by hand: top = missing // 2, the odd
# row at the bottom (TC-IM-05).
CENTRED = [
    pytest.param(2, 6, 2, 2, id="even: 4 missing"),
    pytest.param(2, 5, 1, 2, id="odd: 3 missing, extra row at the bottom"),
    pytest.param(2, 3, 0, 1, id="odd: 1 missing goes to the bottom"),
    pytest.param(2, 2, 0, 0, id="none missing"),
    pytest.param(1, 150, 74, 75, id="1 in 150"),
    pytest.param(149, 150, 0, 1, id="149 in 150"),
    pytest.param(50, 150, 50, 50, id="50 in 150"),
]


@pytest.mark.parametrize(("content", "length", "top", "bottom"), CENTRED)
def test_centred_padding_split(content: int, length: int, top: int, bottom: int) -> None:
    assert centred_padding(content, length) == (top, bottom)


@pytest.mark.parametrize(("content", "length", "top", "bottom"), CENTRED)
def test_pad_centred_places_the_content_between_white_rows(
    content: int, length: int, top: int, bottom: int
) -> None:
    image = Image.new("1", (3, content), BLACK)
    padded = pad_centred(image, length)
    assert padded is not image
    assert padded.mode == "1"
    assert padded.size == (3, length)
    assert pixels(padded) == bytes([WHITE] * 3 * top + [BLACK] * 3 * content + [WHITE] * 3 * bottom)
    assert image.size == (3, content)
    assert set(pixels(image)) == {BLACK}


def test_pad_centred_keeps_row_order() -> None:
    rows = bytes([0, 255, 255, 0])  # a 1 x 4 column: black, white, white, black
    image = Image.frombytes("L", (1, 4), rows).convert("1", dither=None)
    assert pixels(pad_centred(image, 7)) == bytes([255, 0, 255, 255, 0, 255, 255])


def test_pad_centred_to_the_same_length_returns_an_unchanged_copy() -> None:
    image = Image.frombytes("L", (2, 2), bytes([0, 255, 255, 0])).convert("1", dither=None)
    padded = pad_centred(image, 2)
    assert padded is not image
    assert padded.tobytes() == image.tobytes()


@pytest.mark.parametrize("length", [1, -1, 2.5, "4", True])
def test_pad_centred_rejects_invalid_lengths(length: object) -> None:
    with pytest.raises(ConfigurationError, match="padded length"):
        pad_centred(Image.new("1", (3, 2)), length)  # type: ignore[arg-type]


@pytest.mark.parametrize("content", [0, -1, 1.0, True])
def test_centred_padding_rejects_invalid_content_lengths(content: object) -> None:
    with pytest.raises(ConfigurationError, match="content length"):
        centred_padding(content, 5)  # type: ignore[arg-type]


def test_pad_centred_needs_a_monochrome_image() -> None:
    with pytest.raises(ImageValidationError, match="mode '1'"):
        pad_centred(Image.new("L", (3, 2)), 4)


# ---------------------------------------------------------------------------
# Pillow is optional
# ---------------------------------------------------------------------------


def test_missing_pillow_is_a_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """prent[image] is required for preparation; the error names the extra."""

    def missing(name: str) -> object:
        raise ModuleNotFoundError(f"No module named {name!r}")

    monkeypatch.setattr(imaging, "_import_module", missing)
    with pytest.raises(ConfigurationError, match=r"prent\[image\]") as caught:
        to_monochrome(ramp())
    assert isinstance(caught.value.__cause__, ImportError)
    with pytest.raises(ConfigurationError, match=r"prent\[image\]"):
        check_image(ramp())
