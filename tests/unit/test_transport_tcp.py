"""The TCP transport with controlled socket doubles (issue #13).

Name resolution, connection attempts, the shared connect deadline, write and read error mapping,
submission state (decision 35, D11-CERT), lifecycle and cleanup. A fake resolver, fake sockets
and a fake clock make every case deterministic: nothing here touches the network or DNS. Real
sockets are exercised in ``tests/integration/test_transport_tcp_loopback.py``.

Requirements: TC-CN-01, TC-CN-06, TC-CN-08, TC-CN-09, TC-CN-11, TC-CN-14, TC-ST-04, TC-ST-07.
"""

from __future__ import annotations

import errno
import socket
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import pytest

from prent import (
    ConfigurationError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
)
from prent.transports import (
    PollableTransport,
    ReadableTransport,
    TcpAddress,
    TcpTransport,
    Transmission,
    Transport,
    TransportFactory,
    TransportTimeouts,
    parse_connection,
    tcp_transport_factory,
)
from prent.transports import tcp as tcp_module

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
V4 = ("192.0.2.10", 9100)
V4_B = ("192.0.2.11", 9100)


# --- Doubles ----------------------------------------------------------------------------------


@dataclass
class Clock:
    """A monotonic clock that moves only when a double advances it."""

    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class FakeSocket:
    """A socket double. ``sends`` and ``recvs`` script one call each: a value or an exception."""

    clock: Clock
    connect_result: BaseException | None = None
    connect_takes: float = 0.0
    sends: deque[Any] = field(default_factory=deque)
    recvs: deque[Any] = field(default_factory=deque)
    close_error: OSError | None = None
    settimeout_error: OSError | None = None
    timeouts: list[float | None] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    sent: bytearray = field(default_factory=bytearray)
    closed: bool = False

    def settimeout(self, value: float | None) -> None:
        if self.settimeout_error is not None:
            raise self.settimeout_error
        self.timeouts.append(value)

    def connect(self, sockaddr: object) -> None:
        self.calls.append(f"connect {sockaddr}")
        self.clock.now += self.connect_takes
        if self.connect_result is not None:
            raise self.connect_result

    def send(self, data: memoryview) -> object:
        self.calls.append(f"send {len(data)}")
        step = self.sends.popleft() if self.sends else len(data)
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, int) and 0 < step <= len(data):
            self.sent += data[:step]
        return step

    def recv(self, size: int) -> bytes:
        self.calls.append(f"recv {size}")
        step = self.recvs.popleft()
        if isinstance(step, BaseException):
            raise step
        assert isinstance(step, bytes)
        return step[:size]

    def close(self) -> None:
        self.calls.append("close")
        self.closed = True
        if self.close_error is not None:
            raise self.close_error


@dataclass
class Network:
    """Installs a fake resolver, socket constructor and clock into the TCP module."""

    clock: Clock
    resolved: list[tuple[int, Any]] = field(default_factory=lambda: [(socket.AF_INET, V4)])
    resolve_error: OSError | None = None
    resolve_takes: float = 0.0
    sockets: deque[FakeSocket] = field(default_factory=deque)
    created: list[FakeSocket] = field(default_factory=list)
    lookups: list[tuple[Any, ...]] = field(default_factory=list)
    socket_error: OSError | None = None

    def getaddrinfo(self, host: str, port: int, **kwargs: Any) -> list[tuple[Any, ...]]:
        self.lookups.append((host, port, kwargs))
        self.clock.now += self.resolve_takes
        if self.resolve_error is not None:
            raise self.resolve_error
        return [
            (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)
            for family, sockaddr in self.resolved
        ]

    def create_socket(self, family: int, kind: int, proto: int) -> FakeSocket:
        if self.socket_error is not None and not self.created:
            error, self.socket_error = self.socket_error, None
            raise error
        sock = self.sockets.popleft() if self.sockets else FakeSocket(self.clock)
        self.created.append(sock)
        return sock

    def add(self, **kwargs: Any) -> FakeSocket:
        sock = FakeSocket(self.clock, **kwargs)
        self.sockets.append(sock)
        return sock


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch) -> Network:
    clock = Clock()
    network = Network(clock)
    monkeypatch.setattr(tcp_module, "_getaddrinfo", network.getaddrinfo)
    monkeypatch.setattr(tcp_module, "_create_socket", network.create_socket)
    monkeypatch.setattr(tcp_module, "_monotonic", clock)
    return network


