"""Deterministic monochrome conversion of Pillow images (issue #21).

This module holds the image operations that do not depend on a printer: validating a Pillow
image, compositing transparency against white, computing luminance and applying a
:class:`~prent.core.jobs.Threshold`. Printer-specific geometry (printable width, length limits,
padding) belongs to the driver that uses it, for example
:func:`prent.drivers.brother_ql_raster.prepare_image`.

Pillow is an optional dependency, installed with ``pip install 'prent[image]'``. It is imported
only when a function here is called, so ``import prent`` and ``import prent.imaging`` work
without it. :mod:`prent.core` never imports Pillow.

The conversion, step by step (D-Q05, D-Q17, TC-IM-04, TC-IM-11):

1. The input must be a single-frame, non-empty ``PIL.Image.Image`` in one of
   :data:`SUPPORTED_MODES`. Anything else raises
   :class:`~prent.core.exceptions.ImageValidationError`; nothing is guessed.
2. An image with transparency data (an ``LA`` or ``RGBA`` alpha channel, a palette with alpha,
   or a ``"transparency"`` entry in ``image.info``, as reported by Pillow's
   ``Image.has_transparency_data``) is converted to ``RGBA`` and alpha-composited over an
   opaque white image of the same size with ``Image.alpha_composite``.
3. Luminance *L* (0 to 255) is Pillow's documented ``"L"`` mode conversion (ITU-R 601-2 luma).
   Palette images are first converted to ``RGB``.
4. A pixel is black when ``L / 255 < τ``, otherwise white, exactly as
   :meth:`Threshold.is_black <prent.core.jobs.Threshold.is_black>`. The rule is applied as a
   256-entry lookup table with ``Image.point``; no per-pixel Python code runs and no dithering
   is applied.

The result is a new Pillow image in mode ``"1"`` (0 is black, 255 is white) with the input's
size and an empty ``info`` dictionary. The input image is never modified, and the result shares
no pixel data with it. Nothing is resized, rotated or cropped.
"""

from __future__ import annotations

import importlib
from fractions import Fraction
from types import ModuleType
from typing import TYPE_CHECKING, cast

from prent.core.exceptions import ConfigurationError, ImageValidationError, InvalidPrintOptionsError
from prent.core.jobs import Threshold

if TYPE_CHECKING:
    from PIL import Image

__all__ = [
    "BLACK",
    "DEFAULT_THRESHOLD",
    "SUPPORTED_MODES",
    "WHITE",
    "centred_padding",
    "check_image",
    "pad_centred",
    "threshold_table",
    "to_monochrome",
]

SUPPORTED_MODES: tuple[str, ...] = ("1", "L", "LA", "RGB", "RGBA", "P")
"""The Pillow modes accepted as input. Other modes (for example ``I``, ``F``, ``CMYK``,
``PA``, ``RGBa``) are rejected, because converting them would need a transformation that Prent
does not document."""

DEFAULT_THRESHOLD = Threshold(Fraction(1, 2))
"""τ = 1/2 exactly: Prent's default threshold, equal to ``PrintOptions().threshold``
(architecture decision 18)."""

BLACK = 0
"""The value of a black pixel in a mode ``"1"`` image."""

WHITE = 255
"""The value of a white pixel in a mode ``"1"`` image."""

_LEVELS = 256

# Indirection so that tests can simulate a missing Pillow installation.
_import_module = importlib.import_module


def _pillow() -> ModuleType:
    try:
        return _import_module("PIL.Image")
    except ImportError as exc:
        raise ConfigurationError(
            "image preparation needs Pillow, which is not installed; "
            "install it with: pip install 'prent[image]'"
        ) from exc


def threshold_table(threshold: Threshold) -> tuple[int, ...]:
    """The 256-entry lookup table that applies *threshold* to luminance 0 to 255.

    Entry *L* is :data:`BLACK` when ``threshold.is_black(L)``, otherwise :data:`WHITE`.

    Raises:
        InvalidPrintOptionsError: if *threshold* is not a :class:`Threshold`.
    """
    _require_threshold(threshold)
    return tuple(BLACK if threshold.is_black(level) else WHITE for level in range(_LEVELS))


