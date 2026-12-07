"""Whole-job outcomes through the facade, a fake driver and the mock transport.

Exercises the submission table in docs/developer/driver-development.md end to end in simulation:
TC-ST-01, TC-ST-02, TC-ST-03, TC-ST-04, TC-ST-05, TC-CN-09, MG-04 to MG-06. The driver, its
status reply and its models are fictional; this establishes the architecture, not behaviour on
any real printer.
"""

import pytest
from fake_drivers import FakeDriver, FakeImage
from transport_drivers import DONE, FAIL, TransmittingSubmitter

from prent import (
    ConfigurationError,
    DriverRegistry,
    Printer,
    PrinterError,
    PrintOutcome,
    ProtocolError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
)
from prent.transports import TcpAddress, TransportTimeouts
from prent.transports.mock import MockFailure, MockTransport, MockTransportFactory

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
CONNECTION = "tcp://192.0.2.10"
IMAGE = FakeImage(696, 400, bytearray(range(32)))


def make_printer(
    *transports: MockTransport,
    model: str = "FX-100",
    connection: str = CONNECTION,
    chunk_size: int | None = None,
    read_status: bool = False,
    timeouts: TransportTimeouts | None = None,
) -> tuple[Printer, MockTransportFactory]:
    factory = MockTransportFactory(*transports)
    submitter = TransmittingSubmitter(
        factory, timeouts or TransportTimeouts(), chunk_size=chunk_size, read_status=read_status
    )
    registry = DriverRegistry()
    registry.register(FakeDriver(submitter=submitter))
    printer = Printer(
        driver="fake", model=model, media="62", connection=connection, registry=registry
    )
    return printer, factory


# --- Completed transmission -------------------------------------------------------------------


def test_complete_transmission_without_status_is_sent() -> None:
    """TC-ST-01, D4-SENT: transmission is not evidence of printing."""
    transport = MockTransport(reading=Support.UNSUPPORTED)
    printer, factory = make_printer(transport, read_status=True)
    job = printer.prepare(IMAGE)
    result = printer.print(job)
    assert (result.outcome, result.submission) == (PrintOutcome.SENT, COMPLETED)
    assert transport.written == job.payload
    assert transport.calls == ["open", "write", "close"]
    assert len(factory.requests) == 1


def test_partial_writes_transmit_every_byte_exactly_once() -> None:
    transport = MockTransport(writes=[5, 1, 7])
    printer, _ = make_printer(transport, chunk_size=16)
    job = printer.prepare(IMAGE)
    assert printer.print(job).outcome is PrintOutcome.SENT
    assert transport.written == job.payload
    assert transport.received == job.payload


def test_printer_confirmation_gives_printed() -> None:
    """TC-ST-02: completion evidence, read in partial reads, on a model with status reporting."""
    transport = MockTransport(reads=[DONE[:1], DONE[1:3], DONE[3:]])
    printer, _ = make_printer(transport, read_status=True)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.PRINTED, COMPLETED)
    assert transport.closed


def test_status_is_not_read_for_a_model_without_status_reporting() -> None:
    transport = MockTransport(reads=[DONE])
    printer, _ = make_printer(transport, model="FX-200", read_status=True)
    result = printer.print_image(IMAGE)
    assert result.outcome is PrintOutcome.SENT
    assert "read" not in transport.calls


def test_printer_error_after_transmission_is_failed() -> None:
    """TC-ST-03: the printer reported an error; partial output is possible."""
    printer, _ = make_printer(MockTransport(reads=[FAIL]), read_status=True)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.FAILED, COMPLETED)
    assert isinstance(result.error, PrinterError)
    assert result.error.conditions[0].code == "fake_error"
    assert result.may_have_printed


@pytest.mark.parametrize("error", [TransportTimeoutError, TransportConnectionError])
def test_status_read_failure_after_transmission_keeps_completed(
    error: type[TransportError],
) -> None:
    """Everything written, then the status read failed: UNKNOWN, still COMPLETED."""
    transport = MockTransport(reads=[MockFailure(error=error)])
    printer, _ = make_printer(transport, read_status=True)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, COMPLETED)
    assert isinstance(result.error, error)
    assert transport.closed


def test_status_read_that_never_answers_times_out_without_waiting() -> None:
    printer, _ = make_printer(MockTransport(), read_status=True)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, COMPLETED)
    assert isinstance(result.error, TransportTimeoutError)


def test_unexpected_status_reply_is_unknown() -> None:
    printer, _ = make_printer(MockTransport(reads=[b"WHAT"]), read_status=True)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, COMPLETED)
    assert isinstance(result.error, ProtocolError)


def test_close_failure_after_complete_transmission_is_unknown_and_completed() -> None:
    transport = MockTransport(close_failure=MockFailure(error=TransportConnectionError))
    printer, _ = make_printer(transport)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, COMPLETED)
    assert isinstance(result.error, TransportConnectionError)


# --- Failures before anything was sent --------------------------------------------------------