def make(
    identifier: str = "tcp://192.0.2.10", *, connect: float = 5, write: float = 10, read: float = 5
) -> TcpTransport:
    return TcpTransport(
        TcpAddress(identifier), TransportTimeouts(connect=connect, write=write, read=read)
    )


def opened(net: Network, **socket_script: Any) -> tuple[TcpTransport, FakeSocket]:
    sock = net.add(**socket_script)
    transport = make()
    transport.open()
    return transport, sock


def script(values: Iterable[Any]) -> deque[Any]:
    return deque(values)


# --- Construction and the factory -------------------------------------------------------------


def test_construction_and_factory_perform_no_io(net: Network) -> None:
    """Construction performs no I/O: no lookup, no socket (TransportFactory contract)."""
    transport = make("tcp://printer.example:9101")
    factory_made = tcp_transport_factory(parse_connection("tcp://192.0.2.10"), TransportTimeouts())
    assert (net.lookups, net.created) == ([], [])
    assert not transport.is_open
    assert not transport.closed
    assert not factory_made.is_open


def test_transport_satisfies_the_protocols() -> None:
    transport = make()
    assert isinstance(transport, Transport)
    assert isinstance(transport, ReadableTransport)
    assert not isinstance(transport, PollableTransport)  # unchanged by decision 59
    factory: TransportFactory = tcp_transport_factory  # checked by mypy
    assert factory is tcp_transport_factory


def test_factory_returns_an_unopened_transport_with_the_address_and_timeouts() -> None:
    """TC-CN-01, TC-CN-14: the parsed address, default port included, reaches the transport."""
    address = parse_connection("tcp://printer.example")
    timeouts = TransportTimeouts(connect=1, write=2, read=3)
    transport = tcp_transport_factory(address, timeouts)
    assert isinstance(transport, TcpTransport)
    assert (transport.address, transport.timeouts) == (address, timeouts)
    assert transport.address.port == 9100


@pytest.mark.parametrize("identifier", ["usb://0x04f9:0x209d", "file:///dev/usb/lp0"])
def test_factory_rejects_other_schemes_before_any_io(identifier: str) -> None:
    with pytest.raises(ConfigurationError, match="only tcp://") as info:
        tcp_transport_factory(parse_connection(identifier), TransportTimeouts())
    assert info.value.submission is NOT_STARTED


def test_factory_rejects_unparsed_addresses() -> None:
    with pytest.raises(TypeError, match="parsed connection address"):
        tcp_transport_factory("tcp://192.0.2.10", TransportTimeouts())  # type: ignore[arg-type]


def test_constructor_rejects_wrong_argument_types() -> None:
    with pytest.raises(TypeError, match="TcpAddress"):
        TcpTransport(parse_connection("usb://0x04f9:0x209d"))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="TransportTimeouts"):
        TcpTransport(TcpAddress("tcp://192.0.2.10"), 5.0)  # type: ignore[arg-type]


def test_default_timeouts() -> None:
    assert TcpTransport(TcpAddress("tcp://192.0.2.10")).timeouts == TransportTimeouts()


def test_capabilities_for_an_ipv4_address() -> None:
    """TCP is bidirectional; every operation is bounded when no lookup is needed (TC-CN-08)."""
    capabilities = make().capabilities
    assert capabilities.reading is Support.SUPPORTED
    assert capabilities.timeouts is Support.SUPPORTED


def test_capabilities_for_a_host_name_report_unbounded_resolution() -> None:
    """Name resolution cannot be bounded with the standard library: timeouts not SUPPORTED."""
    capabilities = make("tcp://printer.example").capabilities
    assert capabilities.reading is Support.SUPPORTED
    assert capabilities.timeouts is Support.UNSUPPORTED


# --- Name resolution --------------------------------------------------------------------------


def test_ipv4_address_is_resolved_numerically(net: Network) -> None:
    """An IPv4 address never triggers a DNS lookup (AI_NUMERICHOST)."""
    transport, sock = opened(net)
    ((host, port, kwargs),) = net.lookups
    assert (host, port) == ("192.0.2.10", 9100)
    assert kwargs["flags"] == socket.AI_NUMERICHOST
    assert kwargs["type"] == socket.SOCK_STREAM
    assert kwargs["family"] == socket.AF_UNSPEC
    assert sock.calls == [f"connect {V4}"]
    transport.close()


