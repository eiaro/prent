"""The transport contract: protocol-independent byte pipes with an explicit lifecycle.

A *transport* moves bytes between Prent and one printer connection. It knows no manufacturer,
model, media or command language. Printer commands, status packets, page boundaries and print
completion evidence belong to the driver (AGENTS.md §8).

The contract is structural (:class:`typing.Protocol`). A transport does not inherit from a
Prent class. See ``docs/developer/transport-development.md`` for the full rules; the essentials are:

Lifecycle
    A transport object serves **one connection**. It is created without I/O, opened once with
    :meth:`Transport.open` (or ``with transport:``), used, and closed once with
    :meth:`Transport.close`. It cannot be opened again: a closed transport never reconnects.
    The driver owns the lifecycle and opens a new transport for each hardware operation
    (architecture decision 26).

Writing
    :meth:`Transport.write` either returns the number of bytes it accepted, from 1 up to
    ``len(data)``, or raises. Fewer than ``len(data)`` is a **partial write**: the remaining
    bytes were not accepted and the caller continues with them. Accepted bytes are handed to the
    operating system or device driver without user-space buffering. Prent counts accepted bytes
    as *transmitted*; that is never evidence that the printer received or printed them.

Reading
    Only transports whose ``capabilities.reading`` is ``SUPPORTED`` may be read, through
    :class:`ReadableTransport`. :meth:`ReadableTransport.read` returns from 1 up to
    ``max_bytes`` bytes, or raises. A readable transport may also implement
    :class:`PollableTransport`, whose :meth:`~PollableTransport.poll` waits a caller-given time
    and returns ``b""`` when nothing arrived (decision 59).

Errors
    Operational failures raise :class:`~prent.core.exceptions.TransportError` subclasses with
    the underlying exception chained. Their ``submission`` describes **the connection**:
    ``NOT_STARTED`` only when the transport establishes that no byte written on this connection
    (including by the failing call) can have been transferred, otherwise ``INTERRUPTED``.
    Transports never report ``COMPLETED``: they do not know which bytes form a job. The
    job-level classification is done by :class:`~prent.transports.Transmission`.

Timeouts
    Every blocking operation is bounded by :class:`TransportTimeouts`.

Misuse (writing before ``open``, opening twice, reading a write-only transport, an empty write)
is a programming error and raises ``RuntimeError``, ``TypeError`` or ``ValueError``, never a
``PrentError``: it says nothing about what reached the printer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import TracebackType
from typing import TYPE_CHECKING, Protocol, Self, runtime_checkable

from prent.core._validation import require_enum
from prent.core.exceptions import ConfigurationError, UnsupportedCapabilityError
from prent.core.support import Support

if TYPE_CHECKING:
    from prent.transports.connection import ConnectionAddress

__all__ = [
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_READ_TIMEOUT",
    "DEFAULT_WRITE_TIMEOUT",
    "PollableTransport",
    "ReadableTransport",
    "Transport",
    "TransportCapabilities",
    "TransportFactory",
    "TransportTimeouts",
    "require_readable",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class TransportCapabilities:
    """What a transport can do. Each value is three-state and defaults to ``UNKNOWN``.

    ``reading``
        Whether bytes can be read from the printer over this connection (bidirectional
        communication). ``UNSUPPORTED`` for write-only transports. ``UNKNOWN`` when reading is
        possible in principle but not established, for example where it is undocumented. Only
        ``SUPPORTED`` allows reading (:func:`require_readable`); a transport whose ``reading``
        is not ``UNSUPPORTED`` must implement :class:`ReadableTransport`.

    ``timeouts``
        Whether the transport enforces the :class:`TransportTimeouts` it was created with for
        every blocking operation. A transport that cannot bound an operation reports
        ``UNSUPPORTED`` or ``UNKNOWN`` and documents which operation can block.

    ``reading`` describes transport-level byte reception only: it says nothing about whether
    the printer's protocol offers status or what the bytes mean.

    The object is immutable. A transport's ``capabilities`` are constant for its lifetime, with
    one exception (decision 43): ``reading`` may change **once**, from ``UNKNOWN`` to
    ``SUPPORTED`` or ``UNSUPPORTED``, when :meth:`Transport.open` succeeds, for a transport that
    can only establish it from the connection (for example from USB descriptors). The
    transport then replaces its snapshot with a new object. A failed ``open`` publishes
    nothing, the established value is kept after ``close``, and ``timeouts`` never changes.

    Discovery, persistent connections and per-transport status availability are not modelled:
    capabilities are added when a real transport or driver needs them (AGENTS.md §9).

    Raises:
        ConfigurationError: if a value is not a :class:`~prent.core.support.Support`.
    """

    reading: Support = Support.UNKNOWN
    timeouts: Support = Support.UNKNOWN

    def __post_init__(self) -> None:
        require_enum(self.reading, Support, name="reading", error=ConfigurationError)
        require_enum(self.timeouts, Support, name="timeouts", error=ConfigurationError)


DEFAULT_CONNECT_TIMEOUT = 5.0
"""Default for :attr:`TransportTimeouts.connect`, in seconds."""

DEFAULT_WRITE_TIMEOUT = 10.0
"""Default for :attr:`TransportTimeouts.write`, in seconds."""

DEFAULT_READ_TIMEOUT = 5.0
"""Default for :attr:`TransportTimeouts.read`, in seconds."""


@dataclass(frozen=True, slots=True, kw_only=True)
class TransportTimeouts:
    """Time limits, in seconds, for each blocking transport operation (TC-CN-08).

    Each limit applies to **one call** of one operation. It is not a deadline for a whole job:

    ``connect``
        The longest one :meth:`Transport.open` call may take, from start to an open connection
        or an error, including any name resolution the transport performs.

    ``write``
        The longest one :meth:`Transport.write` call may wait without the transport accepting
        any byte. A call that accepts some bytes returns them as a partial write, so this is a
        limit on a stalled transfer; a job written in many calls may take longer in total.

    ``read``
        The longest one :meth:`ReadableTransport.read` call may wait for its first byte.

    When a limit expires the operation raises
    :class:`~prent.core.exceptions.TransportTimeoutError`. A write that times out is ambiguous
    unless the transport establishes that it transferred nothing. A driver that needs a limit
    across several operations (for example waiting for a status reply) keeps its own deadline
    with a monotonic clock.

    Every value must be a finite, positive number of seconds. There is no "wait forever": no
    blocking operation is unbounded by default. Values are stored as ``float``. The defaults
    (5 s, 10 s, 5 s) are chosen to fit a blocking web request; they are not printer
    specifications and are not verified on hardware.

    Raises:
        ConfigurationError: if a value is not a finite, positive ``int`` or ``float``.
    """

    connect: float = DEFAULT_CONNECT_TIMEOUT
    write: float = DEFAULT_WRITE_TIMEOUT
    read: float = DEFAULT_READ_TIMEOUT

    def __post_init__(self) -> None:
        for name in ("connect", "write", "read"):
            object.__setattr__(self, name, _seconds(getattr(self, name), name=name))


def is_count(value: object, minimum: int, maximum: int | None = None) -> bool:
    """``True`` if *value* is an ``int`` (not ``bool``) from *minimum* to *maximum*."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return value >= minimum and (maximum is None or value <= maximum)


