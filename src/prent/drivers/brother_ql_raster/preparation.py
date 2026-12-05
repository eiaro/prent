"""Brother QL raster image preparation: geometry validation, padding and monochrome conversion.

:func:`prepare_image` turns a caller's Pillow image into the logical monochrome raster content
of one label for a resolved model and media combination (issue #21). It applies the reusable
conversion in :mod:`prent.imaging` and the documented Brother geometry of
:mod:`prent.drivers.brother_ql_raster.geometry` and
:mod:`prent.drivers.brother_ql_raster.models`:

==================  ===========================================================================
Media form          Rule on the image (width across the head, length along the feed, in dots)
==================  ===========================================================================
both                The width must equal the media's documented printable width
continuous          A length above the model's maximum is rejected. A length below the model's
                    minimum is centred in white rows up to the minimum; an odd extra row
                    goes at the bottom (TC-IM-05)
die-cut             The length must equal the label's documented printable length
==================  ===========================================================================

Anything else raises :class:`~prent.core.exceptions.ImageValidationError`. Nothing is resized,
rotated or cropped (TC-IM-02, TC-IM-03).

**This is logical raster content, not a raster line.** Pixel column 0 is the first column of the
printable width as the caller drew it. The prepared image is not placed on the print head: the
documented left and right pin margins are not added, and no raster byte or bit order is
derived, because the orientation of the margins is unresolved (BR-C03, BR-HW01, D4-ORI).
TC-IM-13 belongs to the encoder. The die-cut feed margin of QL-700 is unresolved (BR-C07); it
does not affect preparation, only the encoding and execution that will use the margin.

Preparation is pure: it never touches a transport or a printer and needs no hardware.
Pillow is required (``prent[image]``) and is imported only when an image is prepared.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from prent.core.driver import JobGeometry
from prent.core.exceptions import ConfigurationError, ImageValidationError
from prent.core.jobs import Threshold
from prent.drivers.brother_ql_raster.catalog import ResolvedCombination
from prent.imaging import (
    DEFAULT_THRESHOLD,
    centred_padding,
    check_image,
    pad_centred,
    to_monochrome,
)

if TYPE_CHECKING:
    from PIL import Image

__all__ = ["PreparedImage", "prepare_image"]


class PreparedImage:
    """The prepared monochrome content of one label: authoritative for preview and encoding.

    Created by :func:`prepare_image`. It holds its own copy of the pixels: changing the
    caller's original image, or an image returned by :meth:`to_image`, never changes it.

    - ``combination``: the model and media it was prepared for.
    - ``threshold``: the threshold that was applied.
    - ``width_dots`` and ``length_dots``: the effective raster size, after padding.
    - ``content_length_dots``: the length of the caller's image.
    - ``padding_dots``: white rows added (``length_dots - content_length_dots``); 0 unless a
      continuous label was shorter than the model's minimum length.
    - ``top_padding_dots`` and ``bottom_padding_dots``: how those rows are split. The content
      is centred: ``top = padding // 2``, the bottom gets the rest (TC-IM-05). The pixels given
      to the constructor must follow this layout; :func:`prepare_image` produces it.

    Instances compare by identity.

    Raises:
        ConfigurationError: if a field has the wrong type or the sizes are inconsistent.
    """

    __slots__ = ("_combination", "_content_length_dots", "_image", "_threshold")

    _combination: ResolvedCombination
    _threshold: Threshold
    _content_length_dots: int
    _image: Image.Image

    def __init__(
        self,
        *,
        combination: ResolvedCombination,
        threshold: Threshold,
        content_length_dots: int,
        image: Image.Image,
    ) -> None:
        if not isinstance(combination, ResolvedCombination):
            raise ConfigurationError(
                f"combination must be a ResolvedCombination, got {type(combination).__name__}"
            )
        if not isinstance(threshold, Threshold):
            raise ConfigurationError(f"threshold must be a Threshold, got {threshold!r}")
        pixels = check_image(image)
        if pixels.mode != "1":
            raise ConfigurationError(f"a prepared image must have mode '1', got {pixels.mode!r}")
        width, length = pixels.size
        if (
            type(content_length_dots) is not int
            or not 1 <= content_length_dots <= length
            or width != combination.printable_area.width_dots
        ):
            raise ConfigurationError(
                f"inconsistent prepared image: {width} x {length} dots with content length "
                f"{content_length_dots!r}, printable width "
                f"{combination.printable_area.width_dots} dots"
            )
        self._combination = combination
        self._threshold = threshold
        self._content_length_dots = content_length_dots
        self._image = pixels.copy()  # independent of the image passed in

    def __setattr__(self, name: str, value: object) -> None:
        if hasattr(self, "_image"):
            raise AttributeError(f"{type(self).__name__} is immutable")
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(model={self.model!r}, media={self.media!r}, "
            f"width_dots={self.width_dots}, length_dots={self.length_dots}, "
            f"padding_dots={self.padding_dots} (top {self.top_padding_dots}, bottom "
            f"{self.bottom_padding_dots}), threshold={self._threshold.value})"
        )

    @property
    def combination(self) -> ResolvedCombination:
        """The model and media combination the image was prepared for."""
        return self._combination

    @property
    def model(self) -> str:
        """The model identifier."""
        return self._combination.model.identifier

    @property
    def media(self) -> str:
        """The media identifier."""
        return self._combination.media.identifier

    @property
    def threshold(self) -> Threshold:
        """The threshold that was applied."""
        return self._threshold

    @property
    def width_dots(self) -> int:
        """Effective raster width (across the head): the media's printable width."""
        return int(self._image.size[0])

    @property
    def length_dots(self) -> int:
        """Effective raster length (along the feed), after any padding."""
        return int(self._image.size[1])

    @property
    def content_length_dots(self) -> int:
        """The length of the caller's image, before padding."""
        return self._content_length_dots

    @property
    def padding_dots(self) -> int:
        """White rows added to reach the model's minimum continuous length, top and bottom."""
        return self.length_dots - self._content_length_dots

    @property
    def top_padding_dots(self) -> int:
        """White rows above the content: ``padding_dots // 2``."""
        return centred_padding(self._content_length_dots, self.length_dots)[0]

    @property
    def bottom_padding_dots(self) -> int:
        """White rows below the content: the rest of ``padding_dots`` (the odd row, if any)."""
        return centred_padding(self._content_length_dots, self.length_dots)[1]

    @property
    def geometry(self) -> JobGeometry:
        """The effective raster size as the core :class:`~prent.core.driver.JobGeometry`."""
        return JobGeometry(width_dots=self.width_dots, length_dots=self.length_dots)

    def to_image(self) -> Image.Image:
        """A new mode ``"1"`` Pillow copy of the prepared content, for previews.

        Every call returns a new image; changing it does not change this object.
        """
        return self._image.copy()


