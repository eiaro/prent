"""The driver contract: what a printer driver provides to Prent.

A *driver* implements one printer command language, or one family of compatible languages, for
the printer models it lists. Its identifier names that implementation, not a manufacturer: one
manufacturer may need several drivers, one model may appear in several drivers (one per command
language), and one driver may serve models from several manufacturers that implement the same
language.

The contract is a structural :class:`typing.Protocol`. A driver does not inherit from a Prent
base class; it provides the members below and declares the contract version it implements in
:attr:`Driver.contract_version`. See ``docs/developer/driver-development.md``.

The core knows no manufacturer, command language or concrete transport. A driver receives the
connection identifier verbatim and is responsible for opening its own transport.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from prent.core._validation import require_driver_identifier, require_int
from prent.core.capabilities import ModelProfile
from prent.core.exceptions import ConfigurationError, ImageValidationError
from prent.core.geometry import PrintableArea
from prent.core.jobs import PrintOptions, PrintResult
from prent.core.media import Media
from prent.core.status import PrinterStatus

__all__ = [
    "DRIVER_CONTRACT_VERSION",
    "Driver",
    "JobGeometry",
    "PreparedJob",
    "PrintTarget",
]

DRIVER_CONTRACT_VERSION = 1
"""The driver contract version this release of Prent implements.

