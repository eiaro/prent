"""USB printer transport, using the optional PyUSB package (TC-CN-02, TC-CN-05, TC-CN-07).

:class:`UsbTransport` moves bytes to and from one USB printer named by a
``usb://0xVVVV:0xPPPP[/SERIAL]`` address, using PyUSB bulk transfers. It knows no manufacturer,
model or command language: it never interprets, frames or buffers the bytes it carries. See
``docs/developer/transport-development.md`` for the contract and the rules below (decision 44).

Optional dependency
    PyUSB is installed with the ``prent[usb]`` extra and imported only when a transport is
    constructed, so ``import prent`` and ``import prent.transports`` never need PyUSB or a
    native USB library. Without PyUSB, construction raises
    :class:`~prent.core.exceptions.ConfigurationError`. A missing native backend (libusb) is
    found only in :meth:`UsbTransport.open`, which raises
    :class:`~prent.core.exceptions.TransportConnectionError`.

Device selection
    Construction performs no I/O. :meth:`~UsbTransport.open` enumerates the devices with the
    address's vendor and product ID. With a serial, exactly one device whose serial number
    descriptor equals it is used; a serial that cannot be read never matches. Without a serial,
    exactly one matching device is used. Several candidates are rejected, never chosen
    arbitrarily.

Interface and endpoint selection
    From the device's **active** configuration (never changed), only USB Printer Class
    interfaces (class 7, subclass 1) with the unidirectional (1) or bidirectional (2) protocol
    are considered: they carry raw bytes. Vendor-specific interfaces, the IEEE 1284.4
    protocol (3) and every other protocol value are never selected. A unidirectional setting
    needs exactly one bulk OUT endpoint; a bidirectional one also exactly one bulk IN endpoint.
    If any such setting has a different number of bulk endpoints, if no setting qualifies, or if
    several interfaces qualify, ``open`` raises
    :class:`~prent.core.exceptions.ConfigurationError` rather than guess. Within the one
    interface, a bidirectional setting is preferred, then the lowest alternate setting number.
    If the interface has more than one alternate setting, the chosen one is selected
    explicitly (``SET_INTERFACE``) after claiming it; otherwise no request is sent. No rule is
    specific to a manufacturer.

Capabilities (decision 43)
    ``reading`` is ``UNKNOWN`` until :meth:`~UsbTransport.open` succeeds, then ``SUPPORTED``
    when a bidirectional setting with a bulk IN endpoint was selected, otherwise
    ``UNSUPPORTED``. It changes only once and keeps its value after ``close``. ``timeouts`` is
    always ``UNSUPPORTED``: transfers are bounded, but enumeration, descriptor access, claiming
    and cleanup are not.

Resources
    ``open`` claims only the selected interface. A kernel driver bound to it is detached only
    when one is active and the platform supports detaching; it is reattached on ``close`` only
    if this transport detached it. ``close`` releases the interface it claimed and disposes of
    the PyUSB device handle. Nothing resets the device, changes its configuration, reconnects or
    retransmits.

Writing and reading
    :meth:`~UsbTransport.write` makes one bulk OUT transfer of at most
    :data:`MAX_TRANSFER_SIZE` bytes and returns the count PyUSB reports, which may be fewer
    than offered. *Accepted* means transferred to the device over USB: never that the printer
    printed it. :meth:`~UsbTransport.read` makes bulk IN transfers within one ``read`` deadline
    and returns the first non-empty one; empty transfers (zero-length packets) are not returned.
    :meth:`~UsbTransport.poll` makes the same transfers within a caller-given wait and returns
    ``b""`` when nothing arrived (:class:`~prent.transports.PollableTransport`, decision 59).

Submission state of errors (decision 35, D11-CERT)
    Every ``open`` failure is ``NOT_STARTED``. The first bulk OUT transfer makes every later
    error on the connection ``INTERRUPTED``: PyUSB reports no count when a transfer fails, so
    some or all of the data may have reached the device. The transport never reports
    ``COMPLETED``.
"""

from __future__ import annotations