def test_connection_refused_is_raised_as_not_started() -> None:
    """TC-ST-04, TC-ST-05: nothing was sent, so the error is raised and the job did not print."""
    cause = ConnectionRefusedError("refused")
    transport = MockTransport(open_failure=MockFailure(error=TransportConnectionError, cause=cause))
    printer, factory = make_printer(transport)
    with pytest.raises(TransportConnectionError) as info:
        printer.print_image(IMAGE)
    assert info.value.submission is NOT_STARTED
    assert info.value.__cause__ is cause
    assert transport.received == b""
    assert len(factory.requests) == 1


def test_confirmed_first_write_failure_is_raised_as_not_started() -> None:
    transport = MockTransport(writes=[MockFailure(error=TransportConnectionError)])
    printer, _ = make_printer(transport)
    with pytest.raises(TransportConnectionError) as info:
        printer.print_image(IMAGE)
    assert info.value.submission is NOT_STARTED
    assert transport.closed


def test_invalid_connection_is_rejected_before_any_transport_exists() -> None:
    printer, factory = make_printer(MockTransport(), connection="tcp://300.1.1.1")
    with pytest.raises(ConfigurationError) as info:
        printer.print_image(IMAGE)
    assert info.value.submission is NOT_STARTED
    assert factory.requests == []


# --- Ambiguous and interrupted transmission ---------------------------------------------------


@pytest.mark.parametrize("delivered", [0, 7, None])
def test_ambiguous_first_write_is_unknown_and_interrupted(delivered: int | None) -> None:
    """MG-04: a first-write failure without established zero bytes may have printed."""
    failure = MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=delivered)
    transport = MockTransport(writes=[failure])
    printer, factory = make_printer(transport)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, INTERRUPTED)
    assert result.may_have_printed
    assert len(factory.requests) == 1  # never reconnected (TC-CN-09)
    assert len(transport.offered) == 1  # never rewritten


def test_failure_in_a_later_chunk_is_interrupted_not_unreachable() -> None:
    """R-05: data was sent before the failure, so the job is not 'unreachable'."""
    transport = MockTransport(writes=[16, MockFailure(error=TransportConnectionError)])
    printer, factory = make_printer(transport, chunk_size=16)
    job = printer.prepare(IMAGE)
    result = printer.print(job)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, INTERRUPTED)
    assert isinstance(result.error, TransportConnectionError)
    assert transport.written == job.payload[:16]
    assert len(factory.requests) == 1


def test_a_later_print_uses_a_new_connection() -> None:
    """Each hardware operation opens its own transport (decision 26); nothing is replayed."""
    first = MockTransport(writes=[MockFailure(error=TransportTimeoutError, ambiguous=True)])
    second = MockTransport()
    printer, factory = make_printer(first, second)
    job = printer.prepare(IMAGE)
    assert printer.print(job).outcome is PrintOutcome.UNKNOWN
    assert second.calls == []  # Prent did not retry on its own
    assert printer.print(job).outcome is PrintOutcome.SENT  # the application chose to
    assert first.closed
    assert second.closed
    assert [request.address.identifier for request in factory.requests] == [CONNECTION] * 2


# --- Configuration reaching the transport ------------------------------------------------------


def test_parsed_address_and_timeouts_reach_the_factory() -> None:
    """TC-CN-08: the driver passes its validated timeouts with the parsed address."""
    timeouts = TransportTimeouts(connect=1, write=2, read=3)
    printer, factory = make_printer(MockTransport(), timeouts=timeouts)
    printer.print_image(IMAGE)
    (request,) = factory.requests
    assert isinstance(request.address, TcpAddress)
    assert (request.address.host, request.address.port) == ("192.0.2.10", 9100)
    assert request.address.identifier == printer.config.connection == CONNECTION
    assert request.timeouts is timeouts


# --- Contract violations and cleanup ----------------------------------------------------------


class ZeroWriter(MockTransport):
    """A defective transport whose write accepts nothing and raises nothing."""

    def write(self, data: bytes | memoryview) -> int:
        super().write(data)
        return 0


def test_transport_contract_violation_is_unknown_and_interrupted() -> None:
    """A transport defect during a write is reported distinctly and conservatively."""
    transport = ZeroWriter()
    printer, factory = make_printer(transport)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, INTERRUPTED)
    assert isinstance(result.error, TransportContractError)
    assert len(transport.offered) == 1  # no loop, no resend
    assert len(factory.requests) == 1
    assert transport.closed


def test_close_failure_cannot_erase_an_interrupted_submission() -> None:
    transport = MockTransport(
        writes=[MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=3)],
        close_failure=MockFailure(error=TransportConnectionError, message="close failed"),
    )
    printer, _ = make_printer(transport)
    result = printer.print_image(IMAGE)
    assert (result.outcome, result.submission) == (PrintOutcome.UNKNOWN, INTERRUPTED)
    assert isinstance(result.error, TransportTimeoutError)
    assert any("close failed" in note for note in result.error.__notes__)


def test_close_failure_cannot_downgrade_a_completed_submission() -> None:
    transport = MockTransport(close_failure=MockFailure(error=TransportConnectionError))
    printer, _ = make_printer(transport)
    result = printer.print_image(IMAGE)
    assert result.submission is COMPLETED
    assert result.may_have_printed
