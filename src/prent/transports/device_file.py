"""Linux printer device-file transport, using the standard-library :mod:`os` module (TC-CN-03).

:class:`DeviceFileTransport` writes bytes to one Linux printer device file named by a
``file:///dev/usb/lpN`` address. It knows no manufacturer, model or command language: it never
interprets, frames or buffers the bytes it carries. See
``docs/developer/transport-development.md`` for
the contract and the rules below (decision 42).

Platform
    Linux only. The module imports on every platform, but constructing a transport anywhere
    else raises :class:`~prent.core.exceptions.ConfigurationError` (``NOT_STARTED``) before any
    device I/O. The transport never changes device permissions, installs udev rules, detaches
    kernel drivers or enumerates USB devices.

Lifecycle
    Construction performs no I/O. :meth:`DeviceFileTransport.open` opens the existing device
    path once with :func:`os.open`, write-only and non-blocking, and keeps that one file
    descriptor until :meth:`DeviceFileTransport.close` releases it with :func:`os.close`. A
    closed transport is never reopened, and nothing reopens the device after a failure.

Writing
    :meth:`~DeviceFileTransport.write` calls :func:`os.write` and returns the number of bytes
    the device driver accepted, which may be fewer than offered. *Accepted* means handed to the
    kernel device driver: never that the printer received or printed it. When the device is
    temporarily unavailable (``EAGAIN``, ``EWOULDBLOCK``, or ``EINTR`` before any byte), no
    byte was accepted by that call; the transport waits with :meth:`select.poll.poll` until the
    device is writable and calls :func:`os.write` again, all within **one** monotonic deadline
    per :meth:`~DeviceFileTransport.write` call. The deadline is never restarted. Continuing
    after such a zero-transfer failure is not a retransmission.

Timeouts
    ``write`` bounds the readiness waiting of one :meth:`~DeviceFileTransport.write` call.
    ``connect`` is checked after :func:`os.open` returns: an open that took longer fails as a
    timeout. Neither can interrupt the system calls themselves. Linux leaves the behaviour of
    ``open``, ``write`` and ``close`` on a character device to its driver, and a driver may block
    in them even with ``O_NONBLOCK``. ``capabilities.timeouts`` is therefore ``UNSUPPORTED``.
    How the ``usblp`` driver behaves has not been verified on hardware.

Submission state of errors (decision 35, D11-CERT)
    Every :meth:`~DeviceFileTransport.open` failure is ``NOT_STARTED``. A temporary
    unavailability transfers nothing and keeps the connection's state, so a ``write`` that
    times out before :func:`os.write` ever accepted a byte or failed otherwise on this
    connection is ``NOT_STARTED``. Any other failure inside :func:`os.write` may follow a
    transfer, so it and every later error are ``INTERRUPTED``. The transport never reports
    ``COMPLETED``.

    :func:`os.write` returning zero is a :class:`~prent.core.exceptions.TransportConnectionError`;
    a count that is not an ``int``, is negative or exceeds the bytes offered breaks its contract
    and is a :class:`~prent.core.exceptions.TransportContractError`. Both are ``INTERRUPTED``.
"""

from __future__ import annotations

import errno
import math
import os
import select
import sys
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
from prent.transports.connection import DeviceFileAddress

if TYPE_CHECKING:
    from prent.transports.connection import ConnectionAddress

__all__ = ["DeviceFileTransport", "device_file_transport_factory"]

# Module-level references, so that tests can substitute operating-system doubles, a platform
# and a clock. They are private: they are not a supported extension point.
_PLATFORM = sys.platform
_os_open = os.open
_os_write = os.write
_os_close = os.close
_poll: Any = getattr(select, "poll", None)  # absent on Windows; used only on Linux
_monotonic = time.monotonic

# Write-only, non-blocking, never a controlling terminal, never created. getattr() keeps the
# module importable where a flag does not exist (Windows); such systems are rejected before
# open() can run. Python opens descriptors non-inheritable already (PEP 446); O_CLOEXEC states it.
_OPEN_FLAGS = (
    os.O_WRONLY
    | getattr(os, "O_NONBLOCK", 0)
    | getattr(os, "O_NOCTTY", 0)
    | getattr(os, "O_CLOEXEC", 0)
)

