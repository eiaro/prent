"""Printer-reported conditions, printer status and effective status capabilities."""

from __future__ import annotations

import enum
from dataclasses import KW_ONLY, dataclass

from prent.core._validation import require_enum, require_identifier, require_int
from prent.core.exceptions import ConfigurationError
from prent.core.media import MediaForm
from prent.core.support import Support

__all__ = [
    "PrinterCondition",
    "PrinterState",
    "PrinterStatus",
    "ReportedMedia",
    "StatusCapabilities",
]


@dataclass(frozen=True, slots=True)
class PrinterCondition:
    """A condition reported by a printer, such as an empty roll or an open cover.

    ``code`` is a stable, machine-readable identifier defined by the driver (for example
    ``"no_media"``). ``description`` is human-readable text suitable for showing to a user.
    The core does not define the set of codes: they are printer-specific.

    Raises:
        ConfigurationError: if the code is not a valid identifier or the description is empty.
    """

    code: str
    description: str

    def __post_init__(self) -> None:
        require_identifier(self.code, name="condition code", error=ConfigurationError)
        description: object = self.description
        if not isinstance(description, str) or not description.strip():
            raise ConfigurationError("condition description must be a non-empty string")


class PrinterState(enum.StrEnum):
    """What the printer reported it was doing when it sent its status (issue #43).

    Independent of :attr:`PrinterStatus.errors`: a printer can be idle and report an error.
    """

    IDLE = "idle"
    """Not printing: waiting to receive data."""

    PRINTING = "printing"
    """Printing."""

    UNKNOWN = "unknown"
    """Not reported, or reported with a value the driver does not recognise."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ReportedMedia:
    """The media a printer reports as loaded, as the printer reports it (issue #43).

    ``form`` is ``None`` when the printer reports media of a kind the driver does not
    recognise. ``width_mm`` and ``length_mm`` are the printer's own whole-millimetre values,
    ``0`` where it reports none (continuous media has no length). They may differ from the
    nominal size of Prent's media identifiers; drivers document how.

    Raises:
        ConfigurationError: if a value has the wrong type or a size is negative.
    """

    form: MediaForm | None
    width_mm: int
    length_mm: int

    def __post_init__(self) -> None:
        if self.form is not None:
            require_enum(self.form, MediaForm, name="form", error=ConfigurationError)
        require_int(self.width_mm, name="width_mm", minimum=0, error=ConfigurationError)
        require_int(self.length_mm, name="length_mm", minimum=0, error=ConfigurationError)


def _require_conditions(value: object, name: str) -> None:
    if not isinstance(value, tuple) or not all(
        isinstance(item, PrinterCondition) for item in value
    ):
        raise ConfigurationError(f"{name} must be a tuple of PrinterCondition")


@dataclass(frozen=True, slots=True)
class PrinterStatus:
    """The result of a read-only status query (TC-ST-10).

    ``errors`` lists the error conditions the printer reported, in the order the driver
    decoded them; it is empty when the printer reported none. A status query never prints.

    Keyword-only fields (added in issue #43; their defaults keep earlier construction valid):

    ``state``
        What the printer was doing (:class:`PrinterState`).
    ``media``
        The media the printer reports as loaded, or ``None`` when it reports none or the
        driver does not report media. An empty roll is normally also an error condition.
    ``notices``
        Conditions that are not errors, such as a cooling pause.
    ``raw``
        The undecoded status message as received, for diagnostics; empty if the driver keeps
        none. Its format is driver-specific.

    An idle printer without errors is not evidence that any earlier job printed.

    Raises:
        ConfigurationError: if a field has the wrong type.
    """

    errors: tuple[PrinterCondition, ...] = ()
    _: KW_ONLY
    state: PrinterState = PrinterState.UNKNOWN
    media: ReportedMedia | None = None
    notices: tuple[PrinterCondition, ...] = ()
    raw: bytes = b""

    def __post_init__(self) -> None:
        _require_conditions(self.errors, "errors")
        _require_conditions(self.notices, "notices")
        require_enum(self.state, PrinterState, name="state", error=ConfigurationError)
        if self.media is not None and not isinstance(self.media, ReportedMedia):
            raise ConfigurationError(f"media must be ReportedMedia or None, got {self.media!r}")
        if type(self.raw) is not bytes:
            raise ConfigurationError(f"raw must be bytes, got {type(self.raw).__name__}")

    @property
    def has_errors(self) -> bool:
        """``True`` if the printer reported at least one error condition."""
        return bool(self.errors)


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusCapabilities:
    """Effective status support for one configured printer: its model, its driver and the
    transport of its connection together (TC-ST-08, issue #43).

    :attr:`ModelCapabilities.status_reporting
    <prent.core.capabilities.ModelCapabilities.status_reporting>` says whether the **printer
    model** can report status. These values say what Prent can actually do with this
    configuration; each is :attr:`Support.SUPPORTED` only where the model, the driver
    implementation and the transport all establish it.

    ``query``
        :meth:`Printer.status() <prent.Printer.status>` can read the printer's status.
    ``job_errors``
        Printer-reported errors during a print job are detected, so a print can be ``FAILED``
        on the printer's evidence instead of ``SENT``.
    ``completion``
        Completion of a print job can be confirmed, so a print can be ``PRINTED``. Without it,
        a job transmitted without a reported error is ``SENT``.
    ``description``
        Human-readable explanation, for example why results over this connection are
        ``SENT``. Not machine-readable; may be empty.

    ``UNKNOWN`` is never treated as supported. Support stated here is still subject to the
    connection: for example a USB printer whose interface turns out to be write-only when it is
    opened cannot report status, and its results stay ``SENT``.

    Raises:
        ConfigurationError: if a value has the wrong type.
    """

    query: Support = Support.UNKNOWN
    job_errors: Support = Support.UNKNOWN
    completion: Support = Support.UNKNOWN
    description: str = ""

    def __post_init__(self) -> None:
        for name in ("query", "job_errors", "completion"):
            require_enum(getattr(self, name), Support, name=name, error=ConfigurationError)
        if not isinstance(self.description, str):
            raise ConfigurationError(
                f"description must be a string, got {type(self.description).__name__}"
            )
