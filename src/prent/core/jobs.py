"""Print options and print results."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from fractions import Fraction

from prent.core._validation import require_enum, require_int, to_fraction
from prent.core.capabilities import require_supported
from prent.core.exceptions import (
    ConfigurationError,
    InvalidPrintOptionsError,
    InvalidPrintResultError,
    PrentError,
)
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.support import Support

__all__ = [
    "CompressionMode",
    "CutMode",
    "PrintOptions",
    "PrintPriority",
    "PrintResult",
    "Threshold",
    "resolve_compression",
]

_LUMINANCE_MAX = 255


class CompressionMode(enum.StrEnum):
    """How raster compression is requested (D4-CMP, TC-PJ-08)."""

    DISABLED = "disabled"
    """Never compress."""

    PREFERRED = "preferred"
    """Compress if the model supports it; otherwise encode uncompressed."""

    REQUIRED = "required"
    """Compress; reject the job before submission if the model's support is not established."""


def resolve_compression(mode: CompressionMode, support: Support) -> bool:
    """Decide whether to compress, given the requested *mode* and the model's *support*.

    ``PREFERRED`` falls back to uncompressed encoding where support is unsupported or unknown
    (including conflicting documentation recorded as unknown). ``REQUIRED`` is rejected there.

    Returns:
        ``True`` if the job must be compressed, ``False`` if it must be sent uncompressed.

    Raises:
        UnsupportedCapabilityError: for ``REQUIRED`` when *support* is not ``SUPPORTED``.
        InvalidPrintOptionsError: if *mode* is not a :class:`CompressionMode`.
    """
    require_enum(mode, CompressionMode, name="compression", error=InvalidPrintOptionsError)
    require_enum(support, Support, name="support", error=ConfigurationError)
    if mode is CompressionMode.DISABLED:
        return False
    if mode is CompressionMode.PREFERRED:
        return support is Support.SUPPORTED
    require_supported(support, capability="compression")
    return True


class PrintPriority(enum.StrEnum):
    """Whether the printer is asked to favour print speed or print quality.

    A priority, not a resolution: it selects neither dots per inch nor a different raster. A
    driver sends ``QUALITY`` only where the model's ``quality_priority`` capability is
    supported and rejects it elsewhere; ``SPEED`` is the printer's default behaviour and needs
    no capability.
    """

    SPEED = "speed"
    """Favour print speed: the printer's default."""

    QUALITY = "quality"
    """Favour print quality."""


class CutMode(enum.StrEnum):
    """Cutting behaviour.

    A model without a cutter (or with unknown cutter support) must reject anything other than
    ``NONE`` instead of ignoring it (TC-PJ-03).
    """

    NONE = "none"
    """Do not cut."""

    EACH_LABEL = "each_label"
    """Cut after every label, including after each copy (TC-PJ-02)."""


@dataclass(frozen=True, slots=True)
class Threshold:
    """Normalised luminance threshold τ for monochrome conversion (D-Q05, TC-IM-04).

    A pixel is black when ``L / 255 < τ``, where *L* is the integer greyscale intensity (0 to 255)
    from Pillow's documented ``"L"`` mode conversion (D-Q17). τ is held as an exact
    :class:`~fractions.Fraction` so that the comparison has no floating-point error.

    Use :meth:`from_luminance` for an exact boundary: ``Threshold.from_luminance(180)`` is
    τ = 180/255, which makes *L* ≤ 179 black and *L* ≥ 180 white (TC-IM-12). τ = 0.7 is *not*
    equivalent: it makes *L* = 179 white.

    Raises:
        InvalidPrintOptionsError: if *value* is not a ``Fraction`` in [0, 1].
    """

    value: Fraction

    def __post_init__(self) -> None:
        if not isinstance(self.value, Fraction):
            raise InvalidPrintOptionsError(
                f"threshold must be a Fraction, got {type(self.value).__name__}; "
                "use Threshold.from_float() or Threshold.from_luminance()"
            )
        if not 0 <= self.value <= 1:
            raise InvalidPrintOptionsError(f"threshold must be in [0, 1], got {self.value}")

    @classmethod
    def from_float(cls, value: int | float) -> Threshold:
        """Create a threshold from a number in [0.0, 1.0].

        A ``float`` is interpreted by its shortest decimal representation (``0.7`` is exactly
        7/10). Floats cannot express boundaries such as 180/255 exactly; use
        :meth:`from_luminance` for those.
        """
        return cls(to_fraction(value, name="threshold", error=InvalidPrintOptionsError))

    @classmethod
    def from_luminance(cls, level: int) -> Threshold:
        """Create τ = *level* / 255: the lowest luminance *level* that prints white.

        ``level`` 0 prints nothing black; 255 prints everything except pure white black.
        """
        require_int(
            level,
            name="luminance level",
            minimum=0,
            maximum=_LUMINANCE_MAX,
            error=InvalidPrintOptionsError,
        )
        return cls(Fraction(level, _LUMINANCE_MAX))

    def is_black(self, luminance: int) -> bool:
        """Whether a pixel with integer *luminance* (0 to 255) becomes black: ``L / 255 < τ``.

        Evaluated in exact integer arithmetic.
        """
        require_int(
            luminance,
            name="luminance",
            minimum=0,
            maximum=_LUMINANCE_MAX,
            error=InvalidPrintOptionsError,
        )
        return luminance * self.value.denominator < _LUMINANCE_MAX * self.value.numerator


