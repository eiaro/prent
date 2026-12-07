"""Brother QL status read during job transmission over USB (issue #47, decision 59).

A physical three-page QL-700 job (BR-HW05-INTERVAL, issue #25) produced all its labels, but only
one of its three "printing completed" packets was received, and the first packet read after
transmission was a phase change to receiving. The driver read nothing until the whole payload
was written. It now writes the payload in parts and reads the packets that arrived between
them. These tests script, on a :class:`~prent.transports.mock.MockTransport`, *where* packets
arrive relative to the job's writes: a scripted read timeout (``SILENCE``) ends the reading
between two parts, so each group of packets below is read before a given part is written.

This is simulated verification of the driver's handling. On hardware, a four-page QL-700
interval-cut job read this way received all four completions (the smoke test of 2026-12-07,
issue #49), and QL-700 completion over USB is now qualified (``PRINTED``). Why packets were lost
before #47 is not established (docs/reference/hardware-verification.md).

Requirements: TC-ST-02, TC-ST-04, TC-CN-08, TC-CN-09; D4-PRT; issue #49.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import pytest
from brother_ql_status_captures import QL700_CAPTURES
from PIL import Image

from prent import (
    CutMode,
    DriverRegistry,
    Printer,
    PrinterError,
    PrintOptions,
    PrintOutcome,
    PrintResult,
    ProtocolError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
)
from prent.core.driver import PreparedJob
from prent.drivers.brother_ql_raster import BrotherQLRasterDriver
from prent.drivers.brother_ql_raster import driver as driver_module
from prent.drivers.brother_ql_raster import status as status_module
from prent.transports import ConnectionAddress, Transport, TransportCapabilities, TransportTimeouts
from prent.transports.mock import MockFailure, MockTransport

DRIVER = "brother_ql_raster"
QL700_USB = "usb://0x04f9:0x2042"
REQUEST = b"\x1b\x69\x53"  # ESC i S
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
PART = 4096  # bytes per part in these tests, so that a test job has several parts
SHORT = 0.05  # seconds: a completion deadline that expires at once against a silent mock
INTERVAL_JOB = PrintOptions(copies=3, cut=CutMode.INTERVAL, cut_interval=2)  # BR-HW05-INTERVAL

PRINTING_COMPLETED, ERROR_OCCURRED, PHASE_CHANGE = 0x01, 0x02, 0x06
RECEIVING, PRINTING = 0x00, 0x01


def ql700_packet(*, status_type: int, phase: int = RECEIVING, error_2: int = 0) -> bytes:
    """A synthetic QL-700 status packet (identification ``4`` ``5``, 62 mm continuous) laid
    out as in status-and-transports.md §1; the packets of a printing job were not captured."""
    data = bytearray(32)
    data[0:6] = b"\x80\x20\x42\x34\x35\x30"
    data[9], data[10], data[11] = error_2, 62, 0x0A
    data[18], data[19] = status_type, phase
    return bytes(data)


# Captured on hardware (issue #46): the reply to ESC i S with 62 mm continuous loaded, the
# error report of a job sent for other media, and the error report with the cover open.
IDLE = QL700_CAPTURES["idle"]
WRONG_MEDIA = QL700_CAPTURES["media_mismatch"]
CAPTURED_COVER_OPEN = QL700_CAPTURES["cover_open"]

STARTED = ql700_packet(status_type=PHASE_CHANGE, phase=PRINTING)
COMPLETED_PAGE = ql700_packet(status_type=PRINTING_COMPLETED, phase=PRINTING)
RECEIVING_AGAIN = ql700_packet(status_type=PHASE_CHANGE, phase=RECEIVING)
COVER_OPEN = ql700_packet(status_type=ERROR_OCCURRED, error_2=0x10)
SILENCE = MockFailure(error=TransportTimeoutError, message="nothing within the wait")
PAGE_BOUNDARY = [COMPLETED_PAGE, RECEIVING_AGAIN, STARTED]  # one page ends, the next begins


class OneTransport:
    """A transport factory that serves one transport, set after the job is prepared, and fails
    the test on a second connection (nothing is retried or reconnected, TC-CN-09)."""

    def __init__(self) -> None:
        self.transport: Transport | None = None
        self.requests = 0

    def __call__(self, address: ConnectionAddress, timeouts: TransportTimeouts) -> Transport:
        self.requests += 1
        assert self.requests == 1, "the driver opened a second connection"
        assert self.transport is not None
        return self.transport


class Job:
    """A QL-700 job prepared through the public API, and the scripted transport to print it."""

    def __init__(
        self,
        options: PrintOptions = INTERVAL_JOB,
        *,
        completion_timeout: float = SHORT,
        connection: str = QL700_USB,
    ) -> None:
        self.factory = OneTransport()
        registry = DriverRegistry()
        registry.register(
            BrotherQLRasterDriver(self.factory, completion_timeout=completion_timeout)
        )
        self.printer = Printer(
            driver=DRIVER, model="QL-700", media="62", connection=connection, registry=registry
        )
        area = self.printer.printable_area
        image = Image.new("1", (area.width_dots, 150), 1)
        image.putpixel((3, 3), 0)
        self.job: PreparedJob = self.printer.prepare(image, options)

    @property
    def payload(self) -> bytes:
        return self.job.payload

    @property
    def gaps(self) -> int:
        """How many times status is read between parts: once between two parts."""
        return math.ceil(len(self.payload) / PART) - 1

    def script(
        self,
        during: Sequence[Sequence[bytes | MockFailure]],
        after: Sequence[bytes | MockFailure] = (),
    ) -> list[bytes | MockFailure]:
        """The read script: the reply, then ``during[i]`` read after part *i* + 1, each ended
        by ``SILENCE``, silence for the other gaps, then ``after``, read after the job."""
        assert len(during) <= self.gaps, "the job has fewer parts than the test needs"
        steps: list[bytes | MockFailure] = [IDLE]
        for index in range(self.gaps):
            steps += [*(during[index] if index < len(during) else []), SILENCE]
        return steps + list(after)

    def print(self, transport: Transport) -> PrintResult:
        self.factory.transport = transport
        return self.printer.print(self.job)


@pytest.fixture(autouse=True)
def small_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(driver_module, "_PART_BYTES", PART)


@pytest.fixture
def verified() -> None:
    """QL-700 completion is verified over USB in production (issue #49); nothing is patched."""
    assert "QL-700" in status_module.COMPLETION_VERIFIED_MODELS


@pytest.fixture
def unverified(monkeypatch: pytest.MonkeyPatch) -> None:
    """Treats the QL-700 as a model whose completion is not verified (D4-PRT), with its
    packets: the rule for every other model."""
    monkeypatch.setattr(status_module, "COMPLETION_VERIFIED_MODELS", frozenset())


def job_parts(transport: MockTransport) -> list[bytes]:
    """The data offered by each job write: every write after the status request."""
    return transport.offered[1:]


# -- Packets during transmission ------------------------------------------------------------


def test_the_job_is_sent_once_in_parts_with_status_reads_between_them() -> None:
    job = Job()
    transport = MockTransport(reads=job.script([]))
    result = job.print(transport)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    parts = job_parts(transport)
    assert b"".join(parts) == job.payload  # unchanged, each byte offered once
    assert transport.written == REQUEST + job.payload
    assert all(len(part) <= PART for part in parts)
    assert len(parts) == job.gaps + 1 >= 3
    calls = [call for call in transport.calls if call in ("write", "poll")]
    assert calls == ["write"] + ["write", "poll"] * job.gaps + ["write"]


def test_completions_read_during_transmission_complete_a_multipage_job(verified: None) -> None:
    """The QL-700 prints while it receives: pages 1 and 2 report completion while page 3 is
    still being sent. Read in order, they complete the evidence, with page 3's after the job.
    The evidence is settled at once: a further packet after it stays unread."""
    job = Job(completion_timeout=3600)
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY],
            [COMPLETED_PAGE, RECEIVING_AGAIN, COVER_OPEN],
        )
    )
    result = job.print(transport)
    assert result == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    assert transport.unused_reads == 1  # COVER_OPEN, after the evidence was settled


