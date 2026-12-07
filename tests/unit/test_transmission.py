"""Job-level transmission tracking: submission certainty and partial I/O.

TC-ST-04, TC-CN-09, MG-04, MG-06. These tests separate *operations* (one write, one read) from
the *job*: a successful write does not complete a multi-write job, and a failed read does not
erase what was already sent.
"""

from types import TracebackType

import pytest

from prent import (
    DriverContractError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
)
from prent.transports import Transmission, TransportCapabilities
from prent.transports.mock import MockFailure, MockTransport

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
PAYLOAD = bytes(range(10))


def opened(transport: MockTransport) -> MockTransport:
    transport.open()
    return transport


# --- Successful transmission ------------------------------------------------------------------


def test_whole_payload_in_one_write() -> None:
    transport = opened(MockTransport())
    transmission = Transmission(transport, PAYLOAD)
    assert transmission.state is NOT_STARTED
    transmission.send()
    assert transmission.state is COMPLETED
    assert (transmission.bytes_sent, transmission.remaining_bytes) == (10, 0)
    assert transmission.total_bytes == 10
    assert not transmission.failed
    assert transport.written == PAYLOAD


def test_partial_writes_continue_from_the_first_unaccepted_byte() -> None:
    """Continuing a known partial write is not a retransmission: no byte is offered twice."""
    transport = opened(MockTransport(writes=[3, 1, 4]))
    transmission = Transmission(transport, PAYLOAD)
    transmission.send()
    assert transport.offered == [PAYLOAD, PAYLOAD[3:], PAYLOAD[4:], PAYLOAD[8:]]
    assert transport.written == PAYLOAD
    assert transport.received == PAYLOAD
    assert transmission.state is COMPLETED


def test_a_successful_write_does_not_complete_a_multi_write_job() -> None:
    transport = opened(MockTransport())
    transmission = Transmission(transport, PAYLOAD)
    transmission.send(4)
    assert transmission.state is INTERRUPTED
    assert transmission.bytes_sent == 4
    transmission.send(6)
    assert transmission.state is COMPLETED
    assert transport.offered == [PAYLOAD[:4], PAYLOAD[4:]]


def test_send_size_with_partial_writes_stops_at_the_requested_end() -> None:
    transport = opened(MockTransport(writes=[2]))
    transmission = Transmission(transport, PAYLOAD)
    transmission.send(5)
    assert transport.offered == [PAYLOAD[:5], PAYLOAD[2:5]]
    assert transmission.bytes_sent == 5


@pytest.mark.parametrize("size", [0, -1, 11, True, 2.0])
def test_invalid_send_sizes_are_rejected(size: object) -> None:
    transport = opened(MockTransport())
    with pytest.raises(ValueError, match="size"):
        Transmission(transport, PAYLOAD).send(size)  # type: ignore[arg-type]
    assert transport.offered == []


def test_sending_after_completion_is_rejected() -> None:
    transmission = Transmission(opened(MockTransport()), PAYLOAD)
    transmission.send()
    with pytest.raises(ValueError, match="already been sent"):
        transmission.send()


@pytest.mark.parametrize(
    ("payload", "error"), [(b"", ValueError), (bytearray(b"x"), TypeError), ("x", TypeError)]
)
def test_payload_must_be_non_empty_bytes(payload: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        Transmission(MockTransport(), payload)  # type: ignore[arg-type]


# --- Failures during writing ------------------------------------------------------------------


def test_confirmed_failure_of_the_first_write_is_not_started() -> None:
    """Zero-byte transmission is established, so the job did not print (MG-04)."""
    transport = opened(MockTransport(writes=[MockFailure(error=TransportConnectionError)]))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportConnectionError) as info:
        transmission.send()
    assert info.value.submission is NOT_STARTED
    assert transmission.state is NOT_STARTED
    assert transmission.failed


@pytest.mark.parametrize(("delivered", "received"), [(0, b""), (3, PAYLOAD[:3]), (None, PAYLOAD)])
def test_ambiguous_failure_of_the_first_write_is_interrupted(
    delivered: int | None, received: bytes
) -> None:
    """A first-write failure is ambiguous unless zero bytes are established: none, some or all
    of the job may have reached the printer."""
    failure = MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=delivered)
    transport = opened(MockTransport(writes=[failure]))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportTimeoutError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.state is INTERRUPTED
    assert transmission.bytes_sent == 0
    assert transport.received == received