import errno
import importlib
import math
import time
from dataclasses import dataclass
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self

from prent.core.exceptions import (
    ConfigurationError,
    PrentError,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
)
from prent.core.outcomes import SubmissionState
from prent.core.support import Support
from prent.transports.base import TransportCapabilities, TransportTimeouts, is_count, is_wait
from prent.transports.connection import UsbAddress

if TYPE_CHECKING:
    from prent.transports.connection import ConnectionAddress

__all__ = ["MAX_TRANSFER_SIZE", "UsbTransport", "usb_transport_factory"]

MAX_TRANSFER_SIZE = 16384
"""The most bytes one :meth:`UsbTransport.write` or :meth:`UsbTransport.read` transfers.

PyUSB applies a timeout to a whole transfer and reports no count when it expires. Bounding
each transfer keeps the ``write`` limit close to a limit on a stalled transfer, as the
transport contract defines it, and keeps what an ambiguous failure can cover small. It is a
property of this transport, not of any printer."""

# Module-level references, so that tests can substitute a fake PyUSB and a clock. They are
# private: they are not a supported extension point.
_import_module = importlib.import_module
_monotonic = time.monotonic

# USB Printer Class: USB-IF "Universal Serial Bus Device Class Definition for Printing Devices",
# version 1.1 (January 2000), sections 3.2 and 5.3 (interface descriptor): class 07h, subclass
# 01h, protocol 01h unidirectional (bulk OUT), 02h bidirectional (bulk OUT and bulk IN), 03h
# IEEE 1284.4. See docs/reference/protocol-references.md.
_PRINTER_CLASS = 0x07
_PRINTER_SUBCLASS = 0x01
_UNIDIRECTIONAL = 0x01
_BIDIRECTIONAL = 0x02

# Standard endpoint descriptor fields, as PyUSB's usb.util defines them: bmAttributes bits 1..0
# are the transfer type (2 = bulk) and bit 7 of bEndpointAddress is the direction (set = IN).
_TRANSFER_TYPE_MASK = 0x03
_BULK = 0x02
_DIRECTION_IN = 0x80


def _codes(*names: str) -> frozenset[int]:
    return frozenset(
        code for code in (getattr(errno, name, None) for name in names) if code is not None
    )


_TIMED_OUT = _codes("ETIMEDOUT")
_DISCONNECTED = _codes("ENODEV", "ENXIO", "ESHUTDOWN")
_ACCESS_DENIED = _codes("EACCES", "EPERM")
_BUSY = _codes("EBUSY")

# What PyUSB raises for operational failures: USBError (an OSError), ValueError (for example
# "The device has no langid", typically a permission problem) and NotImplementedError (an
# operation the platform's backend does not support).
_PYUSB_ERRORS = (OSError, ValueError, NotImplementedError)

_NOT_OPENED, _OPEN, _CLOSED = "not opened", "open", "closed"
_NOT_STARTED = SubmissionState.NOT_STARTED
_INTERRUPTED = SubmissionState.INTERRUPTED


@dataclass(frozen=True, slots=True)
class _PyUsb:
    """The parts of PyUSB the transport uses."""

    core: Any
    util: Any
    no_backend_error: type[BaseException]
    timeout_error: type[BaseException] | None


@dataclass(frozen=True, slots=True)
class _Selection:
    """The interface setting and endpoints chosen from the descriptors."""

    interface: int
    alternate: int
    alternates: int
    """How many alternate settings the interface has."""
    out_endpoint: int
    in_endpoint: int | None


def _load_pyusb() -> _PyUsb:
    try:
        core = _import_module("usb.core")
        util = _import_module("usb.util")
    except ImportError as exc:
        raise ConfigurationError(
            "USB connections need the optional PyUSB package, which is not installed; "
            "install it with: pip install 'prent[usb]'"
        ) from exc
    return _PyUsb(
        core=core,
        util=util,
        no_backend_error=core.NoBackendError,
        timeout_error=getattr(core, "USBTimeoutError", None),
    )