def test_the_same_evidence_is_sent_while_completion_is_not_verified(unverified: None) -> None:
    """D4-PRT: for a model whose completion is not verified, complete evidence is SENT, and
    the wait still ends."""
    job = Job(completion_timeout=3600)
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY],
            [COMPLETED_PAGE, RECEIVING_AGAIN, COVER_OPEN],
        )
    )
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.unused_reads == 1


def test_every_page_completed_during_transmission(verified: None) -> None:
    """In simulation the last page may even complete before the last part is written; the
    packets still count in order. The final phase change after the job completes it."""
    job = Job()
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY, [COMPLETED_PAGE]], [RECEIVING_AGAIN]
        )
    )
    assert job.print(transport) == PrintResult(PrintOutcome.PRINTED, COMPLETED)


def test_a_packet_split_between_two_reads_is_assembled(verified: None) -> None:
    job = Job()
    first, second = COMPLETED_PAGE[:13], COMPLETED_PAGE[13:]
    transport = MockTransport(
        reads=job.script(
            [[STARTED, first], [second, RECEIVING_AGAIN, STARTED], PAGE_BOUNDARY],
            [COMPLETED_PAGE, RECEIVING_AGAIN],
        )
    )
    assert job.print(transport) == PrintResult(PrintOutcome.PRINTED, COMPLETED)


