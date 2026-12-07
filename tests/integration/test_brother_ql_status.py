"""Brother QL status and print-outcome verification through the public ``Printer`` API (#43).

Every exchange runs over a scripted :class:`~prent.transports.mock.MockTransport`: the tests
script the bytes a printer would send back, built from the documented packet layout
(docs/protocols/brother/status-and-transports.md §1). This is simulated protocol verification;
nothing here is verified on hardware (BR-HW03, BR-HW06). A factory with one scripted transport
fails the test on any second connection, so every test also checks that nothing is retried or
reconnected (TC-CN-09).

Requirements: TC-ST-01 to TC-ST-04, TC-ST-06, TC-ST-08 to TC-ST-10, TC-CN-09.
"""

from __future__ import annotations

import pytest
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
    notification: int = 0,
) -> bytes:
    """A 32-byte status packet laid out as in status-and-transports.md §1 (QL-800 family media
    codes by default)."""
    data = bytearray(32)
    data[0:5] = b"\x80\x20\x42\x34\x41"
    data[8], data[9], data[10], data[11] = error_1, error_2, media_width, media_type
    data[18], data[19], data[22] = status_type, phase, notification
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
    documented status channel, the device file is write-only, and completion is unverified."""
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
    assert "'sent'" in usb.status_capabilities().description
    assert "documented" in tcp.status_capabilities().description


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
    transport = MockTransport(reads=[packet(error_1=0x01, error_2=0x10, media_type=0)])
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
    """The payload is the encoder's, unchanged (raster regression); completion is SENT while
    no model's evidence rule is verified (D4-PRT)."""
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
    assert frozenset() == status_module.COMPLETION_VERIFIED_MODELS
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
