"""The scriptable mock transport (TC-PK-06).

Lifecycle and cleanup, recording, partial writes and reads, scripted failures with the
contract's connection rule, and determinism.
"""

import time

import pytest

from prent import (
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportError,
    TransportTimeoutError,
)
from prent.transports import PollableTransport, TransportTimeouts, parse_connection
from prent.transports.mock import MockFailure, MockTransport, MockTransportFactory, TransportRequest

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED

# --- Lifecycle and cleanup --------------------------------------------------------------------


def test_context_manager_opens_and_closes() -> None:
    transport = MockTransport()
    assert (transport.is_open, transport.closed) == (False, False)
    with transport as opened:
        assert opened is transport
        assert (transport.is_open, transport.closed) == (True, False)
        transport.write(b"abc")
    assert (transport.is_open, transport.closed) == (False, True)
    assert transport.calls == ["open", "write", "close"]


def test_context_manager_closes_on_error_and_does_not_suppress() -> None:
    transport = MockTransport()
    with pytest.raises(KeyError), transport:
        raise KeyError("boom")
    assert transport.closed
    assert transport.calls == ["open", "close"]


def test_transport_is_single_use() -> None:
    """A closed transport never reconnects (TC-CN-09)."""
    transport = MockTransport()
    with transport:
        pass
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    assert transport.calls == ["open", "close"]


def test_transport_cannot_be_opened_twice() -> None:
    transport = MockTransport()
    transport.open()
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()


def test_close_is_idempotent() -> None:
    transport = MockTransport()
    transport.open()
    transport.close()
    transport.close()
    assert transport.calls == ["open", "close"]


def test_close_before_open_prevents_opening() -> None:
    transport = MockTransport()
    transport.close()
    assert transport.closed
    assert transport.calls == []
    with pytest.raises(RuntimeError):
        transport.open()


@pytest.mark.parametrize("operation", ["write", "read"])
def test_io_requires_an_open_transport(operation: str) -> None:
    transport = MockTransport()
    with pytest.raises(RuntimeError, match="not opened"):
        _io(transport, operation)
    transport.open()
    transport.close()
    with pytest.raises(RuntimeError, match="closed"):
        _io(transport, operation)
    assert transport.calls == ["open", "close"]


def _io(transport: MockTransport, operation: str) -> object:
    return transport.write(b"x") if operation == "write" else transport.read(1)


def test_open_failure_leaves_the_transport_closed() -> None:
    """A connection failure before anything is sent is NOT_STARTED, with its cause chained."""
    cause = ConnectionRefusedError("refused")
    transport = MockTransport(
        open_failure=MockFailure(error=TransportConnectionError, cause=cause, message="refused")
    )
    with pytest.raises(TransportConnectionError) as info, transport:
        pass  # pragma: no cover - not reached
    assert info.value.submission is NOT_STARTED
    assert info.value.__cause__ is cause
    assert transport.closed
    assert transport.calls == ["open"]


def test_close_failure_is_raised_when_nothing_else_failed() -> None:
    transport = MockTransport(close_failure=MockFailure(error=TransportConnectionError))
    with pytest.raises(TransportConnectionError) as info, transport:
        pass
    assert info.value.submission is NOT_STARTED
    assert transport.closed


def test_close_failure_after_writing_is_interrupted() -> None:
    transport = MockTransport(close_failure=MockFailure())
    with pytest.raises(TransportError) as info, transport:
        transport.write(b"abc")
    assert info.value.submission is INTERRUPTED


def test_close_failure_does_not_replace_the_propagating_error() -> None:
    """The original error, and so its submission state, is kept; the close error is a note."""
    transport = MockTransport(
        writes=[MockFailure(error=TransportTimeoutError, ambiguous=True)],
        close_failure=MockFailure(message="close failed"),
    )
    with pytest.raises(TransportTimeoutError) as info, transport:
        transport.write(b"abc")
    assert info.value.submission is INTERRUPTED
    assert any("close failed" in note for note in info.value.__notes__)
    assert transport.closed


# --- Writing ----------------------------------------------------------------------------------