def is_wait(value: object) -> bool:
    """``True`` if *value* is a finite, positive ``int`` or ``float`` (not ``bool``)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return math.isfinite(value) and value > 0


def _seconds(value: object, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigurationError(
            f"{name} timeout must be a number of seconds, got {type(value).__name__}"
        )
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise ConfigurationError(
            f"{name} timeout must be a finite, positive number of seconds, got {value!r}"
        )
    return seconds


@runtime_checkable
class Transport(Protocol):
    """A connection to one printer that can send bytes.

    Used once: ``open`` (or ``with``), then ``write``, then ``close``. Not thread-safe; one
    thread uses one transport. See the module documentation for the full contract.
    """

    @property
    def capabilities(self) -> TransportCapabilities:
        """What this transport can do.

        Constant for the transport's lifetime, except that ``reading`` may change once, from
        ``UNKNOWN`` to ``SUPPORTED`` or ``UNSUPPORTED``, when :meth:`open` succeeds
        (decision 43). Check readability after ``open`` for such a transport.
        """
        ...

    def open(self) -> None:
        """Establish the connection, within the ``connect`` timeout.

        Performs the transport's I/O (connecting, finding or opening the device). If it raises,
        the transport holds no resources and is closed. A transport can be opened only once.

        Raises:
            TransportConnectionError: if the connection could not be established
                (``submission=NOT_STARTED``).
            TransportTimeoutError: if it was not established in time (``NOT_STARTED``).
            RuntimeError: if the transport was already opened or closed.
        """
        ...

    def write(self, data: bytes | memoryview) -> int:
        """Send bytes from the start of *data*; return how many were accepted.

        Returns a count from 1 up to ``len(data)``. Fewer is a partial write: the caller
        continues with ``data[count:]``, which is never a retransmission. The call waits at most
        the ``write`` timeout for the transport to accept a byte.

        Raises:
            TransportError: if the write failed. ``submission`` is ``NOT_STARTED`` only if the
                transport establishes that nothing written on this connection, including by this
                call, can have been transferred; otherwise ``INTERRUPTED``. The caller must not
                send the same bytes again.
            TransportTimeoutError: if no byte was accepted in time.
            TransportConnectionError: if the connection was lost.
            ValueError: if *data* is empty.
            RuntimeError: if the transport is not open.
        """
        ...

    def close(self) -> None:
        """Release the connection and its resources. Idempotent.

        Never transmits buffered data, because writes are not buffered in user space, and does
        not block indefinitely. After ``close`` the transport cannot be opened again.

        Raises:
            TransportError: if releasing the connection failed (on the first call only). The
                resources are released as far as possible; ``submission`` follows the same rule
                as for ``write``.
        """
        ...

    def __enter__(self) -> Self:
        """Open the transport and return it."""
        ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the transport; never suppresses an exception.

        If an exception is already propagating and closing also fails with a
        :class:`~prent.core.exceptions.TransportError`, the close error is added to the
        propagating exception as a note (:meth:`BaseException.add_note`) instead of replacing
        it, so the original error and its submission state are kept. Otherwise a close error is
        raised.
        """
        ...