def test_host_name_and_port_are_passed_to_the_resolver(net: Network) -> None:
    """TC-CN-01, TC-CN-14: host name and explicit port."""
    transport = make("tcp://printer.example:9101")
    transport.open()
    ((host, port, kwargs),) = net.lookups
    assert (host, port, kwargs["flags"]) == ("printer.example", 9101, 0)
    transport.close()


def test_resolution_failure_is_a_connection_error(net: Network) -> None:
    net.resolve_error = socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    transport = make("tcp://unknown.example")
    with pytest.raises(TransportConnectionError, match="could not resolve") as info:
        transport.open()
    assert info.value.submission is NOT_STARTED
    assert isinstance(info.value.__cause__, socket.gaierror)
    assert net.created == []
    assert transport.closed


def test_empty_resolution_is_a_connection_error(net: Network) -> None:
    net.resolved = []
    transport = make("tcp://printer.example")
    with pytest.raises(TransportConnectionError, match="no address") as info:
        transport.open()
    assert info.value.submission is NOT_STARTED
    assert transport.closed


def test_slow_resolution_is_reported_as_a_timeout_without_connecting(net: Network) -> None:
    """The connect limit includes resolution. The lookup cannot be interrupted, but an open whose
    lookup outlasted the limit fails as a timeout instead of connecting late."""
    net.resolve_takes = 7.0
    transport = make("tcp://printer.example", connect=5)
    with pytest.raises(TransportTimeoutError, match="no connection was attempted") as info:
        transport.open()
    assert info.value.submission is NOT_STARTED
    assert net.created == []
    assert transport.closed


def test_resolution_time_is_deducted_from_the_connect_budget(net: Network) -> None:
    net.resolve_takes = 2.0
    sock = net.add()
    transport = make("tcp://printer.example", connect=5)
    transport.open()
    assert sock.timeouts == [pytest.approx(3.0)]
    transport.close()


# --- Connecting -------------------------------------------------------------------------------


def test_successful_connection(net: Network) -> None:
    sock = net.add()
    transport = make(connect=5)
    transport.open()
    assert transport.is_open
    assert not transport.closed
    assert sock.timeouts == [5.0]
    transport.close()
    assert sock.closed
    assert transport.closed


def test_connection_refused(net: Network) -> None:
    refused = ConnectionRefusedError(errno.ECONNREFUSED, "refused")
    sock = net.add(connect_result=refused)
    transport = make()
    with pytest.raises(TransportConnectionError, match="could not connect") as info:
        transport.open()
    assert info.value.submission is NOT_STARTED
    assert info.value.__cause__ is refused
    assert sock.closed
    assert transport.closed


def test_connect_timeout(net: Network) -> None:
    sock = net.add(connect_result=TimeoutError("timed out"), connect_takes=5.0)
    transport = make(connect=5)
    with pytest.raises(TransportTimeoutError, match="within the connect timeout") as info:
        transport.open()
    assert info.value.submission is NOT_STARTED
    assert isinstance(info.value.__cause__, TimeoutError)
    assert sock.closed


@pytest.mark.parametrize(
    "error",
    [TimeoutError(errno.ETIMEDOUT, "timed out"), OSError(errno.ETIMEDOUT, "timed out")],
)
def test_operating_system_connect_timeout_is_a_timeout(net: Network, error: OSError) -> None:
    """ETIMEDOUT from the operating system, before Prent's own deadline, is still a timeout."""
    net.add(connect_result=error, connect_takes=1.0)
    with pytest.raises(TransportTimeoutError, match="timed out") as info:
        make(connect=5).open()
    assert info.value.submission is NOT_STARTED
    assert info.value.__cause__ is error


def test_addresses_share_one_deadline(net: Network) -> None:
    """The connect limit is never multiplied by the number of resolved addresses."""
    net.resolved = [(socket.AF_INET, V4), (socket.AF_INET, V4_B)]
    first = net.add(connect_result=ConnectionRefusedError(), connect_takes=3.0)
    second = net.add()
    transport = make("tcp://printer.example", connect=5)
    transport.open()
    assert first.timeouts == [5.0]
    assert second.timeouts == [pytest.approx(2.0)]
    assert first.closed
    assert not second.closed
    transport.close()


