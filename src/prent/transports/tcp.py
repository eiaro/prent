"""Raw TCP transport, using the standard-library :mod:`socket` module (TC-CN-01, TC-CN-06).

:class:`TcpTransport` moves bytes over one TCP connection to a ``tcp://HOST[:PORT]`` address.
It knows no manufacturer, model or command language: it never interprets, frames or buffers the
bytes it carries. See ``docs/developer/transport-development.md`` for the contract and the rules
below.

Lifecycle
    Construction performs no I/O. :meth:`TcpTransport.open` resolves the host, connects once
    and keeps the one socket until :meth:`TcpTransport.close`. A closed transport is never
    reopened, and nothing reconnects after the connection is lost.

Timeouts
    ``connect`` is one deadline for the whole :meth:`~TcpTransport.open` call, shared by every
    resolved address: it is never multiplied by the number of addresses. ``write`` and
    ``read`` are applied to each :meth:`~TcpTransport.write` and :meth:`~TcpTransport.read`
    call with :meth:`socket.socket.settimeout`.

    **Name resolution is not bounded.** The standard library offers no portable way to
    interrupt :func:`socket.getaddrinfo`, and socket timeouts do not apply to it. For an IPv4
    address no lookup is made (``AI_NUMERICHOST``), so every operation is bounded and
    ``capabilities.timeouts`` is ``SUPPORTED``. For a host name the lookup may take as long as
    the operating system's resolver allows; if it ends after the ``connect`` deadline,
    :meth:`~TcpTransport.open` raises :class:`~prent.core.exceptions.TransportTimeoutError`
    without connecting, but it cannot return earlier. ``capabilities.timeouts`` is then
    ``UNSUPPORTED``.

Writing
    :meth:`~TcpTransport.write` makes one :meth:`socket.socket.send` call and returns the number
    of bytes the operating system accepted, which may be fewer than offered. It never uses
    :meth:`socket.socket.sendall`, which hides how much was accepted when it fails. *Accepted*
    means queued in the operating system's send buffer: never that the printer received it.

Submission state of errors (decision 35, D11-CERT)
    ``NOT_STARTED`` only for failures established to happen before :meth:`socket.socket.send`
    was first invoked on this connection: connecting, and a write rejected before it reaches
    ``send``. Once ``send`` has been invoked, the transport cannot know what the operating
    system queued or transmitted, so every later error on the connection, including a failure
    or timeout of that first ``send`` call, is ``INTERRUPTED``. The transport never reports
    ``COMPLETED``.

    A ``send`` returning zero is a :class:`~prent.core.exceptions.TransportConnectionError`; a
    count that is not an ``int``, is negative or exceeds the bytes offered breaks ``send``'s
    contract and is a :class:`~prent.core.exceptions.TransportContractError`. Both are
    ``INTERRUPTED``.
"""

from __future__ import annotations

import errno
import ipaddress
import socket
import time
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self

from prent.core.exceptions import (
    ConfigurationError,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
)
from prent.core.outcomes import SubmissionState
from prent.core.support import Support
from prent.transports.base import TransportCapabilities, TransportTimeouts, is_count
from prent.transports.connection import TcpAddress

if TYPE_CHECKING:
    from prent.transports.connection import ConnectionAddress

__all__ = ["TcpTransport", "tcp_transport_factory"]

# Module-level references, so that tests can substitute socket doubles and a clock. They are
# private: they are not a supported extension point.
_getaddrinfo = socket.getaddrinfo
_create_socket = socket.socket
_monotonic = time.monotonic

_MAX_RECV = 65536
"""The most bytes one :meth:`TcpTransport.read` asks the operating system for."""

# errno values that mean an established connection is gone. ``ConnectionError`` subclasses
# (reset, aborted, broken pipe, refused) are recognised by type. ETIMEDOUT is not here: it is a
# timeout (see ``_is_timeout``).
_LOST = frozenset(
    code
    for code in (
        getattr(errno, name, None)
        for name in (
            "ENOTCONN",
            "ESHUTDOWN",
            "ENETRESET",
            "ENETDOWN",
            "ENETUNREACH",
            "EHOSTUNREACH",
            "EHOSTDOWN",
            "WSAENOTCONN",
            "WSAESHUTDOWN",
            "WSAENETRESET",
            "WSAENETDOWN",
            "WSAENETUNREACH",
            "WSAEHOSTUNREACH",
            "WSAEHOSTDOWN",
        )
    )
    if code is not None
)

_TIMED_OUT = frozenset(
    code
    for code in (getattr(errno, name, None) for name in ("ETIMEDOUT", "WSAETIMEDOUT"))
    if code is not None
)

