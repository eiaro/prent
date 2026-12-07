"""The ``brother_ql_raster`` driver: Brother QL raster printing through the public ``Printer`` API.

:class:`BrotherQLRasterDriver` implements driver contract version 1 by composing the parts of
this package; it adds no protocol or raster logic of its own:

============================  ===============================================================
Contract member               Implementation
============================  ===============================================================
``models()``                  the 12 catalogued model profiles, in inventory order
``media()``                   the 25 implemented media, in inventory order
``resolve(model, media)``     :func:`~prent.drivers.brother_ql_raster.resolve` (D7-Q05): the
                              233 supported combinations; everything else is rejected
``prepare(...)``              :func:`~prent.drivers.brother_ql_raster.prepare_image` for each
                              label, then
                              :func:`~prent.drivers.brother_ql_raster.encode_prepared_images`
``submit(job, connection)``   the payload, written once through a
                              :class:`~prent.transports.Transmission`
``test_connection(...)``      opens and closes a transport; sends nothing
``query_status(...)``         not implemented in this release: rejected
============================  ===============================================================

**Options** (:class:`~prent.core.jobs.PrintOptions`) map onto
:class:`~prent.drivers.brother_ql_raster.RasterJobSettings`:

========================  ==========================================================================
Option                    Raster job
========================  ==========================================================================
``copies``                ``copies`` of each label, consecutive pages of one job (D27-COPY)
``cut``                   ``NONE``: no cut. ``EACH_LABEL``: auto cut every label and at the end.
                          ``INTERVAL``: auto cut every ``cut_interval`` labels (``ESC i A``, 1 to
                          255) and at the end. ``END_OF_JOB``: cut at the end only (``ESC i K``)
``feed_margin_dots``      ``ESC i d``; ``None``: the model's documented value (35 dots on
                          continuous tape, 0 on die-cut and round labels, D4-FEED)
``compression``           ``DISABLED``, ``PREFERRED`` or ``REQUIRED`` TIFF compression (D4-CMP)
``priority``              ``SPEED`` or ``QUALITY`` (``ESC i z`` n1 bit 6, issue #39)
``threshold``             the monochrome threshold of image preparation
========================  ==========================================================================

The encoder rejects whatever a model cannot carry (a cut interval or cut at the end without
the command, required compression or quality priority without established support, a margin
outside the documented range); the driver does not repeat those checks. Every job is encoded
with the catalogued raster orientation (``H-RLM``, D27-ORI) and with the ``printer recovery``
flag set, the provisional choice P23-REC (BR-C11) that the official drivers' output shows.

**Labels.** ``image`` is one Pillow image, or a non-empty list or tuple of Pillow images for a
job of several labels (each with ``copies`` copies, in label order). The preview
(``PreparedJob.image``) has the same shape: one mode ``"1"`` image, or a tuple of them. A
job's ``geometry`` is that of its longest label.

**Execution.** A job is transmitted once and never retried, reconnected or resent
(TC-CN-09). The driver reads no status in this release, over any transport, so a completed
transmission is ``SENT``, never ``PRINTED`` (D4-SENT, D4-PRT); a failure once transmission may
have begun is ``UNKNOWN`` with the submission state reached; a failure before any byte was
transmitted is raised (architecture decision 20).

Pillow (``prent[image]``) is needed to prepare jobs and is imported only then; PyUSB
(``prent[usb]``) only when a ``usb://`` transport is created. Nothing here is verified on
hardware except as recorded in ``docs/hardware-verification.md``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from prent.core.capabilities import ModelProfile
from prent.core.driver import DRIVER_CONTRACT_VERSION, JobGeometry, PreparedJob, PrintTarget
from prent.core.exceptions import (
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    PreparedJobError,
    TransportError,
    UnsupportedCapabilityError,
)
from prent.core.jobs import CutMode, PrintOptions, PrintResult
from prent.core.media import Media
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.status import PrinterStatus
from prent.core.support import Support
from prent.drivers.brother_ql_raster import catalog
from prent.drivers.brother_ql_raster.catalog import DRIVER_IDENTIFIER, ResolvedCombination
from prent.drivers.brother_ql_raster.job import (
    CUT_EACH_LABEL,
    NO_CUT,
    CutterSettings,
    RasterJobSettings,
    encode_prepared_images,
)
from prent.drivers.brother_ql_raster.preparation import PreparedImage, prepare_image
from prent.transports.base import TransportFactory, TransportTimeouts
from prent.transports.connection import parse_connection
from prent.transports.factory import default_transport_factory
from prent.transports.transmission import Transmission

if TYPE_CHECKING:
    from PIL import Image

__all__ = ["PRINTER_RECOVERY", "BrotherQLRasterDriver", "job_settings"]

PRINTER_RECOVERY = True
"""The ``printer recovery`` flag (``80h``) of ``ESC i z`` in every job: on, as the official
drivers send it [B] and as the BR-HW01 prints used. A provisional choice (P23-REC); BR-C11
stays open until BR-HW03."""


def _cutter(options: PrintOptions) -> CutterSettings:
    """The cutter commands for the options' cut mode."""
    if options.cut is CutMode.NONE:
        return NO_CUT
    if options.cut is CutMode.EACH_LABEL:
        return CUT_EACH_LABEL
    if options.cut is CutMode.INTERVAL:
        return CutterSettings(auto_cut=True, cut_every=options.cut_interval, cut_at_end=True)
    return CutterSettings(auto_cut=False, cut_at_end=True)  # END_OF_JOB