def test_an_address_that_exhausts_the_deadline_stops_the_attempts(net: Network) -> None:
    net.resolved = [(socket.AF_INET, V4), (socket.AF_INET, V4_B)]
    first = net.add(connect_result=TimeoutError("timed out"), connect_takes=5.0)
    with pytest.raises(TransportTimeoutError, match="1 of 2 addresses tried"):
        make("tcp://printer.example", connect=5).open()
    assert len(net.created) == 1
    assert first.closed


def test_every_address_refused(net: Network) -> None:
    net.resolved = [(socket.AF_INET, V4), (socket.AF_INET, V4_B)]
    last = ConnectionRefusedError(errno.ECONNREFUSED, "second refused")
    first = net.add(connect_result=ConnectionRefusedError(errno.ECONNREFUSED, "first refused"))
    second = net.add(connect_result=last)
    with pytest.raises(TransportConnectionError, match="2 of 2 addresses tried") as info:
        make("tcp://printer.example").open()
    assert info.value.__cause__ is last
    assert first.closed
    assert second.closed


def test_socket_creation_failure_moves_to_the_next_address(net: Network) -> None:
    """For example an IPv6 result on a host without IPv6 support."""
    net.resolved = [(socket.AF_INET6, ("2001:db8::1", 9100, 0, 0)), (socket.AF_INET, V4)]
    net.socket_error = OSError(errno.EAFNOSUPPORT, "address family not supported")
    sock = net.add()
    transport = make("tcp://printer.example")
    transport.open()
    assert net.created == [sock]
    transport.close()


def test_interruption_while_connecting_releases_the_socket(net: Network) -> None:
    sock = net.add(connect_result=KeyboardInterrupt())
    transport = make()
    with pytest.raises(KeyboardInterrupt):
        transport.open()
    assert sock.closed
    assert transport.closed


def test_close_failure_of_a_failed_attempt_does_not_hide_the_connect_error(net: Network) -> None:
    refused = ConnectionRefusedError()
    net.add(connect_result=refused, close_error=OSError("close failed"))
    with pytest.raises(TransportConnectionError) as info:
        make().open()
    assert info.value.__cause__ is refused


# --- Lifecycle --------------------------------------------------------------------------------


def test_open_twice_and_reopen_after_close_are_programming_errors(net: Network) -> None:
    """A transport never reconnects (TC-CN-09)."""
    transport, _ = opened(net)
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    transport.close()
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    assert len(net.created) == 1


def test_a_failed_open_cannot_be_retried_on_the_same_transport(net: Network) -> None:
    net.add(connect_result=ConnectionRefusedError())
    transport = make()
    with pytest.raises(TransportConnectionError):
        transport.open()
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    assert len(net.created) == 1


@pytest.mark.parametrize("operation", ["write", "read"])
def test_io_before_open_and_after_close_is_a_programming_error(
    net: Network, operation: str
) -> None:
    transport = make()

    def call() -> object:
        return transport.write(b"x") if operation == "write" else transport.read(1)

    with pytest.raises(RuntimeError, match="not opened"):
        call()
    transport.open()
    transport.close()
    with pytest.raises(RuntimeError, match="closed"):
        call()


def test_close_is_idempotent_and_without_open_does_nothing(net: Network) -> None:
    transport = make()
    transport.close()
    transport.close()
    assert transport.closed
    assert net.created == []
    with pytest.raises(RuntimeError):
        transport.open()


def test_context_manager_opens_and_closes(net: Network) -> None:
    sock = net.add()
    with make() as transport:
        assert transport.is_open
        assert transport.write(b"abc") == 3
    assert transport.closed
    assert sock.closed
    assert sock.calls == [f"connect {V4}", "send 3", "close"]


def test_context_manager_does_not_suppress_errors(net: Network) -> None:
    sock = net.add()
    with pytest.raises(KeyError), make():
        raise KeyError("boom")
    assert sock.closed


