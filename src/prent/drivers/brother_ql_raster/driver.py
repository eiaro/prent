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
                              :class:`~prent.transports.Transmission`; over USB framed by a
                              status request before it and the status evidence during and
                              after it
``test_connection(...)``      opens and closes a transport; sends nothing
``query_status(...)``         ``ESC i S`` and its 32-byte reply, over USB only
``status_capabilities(...)``  effective status support per model and connection (TC-ST-08)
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
(TC-CN-09). A failure once transmission may have begun is ``UNKNOWN`` with the submission state
reached; a failure before any byte was transmitted is raised (architecture decision 20).

**Status (issue #43, decision 58).** Status is read only over USB, where the references
document the 32-byte status packet on the bulk IN endpoint, and only when the opened interface
can be read. Over TCP no status channel is documented (BR-HW08) and the Linux device file is
write-only (D4-DEV): jobs there are ``SENT`` and ``query_status`` is rejected (D4-SENT). Over
USB a job is handled in three steps on one connection:

1. *Before the job*: ``ESC i S`` is sent and packets are read until its reply, within the
   ``read`` timeout. Packets queued before the reply are earlier activity and are discarded. A
   printer with an error may answer with an "error occurred" packet instead of a reply (a
   QL-700 with its cover open, issue #46): when no reply arrives, the last such packet received
   is taken as the printer's answer. A reply always takes precedence, so an error report queued
   from earlier activity cannot outweigh a reply showing the error cleared. An answer with an
   error, or one showing the printer printing, raises
   :class:`~prent.core.exceptions.PrinterError` with ``NOT_STARTED``: nothing of the job is
   sent. Without any answer, the job is sent without status, and is ``SENT``.
2. *The job*: the payload, unchanged, written once. When the transport can poll
   (:class:`~prent.transports.PollableTransport`, decision 59; the USB transport can), it is
   written in consecutive parts of at most 16 KiB, and the status packets that arrived
   meanwhile are read between the parts, each read waiting at most 10 ms (issue #47). They are
   part of the job's evidence, in the order received. A printer error among them ends the
   transmission: the rest of the job is not sent, and the job is ``FAILED`` with
   ``INTERRUPTED``. What the printer then holds, and what it needs to recover, is not
   established (see :meth:`BrotherQLRasterDriver._monitored_job`). A broken status channel
   ends only the reading: the job is sent completely and is ``UNKNOWN``.
3. *After the job*: packets are read until they settle the job's evidence
   (:class:`~prent.drivers.brother_ql_raster.status.JobEvidence`) or ``completion_timeout``
   expires. A printer error is ``FAILED`` (pages may have printed); completion evidence is
   ``PRINTED`` only for a model whose evidence rule is verified on hardware (D4-PRT; the
   QL-700, issue #49), and ``SENT`` for every other model; silence or incomplete evidence until
   the deadline is ``SENT``; a broken status channel (connection lost, malformed or truncated
   packets) is ``UNKNOWN``.

**Status during transmission (issue #47).** A QL-700 prints while it receives (USB
sequential printing, status-and-transports.md §3.4), so the first pages of a multi-page job
report completion while later pages are still being sent. Before #47 nothing was read until the
whole payload was written, and a physical three-page QL-700 job received only one of three
"printing completed" packets. Reading between parts consumes such packets as they are produced.
On a QL-700 a four-page interval-cut job read this way received all four (issue #49); why
packets were lost before #47 is not established.

**Latency.** The wait after the job ends as soon as the evidence is settled: at the phase change
that completes the last page, or at the first error, whether or not the model's completion is
verified. Verification decides only between ``PRINTED`` and ``SENT``. With no settling evidence
(a silent printer, or completion missing for some page), a USB print returns about
``completion_timeout`` after the job was transmitted, plus at most one ``read`` timeout: about
35 s with the defaults (30 s and 5 s). A printer that does not reply to the status request
costs at most one ``read`` timeout (5 s) before the job, and then no wait after it. A printer
that answers with an error report (a QL-700 with its cover open) also costs about one ``read``
timeout, even though the report itself arrives at once (about 2.7 ms on the QL-700): the
driver keeps reading in case a reply follows and supersedes a stale report. No shorter window
is used because no evidence establishes how soon such a reply would arrive (issue #46). Reading
between parts adds at most 10 ms per 16 KiB part while the printer is silent, plus the reads of
the packets that arrive. The status
request is not job data: a job write confirmed to have transferred nothing still raises
``NOT_STARTED`` (``call_transferred_nothing``, decision 35).

Pillow (``prent[image]``) is needed to prepare jobs and is imported only then; PyUSB
(``prent[usb]``) only when a ``usb://`` transport is created. Nothing here is verified on
hardware except as recorded in ``docs/reference/hardware-verification.md``.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from prent.core.capabilities import ModelProfile
from prent.core.driver import DRIVER_CONTRACT_VERSION, JobGeometry, PreparedJob, PrintTarget
from prent.core.exceptions import (
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    PrentError,
    PreparedJobError,
    PrinterError,
    ProtocolError,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
)
from prent.core.jobs import CutMode, PrintOptions, PrintResult
from prent.core.media import Media
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.status import PrinterCondition, PrinterStatus, StatusCapabilities
from prent.core.support import Support
from prent.drivers.brother_ql_raster import catalog, commands
from prent.drivers.brother_ql_raster.catalog import DRIVER_IDENTIFIER, ResolvedCombination
from prent.drivers.brother_ql_raster.job import (
    CUT_EACH_LABEL,
    NO_CUT,
    CutterSettings,
    RasterJobSettings,
    encode_prepared_images,
)
from prent.drivers.brother_ql_raster.models import BrotherModel
from prent.drivers.brother_ql_raster.preparation import PreparedImage, prepare_image
from prent.drivers.brother_ql_raster.status import (
    PACKET_SIZE,
    JobEvidence,
    PacketReader,
    Phase,
    StatusPacket,
    StatusType,
    completion_support,
    count_pages,
    job_result,
    printer_conditions,
    printer_status,
)
from prent.transports.base import Transport, TransportFactory, TransportTimeouts
from prent.transports.connection import ConnectionAddress, TcpAddress, UsbAddress, parse_connection
from prent.transports.factory import default_transport_factory
from prent.transports.transmission import Transmission

if TYPE_CHECKING:
    from PIL import Image

__all__ = [
    "DEFAULT_COMPLETION_TIMEOUT",
    "PRINTER_RECOVERY",
    "BrotherQLRasterDriver",
    "job_settings",
]

DEFAULT_COMPLETION_TIMEOUT = 30.0
"""Default for ``completion_timeout``, in seconds: how long the driver waits after a USB job for
status that settles its outcome. Chosen to cover a long label and a cooling pause; not a
printer specification and not verified on hardware (like the transport defaults, decision
37)."""

_PART_BYTES = 16384
"""The most payload bytes sent between two status reads over a transport that can poll
(decision 59, issue #47). Equal to the USB transport's largest transfer, so a part is at most
one bulk transfer when the printer accepts it whole. A choice of this driver, not a printer
specification; not verified on hardware."""

_POLL_TIMEOUT = 0.01
"""How long one status read between parts waits for a packet, in seconds. Short, so that a
silent printer delays the job by little; provisional, not verified on hardware."""

_POLL_READS = 8
"""The most status reads between two parts, so that a stream of packets cannot hold the job
back. Packets left over are read at the next part, or after the job."""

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
            The ``read`` timeout also bounds the wait for the reply to a status request.
        completion_timeout: the longest wait, in seconds, after a USB job for status that
            settles its outcome (:data:`DEFAULT_COMPLETION_TIMEOUT`). Checked before each read,
            so the wait can exceed it by at most one ``read`` timeout. When it expires without
            a printer error the job is ``SENT``. It is reached only when no completion
            sequence or error arrives: either ends the wait at once.

    The driver holds no per-job or per-connection state, so one object can serve several
    printers from several threads at once (TC-CN-10).

    Raises:
        ConfigurationError: if *timeouts* is not ``TransportTimeouts``, *transport_factory*
            is not callable, or *completion_timeout* is not a finite, positive number.
    """

    identifier: str = DRIVER_IDENTIFIER
    contract_version: int = DRIVER_CONTRACT_VERSION

    def __init__(
        self,
        transport_factory: TransportFactory | None = None,
        timeouts: TransportTimeouts | None = None,
        completion_timeout: float = DEFAULT_COMPLETION_TIMEOUT,
    ) -> None:
        if transport_factory is not None and not callable(transport_factory):
            raise ConfigurationError(
                f"transport_factory must be a TransportFactory, got {transport_factory!r}"
            )
        if timeouts is not None and not isinstance(timeouts, TransportTimeouts):
            raise ConfigurationError(f"timeouts must be TransportTimeouts, got {timeouts!r}")
        limit: object = completion_timeout
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int | float)
            or not math.isfinite(limit)
            or limit <= 0
        ):
            raise ConfigurationError(
                "completion_timeout must be a finite, positive number of seconds, got "
                f"{completion_timeout!r}"
            )
        self._factory: TransportFactory = transport_factory or default_transport_factory
        self._timeouts = timeouts or TransportTimeouts()
        self._completion_timeout = float(completion_timeout)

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

        Over USB the job is framed by a status request before it and the status evidence after
        it (see the module documentation); elsewhere only the payload is written.

        Returns:
            ``SENT`` with ``COMPLETED`` when every byte was transmitted and no printer error
            was reported; ``PRINTED`` only on completion evidence for a model whose evidence
            rule is verified (the QL-700, D4-PRT); ``FAILED`` with ``COMPLETED`` and a
            :class:`~prent.core.exceptions.PrinterError` when the printer reported an error
            after receiving the job, or with ``INTERRUPTED`` when it reported one while the job
            was being sent (the rest is then not sent); ``UNKNOWN`` with ``INTERRUPTED`` or
            ``COMPLETED`` when a
            transport failure happened once transmission may have begun, or the status channel
            failed after it.

        Raises:
            PreparedJobError: if *job* was not prepared by this driver (``NOT_STARTED``).
            ConfigurationError: for an invalid connection identifier, or a transport that
                cannot be used here (``NOT_STARTED``).
            TransportError: with ``submission=NOT_STARTED`` when nothing was transmitted, for
                example when the connection could not be opened.
            PrinterError: with ``submission=NOT_STARTED`` when the printer reported an error,
                or that it was printing, before the job was sent.
            ProtocolError: with ``submission=NOT_STARTED`` when the reply to the status request
                before the job was malformed or incomplete.
        """
        job_object: object = job  # Printer checks the type; a direct caller may not have
        if not isinstance(job_object, PreparedJob) or job.target.driver != self.identifier:
            raise PreparedJobError(f"the {self.identifier} driver cannot submit {job!r}")
        model = _combination(job.target).model
        address = parse_connection(connection)
        monitored = _status_capabilities(model, address).job_errors is Support.SUPPORTED
        pages = count_pages(job.payload) if monitored else None
        transport = self._factory(address, self._timeouts)
        transmission = Transmission(transport, job.payload)
        result: PrintResult | None = None
        try:
            with transport:
                started = None
                if pages is not None and transport.capabilities.reading is Support.SUPPORTED:
                    started = self._before_job(transport, model, pages)
                if started is None:
                    transmission.send()
                    result = PrintResult(PrintOutcome.SENT, SubmissionState.COMPLETED)
                else:
                    result = self._monitored_job(transmission, *started)
        except TransportError as exc:
            if result is not None and result.outcome is not PrintOutcome.SENT:
                # Closing failed after the outcome was established from the printer's status.
                if result.error is not None:
                    result.error.add_note(f"closing the connection also failed: {exc}")
                return result
            error = transmission.classify(exc)
            if error.submission.may_have_reached_printer:
                return PrintResult(PrintOutcome.UNKNOWN, error.submission, error)
            if error is exc:
                raise
            raise error from exc
        return result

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
        """Send ``ESC i S`` over *connection* and decode the printer's reply (TC-ST-10).

        Over USB only (:meth:`status_capabilities`). Packets queued before the reply are
        discarded. When the printer answers with an "error occurred" packet and sends no reply
        within the ``read`` timeout, that packet is decoded instead (issue #46). A status that
        reports errors is returned, not raised; its ``raw`` is the packet decoded.

        Raises:
            UnsupportedCapabilityError: over TCP (``UNKNOWN``: no documented status channel) or
                a Linux device file (``UNSUPPORTED``), before any connection; or when the opened
                USB interface cannot be read.
            TransportTimeoutError: with ``submission=NOT_STARTED`` if neither a reply nor an
                error report arrived within the ``read`` timeout.
            TransportError: with ``submission=NOT_STARTED`` if communication failed. A status
                request cannot print, so it never makes a job's outcome uncertain.
            ProtocolError: with ``submission=NOT_STARTED`` if the reply is malformed or
                incomplete.
            ConfigurationError: for an invalid connection identifier or target.
        """
        combination = _combination(target)
        address = parse_connection(connection)
        effective = _status_capabilities(combination.model, address)
        if effective.query is not Support.SUPPORTED:
            raise UnsupportedCapabilityError(
                "status reporting",
                effective.query,
                f"printer status cannot be read over {address.identifier!r}: "
                f"{effective.description}",
            )
        transport = self._factory(address, self._timeouts)
        try:
            with transport:
                reading = transport.capabilities.reading
                if reading is not Support.SUPPORTED:
                    raise UnsupportedCapabilityError(
                        "status reporting",
                        reading,
                        f"the printer interface opened for {address.identifier!r} cannot be "
                        "read, so its status is not available",
                    )
                exchange = self._exchange(transport)
        except TransportError as exc:
            raise _not_started(exc) from exc
        if exchange is None:
            raise TransportTimeoutError(
                "the printer did not reply to the status request within the read timeout "
                f"({self._timeouts.read:g} s)",
                submission=SubmissionState.NOT_STARTED,
            )
        return printer_status(exchange.reply, combination.model)

    def status_capabilities(self, target: PrintTarget, connection: str) -> StatusCapabilities:
        """The effective status support for *target* over *connection* (TC-ST-08).

        Decided from the connection's scheme, the model and this driver; opens no connection.
        ``usb://``: status query and job errors ``SUPPORTED``, completion
        :func:`~prent.drivers.brother_ql_raster.status.completion_support` (``SUPPORTED`` for
        the QL-700, ``UNKNOWN`` for every other model). ``tcp://``: all ``UNKNOWN`` (no
        documented status channel, BR-HW08). ``file://``: all ``UNSUPPORTED`` (write-only, D4-DEV).

        Raises:
            ConfigurationError: for an invalid connection identifier or target.
        """
        combination = _combination(target)
        return _status_capabilities(combination.model, parse_connection(connection))

    # -- Status communication (USB) ---------------------------------------------------------

    def _exchange(self, transport: Transport) -> _Exchange | None:
        """Send ``ESC i S`` and read until its reply; ``None`` if nothing arrived in time.

        Everything before the reply is discarded as earlier activity. Packets and bytes
        received after the reply, in the same read, are kept for the job. Errors are
        ``NOT_STARTED`` with respect to any job: the request cannot print.

        A printer with an error may answer with an "error occurred" packet and no reply (issue
        #46). Such packets are kept while reading continues; only when no reply arrives before
        the reading ends (a read timeout or the deadline) is the last of them the answer, with
        nothing kept for the job. Reading on instead of stopping at the error report lets a
        reply that follows a stale error report take precedence. An answer that is an error
        report always has an error condition (at least ``unspecified_error``), so a job never
        follows it.
        """
        request = Transmission(transport, commands.status_information_request())
        reader = PacketReader()
        error_report: StatusPacket | None = None
        try:
            request.send()
            deadline = time.monotonic() + self._timeouts.read
            while time.monotonic() < deadline:
                try:
                    data = request.read(PACKET_SIZE)
                except TransportTimeoutError:
                    break
                packets = reader.feed(data)
                for index, packet in enumerate(packets):
                    if packet.status_type == StatusType.REPLY:
                        return _Exchange(packet, tuple(packets[index + 1 :]), reader)
                    if packet.status_type == StatusType.ERROR_OCCURRED:
                        error_report = packet
        except TransportError as exc:
            raise _not_started(exc) from exc
        if reader.pending:
            raise ProtocolError(
                f"the reply to the status request was incomplete ({reader.pending} of "
                f"{PACKET_SIZE} bytes)",
                submission=SubmissionState.NOT_STARTED,
            )
        if error_report is not None:
            return _Exchange(error_report, (), reader)
        return None

    def _before_job(
        self, transport: Transport, model: BrotherModel, pages: int
    ) -> tuple[JobEvidence, _Exchange] | None:
        """Check the printer before the job; return the evidence collector for after it.

        ``None`` if the printer did not answer: the job is then sent without status.
        """
        exchange = self._exchange(transport)
        if exchange is None:
            return None
        reply = exchange.reply
        conditions = printer_conditions(reply, model)
        if not conditions and reply.phase == Phase.PRINTING:
            conditions = (_BUSY,)
        if conditions:
            listed = "; ".join(condition.description for condition in conditions)
            raise PrinterError(
                f"the printer reported a problem before the job was sent, so nothing was sent: "
                f"{listed}",
                submission=SubmissionState.NOT_STARTED,
                conditions=conditions,
            )
        return JobEvidence(model, pages), exchange

    def _monitored_job(
        self, transmission: Transmission, evidence: JobEvidence, exchange: _Exchange
    ) -> PrintResult:
        """Send the job and collect its status evidence, during and after transmission.

        When the transport can poll (decision 59), the payload is sent in parts of at most
        :data:`_PART_BYTES`, and the status packets that arrived meanwhile are read between
        them (:meth:`_read_during_job`), so the printer's messages are consumed in order while
        it prints the first pages of a job it is still receiving (issue #47). Otherwise the
        payload is sent whole, as before. The payload is sent once either way: parts are
        consecutive and never repeated.

        A printer error reported before the last part ends the transmission: the rest is not
        sent, and the job is ``FAILED`` with ``INTERRUPTED``. Stopping does not assume what the
        printer did with the data it had received. The references' error flow charts show the
        printer discarding received data and the host resending from a page (V6 §6.2-6.3), for
        the examples they give (cutter jam, end of tape); that is not established for every
        error, for every model or on hardware. Sending the rest after a reported error has no
        documented meaning, so nothing more is sent. Whether the printer keeps part of the
        job, resumes once the error is cleared, or needs operator recovery is unknown; the next
        job starts with the invalidate run and ``ESC @`` and its status request reports a
        remaining error. A failure of the status channel during
        transmission ends the reading, not the transmission: the job is sent completely and is
        ``UNKNOWN`` with ``COMPLETED``, as for the same failure after it.
        """
        for packet in exchange.following:
            evidence.observe(packet)
        reader = exchange.reader
        if not transmission.can_poll:
            transmission.send()
            return self._after_job(transmission, evidence, reader)
        failure: PrentError | None = None  # the status channel failed during transmission
        while True:
            try:
                transmission.send(min(_PART_BYTES, transmission.remaining_bytes))
            except TransportError as exc:
                if failure is not None:
                    exc.add_note(f"reading the printer's status had failed before: {failure}")
                raise
            if not transmission.remaining_bytes:
                break
            if failure is None and not evidence.finished:
                failure = self._read_during_job(transmission, reader, evidence)
            if evidence.errors:
                # Part of the job was sent and the rest is not: INTERRUPTED.
                return job_result(evidence, submission=transmission.state)
        if failure is not None:
            return PrintResult(
                PrintOutcome.UNKNOWN, SubmissionState.COMPLETED, _status_lost(failure)
            )
        return self._after_job(transmission, evidence, reader)

    def _read_during_job(
        self, transmission: Transmission, reader: PacketReader, evidence: JobEvidence
    ) -> PrentError | None:
        """Read the status packets that arrived while the job was being sent, in order, until
        a poll finds nothing, the evidence is settled, or :data:`_POLL_READS` reads were made.

        Each poll waits at most :data:`_POLL_TIMEOUT`, so a silent printer delays the job by
        that much per part. Returns the error if the status channel failed (the reader is then
        not used again), otherwise ``None``.
        """
        for _ in range(_POLL_READS):
            try:
                data = transmission.poll(PACKET_SIZE, _POLL_TIMEOUT)
                if not data:
                    return None
                packets = reader.feed(data)
            except (TransportError, ProtocolError) as exc:
                return exc
            for packet in packets:
                evidence.observe(packet)
            if evidence.finished:
                return None
        return None

    def _after_job(
        self, transmission: Transmission, evidence: JobEvidence, reader: PacketReader
    ) -> PrintResult:
        """Read status after a completely transmitted job until its evidence is settled or
        ``completion_timeout`` expires; never writes.

        The loop ends at once when the evidence is settled (completion, error or
        inconsistency), whatever :func:`completion_support` says: verification only decides the
        result, not the wait. *evidence* may already hold packets read during transmission.
        """
        completed = SubmissionState.COMPLETED
        deadline = time.monotonic() + self._completion_timeout
        while not evidence.finished and time.monotonic() < deadline:
            try:
                data = transmission.read(PACKET_SIZE)
            except TransportTimeoutError:
                continue  # silence: the printer may be printing or cooling
            except TransportError as exc:
                return PrintResult(PrintOutcome.UNKNOWN, completed, exc)
            try:
                packets = reader.feed(data)
            except ProtocolError as exc:
                error = ProtocolError(f"{exc}; the job's outcome is unknown", submission=completed)
                error.__cause__ = exc
                return PrintResult(PrintOutcome.UNKNOWN, completed, error)
            for packet in packets:
                evidence.observe(packet)
        if not evidence.finished and reader.pending:
            return PrintResult(
                PrintOutcome.UNKNOWN,
                completed,
                ProtocolError(
                    f"a status packet from the printer was incomplete ({reader.pending} of "
                    f"{PACKET_SIZE} bytes) when the wait ended; the job's outcome is unknown",
                    submission=completed,
                ),
            )
        return job_result(evidence)


@dataclass(frozen=True, slots=True)
class _Exchange:
    """A status request's answer (its reply, or an error report sent instead), the packets
    that followed a reply in the same read, and the reader holding any incomplete packet after
    them."""

    reply: StatusPacket
    following: tuple[StatusPacket, ...]
    reader: PacketReader


_BUSY = PrinterCondition("printer_busy", "The printer is printing.")

_DESCRIPTIONS = {
    UsbAddress: "Status is read over USB when the printer's USB interface can be read: printer "
    "errors before a job are raised and nothing is sent, and errors reported after it make the "
    "job 'failed'.",
    TcpAddress: "No status channel is documented for raw network printing: a transmitted job "
    "is 'sent', and the printer's status cannot be read.",
}
_NO_COMPLETION = (
    " Completion is not yet confirmed for this model, so a job without a reported error is "
    "'sent', not 'printed'."
)
_COMPLETION = (
    " Completion is confirmed on hardware for this model: a job is 'printed' when the printer "
    "reports every page completed without an error, and 'sent' when that evidence is "
    "incomplete."
)
_DEVICE_FILE = (
    "The Linux device file is used write-only: a transmitted job is 'sent', and the printer's "
    "status cannot be read."
)


def _channel(address: ConnectionAddress) -> Support:
    """Whether the connection carries Brother status: documented over USB (status-and-transports
    §3.2), undocumented over TCP (§4, BR-HW08), not read through a device file (§5, D4-DEV)."""
    if isinstance(address, UsbAddress):
        return Support.SUPPORTED
    if isinstance(address, TcpAddress):
        return Support.UNKNOWN
    return Support.UNSUPPORTED


def _status_capabilities(model: BrotherModel, address: ConnectionAddress) -> StatusCapabilities:
    channel = _channel(address)
    model_support = model.capabilities.status_reporting
    if channel is Support.SUPPORTED and model_support is not Support.SUPPORTED:
        channel = model_support
    description = _DESCRIPTIONS.get(type(address), _DEVICE_FILE)
    completion = channel
    if channel is Support.SUPPORTED:
        completion = completion_support(model)
        description += _COMPLETION if completion is Support.SUPPORTED else _NO_COMPLETION
    return StatusCapabilities(
        query=channel, job_errors=channel, completion=completion, description=description
    )


def _status_lost(failure: PrentError) -> PrentError:
    """The error of a completely transmitted job whose status channel failed while it was
    being sent: *failure* (a transport or protocol error) re-labelled ``COMPLETED``."""
    kind: type[TransportError] | type[ProtocolError] = ProtocolError
    if isinstance(failure, TransportError):
        transport_kind: type[TransportError]
        for transport_kind in (
            TransportTimeoutError,
            TransportConnectionError,
            TransportContractError,
        ):
            if isinstance(failure, transport_kind):
                break
        else:
            transport_kind = TransportError
        kind = transport_kind
    error = kind(
        f"reading the printer's status failed while the job was being sent: {failure}; every "
        "byte of the job was sent, but its outcome is unknown",
        submission=SubmissionState.COMPLETED,
    )
    error.__cause__ = failure
    error.__suppress_context__ = True
    return error


def _not_started(error: TransportError) -> TransportError:
    """*error* with ``submission=NOT_STARTED``, for a failure while only a status request had
    been sent on the connection: the request cannot print, so no job data was transmitted."""
    if error.submission is SubmissionState.NOT_STARTED:
        return error
    kind: type[TransportError]
    for kind in (TransportTimeoutError, TransportConnectionError, TransportContractError):
        if isinstance(error, kind):
            break
    else:
        kind = TransportError
    replaced = kind(f"{error} (no job data was sent)", submission=SubmissionState.NOT_STARTED)
    replaced.__cause__ = error
    replaced.__suppress_context__ = True
    return replaced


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