def job_settings(options: PrintOptions) -> RasterJobSettings:
    """The raster job settings that the driver encodes *options* with.

    Raises:
        InvalidPrintOptionsError: if *options* is not :class:`PrintOptions`, or a value has no
            raster encoding (for example a cut interval above 255).
    """
    if not isinstance(options, PrintOptions):
        raise InvalidPrintOptionsError(f"options must be PrintOptions, got {options!r}")
    return RasterJobSettings(
        cutter=_cutter(options),
        printer_recovery=PRINTER_RECOVERY,
        margin_dots=options.feed_margin_dots,
        compression=options.compression,
        priority=options.priority,
    )


class BrotherQLRasterDriver:
    """The Brother QL raster driver, registered as ``brother_ql_raster`` (decision 31).

    Args:
        transport_factory: creates the transport for each hardware operation;
            :func:`~prent.transports.default_transport_factory` (TCP, USB, Linux device file)
            by default. Tests pass a :class:`~prent.transports.mock.MockTransportFactory`.
        timeouts: the transport timeouts; :class:`~prent.transports.TransportTimeouts`
            defaults (5 s connect, 10 s write, 5 s read; provisional, decision 37) if omitted.

    The driver holds no per-job or per-connection state, so one object can serve several
    printers from several threads at once (TC-CN-10).

    Raises:
        ConfigurationError: if *timeouts* is not ``TransportTimeouts``, or *transport_factory*
            is not callable.
    """

    identifier: str = DRIVER_IDENTIFIER
    contract_version: int = DRIVER_CONTRACT_VERSION

    def __init__(
        self,
        transport_factory: TransportFactory | None = None,
        timeouts: TransportTimeouts | None = None,
    ) -> None:
        if transport_factory is not None and not callable(transport_factory):
            raise ConfigurationError(
                f"transport_factory must be a TransportFactory, got {transport_factory!r}"
            )
        if timeouts is not None and not isinstance(timeouts, TransportTimeouts):
            raise ConfigurationError(f"timeouts must be TransportTimeouts, got {timeouts!r}")
        self._factory: TransportFactory = transport_factory or default_transport_factory
        self._timeouts = timeouts or TransportTimeouts()

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"

    # -- No hardware access -----------------------------------------------------------------

    def models(self) -> tuple[ModelProfile, ...]:
        """The 12 catalogued models, in inventory order (TC-ID-06)."""
        return tuple(model.profile for model in catalog.list_models())

    def media(self) -> tuple[Media, ...]:
        """The 25 implemented media, in inventory order (TC-ID-06). Which of them a model can
        use is decided by :meth:`resolve`."""
        return catalog.list_media()

    def resolve(self, model: str, media: str) -> PrintTarget:
        """Validate a model and media combination and return its target (TC-MD-06).

        Raises:
            UnknownModelError, UnsupportedModelError: for a model that is not known, or known
                but not implemented (TC-ID-05, TC-ID-07).
            UnknownMediaError: for a media identifier that is not known (TC-ID-05).
            IncompatibleMediaError: for a known media the model cannot use, with ``support``
                ``UNSUPPORTED`` (excluded by the reference) or ``UNKNOWN`` (TC-ID-08).
            ConfigurationError: if an identifier is not a string.
        """
        return _target(catalog.resolve(model, media))

    def prepare(self, target: PrintTarget, image: object, options: PrintOptions) -> PreparedJob:
        """Prepare and encode *image* (one Pillow image or a sequence of them) for *target*.

        Every label is validated and prepared, and the whole job encoded, before anything is
        returned: an invalid label, option or combination rejects the whole job, and nothing
        can be transmitted. Deterministic (TC-IM-06).

        Raises:
            ImageValidationError: for an image that cannot be printed as supplied, an empty
                label sequence, or a value that is not a Pillow image (TC-IM-03).
            InvalidPrintOptionsError: for options the model cannot carry out as given, for
                example a feed margin outside the documented range.
            UnsupportedCapabilityError: for options that need a capability the model does not
                have or that is not established (TC-PJ-03, TC-PJ-08).
            ConfigurationError: if Pillow is not installed, or *target* is not a target of
                this driver.
        """
        combination = _combination(target)
        settings = job_settings(options)
        labels = _labels(image)
        prepared: list[PreparedImage] = []
        for index, label in enumerate(labels):
            try:
                # prepare_image checks that the label is a supported Pillow image.
                pixels = cast("Image.Image", label)
                prepared.append(prepare_image(pixels, combination, threshold=options.threshold))
            except ImageValidationError as exc:
                if len(labels) > 1:
                    exc.add_note(f"label {index} of {len(labels)}")
                raise
        payload = encode_prepared_images(prepared, settings, copies=options.copies)
        previews = tuple(item.to_image() for item in prepared)
        return PreparedJob(
            target=target,
            options=options,
            geometry=JobGeometry(
                width_dots=combination.printable_area.width_dots,
                length_dots=max(item.length_dots for item in prepared),
            ),
            image=previews if isinstance(image, list | tuple) else previews[0],
            payload=payload,
        )

    # -- Hardware access --------------------------------------------------------------------

    def submit(self, job: PreparedJob, connection: str) -> PrintResult:
        """Transmit *job*'s payload once over *connection* and report the outcome.

        Returns:
            ``SENT`` with ``COMPLETED`` when every byte was transmitted (no status is read in
            this release, so never ``PRINTED``); ``UNKNOWN`` with ``INTERRUPTED`` or
            ``COMPLETED`` when a transport failure happened once transmission may have begun.

        Raises:
            PreparedJobError: if *job* was not prepared by this driver (``NOT_STARTED``).
            ConfigurationError: for an invalid connection identifier, or a transport that
                cannot be used here (``NOT_STARTED``).
            TransportError: with ``submission=NOT_STARTED`` when nothing was transmitted, for
                example when the connection could not be opened.
        """
        job_object: object = job  # Printer checks the type; a direct caller may not have
        if not isinstance(job_object, PreparedJob) or job.target.driver != self.identifier:
            raise PreparedJobError(f"the {self.identifier} driver cannot submit {job!r}")
        address = parse_connection(connection)
        transport = self._factory(address, self._timeouts)
        transmission = Transmission(transport, job.payload)
        try:
            with transport:
                transmission.send()
        except TransportError as exc:
            error = transmission.classify(exc)
            if error.submission.may_have_reached_printer:
                return PrintResult(PrintOutcome.UNKNOWN, error.submission, error)
            if error is exc:
                raise
            raise error from exc
        return PrintResult(PrintOutcome.SENT, SubmissionState.COMPLETED)

    def test_connection(self, target: PrintTarget, connection: str) -> None:
        """Open and close a connection to the printer, transmitting nothing (TC-CN-11).

        Raises:
            ConfigurationError: for an invalid connection identifier, or a transport that
                cannot be used here.
            TransportError: with ``submission=NOT_STARTED`` if the printer cannot be reached.
        """
        _combination(target)
        transport = self._factory(parse_connection(connection), self._timeouts)
        with transport:
            pass

    def query_status(self, target: PrintTarget, connection: str) -> PrinterStatus:
        """Not implemented in this release: status packets are not decoded.

        Raises:
            UnsupportedCapabilityError: always, with ``support`` ``UNSUPPORTED``, before any
                communication.
        """
        _combination(target)
        raise UnsupportedCapabilityError(
            "status reporting",
            Support.UNSUPPORTED,
            f"the {self.identifier} driver does not read or decode printer status in this "
            "release, over any transport; print results are 'sent', never 'printed'",
        )


def _target(combination: ResolvedCombination) -> PrintTarget:
    return PrintTarget(
        driver=DRIVER_IDENTIFIER,
        model=combination.model.profile,
        media=combination.media,
        printable_area=combination.printable_area,
    )


def _combination(target: object) -> ResolvedCombination:
    """The catalogued combination of *target*, which must be a target this driver resolved."""
    if not isinstance(target, PrintTarget) or target.driver != DRIVER_IDENTIFIER:
        raise ConfigurationError(f"{target!r} is not a {DRIVER_IDENTIFIER} print target")
    combination = catalog.resolve(target.model.identifier, target.media.identifier)
    if _target(combination) != target:
        raise ConfigurationError(
            f"{target!r} does not match the catalogued {DRIVER_IDENTIFIER} target for model "
            f"{target.model.identifier!r} and media {target.media.identifier!r}"
        )
    return combination


def _labels(image: object) -> tuple[object, ...]:
    """The labels of a job: one image, or a non-empty list or tuple of images. The images
    themselves are checked by preparation."""
    if isinstance(image, list | tuple):
        if not image:
            raise ImageValidationError("a job needs at least one label image")
        return tuple(image)
    return (image,)