def test_close_failure_is_raised_once_and_releases_the_socket(net: Network) -> None:
    cause = OSError(errno.EIO, "close failed")
    transport, sock = opened(net, close_error=cause)
    with pytest.raises(TransportError, match="closing") as info:
        transport.close()
    assert info.value.__cause__ is cause
    assert info.value.submission is NOT_STARTED
    assert sock.closed
    assert transport.closed
    transport.close()  # idempotent: not raised again
    assert sock.calls.count("close") == 1


def test_close_failure_after_transfer_is_interrupted(net: Network) -> None:
    transport, _ = opened(net, close_error=OSError("close failed"))
    transport.write(b"job")
    with pytest.raises(TransportError) as info:
        transport.close()
    assert info.value.submission is INTERRUPTED


def test_close_failure_while_an_error_propagates_becomes_a_note(net: Network) -> None:
    """The original error and its submission state are kept (decision 34)."""
    net.add(close_error=OSError("close failed"))
    with pytest.raises(ValueError, match="original") as info, make():
        raise ValueError("original")
    assert any("closing the transport also failed" in note for note in info.value.__notes__)


def test_close_failure_without_a_propagating_error_is_raised(net: Network) -> None:
    net.add(close_error=OSError("close failed"))
    with pytest.raises(TransportError, match="closing"), make():
        pass


# --- Writing ----------------------------------------------------------------------------------


def test_write_returns_the_bytes_accepted_and_applies_the_write_timeout(net: Network) -> None:
    sock = net.add(sends=script([4]))
    transport = make(connect=5, write=7)
    transport.open()
    assert transport.write(b"0123456789") == 4
    assert transport.write(memoryview(b"456789")) == 6
    assert sock.timeouts == [5.0, 7.0, 7.0]
    assert bytes(sock.sent) == b"0123456789"
    transport.close()


def test_write_makes_exactly_one_send_call(net: Network) -> None:
    """No sendall: a partial write is reported, not completed behind the caller's back."""
    transport, sock = opened(net, sends=script([1]))
    assert transport.write(b"abc") == 1
    assert sock.calls[1:] == ["send 3"]
    transport.close()


@pytest.mark.parametrize("data", [bytearray(b"abc"), "abc", 3])
def test_write_rejects_other_types(net: Network, data: object) -> None:
    transport, sock = opened(net)
    with pytest.raises(TypeError, match="bytes or memoryview"):
        transport.write(data)  # type: ignore[arg-type]
    assert sock.sent == b""
    transport.close()


def test_write_rejects_a_memoryview_of_wider_items(net: Network) -> None:
    transport, _ = opened(net)
    with pytest.raises(TypeError, match="buffer of bytes"):
        transport.write(memoryview(b"abcd").cast("H"))
    transport.close()


def test_empty_write_is_a_programming_error(net: Network) -> None:
    transport, sock = opened(net)
    with pytest.raises(ValueError, match="empty"):
        transport.write(b"")
    assert sock.calls == [f"connect {V4}"]
    transport.close()


def test_first_write_timeout_is_interrupted(net: Network) -> None:
    """Once send() was invoked, a timeout is ambiguous, even on the first write (D11-CERT)."""
    transport, _ = opened(net, sends=script([TimeoutError("timed out")]))
    with pytest.raises(TransportTimeoutError, match="writing timed out") as info:
        transport.write(b"job")
    assert info.value.submission is INTERRUPTED
    assert isinstance(info.value.__cause__, TimeoutError)
    transport.close()


def test_failure_before_the_first_send_is_not_started(net: Network) -> None:
    """A write that fails before send() is invoked transferred nothing."""
    transport, sock = opened(net)
    sock.settimeout_error = OSError(errno.EBADF, "bad file descriptor")
    with pytest.raises(TransportError) as info:
        transport.write(b"job")
    assert info.value.submission is NOT_STARTED
    assert not any(call.startswith("send") for call in sock.calls)
    # Still nothing sent: a later failure on the connection stays NOT_STARTED as well.
    sock.settimeout_error = None
    sock.recvs.append(ConnectionResetError())
    with pytest.raises(TransportConnectionError) as later:
        transport.read(1)
    assert later.value.submission is NOT_STARTED
    transport.close()


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("timed out"),
        TimeoutError(errno.ETIMEDOUT, "connection timed out"),
        OSError(errno.ETIMEDOUT, "connection timed out"),
    ],
)
def test_python_and_operating_system_write_timeouts_are_timeouts(
    net: Network, error: OSError
) -> None:
    transport, _ = opened(net, sends=script([1, error]))
    transport.write(b"ab")
    with pytest.raises(TransportTimeoutError) as info:
        transport.write(b"b")
    assert info.value.submission is INTERRUPTED
    assert info.value.__cause__ is error
    transport.close()