def test_writes_are_recorded() -> None:
    transport = MockTransport()
    with transport:
        assert transport.write(b"abc") == 3
        assert transport.write(memoryview(b"defg")[1:]) == 3
    assert transport.written == b"abcefg"
    assert transport.received == b"abcefg"
    assert transport.offered == [b"abc", b"efg"]


def test_scripted_partial_writes() -> None:
    transport = MockTransport(writes=[2, 1, 10])
    with transport:
        assert transport.write(b"abcd") == 2
        assert transport.write(b"cd") == 1
        assert transport.write(b"d") == 1
        assert transport.write(b"rest") == 4  # script used up: accept everything
    assert transport.written == b"abcdrest"
    assert transport.unused_writes == 0


def test_confirmed_write_failure_before_any_transfer_is_not_started() -> None:
    transport = MockTransport(writes=[MockFailure(error=TransportConnectionError)])
    with pytest.raises(TransportConnectionError) as info, transport:
        transport.write(b"abc")
    assert info.value.submission is NOT_STARTED
    assert transport.written == b""
    assert transport.received == b""


def test_confirmed_write_failure_after_a_transfer_is_interrupted() -> None:
    """The connection rule: once a byte was accepted, nothing on the connection is certain."""
    transport = MockTransport(writes=[3, MockFailure(error=TransportConnectionError)])
    transport.open()
    transport.write(b"abc")
    with pytest.raises(TransportConnectionError) as info:
        transport.write(b"def")
    assert info.value.submission is INTERRUPTED
    assert transport.written == b"abc"


@pytest.mark.parametrize(("delivered", "received"), [(0, b""), (2, b"ab"), (None, b"abcd")])
def test_ambiguous_write_failure(delivered: int | None, received: bytes) -> None:
    """None, some or all of an ambiguous write may reach the printer; it is INTERRUPTED."""
    failure = MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=delivered)
    transport = MockTransport(writes=[failure])
    with pytest.raises(TransportTimeoutError) as info, transport:
        transport.write(b"abcd")
    assert info.value.submission is INTERRUPTED
    assert transport.written == b""
    assert transport.received == received


def test_empty_and_wrongly_typed_writes_are_rejected() -> None:
    transport = MockTransport()
    with transport:
        with pytest.raises(ValueError, match="empty"):
            transport.write(b"")
        with pytest.raises(TypeError):
            transport.write("abc")  # type: ignore[arg-type]
    assert transport.offered == []


# --- Reading ----------------------------------------------------------------------------------


def test_scripted_reads_and_partial_reads() -> None:
    transport = MockTransport(reads=[b"abcdef", b"gh"])
    with transport:
        assert transport.read(4) == b"abcd"
        assert transport.read(4) == b"ef"
        assert transport.read(1) == b"g"
        assert transport.read(10) == b"h"
    assert transport.unused_reads == 0


def test_polling_shares_the_read_script_and_returns_nothing_on_silence() -> None:
    silence = MockFailure(error=TransportTimeoutError)
    transport = MockTransport(reads=[b"abcd", silence, b"ef"])
    transport.open()
    assert isinstance(transport, PollableTransport)
    assert transport.poll(3, 0.01) == b"abc"  # partial, like read
    assert transport.poll(3, 0.01) == b"d"
    assert transport.poll(3, 0.01) == b""  # the scripted silence is consumed
    assert transport.read(3) == b"ef"
    assert transport.poll(3, 0.01) == b""  # the script is used up
    assert transport.unused_reads == 0
    assert transport.calls == ["open", "poll", "poll", "poll", "read", "poll"]


def test_polling_raises_other_scripted_failures() -> None:
    transport = MockTransport(reads=[MockFailure(error=TransportConnectionError)])
    transport.open()
    with pytest.raises(TransportConnectionError) as info:
        transport.poll(4, 0.01)
    assert info.value.submission is SubmissionState.NOT_STARTED


@pytest.mark.parametrize(("max_bytes", "timeout"), [(0, 0.01), (4, 0), (4, float("nan"))])
def test_invalid_poll_arguments_are_rejected(max_bytes: int, timeout: float) -> None:
    transport = MockTransport()
    transport.open()
    with pytest.raises(ValueError, match=r"max_bytes|timeout"):
        transport.poll(max_bytes, timeout)