@dataclass(frozen=True, slots=True, kw_only=True)
class PrintOptions:
    """Protocol-independent print options.

    These are validated here in themselves. Drivers validate them against the selected model's
    capabilities and reject what the model cannot do; nothing is silently ignored
    (AGENTS.md §11).

    Defaults: one copy, no cutting, compression preferred, τ = 1/2.

    Raises:
        InvalidPrintOptionsError: if a value has the wrong type or is out of range.
    """

    copies: int = 1
    """Number of identical labels, printed as one submission (TC-PJ-01). At least 1."""

    cut: CutMode = CutMode.NONE
    compression: CompressionMode = CompressionMode.PREFERRED
    threshold: Threshold = field(default_factory=lambda: Threshold(Fraction(1, 2)))

    def __post_init__(self) -> None:
        require_int(self.copies, name="copies", minimum=1, error=InvalidPrintOptionsError)
        require_enum(self.cut, CutMode, name="cut", error=InvalidPrintOptionsError)
        require_enum(
            self.compression, CompressionMode, name="compression", error=InvalidPrintOptionsError
        )
        if not isinstance(self.threshold, Threshold):
            raise InvalidPrintOptionsError(
                f"threshold must be a Threshold, got {type(self.threshold).__name__}"
            )


# Submission states in which each outcome is possible.
_ALLOWED: dict[PrintOutcome, frozenset[SubmissionState]] = {
    PrintOutcome.SENT: frozenset({SubmissionState.COMPLETED}),
    PrintOutcome.PRINTED: frozenset({SubmissionState.COMPLETED}),
    PrintOutcome.FAILED: frozenset(SubmissionState),
    PrintOutcome.UNKNOWN: frozenset({SubmissionState.INTERRUPTED, SubmissionState.COMPLETED}),
}


@dataclass(frozen=True, slots=True)
class PrintResult:
    """The outcome of a print job, with its submission state and any error.

    Invariants (rejected with :class:`InvalidPrintResultError` if violated):

    - ``SENT`` and ``PRINTED`` require ``COMPLETED`` submission and no error.
    - ``FAILED`` requires an error; any submission state is allowed. With ``INTERRUPTED`` or
      ``COMPLETED`` submission, partial physical output is possible.
    - ``UNKNOWN`` requires that data may have reached the printer (``INTERRUPTED`` or
      ``COMPLETED``): if nothing was sent, the outcome is known.
    - If an error is given, its ``submission`` equals the result's ``submission``.
    """

    outcome: PrintOutcome
    submission: SubmissionState
    error: PrentError | None = None

    def __post_init__(self) -> None:
        require_enum(self.outcome, PrintOutcome, name="outcome", error=InvalidPrintResultError)
        require_enum(
            self.submission, SubmissionState, name="submission", error=InvalidPrintResultError
        )
        if self.error is not None and not isinstance(self.error, PrentError):
            raise InvalidPrintResultError(f"error must be a PrentError, got {self.error!r}")
        if self.submission not in _ALLOWED[self.outcome]:
            raise InvalidPrintResultError(
                f"outcome {self.outcome.value!r} is not possible with submission "
                f"{self.submission.value!r}"
            )
        if self.outcome in (PrintOutcome.SENT, PrintOutcome.PRINTED) and self.error is not None:
            raise InvalidPrintResultError(f"outcome {self.outcome.value!r} must not carry an error")
        if self.outcome is PrintOutcome.FAILED and self.error is None:
            raise InvalidPrintResultError("outcome 'failed' requires an error")
        if self.error is not None and self.error.submission is not self.submission:
            raise InvalidPrintResultError(
                f"error submission {self.error.submission.value!r} does not match result "
                f"submission {self.submission.value!r}"
            )

    @property
    def may_have_printed(self) -> bool:
        """``False`` only when it is certain that nothing was printed."""
        return self.submission.may_have_reached_printer
