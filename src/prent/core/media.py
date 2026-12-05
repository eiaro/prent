"""Physical media and model/media compatibility.

Media and printer models are separate concepts (AGENTS.md §10). :class:`Media` describes the
physical stock in millimetres. Raster dimensions depend on the model as well, and are given
per model and media by the driver as a :class:`~prent.core.geometry.PrintableArea`.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from fractions import Fraction

from prent.core._validation import require_enum, require_identifier, to_fraction
from prent.core.exceptions import ConfigurationError, IncompatibleMediaError
from prent.core.support import Support

__all__ = ["Color", "Media", "MediaForm", "require_media_compatible"]


class MediaForm(enum.StrEnum):
    """The physical form of the media."""

    CONTINUOUS = "continuous"
    """Endless tape. Label length is set by the job."""

    DIE_CUT = "die_cut"
    """Pre-cut rectangular labels with a fixed length."""

    ROUND = "round"
    """Pre-cut round labels. Width and length are the diameter."""

    @property
    def has_fixed_length(self) -> bool:
        """``True`` for pre-cut labels, whose length is fixed by the media."""
        return self is not MediaForm.CONTINUOUS


class Color(enum.StrEnum):
    """A colour the media can produce."""

    BLACK = "black"
    RED = "red"


@dataclass(frozen=True, slots=True, init=False)
class Media:
    """Physical media, in millimetres.

    The identifier is kept exactly as given and compared case-sensitively (TC-ID-03).
    ``length_mm`` is ``None`` for continuous media and required for die-cut and round media.
    For round media, ``width_mm`` and ``length_mm`` are both the diameter.

    Millimetre values are stored as exact fractions; a ``float`` is interpreted by its shortest
    decimal representation (``62.0`` → ``62``, ``25.4`` → ``127/5``).

    Raises:
        ConfigurationError: for an invalid identifier, non-positive or non-finite dimensions, a
            length that does not match the form, a round label that is not round, or an empty
            or duplicated colour list.
    """

    identifier: str
    form: MediaForm
    width_mm: Fraction
    length_mm: Fraction | None = None
    colors: tuple[Color, ...] = (Color.BLACK,)

    def __init__(
        self,
        *,
        identifier: str,
        form: MediaForm,
        width_mm: int | float | Fraction,
        length_mm: int | float | Fraction | None = None,
        colors: tuple[Color, ...] = (Color.BLACK,),
    ) -> None:
        require_identifier(identifier, name="media identifier", error=ConfigurationError)
        require_enum(form, MediaForm, name="form", error=ConfigurationError)
        width = _positive_mm(width_mm, name="width_mm")
        length = None if length_mm is None else _positive_mm(length_mm, name="length_mm")
        if form.has_fixed_length and length is None:
            raise ConfigurationError(f"{form.value} media {identifier!r} requires length_mm")
        if not form.has_fixed_length and length is not None:
            raise ConfigurationError(
                f"continuous media {identifier!r} must not have length_mm; "
                "its length is set by the print job"
            )
        if form is MediaForm.ROUND and width != length:
            raise ConfigurationError(
                f"round media {identifier!r} must have equal width_mm and length_mm"
            )
        colors_value: object = colors
        if not isinstance(colors_value, tuple) or not colors_value:
            raise ConfigurationError("colors must be a non-empty tuple of Color")
        for color in colors_value:
            require_enum(color, Color, name="color", error=ConfigurationError)
        if len(set(colors)) != len(colors):
            raise ConfigurationError(f"colors must not contain duplicates, got {colors!r}")

        object.__setattr__(self, "identifier", identifier)
        object.__setattr__(self, "form", form)
        object.__setattr__(self, "width_mm", width)
        object.__setattr__(self, "length_mm", length)
        object.__setattr__(self, "colors", colors)

    @property
    def is_continuous(self) -> bool:
        """``True`` for endless tape."""
        return self.form is MediaForm.CONTINUOUS

    @property
    def is_multicolor(self) -> bool:
        """``True`` if the media can produce more than one colour (for example black/red)."""
        return len(self.colors) > 1


def _positive_mm(value: object, *, name: str) -> Fraction:
    mm = to_fraction(value, name=name, error=ConfigurationError)
    if mm <= 0:
        raise ConfigurationError(f"{name} must be positive, got {value!r}")
    return mm


def require_media_compatible(*, model: str, media: str, support: Support) -> None:
    """Apply the model/media compatibility rule (BR-Q05 decision, TC-MD-06).

    *support* is the driver's documented disposition of the combination:

    - :attr:`Support.SUPPORTED`: accepted.
    - :attr:`Support.UNSUPPORTED`: rejected; the combination is known not to work.
    - :attr:`Support.UNKNOWN`: rejected by default; the combination is not established.

    There is no override. A future explicit override for unknown combinations must never
    bypass known physical constraints or missing critical protocol parameters.

    Unknown *identifiers* are a separate case: drivers raise
    :class:`~prent.core.exceptions.UnknownModelError` or
    :class:`~prent.core.exceptions.UnknownMediaError` before calling this.

    Raises:
        IncompatibleMediaError: for unsupported or unknown combinations, with ``support`` set.
        ConfigurationError: if *support* is not a :class:`Support`.
    """
    require_enum(support, Support, name="support", error=ConfigurationError)
    if support is not Support.SUPPORTED:
        raise IncompatibleMediaError(media, model, support)
