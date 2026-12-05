"""The TCP transport against local loopback servers (issue #13, TC-CN-06 by local server).

Real sockets on 127.0.0.1 only: no external network, DNS or printer. The servers are plain
sockets, sometimes read by a helper thread, and only ever accept one connection. Timing is
never asserted; timeouts that are expected to expire are short, and timeouts that are not
expected to expire are generous.

What this establishes: the transport's behaviour on the operating system's TCP stack. It does
not establish compatibility with any printer, and transmitted bytes are not evidence of
printing (D4-PRT).

Requirements: TC-CN-01, TC-CN-06, TC-CN-08, TC-CN-09, TC-CN-11, TC-ST-01, TC-ST-04.
"""

from __future__ import annotations

import socket
import struct
import threading
from collections.abc import Callable, Iterator

import pytest
from fake_drivers import FakeDriver, FakeImage
from transport_drivers import DONE, TransmittingSubmitter

from prent import (
    DriverRegistry,
    Printer,
    PrintOutcome,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportError,
    TransportTimeoutError,
)
from prent.transports import (
    TcpAddress,
    TcpTransport,
    Transmission,
    TransportTimeouts,
    parse_connection,
    tcp_transport_factory,
)
from prent.transports import tcp as tcp_module

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
SHORT = 0.05  # a limit that is expected to expire
LONG = 30.0  # a limit that is not expected to expire
MAX_FILL = 256 * 1024 * 1024  # bound on bytes written while waiting for a full send buffer


@pytest.fixture
def listener() -> Iterator[socket.socket]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.settimeout(LONG)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    yield server
    server.close()


def connection_of(server: socket.socket) -> str:
    return f"tcp://127.0.0.1:{server.getsockname()[1]}"


def transport_for(
    server: socket.socket, *, connect: float = LONG, write: float = LONG, read: float = LONG
) -> TcpTransport:
    address = parse_connection(connection_of(server))
    assert isinstance(address, TcpAddress)
    return TcpTransport(address, TransportTimeouts(connect=connect, write=write, read=read))


def accept(server: socket.socket) -> socket.socket:
    conn, _ = server.accept()
    conn.settimeout(LONG)
    return conn


def reset(conn: socket.socket) -> None:
    """Close with an immediate reset (RST) instead of an orderly shutdown."""
    conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    conn.close()


def receive_all(conn: socket.socket) -> bytes:
    data = bytearray()
    while chunk := conn.recv(65536):
        data += chunk
    return bytes(data)


class Reader(threading.Thread):
    """Accepts one connection and runs *handle* on it in a background thread."""

    def __init__(self, server: socket.socket, handle: Callable[[socket.socket], bytes]) -> None:
        super().__init__(daemon=True)
        self._listener = server
        self._serve = handle
        self.received = b""
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            conn = accept(self._listener)
            try:
                self.received = self._serve(conn)
            finally:
                conn.close()
        except BaseException as exc:  # noqa: BLE001 - reported to the test thread
            self.error = exc

    def finish(self) -> bytes:
        self.join(LONG)
        assert not self.is_alive()
        if self.error is not None:
            raise self.error
        return self.received


def free_port() -> int:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port: int = probe.getsockname()[1]
    probe.close()
    return port


def fill(transport: TcpTransport) -> tuple[int, TransportError]:
    """Write until a write fails; return the bytes accepted and the error."""
    chunk = bytes(1024 * 1024)
    accepted = 0
    while accepted < MAX_FILL:
        try:
            accepted += transport.write(chunk)
        except TransportError as exc:
            return accepted, exc
    pytest.fail(f"{MAX_FILL} bytes were accepted without the send buffer filling up")


# --- Connection lifecycle ---------------------------------------------------------------------


def test_connect_write_read_and_close(listener: socket.socket) -> None:
    """TC-CN-06, TC-CN-01: raw TCP to an IPv4 address and explicit port, both directions."""
    transport = transport_for(listener)
    assert transport.capabilities.reading is Support.SUPPORTED
    assert transport.capabilities.timeouts is Support.SUPPORTED
    with transport:
        conn = accept(listener)
        try:
            payload = b"\x00\x01binary\xffpayload"
            sent = 0
            while sent < len(payload):
                sent += transport.write(payload[sent:])
            received = b""
            while len(received) < len(payload):
                received += conn.recv(len(payload) - len(received))
            assert received == payload
            conn.sendall(b"reply")
            reply = b""
            while len(reply) < 5:
                reply += transport.read(5 - len(reply))
            assert reply == b"reply"
        finally:
            conn.close()
    assert transport.closed


def test_open_then_close_is_a_connection_test(listener: socket.socket) -> None:
    """TC-CN-11: a TCP connect with no data transferred."""
    transport = transport_for(listener)
    transport.open()
    conn = accept(listener)
    transport.close()
    try:
        assert conn.recv(1) == b""  # orderly close, nothing sent
    finally:
        conn.close()