# -- Incomplete evidence is never PRINTED -------------------------------------------------------


def test_the_sequence_observed_on_the_ql700_stays_sent(verified: None) -> None:
    """BR-HW05-INTERVAL as received on hardware (issue #47): nothing during transmission, then
    a phase change to receiving, one completion and the return to receiving. One completion
    for three pages is incomplete evidence: SENT, even with completion verified."""
    job = Job()
    transport = MockTransport(
        reads=job.script([], [RECEIVING_AGAIN, COMPLETED_PAGE, RECEIVING_AGAIN])
    )
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_an_intermediate_return_to_receiving_does_not_complete_the_job(verified: None) -> None:
    """The printer returns to receiving between pages: the first page's completion and phase
    change during transmission complete one page of three, not the job."""
    job = Job()
    transport = MockTransport(reads=job.script([[STARTED], [COMPLETED_PAGE, RECEIVING_AGAIN]]))
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_returns_to_receiving_alone_never_complete_the_job(verified: None) -> None:
    job = Job()
    transport = MockTransport(
        reads=job.script([[RECEIVING_AGAIN], [RECEIVING_AGAIN]], [RECEIVING_AGAIN] * 3)
    )
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_more_completions_than_pages_during_transmission_are_inconsistent(
    verified: None,
) -> None:
    """Evidence that cannot be attributed reliably is SENT; reading stops once it is settled,
    and the transmission goes on."""
    job = Job()
    transport = MockTransport(reads=job.script([[COMPLETED_PAGE] * 4, [STARTED]]))
    result = job.print(transport)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == REQUEST + job.payload
    assert transport.calls.count("poll") == 4  # nothing read once the evidence was settled


# -- Printer errors during transmission -------------------------------------------------------