A driver declares the version it was written for in :attr:`Driver.contract_version`. Before
v1.0.0 only an exact match is accepted; any change to the members, arguments or semantics of
:class:`Driver` increments this number.
"""


@dataclass(frozen=True, slots=True)
class PrintTarget:
    """A validated combination of driver, model and media, with its printable geometry.

    Drivers create targets in :meth:`Driver.resolve`, only for combinations they accept. A
    target is a plain value: two targets are equal when the driver identifier, the model profile
    (including its capabilities and resolution), the media and the printable area are equal. A
    prepared job can only be submitted to a printer with an equal target.

    Raises:
        ConfigurationError: if a field has the wrong type, the printable width exceeds the
            model's print width, or the printable length does not match the media form
            (``None`` for continuous media, a dot count for fixed-length media).
    """

    driver: str
    model: ModelProfile
    media: Media
    printable_area: PrintableArea

    def __post_init__(self) -> None:
        require_driver_identifier(self.driver, error=ConfigurationError)
        if not isinstance(self.model, ModelProfile):
            raise ConfigurationError(f"model must be a ModelProfile, got {self.model!r}")
        if not isinstance(self.media, Media):
            raise ConfigurationError(f"media must be a Media, got {self.media!r}")
        if not isinstance(self.printable_area, PrintableArea):
            raise ConfigurationError(
                f"printable_area must be a PrintableArea, got {self.printable_area!r}"
            )
        max_width = self.model.capabilities.max_print_width_dots
        if self.printable_area.width_dots > max_width:
            raise ConfigurationError(
                f"printable width {self.printable_area.width_dots} dots exceeds the print width "
                f"of model {self.model.identifier!r} ({max_width} dots)"
            )
        fixed = self.media.form.has_fixed_length
        if fixed and self.printable_area.length_dots is None:
            raise ConfigurationError(
                f"{self.media.form.value} media {self.media.identifier!r} needs a printable "
                "length in dots"
            )
        if not fixed and self.printable_area.length_dots is not None:
            raise ConfigurationError(
                f"continuous media {self.media.identifier!r} must not have a printable length; "
                "its length is set by the job"
            )


@dataclass(frozen=True, slots=True)
class JobGeometry:
    """The effective raster size of one label of a prepared job, in dots.

    This is the size the driver will actually print: after any padding the driver applies, at
    the target model's resolution. ``width_dots`` is across the print head, ``length_dots``
    along the feed. Printer-specific mechanisms such as feed or margins that are not part of
    the raster are not described here (decision 21).

    Raises:
        ConfigurationError: if a dimension is not a positive integer.
    """

    width_dots: int
    length_dots: int

    def __post_init__(self) -> None:
        require_int(self.width_dots, name="width_dots", minimum=1, error=ConfigurationError)
        require_int(self.length_dots, name="length_dots", minimum=1, error=ConfigurationError)


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class PreparedJob:
    """A print job that a driver has prepared and encoded, ready for submission.

    Created only by :meth:`Driver.prepare`. Preparation and encoding are complete: submitting a
    prepared job never prepares or encodes it again (TC-IM-10). A prepared job is bound to its
    ``target`` and ``options``; Prent refuses to submit it to a printer with a different target.

    ``payload`` is the encoded job and the only input to submission. It must be ``bytes``
    (exactly, not a subclass, ``bytearray`` or ``memoryview``), so its content cannot change
    after preparation: changing the caller's original image or the preview image afterwards does
    not change what is printed.

    ``image`` is the prepared image as it will be printed, for previews only (TC-IM-08). Its type
    is defined by the driver and it may be mutable (for example a Pillow image). It must be a new
    object, not the caller's input. Submission never reads it.

    Immutability is shallow: the fields cannot be reassigned, and ``payload`` content is
    immutable, but a mutable ``image`` can still be changed in place. Doing so only changes the
    preview. Prepared jobs compare by identity.

    Raises:
        ConfigurationError: if a field has the wrong type, including a ``payload`` that is not
            exactly ``bytes``.
        ImageValidationError: if the geometry does not fit the target: wider than the printable
            width, longer than a fixed-length label, or outside the model's minimum and maximum
            length on continuous media.
    """

    target: PrintTarget
    options: PrintOptions
    geometry: JobGeometry
    image: object
    payload: bytes

    def __post_init__(self) -> None:
        if type(self.payload) is not bytes:
            raise ConfigurationError(
                f"payload must be bytes, got {type(self.payload).__name__}; the encoded job must "
                "be immutable"
            )
        if not isinstance(self.target, PrintTarget):
            raise ConfigurationError(f"target must be a PrintTarget, got {self.target!r}")
        if not isinstance(self.options, PrintOptions):
            raise ConfigurationError(f"options must be PrintOptions, got {self.options!r}")
        if not isinstance(self.geometry, JobGeometry):
            raise ConfigurationError(f"geometry must be a JobGeometry, got {self.geometry!r}")
        area = self.target.printable_area
        if self.geometry.width_dots > area.width_dots:
            raise ImageValidationError(
                f"prepared width {self.geometry.width_dots} dots exceeds the printable width "
                f"({area.width_dots} dots)"
            )
        length = self.geometry.length_dots
        if area.length_dots is not None:
            if length > area.length_dots:
                raise ImageValidationError(
                    f"prepared length {length} dots exceeds the label's printable length "
                    f"({area.length_dots} dots)"
                )
            return
        capabilities = self.target.model.capabilities
        if not capabilities.min_length_dots <= length <= capabilities.max_length_dots:
            raise ImageValidationError(
                f"prepared length {length} dots is outside the model's printable length range "
                f"({capabilities.min_length_dots} to {capabilities.max_length_dots} dots)"
            )


@runtime_checkable
class Driver(Protocol):
    """The contract every printer driver implements (contract version 1).

    Drivers must be safe to use from several threads at once for different printers: keep no
    per-job or per-connection state on the driver object (TC-CN-10).

    Every method that does not take a connection must work without hardware. Only
    :meth:`submit`, :meth:`test_connection` and :meth:`query_status` may communicate with a
    printer, and only through the connection they are given.

    Errors: methods raise :class:`~prent.core.exceptions.PrentError` subclasses for known
    failures. Exceptions without a ``submission`` argument (configuration, capability, option
    and image errors) must only be raised before any job data is transmitted.
    """

    @property
    def identifier(self) -> str:
        """Stable identifier, ``[a-z][a-z0-9_]*``. Names the implementation, not a vendor."""
        ...

    @property
    def contract_version(self) -> int:
        """The driver contract version implemented, compared with ``DRIVER_CONTRACT_VERSION``."""
        ...

    def models(self) -> Sequence[ModelProfile]:
        """The models this driver supports, in a stable, documented order (TC-ID-06).

        Lists only models whose capabilities and encoding are established. Identifiers are
        unique.
        """
        ...

    def media(self) -> Sequence[Media]:
        """Every media this driver knows, in a stable, documented order (TC-ID-06).

        Whether a media can be used on a model is decided by :meth:`resolve`.
        """
        ...

    def resolve(self, model: str, media: str) -> PrintTarget:
        """Validate a model and media combination and return its printable geometry.

        Must not communicate with a printer.

        Raises:
            UnknownModelError: if the model identifier is unknown (TC-ID-05).
            UnsupportedModelError: if the model is known but not supported.
            UnknownMediaError: if the media identifier is unknown (TC-ID-05).
            IncompatibleMediaError: if the media is known but not usable on the model, with
                ``support`` stating why (TC-ID-08, TC-MD-06).
        """
        ...

    def prepare(self, target: PrintTarget, image: object, options: PrintOptions) -> PreparedJob:
        """Validate *options* and *image* for *target*, prepare the image and encode the job.

        *target* was returned by this driver's :meth:`resolve`. The returned job has exactly
        this *target* and *options*, its complete encoding as ``bytes`` in ``payload``, and a
        preview ``image`` that is a new object, not *image* itself. Must not communicate with a
        printer, and must be deterministic for identical inputs (TC-IM-06).

        Raises:
            InvalidPrintOptionsError: for options that are invalid for the target.
            UnsupportedCapabilityError: for options the model does not support (TC-PJ-03).
            ImageValidationError: for images that cannot be printed as supplied (TC-IM-03).
        """
        ...

    def submit(self, job: PreparedJob, connection: str) -> PrintResult:
        """Transmit a prepared job once, over *connection*, and report the outcome.

        *job* was prepared by this driver for a target equal to the printer's. Transmit its
        ``payload``; never read ``job.image`` or prepare or encode again. The job is transmitted
        at most once: never retry or reconnect after transmission may have begun (TC-CN-09).

        Returns:
            A result for every outcome once transmission may have begun: ``SENT`` when the
            data was transmitted without completion evidence, ``PRINTED`` only on sufficient
            printer evidence, ``FAILED`` for a known failure (with the submission state reached)
            and ``UNKNOWN`` when the outcome cannot be determined. A failure during the first
            write is ``INTERRUPTED`` unless the transport establishes that nothing was sent.

        Raises:
            TransportError: with ``submission=NOT_STARTED`` when the connection could not be
                established and no job data was transmitted.
            PrentError: other known failures before transmission (``NOT_STARTED``).
        """
        ...

    def test_connection(self, target: PrintTarget, connection: str) -> None:
        """Check that the printer is reachable over *connection*, without printing.

        Raises:
            TransportError: with ``submission=NOT_STARTED`` if it is not reachable.
            UnsupportedCapabilityError: if the transport cannot be tested.
        """
        ...

    def query_status(self, target: PrintTarget, connection: str) -> PrinterStatus:
        """Read the printer's status over *connection*, without printing.

        Raises:
            UnsupportedCapabilityError: if status cannot be read over this connection.
            TransportError: with ``submission=NOT_STARTED`` if communication fails.
            ProtocolError: with ``submission=NOT_STARTED`` if the reply cannot be understood.
        """
        ...