def test_bytes_written_before_the_job_do_not_count_as_job_data() -> None:
    """Issue #43: another write on the connection first (a status request), then the job's
    first write is confirmed to transfer nothing. The connection's error says INTERRUPTED; the
    call's own certainty keeps the job NOT_STARTED."""
    transport = opened(MockTransport(writes=[3, MockFailure(error=TransportConnectionError)]))
    Transmission(transport, b"iS").send()
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportConnectionError) as info:
        transmission.send()
    assert info.value.submission is NOT_STARTED
    assert isinstance(info.value.__cause__, TransportConnectionError)
    assert info.value.__cause__.submission is INTERRUPTED  # the connection's own state
    assert info.value.__cause__.call_transferred_nothing
    assert transmission.state is NOT_STARTED
    assert transmission.classify(info.value) is info.value


@pytest.mark.parametrize("delivered", [0, 2, None])
def test_an_ambiguous_job_write_after_other_bytes_is_interrupted(delivered: int | None) -> None:
    failure = MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=delivered)
    transport = opened(MockTransport(writes=[3, failure]))
    Transmission(transport, b"iS").send()
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportTimeoutError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.state is INTERRUPTED


def test_a_confirmed_call_failure_after_job_bytes_is_interrupted() -> None:
    transport = opened(MockTransport(writes=[4, MockFailure(error=TransportConnectionError)]))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportConnectionError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.bytes_sent == 4


def test_classify_uses_the_per_call_indicator() -> None:
    error = TransportError("nothing", submission=INTERRUPTED, call_transferred_nothing=True)
    classified = Transmission(MockTransport(), PAYLOAD).classify(error)
    assert classified.submission is NOT_STARTED
    assert classified.__cause__ is error


@pytest.mark.parametrize("value", [None, 0, 1, "yes"])
def test_the_per_call_indicator_must_be_a_bool(value: object) -> None:
    with pytest.raises(TypeError):
        TransportError("x", submission=INTERRUPTED, call_transferred_nothing=value)  # type: ignore[arg-type]


def test_the_per_call_indicator_claims_nothing_by_default() -> None:
    assert not TransportTimeoutError("x", submission=INTERRUPTED).call_transferred_nothing


def test_failure_after_a_partial_write_is_interrupted() -> None:
    transport = opened(MockTransport(writes=[4, MockFailure(error=TransportConnectionError)]))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportConnectionError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.bytes_sent == 4
    assert transport.written == PAYLOAD[:4]


class OperationScoped:
    """A transport that reports each write's own state, ignoring earlier writes.

    It breaks the contract's connection rule on purpose, to show that the job-level state does
    not depend on it: an operation that sent nothing does not make the job NOT_STARTED.
    """

    capabilities = TransportCapabilities(reading=Support.UNSUPPORTED, timeouts=Support.SUPPORTED)

    def __init__(self) -> None:
        self.writes = 0

    def open(self) -> None: ...

    def close(self) -> None: ...

    def write(self, data: bytes | memoryview) -> int:
        self.writes += 1
        if self.writes == 1:
            return len(data)
        raise TransportConnectionError("lost", submission=NOT_STARTED)

    def __enter__(self) -> "OperationScoped":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


def test_an_operation_that_sent_nothing_does_not_reset_the_job() -> None:
    """Operation state is not job state: after job bytes were sent, the job is INTERRUPTED."""
    transmission = Transmission(OperationScoped(), PAYLOAD)
    transmission.send(5)
    with pytest.raises(TransportConnectionError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert isinstance(info.value.__cause__, TransportConnectionError)
    assert info.value.__cause__.submission is NOT_STARTED
    assert "5 of 10 job bytes" in str(info.value)


def test_a_failed_transmission_is_never_resumed() -> None:
    """TC-CN-09, MG-06: after a failed write nothing is written again."""
    failure = MockFailure(error=TransportTimeoutError, ambiguous=True)
    transport = opened(MockTransport(writes=[failure]))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportTimeoutError):
        transmission.send()
    with pytest.raises(RuntimeError, match="never resends"):
        transmission.send()
    assert transport.offered == [PAYLOAD]
    assert transport.calls == ["open", "write"]


def test_even_a_confirmed_failure_ends_the_transmission() -> None:
    transport = opened(MockTransport(writes=[MockFailure()]))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportError):
        transmission.send()
    with pytest.raises(RuntimeError):
        transmission.send()
    assert transport.calls == ["open", "write"]


