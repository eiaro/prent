"""A scriptable, hardware-independent transport for testing drivers (TC-PK-06).

:class:`MockTransport` follows the transport contract exactly, but moves bytes to and from
memory. It is deterministic: it never sleeps, never touches the network or a device, and
behaves only as scripted. It does not interpret printer commands and simulates no printer: a
test scripts the bytes a printer would send back.

Scripting:

- ``writes``: one step per :meth:`~MockTransport.write` call. An ``int`` *n* accepts at most *n*
  bytes (a partial write when the call offers more); a :class:`MockFailure` fails the call.
  When the script is used up, every write accepts all its bytes.
- ``reads``: one step per :meth:`~MockTransport.read` call. ``bytes`` are returned, at most
  ``max_bytes`` at a time; a longer chunk is returned over several reads (partial reads). A
  :class:`MockFailure` fails the call. When the script is used up, a read times out, as if the
  printer sent nothing within the read timeout.
- :meth:`~MockTransport.poll` (:class:`~prent.transports.PollableTransport`) consumes the same
  ``reads`` script, but silence returns ``b""``: a used-up script, or a scripted
  :class:`~prent.core.exceptions.TransportTimeoutError` failure, which then stands for "nothing
  arrived yet" at that point of the script. A test places packets between a job's writes this
  way.
- ``open_failure`` and ``close_failure`` fail :meth:`~MockTransport.open` and
  :meth:`~MockTransport.close`.

Failures follow the contract's connection rule: their ``submission`` is ``NOT_STARTED`` while no
byte has been accepted on the connection and no write has failed ambiguously, and
``INTERRUPTED`` afterwards. An *ambiguous* write failure is always ``INTERRUPTED``. A
non-ambiguous write failure also sets ``call_transferred_nothing``: the call transferred
nothing, whatever the connection carried before.

Recording, for assertions:

- :attr:`~MockTransport.written`: the bytes the transport accepted (confirmed to the caller);
- :attr:`~MockTransport.received`: what the simulated printer got, which also includes the
  bytes an ambiguous failure delivered without confirming them;
- :attr:`~MockTransport.offered`: the data passed to each ``write`` call;
- :attr:`~MockTransport.calls`: every operation in order, for lifecycle and cleanup checks.

Not thread-safe; like any transport, one instance serves one connection in one thread.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from types import TracebackType
from typing import Self

from prent.core.exceptions import TransportError, TransportTimeoutError
from prent.core.outcomes import SubmissionState
from prent.core.support import Support
from prent.transports.base import TransportCapabilities, TransportTimeouts, is_count, is_wait
from prent.transports.connection import ConnectionAddress, DeviceFileAddress, TcpAddress, UsbAddress

__all__ = ["MockFailure", "MockTransport", "MockTransportFactory", "TransportRequest"]


@dataclass(frozen=True, slots=True, kw_only=True)
class MockFailure:
    """A scripted failure of one transport operation.

    ``error``
        The :class:`~prent.core.exceptions.TransportError` class to raise: ``TransportError``,
        ``TransportConnectionError`` or ``TransportTimeoutError`` (or a subclass with the same
        constructor).

    ``ambiguous``
        Writes only. ``False`` (the default) means the failure is *confirmed* to have
        transferred nothing from this call. ``True`` means the caller cannot know how much was
        transferred: the error is ``INTERRUPTED``.

    ``delivered``
        Writes only, with ``ambiguous=True``: how many bytes of this call actually reached the
        simulated printer (recorded in :attr:`MockTransport.received`, never in
        :attr:`MockTransport.written`). ``None`` means all of them. Use 0, a part or ``None``
        to test that a driver treats none, some and all the same way.

    ``cause``
        An underlying exception to chain as ``__cause__``, for example an ``OSError``.

    ``message``
        The error message.
    """

    error: type[TransportError] = TransportError
    ambiguous: bool = False
    delivered: int | None = 0
    cause: BaseException | None = None
    message: str = "simulated transport failure"

    def __post_init__(self) -> None:
        if not _is_error_type(self.error):
            raise TypeError(f"error must be a TransportError subclass, got {self.error!r}")
        if not isinstance(self.ambiguous, bool):
            raise TypeError(f"ambiguous must be a bool, got {self.ambiguous!r}")
        if self.delivered is not None and not is_count(self.delivered, 0):
            raise ValueError(f"delivered must be None or a non-negative int, got {self.delivered}")
        if not self.ambiguous and self.delivered != 0:
            raise ValueError("only an ambiguous failure can deliver bytes")
        if self.cause is not None and not isinstance(self.cause, BaseException):
            raise TypeError(f"cause must be an exception, got {self.cause!r}")


_NOT_OPENED, _OPEN, _CLOSED = "not opened", "open", "closed"


class MockTransport:
    """A scriptable transport in memory. See the module documentation.

    Args:
        reading: The ``reading`` capability. ``SUPPORTED`` by default; ``UNSUPPORTED`` makes
            the mock behave as a write-only transport.
        timeouts: The ``timeouts`` capability. ``SUPPORTED`` by default.
        writes: Scripted write steps: ``int`` (accept at most that many bytes) or
            :class:`MockFailure`.
        reads: Scripted read steps: non-empty ``bytes`` or :class:`MockFailure`.
        open_failure: Fail :meth:`open` with this failure.
        close_failure: Fail the first :meth:`close` of an open transport with this failure.

    Raises:
        TypeError, ValueError: if the script is malformed.
    """

    def __init__(
        self,
        *,
        reading: Support = Support.SUPPORTED,
        timeouts: Support = Support.SUPPORTED,
        writes: Iterable[int | MockFailure] = (),
        reads: Iterable[bytes | MockFailure] = (),
        open_failure: MockFailure | None = None,
        close_failure: MockFailure | None = None,
    ) -> None:
        self._capabilities = TransportCapabilities(reading=reading, timeouts=timeouts)
        self._writes: deque[int | MockFailure] = deque(_write_steps(writes))
        self._reads: deque[bytes | MockFailure] = deque(_read_steps(reads))
        for name, failure in (("open_failure", open_failure), ("close_failure", close_failure)):
            if not _is_simple_failure(failure):
                raise TypeError(f"{name} must be a non-ambiguous MockFailure, got {failure!r}")
        self._open_failure = open_failure
        self._close_failure = close_failure
        self._state = _NOT_OPENED
        self._transferred = False
        self._written = bytearray()
        self._received = bytearray()
        self.offered: list[bytes] = []
        """The data passed to each ``write`` call, in order."""
        self.calls: list[str] = []
        """Every operation attempted, in order: ``open``, ``write``, ``read``, ``poll``,
        ``close``."""

    # -- Recording --------------------------------------------------------------------------

    @property
    def capabilities(self) -> TransportCapabilities:
        return self._capabilities

    @property
    def written(self) -> bytes:
        """All bytes accepted by ``write`` calls, in order."""
        return bytes(self._written)

    @property
    def received(self) -> bytes:
        """What the simulated printer got: accepted bytes plus unconfirmed ambiguous ones."""
        return bytes(self._received)

    @property
    def is_open(self) -> bool:
        """``True`` between a successful :meth:`open` and :meth:`close`."""
        return self._state == _OPEN

    @property
    def closed(self) -> bool:
        """``True`` once the transport was closed or failed to open. It cannot be reopened."""
        return self._state == _CLOSED

    @property
    def unused_writes(self) -> int:
        """Scripted write steps not consumed yet."""
        return len(self._writes)

    @property
    def unused_reads(self) -> int:
        """Scripted read steps not consumed yet (a partly read chunk counts as one)."""
        return len(self._reads)

    # -- Transport contract -----------------------------------------------------------------

    def open(self) -> None:
        if self._state != _NOT_OPENED:
            raise RuntimeError(f"transport is {self._state}; a transport can be opened only once")
        self.calls.append("open")
        if self._open_failure is not None:
            self._state = _CLOSED
            raise self._error(self._open_failure)
        self._state = _OPEN

    def write(self, data: bytes | memoryview) -> int:
        self._require_open("write")
        if not isinstance(data, bytes | memoryview):
            raise TypeError(f"data must be bytes or memoryview, got {type(data).__name__}")
        chunk = bytes(data)
        if not chunk:
            raise ValueError("data must not be empty")
        self.calls.append("write")
        self.offered.append(chunk)
        step = self._writes.popleft() if self._writes else len(chunk)
        if isinstance(step, MockFailure):
            if step.ambiguous:
                delivered = len(chunk) if step.delivered is None else step.delivered
                self._received += chunk[:delivered]
                self._transferred = True
            # A confirmed failure establishes that this call transferred nothing.
            raise self._error(step, call_transferred_nothing=not step.ambiguous)
        accepted = chunk[:step]
        self._written += accepted
        self._received += accepted
        self._transferred = True
        return len(accepted)

    def read(self, max_bytes: int) -> bytes:
        self._require_open("read")
        if self._capabilities.reading is not Support.SUPPORTED:
            raise RuntimeError(
                f"reading is {self._capabilities.reading.value} on this transport; check "
                "capabilities.reading before reading"
            )
        if not is_count(max_bytes, 1):
            raise ValueError(f"max_bytes must be a positive integer, got {max_bytes!r}")
        self.calls.append("read")
        if not self._reads:
            raise self._error(
                MockFailure(error=TransportTimeoutError, message="no data within the read timeout")
            )
        return self._next_read(max_bytes)

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        """Like :meth:`read`, but silence returns ``b""``: an exhausted script, or a scripted
        :class:`~prent.core.exceptions.TransportTimeoutError` failure, which the poll consumes.
        Any other scripted failure is raised. *timeout* is validated, never waited."""
        self._require_open("poll")
        if self._capabilities.reading is not Support.SUPPORTED:
            raise RuntimeError(
                f"reading is {self._capabilities.reading.value} on this transport; check "
                "capabilities.reading before polling"
            )
        if not is_count(max_bytes, 1):
            raise ValueError(f"max_bytes must be a positive integer, got {max_bytes!r}")
        if not is_wait(timeout):
            raise ValueError(
                f"timeout must be a finite, positive number of seconds, got {timeout!r}"
            )
        self.calls.append("poll")
        if not self._reads:
            return b""
        step = self._reads[0]
        if isinstance(step, MockFailure) and issubclass(step.error, TransportTimeoutError):
            self._reads.popleft()
            return b""
        return self._next_read(max_bytes)

    def close(self) -> None:
        if self._state == _CLOSED:
            return
        was_open = self._state == _OPEN
        self._state = _CLOSED
        if not was_open:
            return
        self.calls.append("close")
        if self._close_failure is not None:
            raise self._error(self._close_failure)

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

    # -- Internal ---------------------------------------------------------------------------

    def _next_read(self, max_bytes: int) -> bytes:
        """Consume the next read step: raise its failure, or return up to *max_bytes* of it."""
        step = self._reads[0]
        if isinstance(step, MockFailure):
            self._reads.popleft()
            raise self._error(step)
        data, rest = step[:max_bytes], step[max_bytes:]
        if rest:
            self._reads[0] = rest
        else:
            self._reads.popleft()
        return data

    def _require_open(self, operation: str) -> None:
        if self._state != _OPEN:
            raise RuntimeError(f"cannot {operation}: transport is {self._state}")

    def _error(
        self, failure: MockFailure, *, call_transferred_nothing: bool = False
    ) -> TransportError:
        submission = (
            SubmissionState.INTERRUPTED if self._transferred else SubmissionState.NOT_STARTED
        )
        error = failure.error(
            failure.message,
            submission=submission,
            call_transferred_nothing=call_transferred_nothing,
        )
        if failure.cause is not None:
            error.__cause__ = failure.cause
            error.__suppress_context__ = True
        return error


def _is_error_type(value: object) -> bool:
    return isinstance(value, type) and issubclass(value, TransportError)


def _is_simple_failure(value: object) -> bool:
    return value is None or (isinstance(value, MockFailure) and not value.ambiguous)


def _write_steps(steps: Iterable[int | MockFailure]) -> list[int | MockFailure]:
    result = list(steps)
    for step in result:
        if isinstance(step, MockFailure):
            continue
        if not is_count(step, 1):
            raise ValueError(f"a write step must be a positive int or a MockFailure, got {step!r}")
    return result


def _read_steps(steps: Iterable[bytes | MockFailure]) -> list[bytes | MockFailure]:
    result = list(steps)
    for step in result:
        if isinstance(step, MockFailure):
            if step.ambiguous:
                raise ValueError("a read failure cannot be ambiguous; reads transmit nothing")
            continue
        if type(step) is not bytes or not step:
            raise ValueError(f"a read step must be non-empty bytes or a MockFailure, got {step!r}")
    return result


@dataclass(frozen=True, slots=True)
class TransportRequest:
    """One call of a :class:`MockTransportFactory`."""

    address: ConnectionAddress
    timeouts: TransportTimeouts


class MockTransportFactory:
    """A :class:`~prent.transports.TransportFactory` that hands out scripted mock transports.

    Each call returns the next of *transports*, in order, and records the address and timeouts
    it was asked for in :attr:`requests`. A call after the last transport raises
    ``RuntimeError``, so a test notices any unexpected extra connection, such as a reconnect.
    """

    def __init__(self, *transports: MockTransport) -> None:
        for transport in transports:
            if not isinstance(transport, MockTransport):
                raise TypeError(f"expected MockTransport objects, got {transport!r}")
        self._pending = deque(transports)
        self.transports: tuple[MockTransport, ...] = transports
        """Every scripted transport, handed out or not."""
        self.requests: list[TransportRequest] = []
        """The address and timeouts of every call, in order."""

    def __call__(self, address: ConnectionAddress, timeouts: TransportTimeouts) -> MockTransport:
        if not isinstance(address, TcpAddress | UsbAddress | DeviceFileAddress):
            raise TypeError(f"address must be a parsed connection address, got {address!r}")
        if not isinstance(timeouts, TransportTimeouts):
            raise TypeError(f"timeouts must be TransportTimeouts, got {timeouts!r}")
        self.requests.append(TransportRequest(address, timeouts))
        if not self._pending:
            raise RuntimeError(
                f"no scripted transport left for request {len(self.requests)} "
                f"({address.identifier!r})"
            )
        return self._pending.popleft()