def test_write_timeout_after_accepted_bytes_is_interrupted(net: Network) -> None:
    transport, _ = opened(net, sends=script([2, TimeoutError("timed out")]))
    assert transport.write(b"job") == 2
    with pytest.raises(TransportTimeoutError) as info:
        transport.write(b"b")
    assert info.value.submission is INTERRUPTED
    transport.close()


@pytest.mark.parametrize(
    "error",
    [
        ConnectionResetError(errno.ECONNRESET, "reset"),
        BrokenPipeError(errno.EPIPE, "broken pipe"),
        ConnectionAbortedError(errno.ECONNABORTED, "aborted"),
        OSError(errno.ENOTCONN, "not connected"),
        OSError(errno.ENETUNREACH, "network unreachable"),
    ],
)
def test_lost_connection_during_write(net: Network, error: OSError) -> None:
    transport, _ = opened(net, sends=script([1, error]))
    transport.write(b"ab")
    with pytest.raises(TransportConnectionError, match="lost while writing") as info:
        transport.write(b"b")
    assert not isinstance(info.value, TransportTimeoutError)
    assert info.value.submission is INTERRUPTED
    assert info.value.__cause__ is error
    transport.close()


def test_first_write_connection_loss_is_interrupted(net: Network) -> None:
    transport, _ = opened(net, sends=script([ConnectionResetError()]))
    with pytest.raises(TransportConnectionError) as info:
        transport.write(b"job")
    assert info.value.submission is INTERRUPTED
    transport.close()


def test_other_socket_errors_during_write(net: Network) -> None:
    """A generic OSError from the first send() is ambiguous too (D11-CERT)."""
    error = OSError(errno.ENOBUFS, "no buffer space")
    transport, _ = opened(net, sends=script([error]))
    with pytest.raises(TransportError, match="writing failed") as info:
        transport.write(b"job")
    assert type(info.value) is TransportError
    assert info.value.submission is INTERRUPTED
    assert info.value.__cause__ is error
    transport.close()


def test_zero_byte_send_is_a_connection_failure(net: Network) -> None:
    """send() returning 0 is a connection failure, and ambiguous."""
    transport, sock = opened(net, sends=script([0]))
    with pytest.raises(TransportConnectionError, match="treating the connection as failed") as info:
        transport.write(b"abc")
    assert type(info.value) is TransportConnectionError
    assert info.value.submission is INTERRUPTED
    sock.recvs.append(TimeoutError("timed out"))
    with pytest.raises(TransportTimeoutError) as later:
        transport.read(1)
    assert later.value.submission is INTERRUPTED
    transport.close()


@pytest.mark.parametrize("count", [4, -1, None, True, False, 1.0, "3"])
def test_impossible_send_count_is_a_contract_violation(net: Network, count: object) -> None:
    """An impossible count breaks send()'s contract; what was transmitted is unknown."""
    transport, sock = opened(net, sends=script([count]))
    with pytest.raises(TransportContractError, match="what was transmitted is unknown") as info:
        transport.write(b"abc")
    assert info.value.submission is INTERRUPTED
    # The connection stays INTERRUPTED for every later failure.
    sock.recvs.append(TimeoutError("timed out"))
    with pytest.raises(TransportTimeoutError) as later:
        transport.read(1)
    assert later.value.submission is INTERRUPTED
    transport.close()


def test_interruption_inside_send_makes_the_connection_ambiguous(net: Network) -> None:
    transport, sock = opened(net, sends=script([KeyboardInterrupt()]))
    with pytest.raises(KeyboardInterrupt):
        transport.write(b"job")
    sock.recvs.append(ConnectionResetError())
    with pytest.raises(TransportConnectionError) as info:
        transport.read(1)
    assert info.value.submission is INTERRUPTED
    transport.close()


# --- Reading ----------------------------------------------------------------------------------