class Misbehaving(MockTransport):
    """A transport whose write returns the scripted *results* in turn, or raises *exception*."""

    def __init__(self, *results: object, exception: BaseException | None = None) -> None:
        super().__init__()
        self.results, self.exception = list(results), exception
        self.write_calls = 0

    def write(self, data: bytes | memoryview) -> int:
        self.write_calls += 1
        if self.exception is not None:
            raise self.exception
        return self.results.pop(0)  # type: ignore[return-value]


INVALID_COUNTS = [0, -1, -10, 11, True, False, None, 2.0, "3", b"3"]


@pytest.mark.parametrize("result", INVALID_COUNTS)
def test_invalid_write_counts_are_contract_violations(result: object) -> None:
    """Zero for non-empty data, negative, too large or not an int (bool included): a defect,
    reported as TransportContractError, never looped on, never completed, never resent."""
    transport = Misbehaving(result)
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportContractError, match="contract violation") as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED  # conservative: the write may have transferred
    assert transport.write_calls == 1  # no loop
    assert transmission.state is INTERRUPTED  # never COMPLETED
    assert transmission.bytes_sent == 0
    assert transmission.failed
    with pytest.raises(RuntimeError, match="never resends"):
        transmission.send()
    assert transport.write_calls == 1  # no retransmission


@pytest.mark.parametrize("result", INVALID_COUNTS)
def test_contract_violation_after_a_partial_write_keeps_the_count(result: object) -> None:
    transport = Misbehaving(4, result)
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportContractError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert (transmission.bytes_sent, transport.write_calls) == (4, 2)


def test_a_count_above_the_offered_chunk_does_not_complete_the_job() -> None:
    """A count larger than the offered data is rejected, even if it would reach the payload end."""
    transport = Misbehaving(10)
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportContractError):
        transmission.send(4)
    assert transmission.state is INTERRUPTED
    assert transmission.bytes_sent == 0


def test_contract_violations_are_distinct_from_operational_errors() -> None:
    assert issubclass(TransportContractError, TransportError)
    for operational in (TransportError, TransportConnectionError, TransportTimeoutError):
        assert not issubclass(operational, TransportContractError)
    transport = opened(MockTransport(writes=[MockFailure(error=TransportTimeoutError)]))
    with pytest.raises(TransportTimeoutError) as info:
        Transmission(transport, PAYLOAD).send()
    assert not isinstance(info.value, TransportContractError)


@pytest.mark.parametrize("exception", [OSError("raw"), KeyboardInterrupt()])
def test_unexpected_exceptions_during_a_write_propagate_and_are_ambiguous(
    exception: BaseException,
) -> None:
    transmission = Transmission(Misbehaving(exception=exception), PAYLOAD)
    with pytest.raises(type(exception)) as info:
        transmission.send()
    assert info.value is exception
    assert transmission.state is INTERRUPTED
    assert transmission.failed


# --- Reading ----------------------------------------------------------------------------------


def test_reads_return_partial_data() -> None:
    transport = opened(MockTransport(reads=[b"ab", b"cd"]))
    transmission = Transmission(transport, PAYLOAD)
    transmission.send()
    assert transmission.read(4) == b"ab"
    assert transmission.read(4) == b"cd"
    assert transmission.state is COMPLETED


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (TransportTimeoutError, TransportTimeoutError),
        (TransportConnectionError, TransportConnectionError),
    ],
)
def test_a_read_failure_keeps_a_completed_transmission(
    error: type[TransportError], kind: type[TransportError]
) -> None:
    """A read failure never erases knowledge of transmitted data: the job stays COMPLETED."""
    transport = opened(MockTransport(reads=[MockFailure(error=error)]))
    transmission = Transmission(transport, PAYLOAD)
    transmission.send()
    with pytest.raises(kind) as info:
        transmission.read(4)
    assert type(info.value) is kind
    assert info.value.submission is COMPLETED
    assert isinstance(info.value.__cause__, TransportError)
    assert info.value.__cause__.submission is INTERRUPTED  # the transport's connection view
    assert transmission.state is COMPLETED


def test_a_read_failure_after_a_partial_transmission_is_interrupted() -> None:
    transport = opened(MockTransport())
    transmission = Transmission(transport, PAYLOAD)
    transmission.send(3)
    with pytest.raises(TransportTimeoutError) as info:
        transmission.read(1)
    assert info.value.submission is INTERRUPTED