class UsbTransport:
    """A USB printer (``usb://0xVVVV:0xPPPP[/SERIAL]``) over PyUSB. See the module notes.

    Implements :class:`~prent.transports.PollableTransport` (and so
    :class:`~prent.transports.ReadableTransport`). ``capabilities.reading`` is
    ``UNKNOWN`` until :meth:`open` succeeds, then ``SUPPORTED`` or ``UNSUPPORTED`` according
    to the selected interface (decision 43). ``capabilities.timeouts`` is ``UNSUPPORTED``.

    Not thread-safe; one thread uses one transport.

    Args:
        address: The parsed ``usb://`` address.
        timeouts: The per-operation limits. The defaults of
            :class:`~prent.transports.TransportTimeouts` when omitted.

    Raises:
        ConfigurationError: if PyUSB is not installed (``NOT_STARTED``).
        TypeError: if *address* is not a :class:`~prent.transports.UsbAddress` or *timeouts*
            is not a :class:`~prent.transports.TransportTimeouts`.
    """

    def __init__(self, address: UsbAddress, timeouts: TransportTimeouts | None = None) -> None:
        if not isinstance(address, UsbAddress):
            raise TypeError(f"address must be a UsbAddress, got {address!r}")
        if timeouts is None:
            timeouts = TransportTimeouts()
        elif not isinstance(timeouts, TransportTimeouts):
            raise TypeError(f"timeouts must be TransportTimeouts, got {timeouts!r}")
        self._pyusb = _load_pyusb()  # imports PyUSB only; no device or backend access
        self._address = address
        self._timeouts = timeouts
        self._capabilities = TransportCapabilities(
            reading=Support.UNKNOWN, timeouts=Support.UNSUPPORTED
        )
        self._state = _NOT_OPENED
        self._device: Any = None
        self._selection: _Selection | None = None
        self._interface: int | None = None
        self._claimed = False
        self._detached = False
        # True once a bulk OUT transfer was invoked on this connection.
        self._transfer_possible = False

    # -- Properties -------------------------------------------------------------------------

    @property
    def capabilities(self) -> TransportCapabilities:
        """``reading`` is ``UNKNOWN`` until a successful :meth:`open` establishes it."""
        return self._capabilities

    @property
    def address(self) -> UsbAddress:
        """The device this transport selects."""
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
        """Select the device, its printer interface and endpoints, and claim the interface.

        The ``connect`` limit is checked when the steps are done: an ``open`` that took longer
        releases everything and fails as a timeout. The steps themselves are not interrupted
        (see the module notes). On failure every resource acquired is released, the transport
        is closed and ``capabilities`` is unchanged.

        Raises:
            TransportConnectionError: if no USB backend is available, no device matches, the
                serial of a candidate cannot be read, access is denied, the device has no
                active configuration or the interface cannot be claimed (``NOT_STARTED``).
            ConfigurationError: if several devices match, or the device has no single usable
                printer interface (``NOT_STARTED``).
            TransportTimeoutError: if opening took longer than ``connect`` (``NOT_STARTED``).
            RuntimeError: if the transport was already opened or closed.
        """
        if self._state != _NOT_OPENED:
            raise RuntimeError(f"transport is {self._state}; a transport can be opened only once")
        # Closed until opened: a failure, or an interruption, leaves nothing to reopen.
        self._state = _CLOSED
        limit = self._timeouts.connect
        deadline = _monotonic() + limit
        try:
            self._device = self._select_device()
            selection = self._claim(self._device)
            if _monotonic() > deadline:
                raise TransportTimeoutError(
                    f"opening {self._name} took longer than the connect timeout ({limit:g} s); "
                    "nothing was written",
                    submission=_NOT_STARTED,
                )
        except PrentError as error:
            for note in self._release():
                error.add_note(f"cleanup after the failed open also failed: {note}")
            raise
        except BaseException:
            self._release()  # the propagating exception is the one reported
            raise
        self._selection = selection
        reading = Support.UNSUPPORTED if selection.in_endpoint is None else Support.SUPPORTED
        # A new snapshot replaces the old one; TransportCapabilities is immutable.
        self._capabilities = TransportCapabilities(reading=reading, timeouts=Support.UNSUPPORTED)
        self._state = _OPEN

    def write(self, data: bytes | memoryview) -> int:
        """Transfer bytes from the start of *data* to the bulk OUT endpoint; return the count.

        Makes one bulk transfer of at most :data:`MAX_TRANSFER_SIZE` bytes, bounded by the
        ``write`` timeout, and returns the count PyUSB reports: from 1 up to ``len(data)``.

        Raises:
            TransportTimeoutError: if the transfer timed out (``INTERRUPTED``: part of it may
                have reached the device).
            TransportConnectionError: if the device was disconnected, or the transfer reported
                zero bytes (``INTERRUPTED``).
            TransportContractError: if PyUSB returned an impossible count (``INTERRUPTED``).
            TransportError: for other transfer failures (``INTERRUPTED``).
            TypeError: if *data* is not ``bytes`` or a one-dimensional byte ``memoryview``.
            ValueError: if *data* is empty.
            RuntimeError: if the transport is not open.
        """
        device, selection = self._require_open("write")
        view = _byte_view(data)
        if len(view) == 0:
            raise ValueError("data must not be empty")
        chunk = bytes(view[:MAX_TRANSFER_SIZE])
        offered = len(chunk)
        # From here on PyUSB may transfer bytes, and a failure does not say how many.
        self._transfer_possible = True
        try:
            written: Any = device.write(
                selection.out_endpoint, chunk, timeout=_milliseconds(self._timeouts.write)
            )
        except OSError as exc:
            raise self._io_error("writing to", exc) from exc
        return self._accepted(written, offered)

    def read(self, max_bytes: int) -> bytes:
        """Receive from 1 up to *max_bytes* bytes from the bulk IN endpoint.

        Makes bulk transfers of at most ``min(max_bytes, MAX_TRANSFER_SIZE)`` bytes until one
        returns data, all within one ``read`` deadline. Empty transfers (zero-length packets)
        are skipped, not returned. Reading never transmits job data.

        Raises:
            TransportTimeoutError: if no byte arrived in time.
            TransportConnectionError: if the device was disconnected.
            TransportContractError: if PyUSB returned something other than a byte sequence of
                at most the requested size.
            TransportError: for other transfer failures. ``submission`` is the connection's
                state: ``NOT_STARTED`` if no bulk OUT transfer was invoked yet.
            ValueError: if *max_bytes* is less than 1.
            RuntimeError: if the transport is not open, or ``capabilities.reading`` is
                ``UNSUPPORTED`` (the interface has no bulk IN endpoint).
        """
        limit = self._timeouts.read
        received = self._receive("read", max_bytes, limit)
        if received is None:
            raise TransportTimeoutError(
                f"{self._name} sent no byte within the read timeout ({limit:g} s)",
                submission=self._submission,
            )
        return received

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        """Receive from 1 up to *max_bytes* bytes if any arrive within *timeout* seconds; ``b""``
        if none do (decision 59).

        The same bulk IN transfers as :meth:`read`, within a deadline of *timeout* instead of
        the ``read`` timeout. No data in time is not an error. Polling never transmits job data.

        Raises:
            TransportConnectionError: if the device was disconnected.
            TransportContractError: if PyUSB returned something other than a byte sequence of
                at most the requested size.
            TransportError: for other transfer failures, with the connection's state.
            ValueError: if *max_bytes* is less than 1, or *timeout* is not a finite, positive
                number of seconds.
            RuntimeError: if the transport is not open, or ``capabilities.reading`` is
                ``UNSUPPORTED``.
        """
        if not is_wait(timeout):
            raise ValueError(
                f"timeout must be a finite, positive number of seconds, got {timeout!r}"
            )
        received = self._receive("poll", max_bytes, float(timeout), quiet=True)
        return b"" if received is None else received

    def close(self) -> None:
        """Release the claimed interface, restore a detached kernel driver, dispose the handle.

        Idempotent; never writes. Every step is attempted even if an earlier one fails. How long
        the steps take is not bounded (see the module notes). ``capabilities`` keeps its value.

        Raises:
            TransportError: if a step failed (first call only), with the connection's state.
                Further failures are added as notes.
        """
        if self._state == _CLOSED:
            return
        self._state = _CLOSED
        failures = self._release()
        if failures:
            first, *others = failures
            error = TransportError(
                f"closing {self._name} failed: {first}", submission=self._submission
            )
            for other in others:
                error.add_note(f"closing also failed: {other}")
            raise error from first.cause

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
        return f"UsbTransport({self._address.identifier!r}, state={self._state!r})"

    # -- Opening ----------------------------------------------------------------------------

    @property
    def _name(self) -> str:
        return f"USB device {self._address.identifier}"

    def _select_device(self) -> Any:
        """Enumerate the devices with the address's IDs and return the one to use."""
        pyusb = self._pyusb
        address = self._address
        try:
            devices = list(
                pyusb.core.find(
                    find_all=True, idVendor=address.vendor_id, idProduct=address.product_id
                )
            )
        except pyusb.no_backend_error as exc:
            raise TransportConnectionError(
                "no USB backend is available to PyUSB (install libusb 1.0 or another backend "
                f"PyUSB supports); cannot open {self._name}",
                submission=_NOT_STARTED,
            ) from exc
        except OSError as exc:
            raise TransportConnectionError(
                f"listing USB devices for {self._name} failed: {_describe(exc)}",
                submission=_NOT_STARTED,
            ) from exc
        try:
            selected = self._choose(devices)
        except PrentError as error:
            # Handles opened to read serial numbers are closed; the selection error is reported.
            for failure in _dispose_all(self._pyusb, devices):
                error.add_note(f"cleanup after the failed selection also failed: {failure}")
            raise
        except BaseException:
            _dispose_all(self._pyusb, devices)
            raise
        failures = _dispose_all(self._pyusb, [d for d in devices if d is not selected])
        if failures:
            failures += _dispose_all(self._pyusb, [selected])
            release_error = TransportConnectionError(
                f"releasing USB devices not selected for {self._name} failed: {failures[0]}",
                submission=_NOT_STARTED,
            )
            for other in failures[1:]:
                release_error.add_note(f"cleanup also failed: {other}")
            raise release_error from failures[0].cause
        return selected

    def _choose(self, devices: list[Any]) -> Any:
        address = self._address
        ids = f"{address.vendor_id:04x}:{address.product_id:04x}"
        if address.serial is None:
            if not devices:
                raise TransportConnectionError(
                    f"no USB device with ID {ids} was found for {address.identifier!r}",
                    submission=_NOT_STARTED,
                )
            if len(devices) > 1:
                raise ConfigurationError(
                    f"{len(devices)} USB devices with ID {ids} were found for "
                    f"{address.identifier!r}; add the serial number to select one "
                    f"(usb://0x{address.vendor_id:04x}:0x{address.product_id:04x}/SERIAL)"
                )
            return devices[0]
        matches: list[Any] = []
        unreadable: list[tuple[Any, BaseException]] = []
        for device in devices:
            try:
                serial = self._serial_of(device)
            except _PYUSB_ERRORS as exc:
                unreadable.append((device, exc))
                continue
            if serial == address.serial:
                matches.append(device)
        if len(matches) > 1:
            raise ConfigurationError(
                f"{len(matches)} USB devices with ID {ids} report the serial number "
                f"{address.serial!r}; Prent does not choose between them"
            )
        if matches:
            return matches[0]
        if unreadable:
            device, cause = unreadable[0]
            error = TransportConnectionError(
                f"no USB device with ID {ids} and serial number {address.serial!r} was found; "
                f"the serial number of {len(unreadable)} of {len(devices)} device(s) with that "
                f"ID could not be read ({_describe(cause)}). Check that the device is "
                "accessible to this user (on Linux, for example, through a udev rule; Prent "
                "does not change permissions)",
                submission=_NOT_STARTED,
            )
            raise error from cause
        raise TransportConnectionError(
            f"no USB device with ID {ids} and serial number {address.serial!r} was found "
            f"({len(devices)} device(s) with that ID have other serial numbers or none)",
            submission=_NOT_STARTED,
        )

    def _serial_of(self, device: Any) -> str | None:
        """The device's serial number, or ``None`` if it has no serial number descriptor."""
        index = device.iSerialNumber
        if not index:
            return None
        device.default_timeout = _milliseconds(self._timeouts.connect)
        value: Any = self._pyusb.util.get_string(device, index)
        return value if isinstance(value, str) else None

    def _claim(self, device: Any) -> _Selection:
        """Choose the interface and endpoints, detach a kernel driver if needed, claim."""
        device.default_timeout = _milliseconds(self._timeouts.connect)
        try:
            configuration = device.get_active_configuration()
        except _PYUSB_ERRORS as exc:
            raise self._open_error(
                "reading the active configuration of", exc, extra=_CONFIGURATION_HINT
            ) from exc
        selection = _select_interface(configuration, self._name)
        number = selection.interface
        self._interface = number
        try:
            active = bool(device.is_kernel_driver_active(number))
        except NotImplementedError:
            active = False  # the platform's backend has no kernel drivers to detach
        except _PYUSB_ERRORS as exc:
            raise self._open_error(
                f"checking for a kernel driver on interface {number} of", exc
            ) from exc
        if active:
            try:
                device.detach_kernel_driver(number)
            except _PYUSB_ERRORS as exc:
                raise self._open_error(
                    f"detaching the kernel driver from interface {number} of", exc
                ) from exc
            self._detached = True
        try:
            self._pyusb.util.claim_interface(device, number)
        except _PYUSB_ERRORS as exc:
            raise self._open_error(f"claiming interface {number} of", exc) from exc
        self._claimed = True
        if selection.alternates > 1:
            # PyUSB assumes alternate setting 0 unless told otherwise, and the device's current
            # setting is unknown: select the chosen one explicitly.
            try:
                device.set_interface_altsetting(
                    interface=number, alternate_setting=selection.alternate
                )
            except _PYUSB_ERRORS as exc:
                raise self._open_error(
                    f"selecting alternate setting {selection.alternate} of interface {number} of",
                    exc,
                ) from exc
        return selection

    def _open_error(self, action: str, exc: BaseException, *, extra: str = "") -> PrentError:
        code = getattr(exc, "errno", None)
        hint = extra
        if code in _ACCESS_DENIED:
            hint = (
                "access was denied; the operator must grant this user access to the device "
                "(on Linux, for example, through a udev rule). Prent does not change permissions"
            )
        elif code in _BUSY:
            hint = "the interface is in use by another program or driver"
        message = f"{action} {self._name} failed: {_describe(exc)}"
        if hint:
            message = f"{message}; {hint}"
        return TransportConnectionError(message, submission=_NOT_STARTED)

    # -- Cleanup ----------------------------------------------------------------------------

    def _release(self) -> list[_Failure]:
        """Undo what this transport acquired, in reverse order; return what failed."""
        failures: list[_Failure] = []
        device, self._device = self._device, None
        if device is None:
            return failures
        number = self._interface
        if self._claimed:
            self._claimed = False
            try:
                self._pyusb.util.release_interface(device, number)
            except _PYUSB_ERRORS as exc:
                failures.append(_Failure(f"releasing interface {number}", exc))
        if self._detached:
            self._detached = False
            try:
                device.attach_kernel_driver(number)
            except _PYUSB_ERRORS as exc:
                failures.append(
                    _Failure(f"reattaching the kernel driver of interface {number}", exc)
                )
        try:
            self._pyusb.util.dispose_resources(device)
        except _PYUSB_ERRORS as exc:
            failures.append(_Failure("disposing of the device handle", exc))
        return failures

    # -- Transfers --------------------------------------------------------------------------

    @property
    def _submission(self) -> SubmissionState:
        return _INTERRUPTED if self._transfer_possible else _NOT_STARTED

    def _require_open(self, operation: str) -> tuple[Any, _Selection]:
        if self._state != _OPEN or self._device is None or self._selection is None:
            raise RuntimeError(f"cannot {operation}: transport is {self._state}")
        return self._device, self._selection

    def _receive(
        self, operation: str, max_bytes: int, limit: float, *, quiet: bool = False
    ) -> bytes | None:
        """Bulk IN transfers until one returns data within *limit* seconds; ``None`` if the
        deadline passed first. A PyUSB timeout is raised as a ``TransportTimeoutError``, or with
        *quiet* ends the wait like the deadline does."""
        device, selection = self._require_open(operation)
        endpoint = selection.in_endpoint
        if endpoint is None:
            raise RuntimeError(
                f"cannot {operation}: the selected interface of {self._name} has no bulk IN "
                "endpoint (capabilities.reading is UNSUPPORTED)"
            )
        if not is_count(max_bytes, 1):
            raise ValueError(f"max_bytes must be a positive integer, got {max_bytes!r}")
        size = min(max_bytes, MAX_TRANSFER_SIZE)
        deadline = _monotonic() + limit
        while True:
            remaining = deadline - _monotonic()
            if remaining <= 0:
                return None
            try:
                result: Any = device.read(endpoint, size, timeout=_milliseconds(remaining))
            except OSError as exc:
                error = self._io_error("reading from", exc)
                if quiet and isinstance(error, TransportTimeoutError):
                    return None
                raise error from exc
            received = self._received(result, size)
            if received:
                return received
            # A zero-length packet means "no data yet": keep waiting within the same deadline.

    def _accepted(self, written: Any, offered: int) -> int:
        if written == 0 and type(written) is int:
            raise TransportConnectionError(
                f"{self._name} accepted 0 of {offered} bytes; treating the device as failed",
                submission=_INTERRUPTED,
            )
        if not is_count(written, 1, offered):
            raise TransportContractError(
                f"PyUSB reported {written!r} bytes written to {self._name} for {offered} "
                "offered; what was transferred is unknown",
                submission=_INTERRUPTED,
            )
        result: int = written
        return result

    def _received(self, result: Any, size: int) -> bytes:
        try:
            received = memoryview(result).cast("B").tobytes()
        except TypeError:
            received = None
        if received is None or len(received) > size:
            raise TransportContractError(
                f"PyUSB returned {type(result).__name__} from {self._name} for a read of at most "
                f"{size} bytes",
                submission=self._submission,
            )
        return received

    def _io_error(self, action: str, exc: OSError) -> TransportError:
        submission = self._submission
        timeout_error = self._pyusb.timeout_error
        if (timeout_error is not None and isinstance(exc, timeout_error)) or (
            isinstance(exc, TimeoutError) or exc.errno in _TIMED_OUT
        ):
            return TransportTimeoutError(
                f"{action} {self._name} timed out: {_describe(exc)}", submission=submission
            )
        if exc.errno in _DISCONNECTED:
            return TransportConnectionError(
                f"{self._name} was disconnected while {action.split()[0]}: {_describe(exc)}",
                submission=submission,
            )
        return TransportError(
            f"{action} {self._name} failed: {_describe(exc)}", submission=submission
        )