_NOT_OPENED, _OPEN, _CLOSED = "not opened", "open", "closed"
_NOT_STARTED = SubmissionState.NOT_STARTED
_INTERRUPTED = SubmissionState.INTERRUPTED


class TcpTransport:
    """A raw TCP connection to one ``tcp://HOST[:PORT]`` address. See the module documentation.

    Implements :class:`~prent.transports.ReadableTransport`. ``capabilities.reading`` is
    ``SUPPORTED``: TCP carries bytes both ways. That describes the connection, not whether a
    printer sends anything back over it.

    Not thread-safe; one thread uses one transport.

    Args:
        address: The parsed ``tcp://`` address.
        timeouts: The per-operation limits. The defaults of
            :class:`~prent.transports.TransportTimeouts` when omitted.

    Raises:
        TypeError: if *address* is not a :class:`~prent.transports.TcpAddress` or *timeouts*
            is not a :class:`~prent.transports.TransportTimeouts`.
    """

    def __init__(self, address: TcpAddress, timeouts: TransportTimeouts | None = None) -> None:
        if not isinstance(address, TcpAddress):
            raise TypeError(f"address must be a TcpAddress, got {address!r}")
        if timeouts is None:
            timeouts = TransportTimeouts()
        elif not isinstance(timeouts, TransportTimeouts):
            raise TypeError(f"timeouts must be TransportTimeouts, got {timeouts!r}")
        self._address = address
        self._timeouts = timeouts
        self._numeric = _is_ipv4(address.host)
        self._capabilities = TransportCapabilities(
            reading=Support.SUPPORTED,
            timeouts=Support.SUPPORTED if self._numeric else Support.UNSUPPORTED,
        )
        self._state = _NOT_OPENED
        self._socket: socket.socket | None = None
        # True once the operating system accepted a byte on this connection, or a write ended
        # without establishing how much it transferred.
        self._transfer_possible = False

    # -- Properties -------------------------------------------------------------------------

    @property
    def capabilities(self) -> TransportCapabilities:
        """``reading`` is ``SUPPORTED``; ``timeouts`` is ``SUPPORTED`` for an IPv4 address and
        ``UNSUPPORTED`` for a host name, whose resolution cannot be bounded."""
        return self._capabilities

    @property
    def address(self) -> TcpAddress:
        """The address this transport connects to."""
        return self._address

    @property
    def timeouts(self) -> TransportTimeouts:
        """The limits this transport applies."""
        return self._timeouts

    @property
    def is_open(self) -> bool:
        """``True`` between a successful :meth:`open` and :meth:`close`."""
        return self._state == _OPEN

    @property
    def closed(self) -> bool:
        """``True`` once the transport was closed or failed to open. It cannot be reopened."""
        return self._state == _CLOSED

    # -- Transport contract -----------------------------------------------------------------

    def open(self) -> None:
        """Resolve the host and connect, within the ``connect`` timeout (see the module notes
        on name resolution).

        Each resolved address is tried in the resolver's order until one connects, all sharing
        one deadline. On failure no socket is left open and the transport is closed.

        Raises:
            TransportConnectionError: if the host could not be resolved, or no address accepted
                the connection (``NOT_STARTED``).
            TransportTimeoutError: if the connection was not established before the deadline
                (``NOT_STARTED``).
            RuntimeError: if the transport was already opened or closed.
        """
        if self._state != _NOT_OPENED:
            raise RuntimeError(f"transport is {self._state}; a transport can be opened only once")
        # Closed until connected: a failure, or an interruption, leaves nothing to reopen.
        self._state = _CLOSED
        limit = self._timeouts.connect
        deadline = _monotonic() + limit
        addresses = self._resolve()
        if _monotonic() >= deadline:
            raise TransportTimeoutError(
                f"resolving {self._endpoint} took longer than the connect timeout ({limit:g} s); "
                "no connection was attempted",
                submission=_NOT_STARTED,
            )
        self._socket = self._connect(addresses, deadline)
        self._state = _OPEN

    def write(self, data: bytes | memoryview) -> int:
        """Offer *data* to the operating system once; return how many bytes it accepted.

        Waits at most the ``write`` timeout for the socket to accept a byte. Returns from 1 up
        to ``len(data)``; fewer is a partial write.

        Once ``send`` has been invoked, every error from this call or any later one on the
        connection is ``INTERRUPTED``.

        Raises:
            TransportTimeoutError: if no byte was accepted in time, or the operating system
                reported that the connection timed out.
            TransportConnectionError: if the connection was lost, or ``send`` accepted zero
                bytes.
            TransportContractError: if ``send`` returned an impossible count (not an ``int``,
                negative, or more than offered).
            TransportError: for other socket failures.
            TypeError: if *data* is not ``bytes`` or a one-dimensional byte ``memoryview``.
            ValueError: if *data* is empty.
            RuntimeError: if the transport is not open.
        """
        sock = self._require_open("write")
        view = _byte_view(data)
        size = len(view)
        if size == 0:
            raise ValueError("data must not be empty")
        try:
            sock.settimeout(self._timeouts.write)
        except OSError as exc:
            # Before send: this call transferred nothing.
            raise self._error(exc, "writing", self._timeouts.write) from exc
        # From here on, what the operating system queued or transmitted is unknown until send
        # returns a valid count, and stays possible afterwards: every later error is INTERRUPTED.
        self._transfer_possible = True
        try:
            accepted: Any = sock.send(view)
        except OSError as exc:
            raise self._error(exc, "writing", self._timeouts.write) from exc
        if accepted == 0 and type(accepted) is int:
            raise TransportConnectionError(
                f"the connection to {self._endpoint} accepted 0 of {size} bytes; "
                "treating the connection as failed",
                submission=_INTERRUPTED,
            )
        if not is_count(accepted, 1, size):
            raise TransportContractError(
                f"send() on the connection to {self._endpoint} returned {accepted!r} for "
                f"{size} bytes offered; what was transmitted is unknown",
                submission=_INTERRUPTED,
            )
        result: int = accepted
        return result

    def read(self, max_bytes: int) -> bytes:
        """Receive from 1 up to *max_bytes* bytes (at most 65536 per call).

        Waits at most the ``read`` timeout for the first byte, then returns what the operating
        system has, without waiting for more. Reading transmits nothing.

        Raises:
            TransportTimeoutError: if no byte arrived in time.
            TransportConnectionError: if the peer closed the connection (end of stream) or the
                connection was lost.
            TransportError: for other socket failures.
            ValueError: if *max_bytes* is less than 1.
            RuntimeError: if the transport is not open.
        """
        sock = self._require_open("read")
        if not is_count(max_bytes, 1):
            raise ValueError(f"max_bytes must be a positive integer, got {max_bytes!r}")
        try:
            sock.settimeout(self._timeouts.read)
            data = sock.recv(min(max_bytes, _MAX_RECV))
        except OSError as exc:
            raise self._error(exc, "reading", self._timeouts.read) from exc
        if not data:
            raise TransportConnectionError(
                f"the connection to {self._endpoint} was closed by the remote end",
                submission=self._submission,
            )
        return data

    def close(self) -> None:
        """Close the socket. Idempotent; never transmits and does not linger.

        Raises:
            TransportError: if closing the socket failed (first call only). The socket is
                released regardless.
        """
        if self._state == _CLOSED:
            return
        self._state = _CLOSED
        sock, self._socket = self._socket, None
        if sock is None:
            return
        try:
            sock.close()
        except OSError as exc:
            raise TransportError(
                f"closing the connection to {self._endpoint} failed: {_describe(exc)}",
                submission=self._submission,
            ) from exc

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if exc is None:
            self.close()
            return
        try:
            self.close()
        except TransportError as close_error:
            exc.add_note(f"closing the transport also failed: {close_error!r}")

    def __repr__(self) -> str:
        return f"TcpTransport({self._address.identifier!r}, state={self._state!r})"

    # -- Internal ---------------------------------------------------------------------------

    @property
    def _endpoint(self) -> str:
        return f"{self._address.host}:{self._address.port}"

    @property
    def _submission(self) -> SubmissionState:
        return _INTERRUPTED if self._transfer_possible else _NOT_STARTED

    def _require_open(self, operation: str) -> socket.socket:
        if self._state != _OPEN or self._socket is None:
            raise RuntimeError(f"cannot {operation}: transport is {self._state}")
        return self._socket

    def _resolve(self) -> list[tuple[int, int, int, Any]]:
        flags = socket.AI_NUMERICHOST if self._numeric else 0
        try:
            results = _getaddrinfo(
                self._address.host,
                self._address.port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
                proto=socket.IPPROTO_TCP,
                flags=flags,
            )
        except OSError as exc:  # socket.gaierror and other resolver failures
            raise TransportConnectionError(
                f"could not resolve {self._address.host!r}: {_describe(exc)}",
                submission=_NOT_STARTED,
            ) from exc
        addresses: list[tuple[int, int, int, Any]] = [
            (family, kind, proto, sockaddr) for family, kind, proto, _, sockaddr in results
        ]
        if not addresses:
            raise TransportConnectionError(
                f"{self._address.host!r} resolved to no address", submission=_NOT_STARTED
            )
        return addresses

    def _connect(
        self, addresses: list[tuple[int, int, int, Any]], deadline: float
    ) -> socket.socket:
        limit = self._timeouts.connect
        last: OSError | None = None
        attempts = 0
        for family, kind, proto, sockaddr in addresses:
            remaining = deadline - _monotonic()
            if remaining <= 0:
                break
            attempts += 1
            sock: socket.socket | None = None
            try:
                sock = _create_socket(family, kind, proto)
                sock.settimeout(remaining)
                sock.connect(sockaddr)
            except OSError as exc:
                last = exc
                if sock is not None:
                    _close_quietly(sock)
                continue
            except BaseException:
                if sock is not None:
                    _close_quietly(sock)
                raise
            return sock
        tried = f"{attempts} of {len(addresses)} address" + ("" if len(addresses) == 1 else "es")
        if last is None or _is_own_timeout(last) or _monotonic() >= deadline:
            error: TransportError = TransportTimeoutError(
                f"could not connect to {self._endpoint} within the connect timeout "
                f"({limit:g} s; {tried} tried)",
                submission=_NOT_STARTED,
            )
        elif _is_timeout(last):
            # ETIMEDOUT from the operating system, before Prent's own deadline.
            error = TransportTimeoutError(
                f"connecting to {self._endpoint} timed out ({tried} tried): {_describe(last)}",
                submission=_NOT_STARTED,
            )
        else:
            error = TransportConnectionError(
                f"could not connect to {self._endpoint} ({tried} tried): {_describe(last)}",
                submission=_NOT_STARTED,
            )
        raise error from last

    def _error(self, exc: OSError, operation: str, limit: float) -> TransportError:
        submission = self._submission
        if _is_own_timeout(exc):
            return TransportTimeoutError(
                f"{operation} timed out after {limit:g} s on the connection to {self._endpoint}",
                submission=submission,
            )
        if _is_timeout(exc):
            return TransportTimeoutError(
                f"the connection to {self._endpoint} timed out while {operation}: {_describe(exc)}",
                submission=submission,
            )
        if isinstance(exc, ConnectionError) or exc.errno in _LOST:
            return TransportConnectionError(
                f"the connection to {self._endpoint} was lost while {operation}: {_describe(exc)}",
                submission=submission,
            )
        return TransportError(
            f"{operation} failed on the connection to {self._endpoint}: {_describe(exc)}",
            submission=submission,
        )