def test_a_read_failure_before_sending_is_not_started() -> None:
    transport = opened(MockTransport())
    with pytest.raises(TransportTimeoutError) as info:
        Transmission(transport, PAYLOAD).read(1)
    assert info.value.submission is NOT_STARTED


def test_reading_a_write_only_transport_before_sending() -> None:
    transmission = Transmission(opened(MockTransport(reading=Support.UNSUPPORTED)), PAYLOAD)
    with pytest.raises(UnsupportedCapabilityError) as info:
        transmission.read(1)
    assert info.value.support is Support.UNSUPPORTED


def test_reading_a_write_only_transport_after_sending_keeps_the_job_state() -> None:
    """A driver defect after transmission must not look like a failure before it."""
    transport = opened(MockTransport(reading=Support.UNKNOWN))
    transmission = Transmission(transport, PAYLOAD)
    transmission.send()
    with pytest.raises(DriverContractError) as info:
        transmission.read(1)
    assert info.value.submission is COMPLETED
    assert transport.calls == ["open", "write"]


class BadReader(MockTransport):
    def __init__(self, result: object) -> None:
        super().__init__()
        self.result = result

    def read(self, max_bytes: int) -> bytes:
        return self.result  # type: ignore[return-value]


@pytest.mark.parametrize("result", [b"", b"toolong", "text", bytearray(b"ab"), None])
def test_invalid_read_results_are_transport_errors(result: object) -> None:
    transmission = Transmission(opened(BadReader(result)), PAYLOAD)
    transmission.send()
    with pytest.raises(TransportContractError, match="contract violation") as info:
        transmission.read(4)
    assert info.value.submission is COMPLETED


@pytest.mark.parametrize("max_bytes", [0, -1, True])
def test_invalid_read_sizes_are_rejected(max_bytes: object) -> None:
    transmission = Transmission(opened(MockTransport()), PAYLOAD)
    with pytest.raises(ValueError, match="max_bytes"):
        transmission.read(max_bytes)  # type: ignore[arg-type]


# --- Polling between parts of a job (decision 59, issue #47) -----------------------------------

SILENCE = MockFailure(error=TransportTimeoutError)


def test_polls_between_parts_return_data_or_nothing_and_keep_the_state() -> None:
    transport = opened(MockTransport(reads=[b"ab", SILENCE]))
    transmission = Transmission(transport, PAYLOAD)
    assert transmission.can_poll
    transmission.send(4)
    assert transmission.poll(4, 0.01) == b"ab"
    assert transmission.poll(4, 0.01) == b""  # nothing arrived: not a failure
    assert transmission.state is INTERRUPTED
    transmission.send()
    assert transmission.poll(4, 0.01) == b""
    assert transmission.state is COMPLETED
    assert transport.calls == ["open", "write", "poll", "poll", "write", "poll"]


@pytest.mark.parametrize(
    ("sent", "state"), [(0, NOT_STARTED), (3, INTERRUPTED), (len(PAYLOAD), COMPLETED)]
)
def test_a_poll_failure_carries_the_job_state(sent: int, state: SubmissionState) -> None:
    transport = opened(MockTransport(reads=[MockFailure(error=TransportConnectionError)]))
    transmission = Transmission(transport, PAYLOAD)
    if sent:
        transmission.send(sent)
    with pytest.raises(TransportConnectionError) as info:
        transmission.poll(4, 0.01)
    assert info.value.submission is state
    assert transmission.state is state


class Readable:
    """A readable transport without ``poll``."""

    def __init__(self, reading: Support = Support.SUPPORTED) -> None:
        self.inner = opened(MockTransport(reading=reading))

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

    def __enter__(self) -> "Readable":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


def test_a_transport_without_poll_cannot_be_polled() -> None:
    transmission = Transmission(Readable(), PAYLOAD)
    assert not transmission.can_poll
    with pytest.raises(TypeError, match="no poll"):
        transmission.poll(4, 0.01)


@pytest.mark.parametrize("reading", [Support.UNSUPPORTED, Support.UNKNOWN])
def test_an_unreadable_transport_cannot_be_polled(reading: Support) -> None:
    transmission = Transmission(opened(MockTransport(reading=reading)), PAYLOAD)
    assert not transmission.can_poll
    with pytest.raises(UnsupportedCapabilityError):
        transmission.poll(4, 0.01)
    transmission.send(3)
    with pytest.raises(DriverContractError) as info:
        transmission.poll(4, 0.01)
    assert info.value.submission is INTERRUPTED