@runtime_checkable
class ReadableTransport(Transport, Protocol):
    """A transport that can also receive bytes from the printer (bidirectional)."""

    def read(self, max_bytes: int) -> bytes:
        """Receive from 1 up to *max_bytes* bytes.

        Waits at most the ``read`` timeout for the first byte, then returns what is available,
        which may be fewer than *max_bytes* (a partial read). The driver assembles messages
        from several reads. Reading never transmits job data.

        Raises:
            TransportTimeoutError: if no byte arrived in time.
            TransportConnectionError: if the connection was closed by the printer or lost.
            TransportError: for other failures. ``submission`` follows the connection rule of
                :meth:`Transport.write`.
            ValueError: if *max_bytes* is less than 1.
            RuntimeError: if the transport is not open.
        """
        ...


@runtime_checkable
class PollableTransport(ReadableTransport, Protocol):
    """A readable transport that can also check for received bytes with a short, caller-given
    wait (decision 59).

    Optional. A driver uses it to read the printer's messages *between* the writes of a job
    without stalling the job for a whole ``read`` timeout when nothing has arrived. A transport
    that does not implement it is read only with :meth:`ReadableTransport.read`.
    """

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        """Receive from 1 up to *max_bytes* bytes if any arrive within *timeout* seconds.

        Like :meth:`ReadableTransport.read`, except that the wait is *timeout*, not the
        ``read`` timeout, and that **no data in time returns** ``b""`` instead of raising: a
        poll that finds nothing is not a failure. Polling never transmits job data.

        Raises:
            TransportConnectionError: if the connection was closed by the printer or lost.
            TransportError: for other failures, with the connection's submission state.
            ValueError: if *max_bytes* is less than 1, or *timeout* is not a finite, positive
                number of seconds.
            RuntimeError: if the transport is not open, or cannot be read.
        """
        ...


class TransportFactory(Protocol):
    """Creates the transport for a parsed connection address (dependency injection).

    A driver receives a factory, for example as a constructor argument, and calls it in each
    hardware operation. Tests pass :class:`~prent.transports.mock.MockTransportFactory`.

    The factory performs **no I/O**: it only selects and constructs a transport for *address*.
    The returned transport is not open. A factory that cannot serve *address* (for example an
    unsupported scheme, or a missing optional dependency) raises a
    :class:`~prent.core.exceptions.PrentError` with ``submission=NOT_STARTED``.
    """

    def __call__(self, address: ConnectionAddress, timeouts: TransportTimeouts) -> Transport:
        """Return a new, unopened transport for *address* that enforces *timeouts*."""
        ...


def require_readable(transport: Transport) -> ReadableTransport:
    """Return *transport* as a :class:`ReadableTransport` if reading is supported.

    Use it before any job data is sent, for example in a status query. During a submission use
    :meth:`Transmission.read <prent.transports.Transmission.read>` instead, which keeps the
    submission state.

    Raises:
        UnsupportedCapabilityError: if ``capabilities.reading`` is ``UNSUPPORTED`` or
            ``UNKNOWN`` (``submission=NOT_STARTED``).
        TypeError: if the transport claims reading but does not implement ``read``.
    """
    reading = transport.capabilities.reading
    if reading is not Support.SUPPORTED:
        raise UnsupportedCapabilityError(
            "reading from the printer",
            reading,
            "reading from the printer is "
            + ("not supported" if reading is Support.UNSUPPORTED else "not known to work")
            + " over this connection",
        )
    if not isinstance(transport, ReadableTransport):
        raise TypeError(
            f"{type(transport).__name__} reports reading as supported but has no read() method"
        )
    return transport
