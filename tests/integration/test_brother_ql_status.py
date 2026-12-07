"""Brother QL status and print-outcome verification through the public ``Printer`` API (#43).

Every exchange runs over a scripted :class:`~prent.transports.mock.MockTransport`: the tests
script the bytes a printer would send back, built from the documented packet layout
(docs/reference/brother-ql/status-and-transports.md §1). This is simulated protocol verification;
nothing here is verified on hardware (BR-HW03, BR-HW06). A factory with one scripted transport
fails the test on any second connection, so every test also checks that nothing is retried or
reconnected (TC-CN-09).

The issue #46 section scripts the four packets captured from a QL-700 over USB on 2026-12-07
(tests/fixtures/brother_ql/status/, with their provenance record) where they apply, and
synthetic packets for scenarios not observed on hardware (a stale error report, several error
reports, an error report without bits, unknown media). Each sequence of packets is scripted:
the corrected handling is verified in simulation only.

Requirements: TC-ST-01 to TC-ST-04, TC-ST-06, TC-ST-08 to TC-ST-10, TC-CN-09.
"""

from __future__ import annotations

import pytest
from brother_ql_status_captures import QL700_CAPTURES
from PIL import Image

from prent import (
    CutMode,
    DriverRegistry,
    MediaForm,
    Printer,
    PrinterError,
    PrinterState,
    PrintOptions,
    PrintOutcome,
    PrintResult,
    ProtocolError,
    StatusCapabilities,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
)
from prent.drivers.brother_ql_raster import BrotherQLRasterDriver, list_models
from prent.drivers.brother_ql_raster import status as status_module
from prent.transports import TransportTimeouts
from prent.transports.mock import MockFailure, MockTransport, MockTransportFactory

DRIVER = "brother_ql_raster"
USB = "usb://0x04f9:0x209d"
TCP = "tcp://192.0.2.10:9100"
FILE = "file:///dev/usb/lp0"
REQUEST = b"\x1b\x69\x53"  # ESC i S
NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
S, U, X = Support.SUPPORTED, Support.UNSUPPORTED, Support.UNKNOWN
SHORT = 0.05  # seconds: a completion deadline that expires at once against a silent mock

REPLY, PRINTING_COMPLETED, ERROR_OCCURRED, PHASE_CHANGE, NOTIFICATION = 0x00, 0x01, 0x02, 0x06, 0x05
RECEIVING, PRINTING = 0x00, 0x01


def packet(
    *,
    status_type: int = REPLY,
    error_1: int = 0,
    error_2: int = 0,
    phase: int = RECEIVING,
    media_type: int = 0x4A,
    media_width: int = 62,
    media_length: int = 0,
    notification: int = 0,
    identification: bytes = b"\x34\x41",
) -> bytes:
    """A 32-byte status packet laid out as in status-and-transports.md §1 (QL-820NWB
    identification and QL-800 family media codes by default)."""
    data = bytearray(32)
    data[0:3] = b"\x80\x20\x42"
    data[3:5] = identification
    data[8], data[9], data[10], data[11] = error_1, error_2, media_width, media_type
    data[17], data[18], data[19], data[22] = media_length, status_type, phase, notification
    return bytes(data)


IDLE = packet()
PRINTING_STARTED = packet(status_type=PHASE_CHANGE, phase=PRINTING)
PAGE_COMPLETED = packet(status_type=PRINTING_COMPLETED, phase=PRINTING)
BACK_TO_RECEIVING = packet(status_type=PHASE_CHANGE, phase=RECEIVING)
PAGE = [PRINTING_STARTED, PAGE_COMPLETED, BACK_TO_RECEIVING]
COVER_OPEN = packet(status_type=ERROR_OCCURRED, error_2=0x10)


def printer_with(
    *transports: MockTransport,
    model: str = "QL-820NWB",
    media: str = "62",
    connection: str = USB,
    completion_timeout: float = 5.0,
    read_timeout: float = 5.0,
) -> tuple[Printer, MockTransportFactory]:
    factory = MockTransportFactory(*transports)
    registry = DriverRegistry()
    registry.register(
        BrotherQLRasterDriver(
            factory,
            TransportTimeouts(read=read_timeout),
            completion_timeout=completion_timeout,
        )
    )
    printer = Printer(
        driver=DRIVER, model=model, media=media, connection=connection, registry=registry
    )
    return printer, factory