def tcp_transport_factory(address: ConnectionAddress, timeouts: TransportTimeouts) -> TcpTransport:
    """A :class:`~prent.transports.TransportFactory` for ``tcp://`` addresses. No I/O.

    Raises:
        ConfigurationError: if *address* is not a ``tcp://`` address (``NOT_STARTED``).
        TypeError: if *address* is not a parsed connection address, or *timeouts* is not a
            :class:`~prent.transports.TransportTimeouts`.
    """
    if isinstance(address, TcpAddress):
        return TcpTransport(address, timeouts)
    scheme = getattr(type(address), "scheme", None)
    if scheme is None:
        raise TypeError(f"address must be a parsed connection address, got {address!r}")
    raise ConfigurationError(
        f"the TCP transport cannot connect to {address.identifier!r}: "
        "only tcp:// addresses are supported"
    )


def _is_ipv4(host: str) -> bool:
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return False
    return True


def _byte_view(data: object) -> memoryview:
    if not isinstance(data, bytes | memoryview):
        raise TypeError(f"data must be bytes or memoryview, got {type(data).__name__}")
    view = memoryview(data)
    if view.ndim != 1 or view.itemsize != 1:
        raise TypeError("data must be a one-dimensional buffer of bytes")
    return view


def _is_own_timeout(exc: OSError) -> bool:
    # Python raises TimeoutError with no errno when a socket timeout expires; only that one says
    # Prent's own limit expired. ETIMEDOUT from the operating system is a timeout too, but its
    # message must not claim Prent's limit.
    return isinstance(exc, TimeoutError) and exc.errno is None


def _is_timeout(exc: OSError) -> bool:
    # Any timeout: Prent's own socket timeout, or ETIMEDOUT from the operating system (raised as
    # TimeoutError on most platforms, but checked by errno in case it is not).
    return isinstance(exc, TimeoutError) or exc.errno in _TIMED_OUT


def _describe(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


def _close_quietly(sock: socket.socket) -> None:
    try:
        sock.close()
    except OSError:
        # The connection attempt already failed; its error is the one reported.
        return