_POLLOUT = getattr(select, "POLLOUT", 4)


def _codes(*names: str) -> frozenset[int]:
    return frozenset(
        code for code in (getattr(errno, name, None) for name in names) if code is not None
    )


# The call accepted no byte and the device may accept later (POSIX write(): EAGAIN or
# EWOULDBLOCK with O_NONBLOCK; EINTR only before any data was written).
_TEMPORARY = _codes("EAGAIN", "EWOULDBLOCK", "EINTR")
# The device is gone, or the other end of the file is closed.
_DISCONNECTED = _codes("ENODEV", "ENXIO", "EPIPE", "ESHUTDOWN")
_TIMED_OUT = _codes("ETIMEDOUT")

_NOT_OPENED, _OPEN, _CLOSED = "not opened", "open", "closed"
_NOT_STARTED = SubmissionState.NOT_STARTED
_INTERRUPTED = SubmissionState.INTERRUPTED


class DeviceFileTransport:
    """A write-only Linux printer device file (``file:///dev/usb/lpN``). See the module notes.

    Implements :class:`~prent.transports.Transport`. ``capabilities.reading`` is
    ``UNSUPPORTED`` and there is no ``read`` method: the device is opened write-only, and
    reading status through it is undocumented (D4-DEV). ``capabilities.timeouts`` is
    ``UNSUPPORTED``: readiness waits are bounded, the system calls are not.

    Not thread-safe; one thread uses one transport.

    Args:
        address: The parsed ``file://`` address.
        timeouts: The per-operation limits. The defaults of
            :class:`~prent.transports.TransportTimeouts` when omitted.

    Raises:
        ConfigurationError: if the operating system is not Linux (``NOT_STARTED``).
        TypeError: if *address* is not a :class:`~prent.transports.DeviceFileAddress` or
            *timeouts* is not a :class:`~prent.transports.TransportTimeouts`.
    """

    def __init__(
        self, address: DeviceFileAddress, timeouts: TransportTimeouts | None = None
    ) -> None:
        if not isinstance(address, DeviceFileAddress):
            raise TypeError(f"address must be a DeviceFileAddress, got {address!r}")
        if timeouts is None:
            timeouts = TransportTimeouts()
        elif not isinstance(timeouts, TransportTimeouts):
            raise TypeError(f"timeouts must be TransportTimeouts, got {timeouts!r}")
        if not _PLATFORM.startswith("linux"):
            raise ConfigurationError(
                f"the device-file transport for {address.identifier!r} requires Linux; "
                f"this system is {_PLATFORM!r}"
            )
        self._address = address
        self._timeouts = timeouts
        self._capabilities = TransportCapabilities(
            reading=Support.UNSUPPORTED, timeouts=Support.UNSUPPORTED
        )
        self._state = _NOT_OPENED
        self._fd: int | None = None
        # True once the device driver accepted a byte on this descriptor, or os.write() ended
        # without establishing that it transferred nothing.
        self._transfer_possible = False

    # -- Properties -------------------------------------------------------------------------

    @property
    def capabilities(self) -> TransportCapabilities:
        """``reading`` and ``timeouts`` are both ``UNSUPPORTED`` (see the module notes)."""
        return self._capabilities

    @property
    def address(self) -> DeviceFileAddress:
        """The device file this transport writes to."""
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
        """Open the device file write-only and non-blocking.

        The path must already exist; it is never created. If :func:`os.open` returns after the
        ``connect`` timeout, the descriptor is closed and the call fails as a timeout. The time
        :func:`os.open` itself takes is not bounded (see the module notes). On failure no
        descriptor is left open and the transport is closed.

        Raises:
            TransportConnectionError: if the device could not be opened, for example because it
                does not exist, access is denied or it is busy (``NOT_STARTED``).
            TransportTimeoutError: if opening took longer than ``connect``, or the operating
                system reported a timeout (``NOT_STARTED``).
            RuntimeError: if the transport was already opened or closed.
        """
        if self._state != _NOT_OPENED:
            raise RuntimeError(f"transport is {self._state}; a transport can be opened only once")
        # Closed until opened: a failure, or an interruption, leaves nothing to reopen.
        self._state = _CLOSED
        limit = self._timeouts.connect
        deadline = _monotonic() + limit
        try:
            fd = _os_open(str(self._address.path), _OPEN_FLAGS)
        except OSError as exc:
            kind = TransportTimeoutError if _is_timeout(exc) else TransportConnectionError
            raise kind(
                f"could not open {self._path}: {_describe(exc)}", submission=_NOT_STARTED
            ) from exc
        try:
            if _monotonic() > deadline:
                raise TransportTimeoutError(
                    f"opening {self._path} took longer than the connect timeout ({limit:g} s); "
                    "nothing was written",
                    submission=_NOT_STARTED,
                )
        except TransportError as error:
            _close_after_failure(fd, error)
            raise
        except BaseException:
            _close_quietly(fd)
            raise
        self._fd = fd
        self._state = _OPEN

    def write(self, data: bytes | memoryview) -> int:
        """Hand bytes from the start of *data* to the device driver; return how many it accepted.

        Returns from 1 up to ``len(data)`` as soon as :func:`os.write` accepts any byte; fewer is
        a partial write. While the device is temporarily unavailable the call waits for it to
        become writable, for at most the ``write`` timeout in total.

        Raises:
            TransportTimeoutError: if no byte was accepted in time. ``NOT_STARTED`` if nothing
                can have been transferred on this descriptor yet, otherwise ``INTERRUPTED``.
            TransportConnectionError: if the device was disconnected, or :func:`os.write`
                returned zero (``INTERRUPTED``).
            TransportContractError: if :func:`os.write` returned an impossible count (not an
                ``int``, negative, or more than offered; ``INTERRUPTED``).
            TransportError: for other failures of :func:`os.write` (``INTERRUPTED``), or of the
                readiness wait (the connection's state is kept).
            TypeError: if *data* is not ``bytes`` or a one-dimensional byte ``memoryview``.
            ValueError: if *data* is empty.
            RuntimeError: if the transport is not open.
        """
        fd = self._require_open("write")
        view = _byte_view(data)
        size = len(view)
        if size == 0:
            raise ValueError("data must not be empty")
        limit = self._timeouts.write
        deadline = _monotonic() + limit
        while True:
            known = self._transfer_possible
            # Until os.write() establishes otherwise, it may have transferred bytes: an
            # unexpected exception inside it (KeyboardInterrupt, ...) leaves this True.
            self._transfer_possible = True
            try:
                accepted: Any = _os_write(fd, view)
            except OSError as exc:
                if exc.errno not in _TEMPORARY:
                    raise self._write_error(exc) from exc
                # No byte accepted by this call: the connection's state is unchanged.
                self._transfer_possible = known
                self._wait_writable(fd, deadline, limit, exc)
                continue
            return self._accepted(accepted, size)

    def close(self) -> None:
        """Close the file descriptor with :func:`os.close`. Idempotent; never writes.

        :func:`os.close` is called once and never retried, even if it fails: on Linux the
        descriptor is released regardless. How long the device driver takes to close is not
        bounded (see the module notes).

        Raises:
            TransportError: if closing failed (first call only). The descriptor is released
                regardless.
        """
        if self._state == _CLOSED:
            return
        self._state = _CLOSED
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _os_close(fd)
        except OSError as exc:
            raise TransportError(
                f"closing {self._path} failed: {_describe(exc)}", submission=self._submission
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
        return f"DeviceFileTransport({self._address.identifier!r}, state={self._state!r})"

    # -- Internal ---------------------------------------------------------------------------

    @property
    def _path(self) -> str:
        return str(self._address.path)

    @property
    def _submission(self) -> SubmissionState:
        return _INTERRUPTED if self._transfer_possible else _NOT_STARTED

    def _require_open(self, operation: str) -> int:
        if self._state != _OPEN or self._fd is None:
            raise RuntimeError(f"cannot {operation}: transport is {self._state}")
        return self._fd

    def _accepted(self, accepted: Any, size: int) -> int:
        if accepted == 0 and type(accepted) is int:
            raise TransportConnectionError(
                f"{self._path} accepted 0 of {size} bytes; treating the device as failed",
                submission=_INTERRUPTED,
            )
        if not is_count(accepted, 1, size):
            raise TransportContractError(
                f"os.write() on {self._path} returned {accepted!r} for {size} bytes offered; "
                "what was transferred is unknown",
                submission=_INTERRUPTED,
            )
        result: int = accepted
        return result

    def _wait_writable(self, fd: int, deadline: float, limit: float, cause: OSError) -> None:
        """Wait until *fd* may accept a byte, or raise once *deadline* has passed."""
        remaining = deadline - _monotonic()
        if remaining <= 0:
            raise TransportTimeoutError(
                f"{self._path} accepted no byte within the write timeout ({limit:g} s)",
                submission=self._submission,
            ) from cause
        try:
            poller = _poll()
            poller.register(fd, _POLLOUT)
            # Rounded up, so that a wait never ends just before the deadline and spins.
            poller.poll(math.ceil(remaining * 1000))
        except OSError as exc:
            raise TransportError(
                f"waiting for {self._path} to accept data failed: {_describe(exc)}",
                submission=self._submission,
            ) from exc
        # Whatever poll() reported (writable, error, hang-up or nothing), the next os.write()
        # gives the device's answer, or the deadline check above ends the wait.

    def _write_error(self, exc: OSError) -> TransportError:
        submission = self._submission  # INTERRUPTED: set before os.write() was called
        if _is_timeout(exc):
            return TransportTimeoutError(
                f"writing to {self._path} timed out: {_describe(exc)}", submission=submission
            )
        if isinstance(exc, ConnectionError) or exc.errno in _DISCONNECTED:
            return TransportConnectionError(
                f"{self._path} was disconnected while writing: {_describe(exc)}",
                submission=submission,
            )
        return TransportError(
            f"writing to {self._path} failed: {_describe(exc)}", submission=submission
        )


def device_file_transport_factory(
    address: ConnectionAddress, timeouts: TransportTimeouts
) -> DeviceFileTransport:
    """A :class:`~prent.transports.TransportFactory` for ``file://`` addresses. No I/O.

    Raises:
        ConfigurationError: if *address* is not a ``file://`` address, or the operating system
            is not Linux (``NOT_STARTED``).
        TypeError: if *address* is not a parsed connection address, or *timeouts* is not a
            :class:`~prent.transports.TransportTimeouts`.
    """
    if isinstance(address, DeviceFileAddress):
        return DeviceFileTransport(address, timeouts)
    scheme = getattr(type(address), "scheme", None)
    if scheme is None:
        raise TypeError(f"address must be a parsed connection address, got {address!r}")
    raise ConfigurationError(
        f"the device-file transport cannot write to {address.identifier!r}: "
        "only file:// addresses are supported"
    )


def _byte_view(data: object) -> memoryview:
    if not isinstance(data, bytes | memoryview):
        raise TypeError(f"data must be bytes or memoryview, got {type(data).__name__}")
    view = memoryview(data)
    if view.ndim != 1 or view.itemsize != 1:
        raise TypeError("data must be a one-dimensional buffer of bytes")
    return view


def _is_timeout(exc: OSError) -> bool:
    return isinstance(exc, TimeoutError) or exc.errno in _TIMED_OUT


def _describe(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


def _close_after_failure(fd: int, error: BaseException) -> None:
    try:
        _os_close(fd)
    except OSError as exc:
        # The original error is the one reported; the cleanup failure is kept beside it.
        error.add_note(f"closing the device file also failed: {_describe(exc)}")


def _close_quietly(fd: int) -> None:
    try:
        _os_close(fd)
    except OSError:
        # Another exception is already propagating; it is the one reported.
        return