def test_read_returns_available_bytes_and_applies_the_read_timeout(net: Network) -> None:
    sock = net.add(recvs=script([b"ab", b"cdef"]))
    transport = make(connect=5, read=3)
    transport.open()
    assert transport.read(10) == b"ab"
    assert transport.read(2) == b"cd"  # partial read: at most max_bytes
    assert sock.timeouts == [5.0, 3.0, 3.0]
    assert sock.calls[1:] == ["recv 10", "recv 2"]
    transport.close()


def test_read_asks_for_at_most_64_kib(net: Network) -> None:
    transport, sock = opened(net, recvs=script([b"x"]))
    assert transport.read(10**9) == b"x"
    assert sock.calls[-1] == "recv 65536"
    transport.close()


@pytest.mark.parametrize("max_bytes", [0, -1, 1.5, True, None])
def test_read_rejects_invalid_sizes(net: Network, max_bytes: object) -> None:
    transport, sock = opened(net)
    with pytest.raises(ValueError, match="max_bytes"):
        transport.read(max_bytes)  # type: ignore[arg-type]
    assert sock.calls == [f"connect {V4}"]
    transport.close()


def test_end_of_stream_is_a_connection_error_not_empty_bytes(net: Network) -> None:
    transport, _ = opened(net, recvs=script([b""]))
    with pytest.raises(TransportConnectionError, match="closed by the remote end") as info:
        transport.read(4)
    assert info.value.submission is NOT_STARTED
    transport.close()


def test_read_timeout(net: Network) -> None:
    transport, _ = opened(net, recvs=script([TimeoutError("timed out")]))
    with pytest.raises(TransportTimeoutError, match="reading timed out") as info:
        transport.read(4)
    assert info.value.submission is NOT_STARTED
    transport.close()


def test_read_failure_after_transfer_is_interrupted(net: Network) -> None:
    """Reading transmits nothing, but the connection already carried bytes (decision 35)."""
    transport, _ = opened(net, recvs=script([b"", ConnectionResetError()]))
    transport.write(b"job")
    with pytest.raises(TransportConnectionError) as info:
        transport.read(4)
    assert info.value.submission is INTERRUPTED
    with pytest.raises(TransportConnectionError, match="lost while reading"):
        transport.read(4)
    transport.close()


# --- Submission tracking through Transmission -------------------------------------------------


def test_transmission_continues_partial_writes(net: Network) -> None:
    transport, sock = opened(net, sends=script([3, 1, 4]))
    transmission = Transmission(transport, b"0123456789")
    transmission.send()
    assert transmission.state is COMPLETED
    assert bytes(sock.sent) == b"0123456789"
    assert sock.calls[1:] == ["send 10", "send 7", "send 6", "send 2"]
    transport.close()


def test_transmission_failure_on_the_first_write_is_interrupted(net: Network) -> None:
    transport, _ = opened(net, sends=script([ConnectionResetError()]))
    transmission = Transmission(transport, b"job")
    with pytest.raises(TransportConnectionError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.state is INTERRUPTED
    with pytest.raises(RuntimeError, match="never resends"):
        transmission.send()
    transport.close()


def test_transmission_failure_before_the_first_send_is_not_started(net: Network) -> None:
    transport, sock = opened(net)
    sock.settimeout_error = OSError(errno.EBADF, "bad file descriptor")
    transmission = Transmission(transport, b"job")
    with pytest.raises(TransportError) as info:
        transmission.send()
    assert info.value.submission is NOT_STARTED
    assert transmission.state is NOT_STARTED
    transport.close()


def test_transmission_failure_after_a_partial_write_is_interrupted(net: Network) -> None:
    transport, sock = opened(net, sends=script([2, TimeoutError("timed out")]))
    transmission = Transmission(transport, b"0123456789")
    with pytest.raises(TransportTimeoutError) as info:
        transmission.send()
    assert info.value.submission is INTERRUPTED
    assert transmission.bytes_sent == 2
    assert bytes(sock.sent) == b"01"
    transport.close()


def test_transmission_keeps_completed_after_a_read_failure(net: Network) -> None:
    transport, _ = opened(net, recvs=script([b""]))
    transmission = Transmission(transport, b"job")
    transmission.send()
    with pytest.raises(TransportConnectionError) as info:
        transmission.read(4)
    assert info.value.submission is COMPLETED
    transport.close()