@pytest.mark.parametrize("reading", [Support.UNSUPPORTED, Support.UNKNOWN])
def test_write_only_mock_cannot_be_polled(reading: Support) -> None:
    transport = MockTransport(reading=reading)
    transport.open()
    with pytest.raises(RuntimeError, match="before polling"):
        transport.poll(4, 0.01)


def test_reading_past_the_script_times_out() -> None:
    """No scripted data behaves as no data within the read timeout, without sleeping."""
    transport = MockTransport()
    with pytest.raises(TransportTimeoutError) as info, transport:
        transport.read(1)
    assert info.value.submission is NOT_STARTED


def test_read_failure_after_writing_is_interrupted() -> None:
    transport = MockTransport(reads=[MockFailure(error=TransportConnectionError)])
    transport.open()
    transport.write(b"job")
    with pytest.raises(TransportConnectionError) as info:
        transport.read(4)
    assert info.value.submission is INTERRUPTED


@pytest.mark.parametrize("reading", [Support.UNSUPPORTED, Support.UNKNOWN])
def test_write_only_mock_cannot_be_read(reading: Support) -> None:
    transport = MockTransport(reading=reading)
    assert transport.capabilities.reading is reading
    with transport, pytest.raises(RuntimeError, match=r"capabilities\.reading"):
        transport.read(1)


@pytest.mark.parametrize("max_bytes", [0, -1, True, 1.5])
def test_invalid_read_size_is_rejected(max_bytes: object) -> None:
    with MockTransport() as transport, pytest.raises(ValueError, match="max_bytes"):
        transport.read(max_bytes)  # type: ignore[arg-type]


# --- Script validation ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"writes": [0]},
        {"writes": [True]},
        {"writes": [b"x"]},
        {"reads": [b""]},
        {"reads": ["text"]},
        {"reads": [MockFailure(ambiguous=True)]},
        {"open_failure": MockFailure(ambiguous=True)},
        {"close_failure": TransportError("x", submission=NOT_STARTED)},
    ],
)
def test_malformed_scripts_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises((TypeError, ValueError)):
        MockTransport(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"error": ValueError},
        {"error": TransportError("x", submission=NOT_STARTED)},
        {"delivered": 1},
        {"ambiguous": True, "delivered": -1},
        {"ambiguous": True, "delivered": True},
        {"ambiguous": 1},
        {"cause": "not an exception"},
    ],
)
def test_malformed_failures_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises((TypeError, ValueError)):
        MockFailure(**kwargs)  # type: ignore[arg-type]


# --- Factory ----------------------------------------------------------------------------------


def test_factory_hands_out_transports_in_order_and_records_requests() -> None:
    """Dependency injection: a driver receives the factory and asks it for each connection."""
    first, second = MockTransport(), MockTransport()
    factory = MockTransportFactory(first, second)
    address, timeouts = parse_connection("tcp://10.0.0.5"), TransportTimeouts(read=1)
    assert factory(address, timeouts) is first
    assert factory(address, TransportTimeouts()) is second
    assert factory.requests[0] == TransportRequest(address, timeouts)
    assert factory.transports == (first, second)
    with pytest.raises(RuntimeError, match="no scripted transport left"):
        factory(address, timeouts)
    assert len(factory.requests) == 3


def test_factory_checks_its_arguments() -> None:
    factory = MockTransportFactory(MockTransport())
    with pytest.raises(TypeError):
        factory("tcp://10.0.0.5", TransportTimeouts())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        factory(parse_connection("tcp://10.0.0.5"), 5.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        MockTransportFactory(object())  # type: ignore[arg-type]


# --- Determinism ------------------------------------------------------------------------------


def test_mock_never_sleeps(monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeouts are simulated: the mock never waits."""

    def forbidden(*args: object) -> None:
        raise AssertionError("the mock must not sleep")

    monkeypatch.setattr(time, "sleep", forbidden)
    transport = MockTransport(writes=[MockFailure(error=TransportTimeoutError, ambiguous=True)])
    with pytest.raises(TransportTimeoutError), transport:
        transport.write(b"x")
    with pytest.raises(TransportTimeoutError), MockTransport() as reader:
        reader.read(1)