def check_image(image: object) -> Image.Image:
    """Validate that *image* can be converted, and return it unchanged (not a copy).

    Raises:
        ConfigurationError: if Pillow is not installed.
        ImageValidationError: if *image* is not a ``PIL.Image.Image``, has a mode outside
            :data:`SUPPORTED_MODES`, has more than one frame, or has no pixels.
    """
    pil = _pillow()
    if not isinstance(image, pil.Image):
        raise ImageValidationError(f"image must be a PIL.Image.Image, got {type(image).__name__}")
    if image.mode not in SUPPORTED_MODES:
        raise ImageValidationError(
            f"image mode {image.mode!r} is not supported; supported modes: "
            f"{', '.join(SUPPORTED_MODES)}. Convert the image explicitly before preparation"
        )
    frames = getattr(image, "n_frames", 1)
    if frames != 1:
        raise ImageValidationError(
            f"image has {frames} frames; only single-frame images can be prepared. "
            "Select a frame and copy it before preparation"
        )
    width, height = image.size
    if width < 1 or height < 1:
        raise ImageValidationError(f"image has no pixels ({width} x {height})")
    return cast("Image.Image", image)


def to_monochrome(image: Image.Image, threshold: Threshold = DEFAULT_THRESHOLD) -> Image.Image:
    """Convert *image* to a new mode ``"1"`` image with the documented threshold rule.

    See the module documentation for each step. The result has the same size as *image*.

    Raises:
        ConfigurationError: if Pillow is not installed.
        InvalidPrintOptionsError: if *threshold* is not a :class:`Threshold`.
        ImageValidationError: if *image* is rejected by :func:`check_image`, or Pillow cannot
            load or convert its pixel data (the Pillow error is chained).
    """
    table = threshold_table(threshold)
    pil = _pillow()
    source = check_image(image)
    try:
        luminance = _luminance(pil, source)
        result: Image.Image = luminance.point(list(table), "1")
    except (OSError, ValueError) as exc:
        raise ImageValidationError(f"image could not be converted: {exc}") from exc
    result.info.clear()
    return result


def centred_padding(content_length: int, length: int) -> tuple[int, int]:
    """The white rows ``(top, bottom)`` that centre *content_length* rows in *length* rows.

    ``top = (length - content_length) // 2`` and ``bottom`` is the rest, so an odd extra row
    goes at the bottom (TC-IM-05, Tusj's existing behaviour).

    Raises:
        ConfigurationError: if either value is not an integer, *content_length* is below 1, or
            *length* is shorter than *content_length*.
    """
    if type(content_length) is not int or content_length < 1:
        raise ConfigurationError(
            f"content length must be a positive integer, got {content_length!r}"
        )
    if type(length) is not int or length < content_length:
        raise ConfigurationError(
            f"padded length must be an integer of at least {content_length} dots, got {length!r}"
        )
    missing = length - content_length
    top = missing // 2
    return top, missing - top


def pad_centred(image: Image.Image, length: int) -> Image.Image:
    """A new mode ``"1"`` image: *image* centred along its length in *length* white rows.

    The width is unchanged. The white rows above and below are :func:`centred_padding`: for an
    odd number of missing rows, the extra row is at the bottom. With *length* equal to the
    image's length, the result is an unchanged copy.

    Raises:
        ConfigurationError: if Pillow is not installed, or *length* is not an integer at least
            as long as *image*.
        ImageValidationError: if *image* is not a valid mode ``"1"`` image.
    """
    pil = _pillow()
    source = check_image(image)
    if source.mode != "1":
        raise ImageValidationError(f"only mode '1' images can be padded, got {source.mode!r}")
    width, height = source.size
    top, _ = centred_padding(height, length)
    padded: Image.Image = pil.new("1", (width, length), WHITE)
    padded.paste(source, (0, top))
    return padded


def _luminance(pil: ModuleType, image: Image.Image) -> Image.Image:
    """A new mode ``"L"`` image: transparency composited over white, then Pillow's luma."""
    if image.has_transparency_data:
        white = pil.new("RGBA", image.size, (WHITE, WHITE, WHITE, 255))
        composited: Image.Image = pil.alpha_composite(white, image.convert("RGBA"))
        return composited.convert("L")
    if image.mode == "P":
        return image.convert("RGB").convert("L")
    # "1", "L" and "RGB". convert() returns a copy even when the mode is already "L".
    return image.convert("L")


def _require_threshold(threshold: object) -> None:
    if not isinstance(threshold, Threshold):
        raise InvalidPrintOptionsError(
            f"threshold must be a Threshold, got {type(threshold).__name__}"
        )