def test_connection_refused() -> None:
    """A closed port refuses. Windows retries refused loopback connects for about two seconds."""
    transport = TcpTransport(
        TcpAddress(f"tcp://127.0.0.1:{free_port()}"), TransportTimeouts(connect=LONG)
    )
    with pytest.raises(TransportConnectionError, match="could not connect") as info:
        transport.open()
    assert info.value.submission is NOT_STARTED
    assert isinstance(info.value.__cause__, ConnectionRefusedError)
    assert transport.closed
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()


def test_host_name_resolution_with_a_real_connection(
    listener: socket.socket, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A host name is resolved by the resolver (here a stand-in, never DNS) and then connected."""
    port = listener.getsockname()[1]
    lookups: list[str] = []

    def resolve(host: str, port_: int, **_: object) -> list[tuple[object, ...]]:
        lookups.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port_))]

    monkeypatch.setattr(tcp_module, "_getaddrinfo", resolve)
    transport = tcp_transport_factory(
        parse_connection(f"tcp://printer.example:{port}"), TransportTimeouts(connect=LONG)
    )
    assert transport.capabilities.timeouts is Support.UNSUPPORTED
    with transport:
        accept(listener).close()
    assert lookups == ["printer.example"]


# --- Reading ----------------------------------------------------------------------------------


def test_partial_reads(listener: socket.socket) -> None:
    with transport_for(listener) as transport:
        conn = accept(listener)
        try:
            conn.sendall(b"0123456789")
            chunks: list[bytes] = []
            while sum(map(len, chunks)) < 10:
                chunk = transport.read(4)
                assert 1 <= len(chunk) <= 4
                chunks.append(chunk)
            assert b"".join(chunks) == b"0123456789"
        finally:
            conn.close()


def test_read_timeout_keeps_the_connection_usable(listener: socket.socket) -> None:
    """TC-CN-08: a read that gets nothing in time times out; data sent later is still read."""
    with transport_for(listener, read=SHORT) as transport:
        conn = accept(listener)
        try:
            with pytest.raises(TransportTimeoutError) as info:
                transport.read(4)
            assert info.value.submission is NOT_STARTED
            conn.sendall(b"late")
            assert transport.read(4)[:1] == b"l"
        finally:
            conn.close()


def test_remote_end_of_stream(listener: socket.socket) -> None:
    with transport_for(listener) as transport:
        accept(listener).close()
        with pytest.raises(TransportConnectionError, match="closed by the remote end") as info:
            transport.read(4)
        assert info.value.submission is NOT_STARTED


def test_remote_end_of_stream_after_writing_is_interrupted(listener: socket.socket) -> None:
    with transport_for(listener) as transport:
        conn = accept(listener)
        transport.write(b"job")
        assert conn.recv(3) == b"job"
        conn.close()
        with pytest.raises(TransportConnectionError) as info:
            transport.read(4)
        assert info.value.submission is INTERRUPTED


def test_connection_reset_while_reading(listener: socket.socket) -> None:
    with transport_for(listener) as transport:
        reset(accept(listener))
        with pytest.raises(TransportConnectionError, match="lost while reading") as info:
            transport.read(4)
        assert isinstance(info.value.__cause__, ConnectionError)
        assert info.value.submission is NOT_STARTED


# --- Writing ----------------------------------------------------------------------------------


def test_write_timeout_when_the_peer_stops_reading(listener: socket.socket) -> None:
    """TC-CN-08: the write limit bounds a stall. Exactly the accepted bytes reach the peer."""
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    transport = transport_for(listener, write=SHORT)
    transport.open()
    conn = accept(listener)
    try:
        accepted, error = fill(transport)
        assert isinstance(error, TransportTimeoutError)
        assert error.submission is INTERRUPTED
        assert accepted > 0
        transport.close()  # orderly: the queued bytes are still delivered
        assert len(receive_all(conn)) == accepted
    finally:
        transport.close()
        conn.close()


def test_connection_reset_while_writing(listener: socket.socket) -> None:
    """Connection loss surfaces as TransportConnectionError; nothing reconnects (TC-CN-09)."""
    with transport_for(listener) as transport:
        conn = accept(listener)
        transport.write(b"job")
        reset(conn)
        with pytest.raises(TransportConnectionError) as info:
            transport.read(1)  # waits until the reset has arrived
        accepted, error = fill(transport)
        assert isinstance(error, TransportConnectionError)
        assert error.submission is INTERRUPTED
        assert accepted == 0
        assert info.value.submission is INTERRUPTED


def test_reset_before_any_write(listener: socket.socket) -> None:
    """Before send() is invoked nothing can have been transferred: NOT_STARTED. Once the
    first send() has been invoked, its failure is INTERRUPTED, even though the socket
    accepted no byte (D11-CERT)."""
    with transport_for(listener) as transport:
        reset(accept(listener))
        with pytest.raises(TransportConnectionError) as before:
            transport.read(1)
        assert before.value.submission is NOT_STARTED
        accepted, error = fill(transport)
        assert accepted == 0
        assert isinstance(error, TransportConnectionError)
        assert error.submission is INTERRUPTED


# --- Submission tracking through Transmission -------------------------------------------------


def test_transmission_of_a_large_payload_completes(listener: socket.socket) -> None:
    """Partial writes are continued until every byte is accepted, exactly once."""
    payload = bytes(range(256)) * (16 * 1024)  # 4 MiB
    reader = Reader(listener, receive_all)
    reader.start()
    transport = transport_for(listener)
    transmission = Transmission(transport, payload)
    with transport:
        transmission.send()
    assert transmission.state is COMPLETED
    assert reader.finish() == payload


def test_transmission_read_failure_after_completion_stays_completed(
    listener: socket.socket,
) -> None:
    """TC-ST-04: a status read that fails after the whole job was sent is COMPLETED."""

    def read_then_close(conn: socket.socket) -> bytes:
        return conn.recv(3)

    reader = Reader(listener, read_then_close)
    reader.start()
    transport = transport_for(listener)
    transmission = Transmission(transport, b"job")
    with transport:
        transmission.send()
        assert reader.finish() == b"job"
        with pytest.raises(TransportConnectionError) as info:
            transmission.read(4)
    assert info.value.submission is COMPLETED


def test_transmission_interrupted_by_connection_loss(listener: socket.socket) -> None:
    """TC-ST-04, TC-CN-09: loss mid-job is INTERRUPTED and the job is never resent.

    The peer provably received bytes, but ``bytes_sent`` may still be 0: on macOS a ``send()``
    that has already transmitted data can fail with a reset instead of returning its partial
    count. That is why a failure after ``send()`` was invoked is never ``NOT_STARTED``.
    """
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    payload = bytes(64 * 1024 * 1024)

    def read_some_then_reset(conn: socket.socket) -> bytes:
        data = conn.recv(1024)
        reset(conn)
        return data

    reader = Reader(listener, read_some_then_reset)
    reader.start()
    transport = transport_for(listener)
    transmission = Transmission(transport, payload)
    with transport:
        with pytest.raises(TransportConnectionError) as info:  # noqa: PT012 - chunked send loop
            while transmission.remaining_bytes:
                transmission.send(min(1024 * 1024, transmission.remaining_bytes))
        received = reader.finish()
    assert received  # bytes reached the peer, whatever send() reported
    assert info.value.submission is INTERRUPTED
    assert transmission.state is INTERRUPTED
    assert transmission.bytes_sent < len(payload)
    with pytest.raises(RuntimeError, match="never resends"):
        transmission.send()


# --- Through the Printer facade ---------------------------------------------------------------


def make_printer(server: socket.socket, *, read_status: bool = False) -> Printer:
    submitter = TransmittingSubmitter(
        tcp_transport_factory,
        TransportTimeouts(connect=LONG, write=LONG, read=LONG),
        read_status=read_status,
    )
    registry = DriverRegistry()
    registry.register(FakeDriver(submitter=submitter))
    return Printer(
        driver="fake",
        model="FX-100",
        media="62",
        connection=connection_of(server),
        registry=registry,
    )


def test_print_over_tcp_is_sent(listener: socket.socket) -> None:
    """TC-ST-01, D4-SENT: transmission over TCP is not evidence of printing."""
    printer = make_printer(listener)
    job = printer.prepare(FakeImage(696, 400, bytearray(range(32))))
    reader = Reader(listener, receive_all)
    reader.start()
    result = printer.print(job)
    assert (result.outcome, result.submission) == (PrintOutcome.SENT, COMPLETED)
    assert reader.finish() == job.payload


def test_print_over_tcp_with_a_fictional_status_reply(listener: socket.socket) -> None:
    """The reply is the fake driver's fictional four bytes, not any printer's protocol."""
    printer = make_printer(listener, read_status=True)
    job = printer.prepare(FakeImage(696, 400, bytearray(range(32))))

    def reply(conn: socket.socket) -> bytes:
        received = b""
        while len(received) < len(job.payload):
            received += conn.recv(65536)
        conn.sendall(DONE)
        return received

    reader = Reader(listener, reply)
    reader.start()
    result = printer.print(job)
    assert (result.outcome, result.submission) == (PrintOutcome.PRINTED, COMPLETED)
    assert reader.finish() == job.payload


def test_unreachable_printer_is_not_started() -> None:
    """A refused connection is raised before submission: the job did not print."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        probe.listen(1)
        printer = make_printer(probe)
    job = printer.prepare(FakeImage(696, 400, bytearray(range(32))))
    with pytest.raises(TransportConnectionError) as info:
        printer.print(job)
    assert info.value.submission is NOT_STARTED