class BadPoller(MockTransport):
    def __init__(self, result: object) -> None:
        super().__init__()
        self.result = result

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        return self.result  # type: ignore[return-value]


@pytest.mark.parametrize("result", [b"toolong", "text", bytearray(b"ab"), None])
def test_invalid_poll_results_are_transport_errors(result: object) -> None:
    transmission = Transmission(opened(BadPoller(result)), PAYLOAD)
    transmission.send(2)
    with pytest.raises(TransportContractError, match="contract violation") as info:
        transmission.poll(4, 0.01)
    assert info.value.submission is INTERRUPTED


@pytest.mark.parametrize(
    ("max_bytes", "timeout"),
    [(0, 0.01), (True, 0.01), (4, 0), (4, -1), (4, float("inf")), (4, float("nan")), (4, True)],
)
def test_invalid_poll_arguments_are_rejected(max_bytes: object, timeout: object) -> None:
    transmission = Transmission(opened(MockTransport()), PAYLOAD)
    with pytest.raises(ValueError, match=r"max_bytes|timeout"):
        transmission.poll(max_bytes, timeout)  # type: ignore[arg-type]


# --- Classifying errors from outside send and read --------------------------------------------


def test_open_errors_are_classified_unchanged() -> None:
    transport = MockTransport(open_failure=MockFailure(error=TransportConnectionError))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportConnectionError) as info:
        transport.open()
    assert transmission.classify(info.value) is info.value
    assert info.value.submission is NOT_STARTED


def test_close_error_after_completion_is_completed() -> None:
    transport = MockTransport(close_failure=MockFailure(error=TransportConnectionError))
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportConnectionError) as info, transport:
        transmission.send()
    assert info.value.submission is INTERRUPTED  # the transport's view of the connection
    classified = transmission.classify(info.value)
    assert type(classified) is TransportConnectionError
    assert classified.submission is COMPLETED
    assert classified.__cause__ is info.value
    assert transmission.classify(classified) is classified


def test_classifying_an_ambiguous_error_without_job_bytes_is_interrupted() -> None:
    error = TransportError("lost", submission=INTERRUPTED)
    assert Transmission(MockTransport(), PAYLOAD).classify(error) is error


def test_a_transport_error_never_makes_an_unsent_job_completed() -> None:
    error = TransportError("odd", submission=COMPLETED)
    classified = Transmission(MockTransport(), PAYLOAD).classify(error)
    assert classified.submission is INTERRUPTED


def test_classify_preserves_the_error_kind() -> None:
    transmission = Transmission(opened(MockTransport()), PAYLOAD)
    transmission.send()
    for kind in (TransportError, TransportConnectionError, TransportTimeoutError):
        classified = transmission.classify(kind("x", submission=INTERRUPTED))
        assert type(classified) is kind
        assert classified.submission is COMPLETED


# --- Cleanup never erases or downgrades certainty ---------------------------------------------


@pytest.mark.parametrize("close_state", [NOT_STARTED, INTERRUPTED])
def test_close_errors_cannot_downgrade_a_completed_job(close_state: SubmissionState) -> None:
    transmission = Transmission(opened(MockTransport()), PAYLOAD)
    transmission.send()
    classified = transmission.classify(TransportError("close failed", submission=close_state))
    assert classified.submission is COMPLETED


@pytest.mark.parametrize("close_state", [NOT_STARTED, INTERRUPTED])
def test_close_errors_cannot_downgrade_an_interrupted_job(close_state: SubmissionState) -> None:
    transmission = Transmission(opened(MockTransport()), PAYLOAD)
    transmission.send(3)
    classified = transmission.classify(TransportError("close failed", submission=close_state))
    assert classified.submission is INTERRUPTED


def test_a_close_failure_keeps_the_write_error_and_its_state() -> None:
    """The propagating write error survives; the close failure becomes a note, not a new error."""
    transport = MockTransport(
        writes=[MockFailure(error=TransportTimeoutError, ambiguous=True)],
        close_failure=MockFailure(error=TransportConnectionError, message="close failed"),
    )
    transmission = Transmission(transport, PAYLOAD)
    with pytest.raises(TransportTimeoutError) as info, transport:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.classify(info.value) is info.value
    assert any("close failed" in note for note in info.value.__notes__)