def test_an_error_during_transmission_stops_the_job() -> None:
    """A reported error ends the transmission: the rest is not sent, never resent, and the job
    is FAILED with INTERRUPTED submission. No buffer clearing by the printer is assumed
    (decision 59)."""
    job = Job()
    transport = MockTransport(reads=job.script([[STARTED, COVER_OPEN]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is INTERRUPTED
    assert isinstance(result.error, PrinterError)
    assert result.error.submission is INTERRUPTED
    assert [condition.code for condition in result.error.conditions] == ["cover_open"]
    assert "while the job was being sent" in str(result.error)
    assert "0 of 3 pages reported completed" in str(result.error)
    assert job_parts(transport) == [job.payload[:PART]]  # only the first part was sent
    assert transport.calls[-1] == "close"
    assert transport.calls[-2] == "poll"  # nothing written or read after the error


def test_an_error_after_pages_completed_during_transmission() -> None:
    job = Job()
    transport = MockTransport(reads=job.script([[STARTED], PAGE_BOUNDARY, [WRONG_MEDIA]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is INTERRUPTED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["replace_media"]
    assert "1 of 3 pages reported completed" in str(result.error)
    assert b"".join(job_parts(transport)) == job.payload[: 3 * PART]


def test_an_error_read_during_transmission_is_not_overwritten_by_later_packets() -> None:
    """The first error settles the evidence; packets after it in the same gap stay unread."""
    job = Job()
    transport = MockTransport(reads=job.script([[COVER_OPEN, *PAGE_BOUNDARY]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["cover_open"]


def test_an_error_after_the_last_part_is_failed_with_completed_submission() -> None:
    job = Job()
    transport = MockTransport(reads=job.script([[STARTED]], [COMPLETED_PAGE, COVER_OPEN]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is COMPLETED
    assert isinstance(result.error, PrinterError)
    assert result.error.submission is COMPLETED
    assert "after receiving the job" in str(result.error)
    assert transport.written == REQUEST + job.payload


def test_an_error_before_the_last_part_is_interrupted_whatever_was_sent() -> None:
    """Review of #47, submission accounting: an error read in the last gap still leaves the
    last part unsent, so the job is INTERRUPTED, never COMPLETED."""
    job = Job()
    transport = MockTransport(reads=job.script([[]] * (job.gaps - 1) + [[COVER_OPEN]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is INTERRUPTED
    assert isinstance(result.error, PrinterError)
    assert result.error.submission is INTERRUPTED
    assert result.may_have_printed
    sent = transport.written[len(REQUEST) :]
    assert sent == job.payload[: job.gaps * PART]  # every part but the last, each once
    assert 0 < len(sent) < len(job.payload)
    assert "check its status before printing again" in str(result.error)


def test_an_error_on_a_partly_accepted_part_counts_only_accepted_bytes() -> None:
    """Partial writes inside a part are continued until the part is accepted; the job is
    INTERRUPTED with exactly the accepted bytes sent."""
    job = Job()
    transport = MockTransport(writes=[10**9, 1000, 10**9], reads=job.script([[COVER_OPEN]]))
    result = job.print(transport)
    assert (result.outcome, result.submission) == (PrintOutcome.FAILED, INTERRUPTED)
    assert transport.written == REQUEST + job.payload[:PART]
    assert transport.offered[1:] == [job.payload[:PART], job.payload[1000:PART]]


def test_a_close_failure_keeps_a_failure_that_stopped_the_job() -> None:
    job = Job()
    transport = MockTransport(
        reads=job.script([[COVER_OPEN]]),
        close_failure=MockFailure(error=TransportConnectionError, message="close failed"),
    )
    result = job.print(transport)
    assert (result.outcome, result.submission) == (PrintOutcome.FAILED, INTERRUPTED)
    assert isinstance(result.error, PrinterError)
    assert any("closing the connection also failed" in note for note in result.error.__notes__)


@pytest.mark.parametrize("kind", ["printer error", "transport failure", "incomplete evidence"])
def test_printer_failure_transport_failure_and_incomplete_evidence_stay_distinct(
    kind: str, verified: None
) -> None:
    """A printer-reported error is FAILED with a PrinterError; a transport failure during
    transmission is UNKNOWN with a TransportError, never a PrinterError; missing completions
    are SENT without an error, never PRINTED or FAILED."""
    job = Job()
    if kind == "printer error":
        transport = MockTransport(reads=job.script([[STARTED, COVER_OPEN]]))
    elif kind == "transport failure":
        lost = MockFailure(error=TransportConnectionError, message="gone", ambiguous=True)
        transport = MockTransport(writes=[10**9, 10**9, lost], reads=job.script([[STARTED]]))
    else:
        transport = MockTransport(reads=job.script([[STARTED], PAGE_BOUNDARY]))
    result = job.print(transport)
    expected = {
        "printer error": (PrintOutcome.FAILED, INTERRUPTED, PrinterError),
        "transport failure": (PrintOutcome.UNKNOWN, INTERRUPTED, TransportConnectionError),
        "incomplete evidence": (PrintOutcome.SENT, COMPLETED, type(None)),
    }[kind]
    assert (result.outcome, result.submission, type(result.error)) == expected


# -- A broken status channel during transmission ----------------------------------------------


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (MockFailure(error=TransportConnectionError, message="pipe"), TransportConnectionError),
        (MockFailure(error=TransportError, message="overflow"), TransportError),
        (MockFailure(error=TransportContractError, message="impossible"), TransportContractError),
        (b"\x00" * 32, ProtocolError),
        (b"\x80\x20\x43" + bytes(29), ProtocolError),  # wrong header byte
    ],
    ids=["connection", "transport", "contract", "malformed", "bad-header"],
)
def test_a_status_failure_during_transmission_sends_the_job_and_is_unknown(
    failure: bytes | MockFailure, kind: type[Exception]
) -> None:
    """Reading stops, the transmission does not: the job is sent once, completely, and its
    outcome is UNKNOWN with COMPLETED submission, as for the same failure after the job."""
    job = Job()
    transport = MockTransport(reads=job.script([[STARTED, failure]], [COMPLETED_PAGE]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is COMPLETED
    assert type(result.error) is kind
    assert result.error.submission is COMPLETED
    assert "while the job was being sent" in str(result.error)
    assert result.error.__cause__ is not None
    assert transport.written == REQUEST + job.payload
    assert transport.calls.count("poll") == 2  # none after the failure
    assert "read" not in transport.calls[transport.calls.index("poll") :]


def test_a_write_failure_after_a_status_failure_keeps_both() -> None:
    job = Job()
    broken = MockFailure(error=TransportConnectionError, message="status pipe error")
    lost = MockFailure(error=TransportConnectionError, message="gone", ambiguous=True)
    transport = MockTransport(writes=[10**9, 10**9, 10**9, lost], reads=job.script([[broken]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is INTERRUPTED
    assert isinstance(result.error, TransportConnectionError)
    assert any("status had failed before" in note for note in result.error.__notes__)


def test_a_packet_left_incomplete_during_transmission_is_unknown() -> None:
    """A truncated packet is a broken status channel (UNKNOWN), not missing evidence (SENT)."""
    job = Job()
    transport = MockTransport(reads=job.script([[STARTED, COMPLETED_PAGE[:10]]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is COMPLETED
    assert isinstance(result.error, ProtocolError)
    assert "incomplete" in str(result.error)


# -- Partial transmission and timeouts ----------------------------------------------------------


def test_partial_writes_within_a_part_are_continued_without_resending() -> None:
    job = Job()
    transport = MockTransport(writes=[10**9, 1000, 1, 2000], reads=job.script([[STARTED]]))
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == REQUEST + job.payload
    assert transport.received == REQUEST + job.payload  # no byte offered twice


@pytest.mark.parametrize("error", [TransportTimeoutError, TransportConnectionError])
def test_an_ambiguous_write_failure_after_status_reads_is_unknown(
    error: type[TransportError],
) -> None:
    """A write that fails after part of the job was sent (a write timeout, a lost device) is
    UNKNOWN with INTERRUPTED, whatever was read before; nothing is resent or reconnected."""
    job = Job()
    failure = MockFailure(error=error, message="stalled", ambiguous=True, delivered=10)
    transport = MockTransport(
        writes=[10**9, 10**9, failure], reads=job.script([PAGE_BOUNDARY, [COMPLETED_PAGE]])
    )
    result = job.print(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is INTERRUPTED
    assert type(result.error) is error
    assert result.error.submission is INTERRUPTED
    assert transport.calls.count("write") == 3
    assert transport.calls[-1] == "close"


def test_each_read_between_parts_waits_only_the_poll_timeout() -> None:
    """A silent printer delays the job by at most one short poll per part, never by the
    ``read`` timeout (TC-CN-08)."""
    waits: list[float] = []

    class Recording(MockTransport):
        def poll(self, max_bytes: int, timeout: float) -> bytes:
            waits.append(timeout)
            return super().poll(max_bytes, timeout)

    job = Job()
    transport = Recording(reads=job.script([]))
    job.print(transport)
    assert waits == [driver_module._POLL_TIMEOUT] * job.gaps
    assert 0 < driver_module._POLL_TIMEOUT < TransportTimeouts().read


def test_reads_between_two_parts_are_bounded() -> None:
    """A printer that keeps sending cannot hold the job back: at most ``_POLL_READS`` reads
    between two parts. The rest is read at the next gap, in order."""
    limit = driver_module._POLL_READS
    job = Job()
    flood = [RECEIVING_AGAIN] * (limit + 3)
    transport = MockTransport(reads=job.script([flood]))
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)
    calls = [call for call in transport.calls if call in ("write", "poll")]
    # The status request, part 1, `limit` reads, part 2, then the 3 packets left and the
    # silence that ends the second gap, part 3.
    expected = ["write", "write", *["poll"] * limit, "write", *["poll"] * 4, "write"]
    assert calls[: len(expected)] == expected


def test_a_job_of_one_part_reads_nothing_during_transmission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With the production part size, a one-label job is one part, written as before #47."""
    monkeypatch.setattr(driver_module, "_PART_BYTES", 16384)
    job = Job(PrintOptions())
    assert len(job.payload) <= 16384
    transport = MockTransport(reads=[IDLE, STARTED, COMPLETED_PAGE, RECEIVING_AGAIN])
    assert job.print(transport) == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    assert "poll" not in transport.calls
    assert job_parts(transport) == [job.payload]


# -- Transports that cannot poll --------------------------------------------------------------


class ReadOnly:
    """A readable transport without ``poll``: the driver sends the job whole, as before #47."""

    def __init__(self, inner: MockTransport) -> None:
        self.inner = inner

    @property
    def capabilities(self) -> TransportCapabilities:
        return self.inner.capabilities

    def open(self) -> None:
        self.inner.open()

    def write(self, data: bytes | memoryview) -> int:
        return self.inner.write(data)

    def read(self, max_bytes: int) -> bytes:
        return self.inner.read(max_bytes)

    def close(self) -> None:
        self.inner.close()

    def __enter__(self) -> ReadOnly:
        self.open()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def test_a_transport_without_poll_is_read_only_after_the_job(verified: None) -> None:
    job = Job()
    inner = MockTransport(
        reads=[IDLE, STARTED, *PAGE_BOUNDARY, *PAGE_BOUNDARY, COMPLETED_PAGE, RECEIVING_AGAIN]
    )
    assert inner.capabilities.reading is Support.SUPPORTED
    assert job.print(ReadOnly(inner)) == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    assert job_parts(inner) == [job.payload]  # whole, as before #47
    assert "poll" not in inner.calls


# -- A printer that drops unread packets (hypothesis H1, not established) -----------------------


class DroppingPrinter(MockTransport):
    """A *model* of hypothesis H1 of issue #47, not of an observed printer: the device keeps at
    most *keep* unread status packets and drops the oldest when another is produced.

    Packets are produced as the job's bytes arrive, as a printer that prints while it receives
    (USB sequential printing) would: page 1 starts after a sixth of the job, page 1 completes
    and page 2 starts halfway, page 2 completes and page 3 starts after five sixths. Page 3
    completes after the job, once the packets before it were read. The reply to ``ESC i S`` is
    scripted as usual.
    """

    def __init__(self, job: Job, keep: int) -> None:
        super().__init__(reads=[IDLE])
        size = len(job.payload)
        self.events = [
            (size // 6, [STARTED]),
            (size // 2, PAGE_BOUNDARY),
            (size * 5 // 6, PAGE_BOUNDARY),
        ]
        self.later = [COMPLETED_PAGE, RECEIVING_AGAIN]
        self.size = size
        self.keep = keep
        self.unread: list[bytes] = []
        self.dropped = 0

    def write(self, data: bytes | memoryview) -> int:
        accepted = super().write(data)
        received = len(self.written) - len(REQUEST)
        while self.events and self.events[0][0] <= received:
            for item in self.events.pop(0)[1]:
                self._produce(item)
        return accepted

    def read(self, max_bytes: int) -> bytes:
        if self.unused_reads:  # the reply to ESC i S
            return super().read(max_bytes)
        self.calls.append("read")
        data = self._take()
        if data is None:
            raise self._error(MockFailure(error=TransportTimeoutError))
        return data

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        self.calls.append("poll")
        return self._take() or b""

    def _produce(self, item: bytes) -> None:
        if len(self.unread) == self.keep:
            self.unread.pop(0)
            self.dropped += 1
        self.unread.append(item)

    def _take(self) -> bytes | None:
        if not self.unread and self.later and len(self.written) - len(REQUEST) == self.size:
            for item in self.later:  # page 3 completes after the job
                self._produce(item)
            self.later = []
        return self.unread.pop(0) if self.unread else None


def test_h1_model_reading_between_parts_keeps_every_packet(verified: None) -> None:
    """If the printer keeps as many unread packets as it produces during one part (here 3, one
    page boundary), reading between parts receives them all and the evidence is complete."""
    job = Job()
    printer = DroppingPrinter(job, keep=3)
    assert job.print(printer) == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    assert printer.dropped == 0


def test_h1_model_reading_after_the_job_loses_completions(verified: None) -> None:
    """The same printer read only after the job, as before #47 (a transport without ``poll``):
    packets produced during transmission are dropped, the evidence is incomplete, and the job
    is SENT, never PRINTED."""
    job = Job()
    printer = DroppingPrinter(job, keep=3)
    assert job.print(ReadOnly(printer)) == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert printer.dropped > 0


def test_h1_model_with_fewer_kept_than_produced_per_part_stays_sent(verified: None) -> None:
    """The limit of the correction: a printer that keeps fewer packets than it produces during
    one part still loses some, even read between parts. The job is then SENT, never PRINTED,
    and nothing is resent."""
    job = Job()
    printer = DroppingPrinter(job, keep=1)
    assert job.print(printer) == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert printer.dropped > 0
    assert printer.written == REQUEST + job.payload


# -- QL-700 completion qualified over USB (issue #49) -----------------------------------------
#
# Production rule, nothing patched. The job has the shape of the hardware smoke test that
# passed on 2026-12-07: four labels, cut every two. The error packets are the QL-700's own,
# captured on hardware (issue #46).

SMOKE_JOB = PrintOptions(copies=4, cut=CutMode.INTERVAL, cut_interval=2)


def smoke_job(**kwargs: object) -> Job:
    job = Job(SMOKE_JOB, **kwargs)  # type: ignore[arg-type]
    assert job.gaps >= 3
    return job


def test_ql700_complete_evidence_without_errors_is_printed() -> None:
    """As observed on hardware: pages complete while later parts are sent, every intermediate
    return to receiving is passed over, and the last page's completion and return to receiving
    after the job settle the evidence at once."""
    assert completion_support_of("QL-700") is Support.SUPPORTED
    job = smoke_job(completion_timeout=3600)
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY, PAGE_BOUNDARY],
            [COMPLETED_PAGE, RECEIVING_AGAIN, CAPTURED_COVER_OPEN],
        )
    )
    assert job.print(transport) == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    assert transport.written == REQUEST + job.payload  # sent once, unchanged
    assert transport.unused_reads == 1  # nothing read once the evidence was settled


@pytest.mark.parametrize("completions", [0, 1, 3])
def test_ql700_incomplete_evidence_stays_sent(completions: int) -> None:
    """Fewer completions than pages, each followed by a return to receiving, is SENT once the
    deadline expires, never PRINTED."""
    job = smoke_job()
    after = [STARTED, *([COMPLETED_PAGE, RECEIVING_AGAIN] * completions), RECEIVING_AGAIN]
    transport = MockTransport(reads=job.script([], after))
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_ql700_surplus_completions_stay_sent() -> None:
    job = smoke_job()
    transport = MockTransport(reads=job.script([], [COMPLETED_PAGE] * 5 + [RECEIVING_AGAIN]))
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)


@pytest.mark.parametrize(
    ("error", "code"), [(WRONG_MEDIA, "replace_media"), (CAPTURED_COVER_OPEN, "cover_open")]
)
def test_ql700_a_later_page_error_is_failed_never_printed(error: bytes, code: str) -> None:
    """Three pages completed, then an error on the last: FAILED with the error, whatever the
    verification."""
    job = smoke_job(completion_timeout=3600)
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY, PAGE_BOUNDARY], [error, RECEIVING_AGAIN]
        )
    )
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is COMPLETED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == [code]
    assert "3 of 4 pages reported completed" in str(result.error)
    assert result.may_have_printed


def test_ql700_an_error_after_the_last_completion_is_failed() -> None:
    """Every page reported completed, but an error arrives before the return to receiving
    that would complete the evidence: FAILED, not PRINTED."""
    job = smoke_job(completion_timeout=3600)
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY, PAGE_BOUNDARY],
            [COMPLETED_PAGE, WRONG_MEDIA, RECEIVING_AGAIN],
        )
    )
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert "4 of 4 pages reported completed" in str(result.error)


def test_ql700_an_interrupted_job_is_failed() -> None:
    """The captured cover-open report during transmission stops the job: FAILED, INTERRUPTED."""
    job = smoke_job()
    transport = MockTransport(reads=job.script([[STARTED], PAGE_BOUNDARY, [CAPTURED_COVER_OPEN]]))
    result = job.print(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is INTERRUPTED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["cover_open"]
    assert b"".join(job_parts(transport)) == job.payload[: 3 * PART]


def test_ql700_a_broken_status_channel_after_the_job_is_unknown() -> None:
    """Three pages completed, then a truncated packet: a broken status channel is UNKNOWN,
    not PRINTED and not SENT."""
    job = smoke_job()
    transport = MockTransport(
        reads=job.script(
            [[STARTED], PAGE_BOUNDARY, PAGE_BOUNDARY, PAGE_BOUNDARY], [COMPLETED_PAGE[:10]]
        )
    )
    result = job.print(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is COMPLETED
    assert isinstance(result.error, ProtocolError)
    assert "incomplete" in str(result.error)


def test_ql700_over_tcp_is_sent_without_reading_status() -> None:
    """Qualification is for USB only: over TCP no status is exchanged and the job is SENT."""
    job = smoke_job(connection="tcp://192.0.2.10:9100")
    transport = MockTransport(reads=[IDLE, STARTED, *PAGE_BOUNDARY * 3, COMPLETED_PAGE])
    assert job.print(transport) == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == job.payload
    assert "read" not in transport.calls
    assert "poll" not in transport.calls


def completion_support_of(model: str) -> Support:
    from prent.drivers.brother_ql_raster import get_model

    return status_module.completion_support(get_model(model))