def label(printer: Printer) -> Image.Image:
    area = printer.printable_area
    image = Image.new("1", (area.width_dots, area.length_dots or 150), 1)
    image.putpixel((3, 3), 0)
    return image


def print_one(
    transport: MockTransport, *, options: PrintOptions | None = None, **kwargs: object
) -> tuple[PrintResult, bytes]:
    printer, factory = printer_with(transport, **kwargs)  # type: ignore[arg-type]
    job = printer.prepare(label(printer), options)
    result = printer.print(job)
    assert len(factory.requests) == 1  # never reconnected or retried
    return result, job.payload


@pytest.fixture
def verified(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulates a future BR-HW06 result for QL-820NWB (D4-PRT); not a hardware claim."""
    monkeypatch.setattr(status_module, "COMPLETION_VERIFIED_MODELS", frozenset({"QL-820NWB"}))


# -- Effective status capabilities (TC-ST-08) ------------------------------------------------

MODELS = [model.identifier for model in list_models()]


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize(
    ("connection", "expected"),
    [(USB, (S, S, X)), (TCP, (X, X, X)), (FILE, (U, U, U))],
)
def test_effective_status_capabilities_per_model_and_transport(
    model: str, connection: str, expected: tuple[Support, Support, Support]
) -> None:
    """Hardware support (the model's status packet) is not effective support: TCP has no
    documented status channel, the device file is write-only, and completion is verified only
    for the QL-700 over USB (issue #49)."""
    if model == "QL-700" and connection == USB:
        expected = (S, S, S)
    printer, factory = printer_with(model=model, connection=connection)
    assert printer.capabilities.status_reporting is S  # the model
    effective = printer.status_capabilities()
    assert isinstance(effective, StatusCapabilities)
    assert (effective.query, effective.job_errors, effective.completion) == expected
    assert effective.description
    assert factory.requests == []  # no connection


def test_effective_completion_follows_verification(verified: None) -> None:
    printer, _ = printer_with()
    assert printer.status_capabilities().completion is S
    other, _ = printer_with(model="QL-700")
    assert other.status_capabilities().completion is X


def test_descriptions_explain_sent_results() -> None:
    usb, _ = printer_with()
    tcp, _ = printer_with(connection=TCP)
    assert "not yet confirmed" in usb.status_capabilities().description
    assert "documented" in tcp.status_capabilities().description


def test_the_ql700_description_explains_printed_results() -> None:
    usb, _ = printer_with(model="QL-700")
    description = usb.status_capabilities().description
    assert "confirmed on hardware" in description
    assert "'printed'" in description
    assert "incomplete" in description
    for connection in (TCP, FILE):
        other, _ = printer_with(model="QL-700", connection=connection)
        assert "'printed'" not in other.status_capabilities().description


# -- Printer.status() (TC-ST-10, TC-ST-03) ---------------------------------------------------


def test_status_query_sends_esc_i_s_and_decodes_the_reply() -> None:
    reply = packet(media_type=0x4B, media_width=62)
    transport = MockTransport(reads=[reply])
    printer, _ = printer_with(transport)
    status = printer.status()
    assert transport.written == REQUEST
    assert transport.calls == ["open", "write", "read", "close"]
    assert status.errors == ()
    assert status.state is PrinterState.IDLE
    assert status.media is not None
    assert status.media.form is MediaForm.DIE_CUT
    assert status.raw == reply


def test_status_query_returns_printer_errors() -> None:
    transport = MockTransport(
        reads=[packet(error_1=0x01, error_2=0x10, media_type=0, media_width=0)]
    )
    printer, _ = printer_with(transport)
    status = printer.status()
    assert [error.code for error in status.errors] == ["no_media", "cover_open"]
    assert status.media is None


def test_stale_packets_before_the_reply_are_discarded() -> None:
    transport = MockTransport(reads=[COVER_OPEN, PAGE_COMPLETED, IDLE])
    printer, _ = printer_with(transport)
    assert printer.status().errors == ()


def test_fragmented_reply_is_assembled() -> None:
    transport = MockTransport(reads=[IDLE[:1], IDLE[1:20], IDLE[20:]])
    printer, _ = printer_with(transport)
    assert printer.status().raw == IDLE


def test_no_reply_is_a_bounded_timeout_before_submission() -> None:
    transport = MockTransport()  # every read times out
    printer, _ = printer_with(transport, read_timeout=SHORT)
    with pytest.raises(TransportTimeoutError) as info:
        printer.status()
    assert info.value.submission is NOT_STARTED
    assert transport.closed


@pytest.mark.parametrize(
    ("reads", "error"),
    [
        ([b"\x00" * 32], ProtocolError),
        ([IDLE[:10]], ProtocolError),
        ([MockFailure(error=TransportConnectionError)], TransportConnectionError),
    ],
)
def test_status_query_failures_are_not_started(
    reads: list[bytes | MockFailure], error: type[Exception]
) -> None:
    """A status request cannot print: failures never make anything uncertain."""
    transport = MockTransport(reads=reads)
    printer, _ = printer_with(transport)
    with pytest.raises(error) as info:
        printer.status()
    assert getattr(info.value, "submission", None) is NOT_STARTED
    assert transport.written == REQUEST


def test_close_failure_after_a_status_query_is_not_started() -> None:
    transport = MockTransport(
        reads=[IDLE], close_failure=MockFailure(error=TransportConnectionError)
    )
    printer, _ = printer_with(transport)
    with pytest.raises(TransportConnectionError) as info:
        printer.status()
    assert info.value.submission is NOT_STARTED


@pytest.mark.parametrize(("connection", "support"), [(TCP, X), (FILE, U)])
def test_status_query_is_rejected_where_no_channel_exists(
    connection: str, support: Support
) -> None:
    printer, factory = printer_with(connection=connection)
    with pytest.raises(UnsupportedCapabilityError) as info:
        printer.status()
    assert info.value.support is support
    assert info.value.submission is NOT_STARTED
    assert factory.requests == []


def test_status_query_over_a_write_only_usb_interface_is_rejected() -> None:
    transport = MockTransport(reading=U)
    printer, _ = printer_with(transport)
    with pytest.raises(UnsupportedCapabilityError) as info:
        printer.status()
    assert info.value.support is U
    assert transport.written == b""


# -- Printing over USB: outcome verification ---------------------------------------------------


def test_job_is_framed_by_the_status_exchange_and_sent_unchanged() -> None:
    """The payload is the encoder's, unchanged (raster regression); completion is SENT for
    QL-820NWB, whose evidence rule is not verified (D4-PRT)."""
    transport = MockTransport(reads=[IDLE, *PAGE])
    result, payload = print_one(transport)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == REQUEST + payload
    assert transport.offered[1] == payload  # the job is written in one piece, as before
    assert transport.unused_reads == 0  # the evidence was read to its end


@pytest.mark.parametrize("copies", [1, 3])
def test_completion_ends_the_wait_at_once_without_verification(copies: int) -> None:
    """Verification decides PRINTED versus SENT, never how long to wait: the loop stops at the
    completion sequence. A further scripted packet stays unread; had the loop gone on, it would
    have read it and then waited out the hour-long deadline."""
    assert "QL-820NWB" not in status_module.COMPLETION_VERIFIED_MODELS
    transport = MockTransport(reads=[IDLE, *(PAGE * copies), COVER_OPEN])
    result, _ = print_one(transport, options=PrintOptions(copies=copies), completion_timeout=3600)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.unused_reads == 1
    assert transport.calls.count("read") == 1 + 3 * copies


def test_completion_ends_the_wait_at_once_when_verified(verified: None) -> None:
    transport = MockTransport(reads=[IDLE, *PAGE, COVER_OPEN])
    result, _ = print_one(transport, completion_timeout=3600)
    assert result == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    assert transport.unused_reads == 1


def test_a_printer_error_ends_the_wait_at_once() -> None:
    transport = MockTransport(reads=[IDLE, PRINTING_STARTED, COVER_OPEN, IDLE])
    result, _ = print_one(transport, completion_timeout=3600)
    assert result.outcome is PrintOutcome.FAILED
    assert transport.unused_reads == 1


def test_confirmed_completion_is_printed(verified: None) -> None:
    transport = MockTransport(reads=[IDLE, *PAGE])
    result, _ = print_one(transport)
    assert result == PrintResult(PrintOutcome.PRINTED, COMPLETED)


@pytest.mark.parametrize("copies", [2, 3])
def test_multipage_completion_needs_every_page(verified: None, copies: int) -> None:
    options = PrintOptions(copies=copies, cut=CutMode.EACH_LABEL)
    complete = MockTransport(reads=[IDLE, *(PAGE * copies)])
    assert print_one(complete, options=options)[0].outcome is PrintOutcome.PRINTED
    partial = MockTransport(reads=[IDLE, *(PAGE * (copies - 1))])
    result, _ = print_one(partial, options=options, completion_timeout=SHORT)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_stale_completion_before_the_reply_is_not_attributed(verified: None) -> None:
    """Packets queued before the reply belong to earlier activity."""
    transport = MockTransport(reads=[*PAGE, COVER_OPEN, IDLE])
    result, _ = print_one(transport, completion_timeout=SHORT)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_printer_error_during_the_job_is_failed() -> None:
    transport = MockTransport(reads=[IDLE, PRINTING_STARTED, COVER_OPEN])
    result, _ = print_one(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is COMPLETED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["cover_open"]
    assert result.may_have_printed


def test_error_in_the_second_page_of_a_multipage_job(verified: None) -> None:
    transport = MockTransport(
        reads=[IDLE, *PAGE, PRINTING_STARTED, packet(status_type=ERROR_OCCURRED, error_1=0x01)]
    )
    result, _ = print_one(transport, options=PrintOptions(copies=2))
    assert result.outcome is PrintOutcome.FAILED
    assert isinstance(result.error, PrinterError)
    assert "1 of 2 pages" in str(result.error)


def test_an_error_after_completion_is_not_attributed() -> None:
    transport = MockTransport(reads=[IDLE, b"".join(PAGE) + COVER_OPEN])
    result, _ = print_one(transport)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)


@pytest.mark.parametrize(
    "conditions",
    [
        (packet(error_1=0x01, media_type=0), ["no_media"]),
        (packet(error_2=0x10), ["cover_open"]),
        (packet(phase=PRINTING), ["printer_busy"]),
    ],
)
def test_a_problem_before_the_job_raises_and_nothing_is_sent(
    conditions: tuple[bytes, list[str]],
) -> None:
    """TC-ST-03, TC-ST-05: the job certainly did not print."""
    reply, expected = conditions
    transport = MockTransport(reads=[reply])
    printer, factory = printer_with(transport)
    with pytest.raises(PrinterError) as info:
        printer.print_image(label(printer))
    assert info.value.submission is NOT_STARTED
    assert [condition.code for condition in info.value.conditions] == expected
    assert transport.written == REQUEST
    assert len(factory.requests) == 1


def test_without_a_reply_the_job_is_sent_without_status() -> None:
    transport = MockTransport(reads=[])
    result, payload = print_one(transport, read_timeout=SHORT)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == REQUEST + payload
    assert transport.calls.count("read") == 1  # no wait for completion


def test_silence_after_the_job_is_sent_when_the_deadline_expires() -> None:
    transport = MockTransport(reads=[IDLE, PRINTING_STARTED])
    result, _ = print_one(transport, completion_timeout=SHORT)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_cooling_pauses_are_waited_through(verified: None) -> None:
    cooling = packet(status_type=NOTIFICATION, notification=0x03)
    timeout = MockFailure(error=TransportTimeoutError)
    transport = MockTransport(
        reads=[IDLE, PRINTING_STARTED, cooling, timeout, timeout, PAGE_COMPLETED, BACK_TO_RECEIVING]
    )
    assert print_one(transport)[0].outcome is PrintOutcome.PRINTED


def test_fragmented_status_after_the_job(verified: None) -> None:
    stream = IDLE + b"".join(PAGE)
    transport = MockTransport(reads=[stream[:40], stream[40:41], stream[41:90], stream[90:]])
    assert print_one(transport)[0].outcome is PrintOutcome.PRINTED


@pytest.mark.parametrize(
    "reads",
    [
        [IDLE, PRINTING_STARTED, MockFailure(error=TransportConnectionError)],
        [IDLE, PRINTING_STARTED, b"\x00" * 32],
        [IDLE, PAGE_COMPLETED[:12]],
    ],
    ids=["connection lost", "malformed", "incomplete"],
)
def test_a_broken_status_channel_after_the_job_is_unknown(
    verified: None, reads: list[bytes | MockFailure]
) -> None:
    """Interrupted communication after transmission: the outcome cannot be established."""
    transport = MockTransport(reads=reads)
    result, _ = print_one(transport, completion_timeout=SHORT)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is COMPLETED
    assert isinstance(result.error, TransportError | ProtocolError)
    assert result.error.submission is COMPLETED


@pytest.mark.parametrize(
    "failure",
    [
        MockFailure(error=TransportConnectionError),
        MockFailure(error=TransportTimeoutError, ambiguous=True),
    ],
)
def test_a_failed_status_request_raises_and_the_job_is_not_sent(failure: MockFailure) -> None:
    transport = MockTransport(writes=[failure])
    printer, factory = printer_with(transport)
    with pytest.raises(TransportError) as info:
        printer.print_image(label(printer))
    assert info.value.submission is NOT_STARTED
    assert len(transport.offered) == 1  # only the request was offered
    assert len(factory.requests) == 1


def test_a_failed_reply_read_raises_and_the_job_is_not_sent() -> None:
    transport = MockTransport(reads=[MockFailure(error=TransportConnectionError)])
    printer, _ = printer_with(transport)
    with pytest.raises(TransportConnectionError) as info:
        printer.print_image(label(printer))
    assert info.value.submission is NOT_STARTED
    assert transport.written == REQUEST


def test_confirmed_zero_transfer_of_the_job_after_status_raises_not_started() -> None:
    """The status request is not job data: when the job's first write is confirmed to have
    transferred nothing, the job did not print, as before #43 (TC-ST-04)."""
    transport = MockTransport(writes=[3, MockFailure(error=TransportConnectionError)], reads=[IDLE])
    printer, factory = printer_with(transport)
    with pytest.raises(TransportConnectionError) as info:
        printer.print_image(label(printer))
    assert info.value.submission is NOT_STARTED
    assert transport.received == REQUEST  # no job byte reached the printer
    assert transport.calls.count("write") == 2  # never retried
    assert len(factory.requests) == 1


@pytest.mark.parametrize("delivered", [0, 100, None])
def test_ambiguous_job_write_after_status_is_unknown(delivered: int | None) -> None:
    failure = MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=delivered)
    transport = MockTransport(writes=[3, failure], reads=[IDLE])
    result, _ = print_one(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is INTERRUPTED
    assert transport.calls.count("write") == 2


def test_confirmed_failure_after_part_of_the_job_is_unknown() -> None:
    """Job bytes were accepted before the failure: the job may have printed."""
    transport = MockTransport(
        writes=[3, 100, MockFailure(error=TransportConnectionError)], reads=[IDLE]
    )
    result, payload = print_one(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is INTERRUPTED
    assert transport.written == REQUEST + payload[:100]


def test_close_failure_keeps_a_printer_failure() -> None:
    transport = MockTransport(
        reads=[IDLE, COVER_OPEN], close_failure=MockFailure(error=TransportConnectionError)
    )
    result, _ = print_one(transport)
    assert result.outcome is PrintOutcome.FAILED
    assert result.error is not None
    assert any("closing" in note for note in result.error.__notes__)


def test_close_failure_after_a_sent_job_is_still_unknown() -> None:
    """Behaviour from #41, unchanged."""
    transport = MockTransport(
        reads=[IDLE, *PAGE], close_failure=MockFailure(error=TransportConnectionError)
    )
    result, _ = print_one(transport)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is COMPLETED


# -- Unidirectional and undocumented channels (TC-ST-01, TC-ST-09) ---------------------------


def test_write_only_usb_interface_prints_without_status() -> None:
    transport = MockTransport(reading=U, reads=[IDLE])
    result, payload = print_one(transport)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == payload
    assert "read" not in transport.calls


@pytest.mark.parametrize("connection", [TCP, FILE])
def test_no_status_is_exchanged_over_tcp_or_a_device_file(connection: str, verified: None) -> None:
    """D4-SENT: no request is sent and nothing is read, even where the transport could read."""
    transport = MockTransport(reads=[IDLE, *PAGE])
    result, payload = print_one(transport, connection=connection)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == payload
    assert "read" not in transport.calls


@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan"), True, "30"])
def test_completion_timeout_is_validated(value: object) -> None:
    from prent import ConfigurationError

    with pytest.raises(ConfigurationError):
        BrotherQLRasterDriver(completion_timeout=value)  # type: ignore[arg-type]


# -- QL-700 status observations (issue #46) --------------------------------------------------

QL700_USB = "usb://0x04f9:0x2042"


def ql700_packet(**fields: int) -> bytes:
    """A synthetic QL-700 packet (identification ``4`` ``5``, V6 media codes: 62 mm
    continuous), for scenarios not captured on hardware."""
    values: dict[str, int] = {"media_type": 0x0A, "media_width": 62} | fields
    return packet(identification=b"\x34\x35", **values)


# Captured on hardware (issue #46):
# BR-HW03-IDLE: the reply to ESC i S, 62 mm continuous loaded.
QL700_IDLE = QL700_CAPTURES["idle"]
# BR-HW03-COVER: with the cover open, ESC i S was answered with "error occurred" and error 2
# bit 4, about 2.7 ms after the read began, and no reply followed.
QL700_COVER_OPEN = QL700_CAPTURES["cover_open"]
# BR-HW03-NOMEDIA: without a roll, a reply with media type, width and length 0 and no error bit.
QL700_NO_MEDIA = QL700_CAPTURES["no_media"]
# BR-HW03-WRONGMEDIA: a 29 mm job with 62 mm media loaded; error 2 bit 0, phase "printing".
QL700_WRONG_MEDIA = QL700_CAPTURES["media_mismatch"]


def ql700(*transports: MockTransport, media: str = "62", **kwargs: object) -> Printer:
    printer, _ = printer_with(
        *transports,
        model="QL-700",
        media=media,
        connection=QL700_USB,
        **kwargs,  # type: ignore[arg-type]
    )
    return printer


def test_ql700_cover_open_status_query_returns_the_error_report() -> None:
    """BUG-01: the error report answering ESC i S is no longer discarded (no timeout)."""
    transport = MockTransport(reads=[QL700_COVER_OPEN])
    status = ql700(transport).status()
    assert [error.code for error in status.errors] == ["cover_open"]
    assert status.raw == QL700_COVER_OPEN
    assert transport.written == REQUEST
    # One more read for a reply, which times out; no second request.
    assert transport.calls == ["open", "write", "read", "read", "close"]


def test_ql700_cover_open_blocks_the_job_and_nothing_is_sent() -> None:
    transport = MockTransport(reads=[QL700_COVER_OPEN])
    printer, factory = printer_with(transport, model="QL-700", connection=QL700_USB)
    with pytest.raises(PrinterError) as info:
        printer.print_image(label(printer))
    assert info.value.submission is NOT_STARTED
    assert [condition.code for condition in info.value.conditions] == ["cover_open"]
    assert transport.written == REQUEST
    assert len(factory.requests) == 1


def test_a_reply_takes_precedence_over_an_earlier_error_report() -> None:
    """A stale error report followed by a reply without errors does not block the job.

    Not observed on hardware: a scripted sequence of two captured packets."""
    transport = MockTransport(reads=[QL700_COVER_OPEN, QL700_IDLE])
    status = ql700(transport).status()
    assert status.errors == ()
    assert status.raw == QL700_IDLE
    job_transport = MockTransport(reads=[QL700_COVER_OPEN + QL700_IDLE])
    printer = ql700(job_transport, completion_timeout=SHORT)
    result = printer.print_image(label(printer))
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_a_reply_with_errors_takes_precedence_over_an_error_report() -> None:
    reply = ql700_packet(error_1=0x01, media_type=0x00, media_width=0)
    transport = MockTransport(reads=[QL700_COVER_OPEN, reply])
    assert [error.code for error in ql700(transport).status().errors] == ["no_media"]


def test_the_last_error_report_is_the_answer() -> None:
    first = ql700_packet(status_type=ERROR_OCCURRED, error_2=0x40)
    transport = MockTransport(reads=[first, PAGE_COMPLETED, QL700_COVER_OPEN, PRINTING_STARTED])
    status = ql700(transport).status()
    assert status.raw == QL700_COVER_OPEN


@pytest.mark.parametrize(
    "reads",
    [[PAGE_COMPLETED], [PRINTING_STARTED, BACK_TO_RECEIVING], [packet(status_type=NOTIFICATION)]],
)
def test_packets_other_than_replies_and_error_reports_are_still_no_answer(
    reads: list[bytes],
) -> None:
    transport = MockTransport(reads=reads)
    with pytest.raises(TransportTimeoutError) as info:
        ql700(transport, read_timeout=SHORT).status()
    assert info.value.submission is NOT_STARTED


def test_an_error_report_followed_by_an_incomplete_packet_is_malformed() -> None:
    transport = MockTransport(reads=[QL700_COVER_OPEN + QL700_IDLE[:10]])
    with pytest.raises(ProtocolError) as info:
        ql700(transport).status()
    assert info.value.submission is NOT_STARTED


def test_an_error_report_without_bits_still_blocks_the_job() -> None:
    transport = MockTransport(reads=[ql700_packet(status_type=ERROR_OCCURRED)])
    printer = ql700(transport)
    with pytest.raises(PrinterError) as info:
        printer.print_image(label(printer))
    assert [condition.code for condition in info.value.conditions] == ["unspecified_error"]
    assert transport.written == REQUEST


def test_ql700_no_media_status_query() -> None:
    """BUG-02: the absent-media signature is no_media, not an idle printer without errors."""
    transport = MockTransport(reads=[QL700_NO_MEDIA])
    status = ql700(transport).status()
    assert [error.code for error in status.errors] == ["no_media"]
    assert status.media is None
    assert status.state is PrinterState.IDLE
    assert status.raw == QL700_NO_MEDIA


def test_ql700_no_media_blocks_the_job_and_nothing_is_sent() -> None:
    transport = MockTransport(reads=[QL700_NO_MEDIA])
    printer = ql700(transport)
    with pytest.raises(PrinterError) as info:
        printer.print_image(label(printer))
    assert info.value.submission is NOT_STARTED
    assert [condition.code for condition in info.value.conditions] == ["no_media"]
    assert transport.written == REQUEST


def test_ql700_unknown_media_is_reported_and_does_not_block() -> None:
    """Media of a type V6 does not define is unknown, not absent: no condition is invented."""
    unknown = ql700_packet(media_type=0x4A, media_width=62)
    status = ql700(MockTransport(reads=[unknown])).status()
    assert status.errors == ()
    assert status.media is not None
    assert (status.media.form, status.media.width_mm) == (None, 62)
    transport = MockTransport(reads=[unknown])
    printer = ql700(transport, completion_timeout=SHORT)
    assert printer.print_image(label(printer)).outcome is PrintOutcome.SENT


def test_ql700_normal_status_query() -> None:
    status = ql700(MockTransport(reads=[QL700_IDLE])).status()
    assert status.errors == ()
    assert status.state is PrinterState.IDLE
    assert status.media is not None
    assert (status.media.form, status.media.width_mm, status.media.length_mm) == (
        MediaForm.CONTINUOUS,
        62,
        0,
    )


def test_ql700_media_mismatch_after_the_job_is_failed() -> None:
    """BUG-03: error 2 bit 0 on a QL-700 is classified as a media mismatch."""
    transport = MockTransport(reads=[QL700_IDLE, QL700_WRONG_MEDIA])
    printer = ql700(transport, media="29")
    result = printer.print_image(label(printer))
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is COMPLETED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["replace_media"]


def test_media_mismatch_bit_is_not_extrapolated_to_other_v6_models() -> None:
    """The QL-700 captures replayed as if from a QL-570 (the decoder does not check the
    identification bytes): only the bit's meaning per model is under test."""
    transport = MockTransport(reads=[QL700_IDLE, QL700_WRONG_MEDIA])
    printer, _ = printer_with(transport, model="QL-570", connection="usb://0x04f9:0x2028")
    result = printer.print_image(label(printer))
    assert result.outcome is PrintOutcome.FAILED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["unknown_error_2_bit_0"]
