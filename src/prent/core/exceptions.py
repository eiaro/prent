"""Public exception hierarchy.

Every exception Prent raises derives from :class:`PrentError` (TC-ST-07). Underlying
exceptions are preserved with exception chaining (``raise ... from exc``).

Every :class:`PrentError` has a :attr:`~PrentError.submission` attribute. Validation,
configuration and capability errors are raised before anything is transmitted, so their
submission state is always :attr:`SubmissionState.NOT_STARTED` (TC-ST-05). Transport, protocol
and printer errors can happen before, during or after transmission, so they must be given their
submission state explicitly (TC-ST-04).

::

    PrentError
    ├── ConfigurationError
    │   ├── DriverNotFoundError
    │   ├── DriverLoadError
    │   │   └── IncompatibleDriverError
    │   ├── DuplicateDriverError
    │   ├── UnsupportedModelError
    │   │   └── UnknownModelError
    │   └── UnsupportedMediaError
    │       ├── UnknownMediaError
    │       └── IncompatibleMediaError
    ├── UnsupportedCapabilityError
    ├── InvalidPrintOptionsError
    ├── ImageValidationError
    ├── InvalidPrintResultError (also ValueError)
    ├── PreparedJobError
    ├── DriverContractError
    ├── TransportError
    │   ├── TransportConnectionError
    │   ├── TransportTimeoutError
    │   └── TransportContractError
    ├── ProtocolError
    └── PrinterError
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from prent.core.outcomes import SubmissionState
from prent.core.support import Support

if TYPE_CHECKING:
    from collections.abc import Iterable

    from prent.core.status import PrinterCondition

__all__ = [
    "ConfigurationError",
    "DriverContractError",
    "DriverLoadError",
    "DriverNotFoundError",
    "DuplicateDriverError",
    "ImageValidationError",
    "IncompatibleDriverError",
    "IncompatibleMediaError",
    "InvalidPrintOptionsError",
    "InvalidPrintResultError",
    "PrentError",
    "PreparedJobError",
    "PrinterError",
    "ProtocolError",
    "TransportConnectionError",
    "TransportContractError",
    "TransportError",
    "TransportTimeoutError",
    "UnknownMediaError",
    "UnknownModelError",
    "UnsupportedCapabilityError",
    "UnsupportedMediaError",
    "UnsupportedModelError",
]


class PrentError(Exception):
    """Base class of every exception raised by Prent."""

    submission: SubmissionState = SubmissionState.NOT_STARTED
    """How far transmission got when the error occurred."""


def _require_not_supported(support: object) -> None:
    # Programming error by the raiser, so a built-in exception is appropriate.
    if not isinstance(support, Support) or support is Support.SUPPORTED:
        raise ValueError(f"support must be UNSUPPORTED or UNKNOWN, got {support!r}")


# ---------------------------------------------------------------------------
# Errors raised before submission
# ---------------------------------------------------------------------------


class ConfigurationError(PrentError):
    """Invalid configuration or an invalid domain-object definition."""


class DriverNotFoundError(ConfigurationError):
    """No driver is registered or installed under the requested identifier.

    Distinct from :class:`DriverLoadError`: here nothing provides the identifier at all.
    """

    def __init__(self, driver: str, available: Iterable[str] = ()) -> None:
        names = tuple(available)
        hint = f"; available drivers: {', '.join(names)}" if names else "; no drivers are available"
        super().__init__(f"no printer driver is available with identifier {driver!r}{hint}")
        self.driver = driver
        self.available: tuple[str, ...] = names


class DriverLoadError(ConfigurationError):
    """A driver plugin is installed under the identifier, but could not be loaded.

    Raised when importing the ``prent.drivers`` entry point, or calling its factory, fails. The
    original exception is chained as ``__cause__``. Prent never installs or downloads a
    replacement.
    """

    def __init__(self, driver: str, message: str) -> None:
        super().__init__(message)
        self.driver = driver


class IncompatibleDriverError(DriverLoadError):
    """A driver was loaded or registered, but does not satisfy Prent's driver contract.

    For example: it implements an unsupported contract version, lacks a required member, or
    reports an identifier different from the one it was registered under.
    """


class DuplicateDriverError(ConfigurationError):
    """More than one driver claims the same identifier.

    Prent never picks one silently: an identifier must be provided by exactly one explicit
    registration or one entry point.
    """

    def __init__(self, driver: str, sources: Iterable[str]) -> None:
        self.sources: tuple[str, ...] = tuple(sources)
        super().__init__(
            f"driver identifier {driver!r} is provided more than once: {', '.join(self.sources)}"
        )
        self.driver = driver


class UnsupportedModelError(ConfigurationError):
    """The printer model cannot be used with the selected driver."""

    def __init__(self, model: str, message: str | None = None) -> None:
        super().__init__(message or f"printer model {model!r} is not supported")
        self.model = model


class UnknownModelError(UnsupportedModelError):
    """The model identifier is not known to the selected driver at all (TC-ID-05)."""

    def __init__(self, model: str) -> None:
        super().__init__(model, f"unknown printer model {model!r}")


class UnsupportedMediaError(ConfigurationError):
    """The media cannot be used."""

    def __init__(self, media: str, message: str | None = None) -> None:
        super().__init__(message or f"media {media!r} is not supported")
        self.media = media


class UnknownMediaError(UnsupportedMediaError):
    """The media identifier is not known to the selected driver at all (TC-ID-05)."""

    def __init__(self, media: str) -> None:
        super().__init__(media, f"unknown media {media!r}")


class IncompatibleMediaError(UnsupportedMediaError):
    """The media identifier is known, but cannot be used with the selected model.

    ``support`` tells *why* (TC-ID-08): :attr:`Support.UNSUPPORTED` means the combination is
    known not to work; :attr:`Support.UNKNOWN` means it has not been established that it works.
    Both are rejected (BR-Q05 decision).
    """

    def __init__(self, media: str, model: str, support: Support) -> None:
        _require_not_supported(support)
        if support is Support.UNSUPPORTED:
            reason = "is not supported on"
        else:
            reason = "has not been verified for"
        super().__init__(media, f"media {media!r} {reason} printer model {model!r}")
        self.model = model
        self.support = support


class UnsupportedCapabilityError(PrentError):
    """A requested behaviour needs a capability the model does not support or that is unknown.

    ``support`` is :attr:`Support.UNSUPPORTED` or :attr:`Support.UNKNOWN`. Unknown capabilities
    are never treated as supported.
    """

    def __init__(self, capability: str, support: Support, message: str | None = None) -> None:
        _require_not_supported(support)
        if message is None:
            if support is Support.UNSUPPORTED:
                message = f"{capability} is not supported by this printer model"
            else:
                message = f"{capability} is not known to be supported by this printer model"
        super().__init__(message)
        self.capability = capability
        self.support = support


class InvalidPrintOptionsError(PrentError):
    """Print options are invalid in themselves or for the selected printer."""


class ImageValidationError(PrentError):
    """The image cannot be printed as supplied (for example, wrong width)."""


class InvalidPrintResultError(PrentError, ValueError):
    """A :class:`~prent.core.jobs.PrintResult` was constructed with invalid or inconsistent values.

    This signals a programming error in the code that builds the result (normally a driver),
    not an operational printer failure. It also derives from :class:`ValueError`.
    """


class PreparedJobError(PrentError):
    """A prepared job was used in a way that could print the wrong output.

    Raised before anything is transmitted: when a prepared job is passed to preparation again
    (double preparation), or submitted to a printer whose driver, model, media or geometry
    differs from the one it was prepared for.
    """


# ---------------------------------------------------------------------------
# Errors that may occur during or after submission
# ---------------------------------------------------------------------------


class _SubmissionAwareError(PrentError):
    """Base for errors whose submission state must be stated explicitly."""

    def __init__(self, message: str, *, submission: SubmissionState) -> None:
        if not isinstance(submission, SubmissionState):
            raise TypeError(f"submission must be a SubmissionState, got {submission!r}")
        super().__init__(message)
        self.submission = submission


class TransportError(_SubmissionAwareError):
    """Communication with the printer failed.

    Distinct from :class:`PrinterError`: the transport failed, not the printer.

    ``submission`` describes the whole connection (decision 35). ``call_transferred_nothing``
    is a separate, per-call indicator (issue #43): ``True`` only when the transport establishes
    that the failing call itself transferred no byte. It lets a driver that wrote other bytes
    first on the connection (for example a status request) keep a job ``NOT_STARTED`` when the
    job's first write transferred nothing. ``False``, the default, claims nothing.

    Raises:
        TypeError: if *call_transferred_nothing* is not a ``bool``.
    """

    def __init__(
        self, message: str, *, submission: SubmissionState, call_transferred_nothing: bool = False
    ) -> None:
        if not isinstance(call_transferred_nothing, bool):
            raise TypeError(
                f"call_transferred_nothing must be a bool, got {call_transferred_nothing!r}"
            )
        super().__init__(message, submission=submission)
        self.call_transferred_nothing = call_transferred_nothing


class TransportConnectionError(TransportError):
    """A connection could not be established or was lost.

    Named to avoid shadowing the built-in :class:`ConnectionError`.
    """


class TransportTimeoutError(TransportError):
    """A transport operation did not complete within its timeout."""


class TransportContractError(TransportError):
    """A transport broke the transport contract: a defect in the transport, not an operational
    failure of the connection.

    For example, ``write`` reported an impossible byte count (zero, negative, more than offered,
    or not an ``int``), or ``read`` returned something other than 1 to ``max_bytes`` bytes. A
    transport that breaks its contract during a write cannot be trusted about what it
    transferred, so ``submission`` is at least ``INTERRUPTED`` once a write was attempted. It is a
    :class:`TransportError`, so the facade reports it like any other transport failure after
    submission may have begun; its type tells it apart from expected operational errors.
    """


class ProtocolError(_SubmissionAwareError):
    """The printer's response could not be understood or violated the protocol."""


class PrinterError(_SubmissionAwareError):
    """The printer reported one or more error conditions (TC-ST-03).

    ``conditions`` carries the stable, machine-readable codes and human-readable descriptions.
    """

    def __init__(
        self,
        message: str,
        *,
        submission: SubmissionState,
        conditions: Iterable[PrinterCondition] = (),
    ) -> None:
        super().__init__(message, submission=submission)
        self.conditions: tuple[PrinterCondition, ...] = tuple(conditions)


class DriverContractError(_SubmissionAwareError):
    """A driver broke Prent's driver contract: a programming error in the driver.

    For example, a driver returned an object of the wrong type, a prepared job for a different
    printer, or a print result it could not honestly have. This is not an operational printer
    failure, so it is raised rather than returned in a result.

    ``submission`` states how far transmission may have got. When the violation is detected
    after the driver was asked to submit a job, it is at least
    :attr:`SubmissionState.INTERRUPTED`: the job may have printed and must not be retried
    automatically.
    """