def usb_transport_factory(address: ConnectionAddress, timeouts: TransportTimeouts) -> UsbTransport:
    """A :class:`~prent.transports.TransportFactory` for ``usb://`` addresses. No I/O.

    Raises:
        ConfigurationError: if *address* is not a ``usb://`` address, or PyUSB is not installed
            (``NOT_STARTED``).
        TypeError: if *address* is not a parsed connection address, or *timeouts* is not a
            :class:`~prent.transports.TransportTimeouts`.
    """
    if isinstance(address, UsbAddress):
        return UsbTransport(address, timeouts)
    scheme = getattr(type(address), "scheme", None)
    if scheme is None:
        raise TypeError(f"address must be a parsed connection address, got {address!r}")
    raise ConfigurationError(
        f"the USB transport cannot connect to {address.identifier!r}: "
        "only usb:// addresses are supported"
    )


# -- Descriptor selection -----------------------------------------------------------------------

_CONFIGURATION_HINT = "Prent uses the device's active configuration and never changes it"


def _select_interface(configuration: Any, name: str) -> _Selection:
    """Choose the printer interface setting and its endpoints from *configuration*.

    Pure: reads descriptors already fetched by PyUSB, sends nothing to the device.
    """
    alternates: dict[int, int] = {}
    usable: list[_Selection] = []
    problems: list[str] = []
    for setting in configuration:
        number = int(setting.bInterfaceNumber)
        alternate = int(setting.bAlternateSetting)
        alternates[number] = alternates.get(number, 0) + 1
        protocol = setting.bInterfaceProtocol
        if (setting.bInterfaceClass, setting.bInterfaceSubClass) != (
            _PRINTER_CLASS,
            _PRINTER_SUBCLASS,
        ) or protocol not in (_UNIDIRECTIONAL, _BIDIRECTIONAL):
            continue
        outs: list[int] = []
        ins: list[int] = []
        for endpoint in setting:
            if endpoint.bmAttributes & _TRANSFER_TYPE_MASK != _BULK:
                continue
            address = int(endpoint.bEndpointAddress)
            (ins if address & _DIRECTION_IN else outs).append(address)
        label = f"interface {number} alternate setting {alternate}"
        if len(outs) != 1:
            problems.append(f"{label} has {len(outs)} bulk OUT endpoints instead of 1")
            continue
        in_endpoint: int | None = None
        if protocol == _BIDIRECTIONAL:
            if len(ins) != 1:
                problems.append(
                    f"{label} is bidirectional but has {len(ins)} bulk IN endpoints instead of 1"
                )
                continue
            in_endpoint = ins[0]
        usable.append(_Selection(number, alternate, 0, outs[0], in_endpoint))
    if problems:
        raise ConfigurationError(
            f"{name} has a printer interface that Prent cannot use unambiguously: "
            + "; ".join(problems)
        )
    if not usable:
        raise ConfigurationError(
            f"{name} has no USB Printer Class interface with the unidirectional or "
            "bidirectional protocol (class 7, subclass 1, protocol 1 or 2) in its active "
            "configuration; vendor-specific interfaces and other protocols (such as IEEE "
            "1284.4) are not selected"
        )
    numbers = sorted({selection.interface for selection in usable})
    if len(numbers) > 1:
        raise ConfigurationError(
            f"{name} has {len(numbers)} printer interfaces ({', '.join(map(str, numbers))}); "
            "Prent does not choose between them"
        )
    best = min(usable, key=lambda s: (s.in_endpoint is None, s.alternate))
    return _Selection(
        best.interface,
        best.alternate,
        alternates[best.interface],
        best.out_endpoint,
        best.in_endpoint,
    )


# -- Helpers ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Failure:
    """A cleanup step that failed, and why."""

    step: str
    cause: BaseException

    def __str__(self) -> str:
        return f"{self.step}: {_describe(self.cause)}"


def _dispose_all(pyusb: _PyUsb, devices: list[Any]) -> list[_Failure]:
    """Release PyUSB's handle and claims for each device; return what failed."""
    failures: list[_Failure] = []
    for device in devices:
        try:
            pyusb.util.dispose_resources(device)
        except _PYUSB_ERRORS as exc:
            failures.append(_Failure("releasing a USB device", exc))
    return failures


def _milliseconds(seconds: float) -> int:
    """*seconds* as a positive whole number of milliseconds, rounded up.

    PyUSB treats a timeout of 0 as "wait forever", so a positive limit never becomes 0.
    """
    return max(1, math.ceil(seconds * 1000))


def _byte_view(data: object) -> memoryview:
    if not isinstance(data, bytes | memoryview):
        raise TypeError(f"data must be bytes or memoryview, got {type(data).__name__}")
    view = memoryview(data)
    if view.ndim != 1 or view.itemsize != 1:
        raise TypeError("data must be a one-dimensional buffer of bytes")
    return view


def _describe(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__