def prepare_image(
    image: Image.Image,
    combination: ResolvedCombination,
    *,
    threshold: Threshold = DEFAULT_THRESHOLD,
) -> PreparedImage:
    """Validate *image* against *combination*'s geometry and prepare its monochrome content.

    *combination* comes from :func:`~prent.drivers.brother_ql_raster.resolve`. The image's
    size is checked before any pixel is converted. The conversion is
    :func:`prent.imaging.to_monochrome` with *threshold* (default τ = 1/2;
    ``Threshold.from_luminance(180)`` for Tusj compatibility, D-T180). A continuous label
    shorter than the model's minimum length is then centred in white rows up to the minimum,
    with an odd extra row at the bottom. An image already at least as long is not moved.

    Deterministic: identical inputs give identical pixels. *image* is never modified.

    Raises:
        ConfigurationError: if Pillow is not installed, or *combination* is not a
            ``ResolvedCombination``.
        InvalidPrintOptionsError: if *threshold* is not a ``Threshold``.
        ImageValidationError: if the image is not a supported Pillow image (see
            :func:`prent.imaging.check_image`), its width is not the printable width, a
            die-cut image's length is not the printable length, or a continuous image is
            longer than the model's maximum length.
    """
    if not isinstance(combination, ResolvedCombination):
        raise ConfigurationError(
            f"combination must be a ResolvedCombination, got {type(combination).__name__}"
        )
    source = check_image(image)
    width, length = source.size
    target_length = _target_length(combination, width, length)
    monochrome = to_monochrome(source, threshold)
    if target_length != length:
        monochrome = pad_centred(monochrome, target_length)
    return PreparedImage(
        combination=combination,
        threshold=threshold,
        content_length_dots=length,
        image=monochrome,
    )


def _target_length(combination: ResolvedCombination, width: int, length: int) -> int:
    """Check the image size against the documented geometry; return the effective length."""
    model = combination.model.identifier
    media = combination.media.identifier
    area = combination.printable_area
    if width != area.width_dots:
        raise ImageValidationError(
            f"image width {width} dots does not match the printable width of media {media!r} "
            f"on {model} ({area.width_dots} dots); Prent does not resize, crop or rotate images"
        )
    if area.length_dots is not None:
        if length != area.length_dots:
            raise ImageValidationError(
                f"image length {length} dots does not match the printable length of die-cut "
                f"media {media!r} on {model} ({area.length_dots} dots); Prent does not resize, "
                "crop or rotate images"
            )
        return length
    capabilities = combination.model.capabilities
    if length > capabilities.max_length_dots:
        raise ImageValidationError(
            f"image length {length} dots exceeds the maximum continuous length of {model} "
            f"({capabilities.max_length_dots} dots); Prent does not crop images"
        )
    return max(length, capabilities.min_length_dots)
