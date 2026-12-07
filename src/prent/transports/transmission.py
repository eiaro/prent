"""Job-level transmission tracking: how far a prepared job got over a transport.

A transport only knows its own connection. Whether a *job* was not started, interrupted or
completely transmitted depends on which of the job's bytes the transport accepted, which only
the sender can count. :class:`Transmission` does this counting for a driver, so that every
failure during a submission carries the job's true
:class:`~prent.core.outcomes.SubmissionState` (TC-ST-04, MG-04).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from prent.core.exceptions import (
    DriverContractError,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
)
from prent.core.outcomes import SubmissionState
from prent.core.support import Support
from prent.transports.base import PollableTransport, ReadableTransport, is_count, is_wait

if TYPE_CHECKING:
    from prent.transports.base import Transport

__all__ = ["Transmission"]

_NOT_STARTED = SubmissionState.NOT_STARTED
_INTERRUPTED = SubmissionState.INTERRUPTED
_COMPLETED = SubmissionState.COMPLETED


class Transmission:
    """Sends one job's payload over one open transport, once, and records how far it got.

    The driver creates one ``Transmission`` per submission, after creating the transport and
    before or after opening it, and performs every write and read of the submission through it:

    - :meth:`send` writes the next part of the payload (or all of it). It continues partial
      writes from the first byte the transport did not accept: continuing a *known* partial
      write is not a retransmission.
    - After any failed write the transmission is finished. It never writes again, so an
      ambiguous submission is never resent (TC-CN-09). The transport is never reopened.
    - :meth:`read` reads from the printer without changing what is known about the job's
      transmission: a read failure never erases bytes already sent. :meth:`poll` does the same
      with a short wait, returning ``b""`` when nothing arrived, so that the driver can read
      between the parts of a job sent with ``send(size)`` (decision 59).
    - :meth:`classify` turns any transport error raised during the submission, including one
      from opening or closing the transport, into an error with the job's submission state.

    :attr:`state` is:

    ``NOT_STARTED``
        No byte of the payload has been accepted and no write of the payload failed
        ambiguously: the job did not print.
    ``INTERRUPTED``
        Some bytes were accepted, or a write failed without establishing that it transferred
        nothing, and not all bytes are confirmed. The printer may have received none, some or
        all of the job.
    ``COMPLETED``
        Every byte of the payload was accepted by the transport. This is not evidence of
        printing (D4-PRT).

    Errors from :meth:`send` and :meth:`read` already carry the job's submission state. An
    error whose state differs from the transport's own is re-raised as a new error of the same
    kind (:class:`~prent.core.exceptions.TransportTimeoutError`,
    :class:`~prent.core.exceptions.TransportConnectionError`,
    :class:`~prent.core.exceptions.TransportContractError` or
    :class:`~prent.core.exceptions.TransportError`) with the original chained as ``__cause__``.

    Not thread-safe; it belongs to one submission.

    Raises:
        TypeError: if *payload* is not exactly ``bytes``.
        ValueError: if *payload* is empty.
    """

    def __init__(self, transport: Transport, payload: bytes) -> None:
        if type(payload) is not bytes:
            raise TypeError(f"payload must be bytes, got {type(payload).__name__}")
        if not payload:
            raise ValueError("payload must not be empty")
        self._transport = transport
        self._payload = memoryview(payload)
        self._sent = 0
        self._ambiguous = False
        self._finished = False
        # Errors that already carry the job's state. Kept by reference, not by id(), so that a
        # collected error's id cannot be mistaken for a new one.
        self._classified: list[TransportError] = []

    # -- State ------------------------------------------------------------------------------

    @property
    def total_bytes(self) -> int:
        """Length of the payload."""
        return len(self._payload)

    @property
    def bytes_sent(self) -> int:
        """Payload bytes the transport has accepted, counted from the start of the payload."""
        return self._sent

    @property
    def remaining_bytes(self) -> int:
        """Payload bytes not yet accepted."""
        return len(self._payload) - self._sent

    @property
    def failed(self) -> bool:
        """``True`` once a write has failed. No further write is attempted."""
        return self._finished and self._sent < len(self._payload)

    @property
    def state(self) -> SubmissionState:
        """How far the job's transmission got, as far as can be established."""
        if self._sent == len(self._payload):
            return _COMPLETED
        if self._sent or self._ambiguous:
            return _INTERRUPTED
        return _NOT_STARTED

    # -- Operations -------------------------------------------------------------------------

    def send(self, size: int | None = None) -> None:
        """Write the next *size* payload bytes, or all remaining bytes if *size* is ``None``.

        Returns when the transport has accepted all of them, writing as often as partial writes
        require.

        Raises:
            TransportError: if a write failed, with the job's submission state. After this the
                transmission is finished.
            TransportContractError: if the transport reported an impossible byte count (zero,
                negative, more than offered, or not an ``int``). The job is at least
                ``INTERRUPTED`` and the transmission is finished: it never loops, never reports
                completion and never writes again.
            ValueError: if *size* is not from 1 to :attr:`remaining_bytes`, or nothing is left.
            RuntimeError: if a previous write failed: a failed transmission is never resumed.
        """
        if self.failed:
            raise RuntimeError(
                "a write of this job already failed; Prent never resends job data that may have "
                "reached the printer"
            )
        remaining = self.remaining_bytes
        if remaining == 0:
            raise ValueError("the whole payload has already been sent")
        if size is None:
            size = remaining
        elif not is_count(size, 1, remaining):
            raise ValueError(f"size must be from 1 to {remaining} (the bytes left), got {size!r}")
        end = self._sent + size
        while self._sent < end:
            chunk = self._payload[self._sent : end]
            try:
                accepted = self._transport.write(chunk)
            except TransportError as exc:
                self._finished = True
                # The connection's state may reflect bytes written before the job (for example
                # a status request); the call's own certainty decides for the job's bytes.
                if exc.submission is not _NOT_STARTED and not exc.call_transferred_nothing:
                    self._ambiguous = True
                error = self.classify(exc)
                if error is exc:
                    raise
                raise error from exc
            except BaseException:
                # A transport defect or an interruption (KeyboardInterrupt) during a write: what
                # was transferred is unknown, so the job may have been sent.
                self._finished = True
                self._ambiguous = True
                raise
            if not is_count(accepted, 1, len(chunk)):
                self._fail_contract(
                    f"write() returned {accepted!r} for {len(chunk)} bytes; it must accept from 1 "
                    f"to {len(chunk)} bytes or raise"
                )
            self._sent += accepted
        if self._sent == len(self._payload):
            self._finished = True

    def read(self, max_bytes: int) -> bytes:
        """Read from 1 up to *max_bytes* bytes from the printer.

        Reading does not change :attr:`state`. A read may be attempted after a failed write.

        Raises:
            TransportError: if the read failed, with the job's submission state.
            TransportContractError: if the transport returned something other than 1 to
                *max_bytes* bytes; the job's state is unchanged.
            UnsupportedCapabilityError: if the transport cannot be read and no job data has
                been sent (``NOT_STARTED``).
            DriverContractError: if the transport cannot be read and job data may have been
                sent; ``submission`` is the job's state. Check readability before sending.
            ValueError: if *max_bytes* is less than 1.
            TypeError: if the transport claims reading but has no ``read`` method.
        """
        transport = self._readable()
        if not isinstance(transport, ReadableTransport):
            raise TypeError(
                f"{type(transport).__name__} reports reading as supported but has no read() method"
            )
        if not is_count(max_bytes, 1):
            raise ValueError(f"max_bytes must be a positive integer, got {max_bytes!r}")
        try:
            data = transport.read(max_bytes)
        except TransportError as exc:
            error = self.classify(exc)
            if error is exc:
                raise
            raise error from exc
        if not _is_bytes(data, max_bytes):
            # Reading transmits nothing, so the job's state is unchanged.
            raise self._contract_error(
                self.state,
                f"read({max_bytes}) returned {_describe(data)}; it must return from 1 to "
                f"{max_bytes} bytes or raise",
            )
        return data

    @property
    def can_poll(self) -> bool:
        """``True`` if the transport can be read now and implements
        :class:`~prent.transports.PollableTransport`, so that :meth:`poll` may be used."""
        transport = self._transport
        return transport.capabilities.reading is Support.SUPPORTED and isinstance(
            transport, PollableTransport
        )

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        """Read from 1 up to *max_bytes* bytes if any arrive within *timeout* seconds; ``b""``
        if none do (decision 59).

        For reading the printer's messages between the writes of a job: like :meth:`read`, it
        does not change :attr:`state`, and may be attempted after a failed write.

        Raises:
            TransportError: if the poll failed, with the job's submission state.
            TransportContractError: if the transport returned something other than up to
                *max_bytes* bytes; the job's state is unchanged.
            UnsupportedCapabilityError, DriverContractError: as for :meth:`read`, if the
                transport cannot be read.
            TypeError: if the transport does not implement ``poll`` (check :attr:`can_poll`).
            ValueError: if *max_bytes* is less than 1, or *timeout* is not a finite, positive
                number of seconds.
        """
        transport = self._readable()
        if not isinstance(transport, PollableTransport):
            raise TypeError(f"{type(transport).__name__} has no poll() method")
        if not is_count(max_bytes, 1):
            raise ValueError(f"max_bytes must be a positive integer, got {max_bytes!r}")
        if not is_wait(timeout):
            raise ValueError(
                f"timeout must be a finite, positive number of seconds, got {timeout!r}"
            )
        try:
            data = transport.poll(max_bytes, timeout)
        except TransportError as exc:
            error = self.classify(exc)
            if error is exc:
                raise
            raise error from exc
        if not (type(data) is bytes and len(data) <= max_bytes):
            raise self._contract_error(
                self.state,
                f"poll({max_bytes}, ...) returned {_describe(data)}; it must return up to "
                f"{max_bytes} bytes or raise",
            )
        return data

    def classify(self, error: TransportError) -> TransportError:
        """Return *error* with the job's submission state.

        Use it for transport errors raised outside :meth:`send` and :meth:`read` during the
        submission, for example by ``open`` or ``close``. The rule:

        - if :attr:`state` is ``INTERRUPTED`` or ``COMPLETED``, that is the job's state;
        - otherwise the job is ``NOT_STARTED`` only if *error* says nothing can have been
          transferred on the connection, or that the failing call transferred nothing
          (``call_transferred_nothing``; no job byte was accepted before it), and
          ``INTERRUPTED`` if it says something may have been.

        Returns *error* itself when its ``submission`` already matches, or when it came from
        this method before; otherwise a new error of the same kind, with *error* as
        ``__cause__``.
        """
        if any(known is error for known in self._classified):
            return error
        state = self.state
        if (
            state is _NOT_STARTED
            and error.submission is not _NOT_STARTED
            and not error.call_transferred_nothing
        ):
            state = _INTERRUPTED
        if error.submission is state:
            self._classified.append(error)
            return error
        kind: type[TransportError]
        if isinstance(error, TransportTimeoutError):
            kind = TransportTimeoutError
        elif isinstance(error, TransportConnectionError):
            kind = TransportConnectionError
        elif isinstance(error, TransportContractError):
            kind = TransportContractError
        else:
            kind = TransportError
        classified = kind(
            f"{error} ({self._sent} of {len(self._payload)} job bytes confirmed sent)",
            submission=state,
        )
        classified.__cause__ = error
        classified.__suppress_context__ = True
        self._classified.append(classified)
        return classified

    # -- Internal ---------------------------------------------------------------------------

    def _readable(self) -> Transport:
        """The transport, if its ``reading`` is ``SUPPORTED``; otherwise the error for reading
        it in the job's current state."""
        transport = self._transport
        reading = transport.capabilities.reading
        if reading is Support.SUPPORTED:
            return transport
        state = self.state
        if state is _NOT_STARTED:
            raise UnsupportedCapabilityError(
                "reading from the printer",
                reading,
                "reading from the printer is not supported over this connection",
            )
        raise DriverContractError(
            "the driver tried to read from a transport that cannot be read, after job data "
            "may have been sent",
            submission=state,
        )

    def _contract_error(self, state: SubmissionState, message: str) -> TransportContractError:
        error = TransportContractError(f"transport contract violation: {message}", submission=state)
        self._classified.append(error)
        return error

    def _fail_contract(self, message: str) -> None:
        # A transport that breaks its contract during a write cannot be trusted about what it
        # transferred: the job may have been sent.
        self._finished = True
        self._ambiguous = True
        raise self._contract_error(self.state, message)


def _is_bytes(data: object, max_bytes: int) -> bool:
    return type(data) is bytes and 1 <= len(data) <= max_bytes


def _describe(data: object) -> str:
    if isinstance(data, bytes | bytearray | memoryview):
        return f"{type(data).__name__} of length {len(data)}"
    return repr(data)
