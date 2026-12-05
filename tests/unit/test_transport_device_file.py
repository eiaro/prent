"""The Linux device-file transport with controlled operating-system doubles (issue #15).

Platform rejection, lifecycle, the open flags, partial writes, temporary unavailability within
one write deadline, error classification, submission state (decision 35, D11-CERT), invalid
return values and cleanup. Fake ``os.open``, ``os.write``, ``os.close``, ``select.poll`` and a
fake clock make every case deterministic and portable: nothing here opens a device, and these
tests run on every operating system. Real descriptors are exercised on Linux in
``tests/integration/test_transport_device_file_fifo.py``.

Requirements: TC-CN-03, TC-CN-08, TC-CN-09, TC-CN-11, TC-ST-04, TC-ST-07, TC-ST-08.
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import pytest

from prent import (
    ConfigurationError,
    PrentError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
)
from prent.transports import (
    DeviceFileAddress,
    DeviceFileTransport,
    ReadableTransport,
    Transmission,
    Transport,
    TransportFactory,
    TransportTimeouts,
    device_file_transport_factory,
    parse_connection,
    require_readable,
)
from prent.transports import device_file as device_module

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
ADDRESS = DeviceFileAddress("file:///dev/usb/lp0")
FD = 7


def _os_error(code: int) -> OSError:
    """The exception ``os.write`` raises for *code* (Python picks the subclass from errno)."""
    return OSError(code, os.strerror(code))


EAGAIN = errno.EAGAIN
WOULD_BLOCK = errno.EWOULDBLOCK


# --- Doubles ----------------------------------------------------------------------------------


@dataclass
class Clock:
    """A monotonic clock that moves only when a double advances it."""

    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class FakePoller:
    system: FakeSystem
    registered: list[tuple[int, int]] = field(default_factory=list)

    def register(self, fd: int, events: int) -> None:
        self.registered.append((fd, events))

    def poll(self, timeout_ms: int) -> list[tuple[int, int]]:
        system = self.system
        system.calls.append(f"poll {timeout_ms}")
        system.poll_timeouts.append(timeout_ms)
        step = system.polls.popleft() if system.polls else None
        if isinstance(step, BaseException):
            raise step
        # A number is how long the wait took; None means it waited the whole timeout.
        system.clock.now += timeout_ms / 1000 if step is None else step
        return [(fd, device_module._POLLOUT) for fd, _ in self.registered]


@dataclass
class FakeSystem:
    """Stands in for ``os.open``, ``os.write``, ``os.close`` and ``select.poll``.

    ``writes`` scripts one ``os.write`` call each: an exception to raise, or a value to return
    as is. Once the script is used up, every byte offered is accepted. ``polls`` scripts each
    wait.
    """

    clock: Clock
    open_result: BaseException | None = None
    open_takes: float = 0.0
    writes: deque[Any] = field(default_factory=deque)
    polls: deque[Any] = field(default_factory=deque)
    close_error: BaseException | None = None
    calls: list[str] = field(default_factory=list)
    opened: list[tuple[str, int]] = field(default_factory=list)
    written: bytearray = field(default_factory=bytearray)
    poll_timeouts: list[int] = field(default_factory=list)
    closed: list[int] = field(default_factory=list)

    def open(self, path: str, flags: int) -> int:
        self.calls.append(f"open {path}")
        self.opened.append((path, flags))
        self.clock.now += self.open_takes
        if self.open_result is not None:
            raise self.open_result
        return FD

    def write(self, fd: int, data: memoryview) -> object:
        assert fd == FD
        assert isinstance(data, memoryview)
        self.calls.append(f"write {len(data)}")
        step = self.writes.popleft() if self.writes else len(data)
        if isinstance(step, BaseException):
            raise step
        if type(step) is int and 0 < step <= len(data):
            self.written += data[:step]
        return step

    def close(self, fd: int) -> None:
        self.calls.append("close")
        self.closed.append(fd)
        if self.close_error is not None:
            raise self.close_error

    def poll(self) -> FakePoller:
        return FakePoller(self)


@pytest.fixture
def system(monkeypatch: pytest.MonkeyPatch) -> FakeSystem:
    clock = Clock()
    fake = FakeSystem(clock)
    monkeypatch.setattr(device_module, "_PLATFORM", "linux")
    monkeypatch.setattr(device_module, "_os_open", fake.open)
    monkeypatch.setattr(device_module, "_os_write", fake.write)
    monkeypatch.setattr(device_module, "_os_close", fake.close)
    monkeypatch.setattr(device_module, "_poll", fake.poll)
    monkeypatch.setattr(device_module, "_monotonic", clock)
    return fake


def _opened(system: FakeSystem, timeouts: TransportTimeouts | None = None) -> DeviceFileTransport:
    transport = DeviceFileTransport(ADDRESS, timeouts)
    transport.open()
    return transport


# --- Construction, platform and factory -------------------------------------------------------


def test_construction_performs_no_io(system: FakeSystem) -> None:
    """TC-CN-03: building a transport touches no device."""
    transport = DeviceFileTransport(ADDRESS)
    assert system.calls == []
    assert transport.address is ADDRESS
    assert transport.timeouts == TransportTimeouts()
    assert not transport.is_open
    assert not transport.closed
    assert repr(transport) == "DeviceFileTransport('file:///dev/usb/lp0', state='not opened')"


def test_capabilities_are_write_only_without_timeout_guarantee(system: FakeSystem) -> None:
    """TC-ST-08: reading is unsupported; timeouts are reported conservatively (decision 42)."""
    transport = DeviceFileTransport(ADDRESS)
    assert transport.capabilities.reading is Support.UNSUPPORTED
    assert transport.capabilities.timeouts is Support.UNSUPPORTED
    assert isinstance(transport, Transport)
    assert not isinstance(transport, ReadableTransport)
    assert not hasattr(transport, "read")
    with pytest.raises(UnsupportedCapabilityError) as caught:
        require_readable(transport)
    assert caught.value.submission is NOT_STARTED


@pytest.mark.parametrize("address", ["/dev/usb/lp0", parse_connection("tcp://192.0.2.1"), None])
def test_construction_rejects_other_addresses(system: FakeSystem, address: Any) -> None:
    with pytest.raises(TypeError, match="DeviceFileAddress"):
        DeviceFileTransport(address)


def test_construction_rejects_other_timeouts(system: FakeSystem) -> None:
    with pytest.raises(TypeError, match="TransportTimeouts"):
        DeviceFileTransport(ADDRESS, 5.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("platform", ["win32", "darwin", "freebsd14", "cygwin", "emscripten"])
def test_unsupported_platforms_are_rejected_before_device_io(
    system: FakeSystem, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(device_module, "_PLATFORM", platform)
    with pytest.raises(ConfigurationError, match="requires Linux") as caught:
        DeviceFileTransport(ADDRESS)
    assert caught.value.submission is NOT_STARTED
    assert platform in str(caught.value)
    with pytest.raises(ConfigurationError, match="requires Linux"):
        device_file_transport_factory(ADDRESS, TransportTimeouts())
    assert system.calls == []


def test_factory_builds_an_unopened_transport(system: FakeSystem) -> None:
    factory: TransportFactory = device_file_transport_factory
    timeouts = TransportTimeouts(connect=1, write=2, read=3)
    transport = factory(ADDRESS, timeouts)
    assert isinstance(transport, DeviceFileTransport)
    assert transport.timeouts is timeouts
    assert not transport.is_open
    assert system.calls == []


@pytest.mark.parametrize("identifier", ["tcp://192.0.2.1", "usb://0x04f9:0x209d"])
def test_factory_rejects_other_schemes(system: FakeSystem, identifier: str) -> None:
    with pytest.raises(ConfigurationError, match="only file://") as caught:
        device_file_transport_factory(parse_connection(identifier), TransportTimeouts())
    assert caught.value.submission is NOT_STARTED


def test_factory_rejects_unparsed_addresses(system: FakeSystem) -> None:
    with pytest.raises(TypeError, match="parsed connection address"):
        device_file_transport_factory("file:///dev/usb/lp0", TransportTimeouts())  # type: ignore[arg-type]


def test_importing_and_constructing_on_this_operating_system() -> None:
    """The module imports everywhere; only Linux can construct a transport (no patching)."""
    code = (
        "import json, sys\n"
        "from prent import ConfigurationError\n"
        "from prent.transports import DeviceFileTransport, parse_connection\n"
        "try:\n"
        "    DeviceFileTransport(parse_connection('file:///dev/usb/lp0'))\n"
        "    outcome = 'constructed'\n"
        "except ConfigurationError:\n"
        "    outcome = 'rejected'\n"
        "print(json.dumps([sys.platform, outcome]))\n"
    )
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    platform, outcome = json.loads(result.stdout)
    assert outcome == ("constructed" if platform.startswith("linux") else "rejected")


# --- open -------------------------------------------------------------------------------------


def test_open_uses_the_validated_path_write_only_and_non_blocking(system: FakeSystem) -> None:
    transport = _opened(system)
    assert transport.is_open
    assert system.opened == [("/dev/usb/lp0", device_module._OPEN_FLAGS)]
    assert system.calls == ["open /dev/usb/lp0"]


def test_open_flags_on_linux() -> None:
    """Write-only, non-blocking, no controlling terminal, never created or truncated."""
    if sys.platform != "linux":
        pytest.skip("the open flags exist only on Linux")
    else:
        flags = device_module._OPEN_FLAGS
        assert flags & os.O_ACCMODE == os.O_WRONLY
        assert flags & os.O_NONBLOCK
        assert flags & os.O_NOCTTY
        assert flags & os.O_CLOEXEC
        assert not flags & (os.O_CREAT | os.O_TRUNC | os.O_APPEND)


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(errno.ENOENT, "No such file or directory"),
        PermissionError(errno.EACCES, "Permission denied"),
        _os_error(errno.EBUSY),
        _os_error(errno.ENODEV),
        _os_error(errno.ENXIO),
        _os_error(errno.EIO),
    ],
)
def test_open_failure_is_a_connection_error_before_submission(
    system: FakeSystem, error: OSError
) -> None:
    """Missing, inaccessible and busy devices: nothing was written (D11-CERT)."""
    system.open_result = error
    transport = DeviceFileTransport(ADDRESS)
    with pytest.raises(TransportConnectionError, match="could not open /dev/usb/lp0") as caught:
        transport.open()
    assert type(caught.value) is TransportConnectionError
    assert caught.value.submission is NOT_STARTED
    assert caught.value.__cause__ is error
    assert transport.closed
    assert system.closed == []
    with pytest.raises(RuntimeError, match="opened only once"):
        transport.open()
    transport.close()
    assert system.calls == ["open /dev/usb/lp0"]


def test_open_reporting_a_timeout_is_a_timeout_error(system: FakeSystem) -> None:
    system.open_result = _os_error(errno.ETIMEDOUT)
    with pytest.raises(TransportTimeoutError) as caught:
        DeviceFileTransport(ADDRESS).open()
    assert caught.value.submission is NOT_STARTED


def test_open_that_outlasts_the_connect_timeout_closes_and_times_out(system: FakeSystem) -> None:
    system.open_takes = 2.5
    transport = DeviceFileTransport(ADDRESS, TransportTimeouts(connect=2))
    with pytest.raises(TransportTimeoutError, match="connect timeout") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert system.closed == [FD]
    assert transport.closed
    assert not transport.is_open


def test_open_within_the_connect_timeout_succeeds(system: FakeSystem) -> None:
    system.open_takes = 2.0
    transport = _opened(system, TransportTimeouts(connect=2))
    assert transport.is_open


def test_cleanup_failure_after_a_slow_open_keeps_the_original_error(system: FakeSystem) -> None:
    system.open_takes = 3
    system.close_error = _os_error(errno.EIO)
    with pytest.raises(TransportTimeoutError) as caught:
        DeviceFileTransport(ADDRESS, TransportTimeouts(connect=1)).open()
    assert caught.value.submission is NOT_STARTED
    assert any("closing the device file also failed" in note for note in caught.value.__notes__)
    assert system.closed == [FD]


def test_interruption_after_open_releases_the_descriptor(
    system: FakeSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = iter([1000.0])

    def clock() -> float:
        try:
            return next(calls)
        except StopIteration:
            raise KeyboardInterrupt from None

    monkeypatch.setattr(device_module, "_monotonic", clock)
    transport = DeviceFileTransport(ADDRESS)
    with pytest.raises(KeyboardInterrupt):
        transport.open()
    assert system.closed == [FD]
    assert transport.closed


def test_open_twice_or_after_close_is_a_programming_error(system: FakeSystem) -> None:
    transport = _opened(system)
    with pytest.raises(RuntimeError, match="opened only once"):
        transport.open()
    transport.close()
    with pytest.raises(RuntimeError, match="opened only once"):
        transport.open()
    assert system.calls.count("open /dev/usb/lp0") == 1


# --- write: success, partial writes and misuse ------------------------------------------------


def test_write_returns_the_accepted_count(system: FakeSystem) -> None:
    transport = _opened(system)
    assert transport.write(b"abcdef") == 6
    assert transport.write(memoryview(b"xyz")) == 3
    assert bytes(system.written) == b"abcdefxyz"


def test_partial_write_returns_immediately(system: FakeSystem) -> None:
    """A partial count is returned at once; the transport never writes the rest itself."""
    system.writes.extend([2])
    transport = _opened(system)
    assert transport.write(b"abcdef") == 2
    assert system.calls == ["open /dev/usb/lp0", "write 6"]
    assert bytes(system.written) == b"ab"


def test_write_misuse_is_a_programming_error(system: FakeSystem) -> None:
    transport = DeviceFileTransport(ADDRESS)
    with pytest.raises(RuntimeError, match="not opened"):
        transport.write(b"x")
    transport.open()
    with pytest.raises(ValueError, match="empty"):
        transport.write(b"")
    with pytest.raises(TypeError, match="bytes or memoryview"):
        transport.write(bytearray(b"x"))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="one-dimensional"):
        transport.write(memoryview(b"abcd").cast("B", (2, 2)))
    transport.close()
    with pytest.raises(RuntimeError, match="closed"):
        transport.write(b"x")
    assert not any(call.startswith("write") for call in system.calls)
    for error in (RuntimeError, ValueError, TypeError):
        assert not issubclass(error, PrentError)


# --- write: temporary unavailability and the single deadline ----------------------------------


@pytest.mark.parametrize("code", [EAGAIN, WOULD_BLOCK, errno.EINTR])
def test_temporary_unavailability_waits_and_continues(system: FakeSystem, code: int) -> None:
    system.writes.extend([_os_error(code), 4])
    system.polls.extend([0.5])
    transport = _opened(system)
    assert transport.write(b"abcdef") == 4
    assert system.calls == ["open /dev/usb/lp0", "write 6", "poll 10000", "write 6"]
    assert bytes(system.written) == b"abcd"


def test_the_deadline_is_not_restarted_after_unavailability(system: FakeSystem) -> None:
    """One monotonic deadline per write call: each wait gets only the time left."""
    system.writes.extend([_os_error(EAGAIN)] * 3)
    system.polls.extend([4.0, 4.0])
    transport = _opened(system)
    assert transport.write(b"abc") == 3
    assert system.poll_timeouts == [10000, 6000, 2000]


def test_wait_rounds_up_to_whole_milliseconds(system: FakeSystem) -> None:
    system.writes.extend([_os_error(EAGAIN), _os_error(EAGAIN)])
    system.polls.extend([9.9995])
    transport = _opened(system)
    transport.write(b"a")
    assert system.poll_timeouts == [10000, 1]


def test_unavailability_until_the_deadline_before_any_transfer_is_not_started(
    system: FakeSystem,
) -> None:
    """D11-CERT: EAGAIN accepts nothing, so a first write that never succeeds sent nothing."""
    system.writes.extend([_os_error(EAGAIN)] * 3)
    system.polls.extend([None, None])
    transport = _opened(system, TransportTimeouts(write=1.5))
    with pytest.raises(
        TransportTimeoutError, match=r"within the write timeout \(1.5 s\)"
    ) as caught:
        transport.write(b"abc")
    assert caught.value.submission is NOT_STARTED
    assert isinstance(caught.value.__cause__, BlockingIOError)
    assert system.poll_timeouts == [1500]
    assert system.written == b""
    assert transport.is_open


def test_unavailability_after_accepted_bytes_is_interrupted(system: FakeSystem) -> None:
    system.writes.extend([2, _os_error(EAGAIN), _os_error(EAGAIN)])
    transport = _opened(system, TransportTimeouts(write=1))
    assert transport.write(b"abcd") == 2
    with pytest.raises(TransportTimeoutError) as caught:
        transport.write(b"cd")
    assert caught.value.submission is INTERRUPTED


def test_wait_failure_keeps_the_connection_state(system: FakeSystem) -> None:
    failure = _os_error(errno.ENOMEM)
    system.writes.extend([_os_error(EAGAIN)])
    system.polls.extend([failure])
    transport = _opened(system)
    with pytest.raises(TransportError, match="waiting for /dev/usb/lp0") as caught:
        transport.write(b"abc")
    assert type(caught.value) is TransportError
    assert caught.value.submission is NOT_STARTED
    assert caught.value.__cause__ is failure


def test_interruption_during_a_wait_keeps_zero_transfer(system: FakeSystem) -> None:
    system.writes.extend([_os_error(EAGAIN)])
    system.polls.extend([KeyboardInterrupt()])
    system.close_error = _os_error(errno.EIO)
    transport = _opened(system)
    with pytest.raises(KeyboardInterrupt):
        transport.write(b"abc")
    with pytest.raises(TransportError) as caught:
        transport.close()
    assert caught.value.submission is NOT_STARTED


# --- write: failures --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        _os_error(errno.ENODEV),
        _os_error(errno.ENXIO),
        _os_error(errno.EPIPE),
        *([_os_error(errno.ESHUTDOWN)] if hasattr(errno, "ESHUTDOWN") else []),
        BrokenPipeError(errno.EPIPE, "Broken pipe"),
    ],
)
def test_disconnection_while_writing_is_interrupted(system: FakeSystem, error: OSError) -> None:
    system.writes.extend([error])
    transport = _opened(system)
    with pytest.raises(TransportConnectionError, match="disconnected") as caught:
        transport.write(b"abc")
    assert type(caught.value) is TransportConnectionError
    assert caught.value.submission is INTERRUPTED
    assert caught.value.__cause__ is error


@pytest.mark.parametrize("code", [errno.EIO, errno.ENOSPC, errno.EINVAL, errno.EFAULT])
def test_generic_write_failure_is_interrupted_even_on_the_first_write(
    system: FakeSystem, code: int
) -> None:
    """D11-CERT: os.write() failed without establishing zero transfer."""
    error = _os_error(code)
    system.writes.extend([error])
    transport = _opened(system)
    with pytest.raises(TransportError, match="writing to /dev/usb/lp0 failed") as caught:
        transport.write(b"abc")
    assert type(caught.value) is TransportError
    assert caught.value.submission is INTERRUPTED
    assert caught.value.__cause__ is error


def test_operating_system_timeout_while_writing_is_interrupted(system: FakeSystem) -> None:
    system.writes.extend([_os_error(errno.ETIMEDOUT)])
    transport = _opened(system)
    with pytest.raises(TransportTimeoutError) as caught:
        transport.write(b"abc")
    assert caught.value.submission is INTERRUPTED


def test_zero_accepted_is_a_connection_error(system: FakeSystem) -> None:
    system.writes.extend([0])
    transport = _opened(system)
    with pytest.raises(TransportConnectionError, match="accepted 0 of 3 bytes") as caught:
        transport.write(b"abc")
    assert type(caught.value) is TransportConnectionError
    assert caught.value.submission is INTERRUPTED


@pytest.mark.parametrize("value", [True, False, -1, 4, 1.0, None, "3", b"3"])
def test_impossible_counts_break_the_contract(system: FakeSystem, value: object) -> None:
    system.writes.extend([value])
    transport = _opened(system)
    with pytest.raises(TransportContractError, match="returned") as caught:
        transport.write(b"abc")
    assert caught.value.submission is INTERRUPTED


def test_unexpected_exception_inside_write_propagates_and_counts_as_possible_transfer(
    system: FakeSystem,
) -> None:
    system.writes.extend([KeyboardInterrupt()])
    system.close_error = _os_error(errno.EIO)
    transport = _opened(system)
    with pytest.raises(KeyboardInterrupt):
        transport.write(b"abc")
    with pytest.raises(TransportError) as caught:
        transport.close()
    assert caught.value.submission is INTERRUPTED


def test_certainty_is_never_downgraded_after_a_failure(system: FakeSystem) -> None:
    """Once data may have been transferred, later errors stay INTERRUPTED."""
    system.writes.extend([_os_error(errno.EIO), _os_error(EAGAIN), _os_error(EAGAIN)])
    system.close_error = _os_error(errno.EIO)
    transport = _opened(system, TransportTimeouts(write=1))
    with pytest.raises(TransportError):
        transport.write(b"abc")
    with pytest.raises(TransportTimeoutError) as timed_out:
        transport.write(b"abc")
    assert timed_out.value.submission is INTERRUPTED
    with pytest.raises(TransportError) as closing:
        transport.close()
    assert closing.value.submission is INTERRUPTED


def test_write_failures_never_reopen_or_repeat(system: FakeSystem) -> None:
    """TC-CN-09: an ambiguous write is not repeated, and the device is not reopened."""
    system.writes.extend([_os_error(errno.ENODEV)])
    transport = _opened(system)
    with pytest.raises(TransportConnectionError):
        transport.write(b"abc")
    assert system.calls == ["open /dev/usb/lp0", "write 3"]


# --- close and the context manager ------------------------------------------------------------


def test_close_is_idempotent(system: FakeSystem) -> None:
    transport = _opened(system)
    transport.close()
    transport.close()
    assert system.closed == [FD]
    assert transport.closed
    assert not transport.is_open


def test_close_before_open_does_nothing(system: FakeSystem) -> None:
    transport = DeviceFileTransport(ADDRESS)
    transport.close()
    assert transport.closed
    assert system.calls == []


def test_close_failure_is_raised_once_and_never_retried(system: FakeSystem) -> None:
    error = _os_error(errno.EIO)
    system.close_error = error
    transport = _opened(system)
    with pytest.raises(TransportError, match="closing /dev/usb/lp0 failed") as caught:
        transport.close()
    assert caught.value.submission is NOT_STARTED
    assert caught.value.__cause__ is error
    transport.close()
    assert system.closed == [FD]
    assert transport.closed


def test_close_failure_after_a_write_is_interrupted(system: FakeSystem) -> None:
    system.close_error = _os_error(errno.EIO)
    transport = _opened(system)
    transport.write(b"abc")
    with pytest.raises(TransportError) as caught:
        transport.close()
    assert caught.value.submission is INTERRUPTED


def test_context_manager_opens_and_closes(system: FakeSystem) -> None:
    with DeviceFileTransport(ADDRESS) as transport:
        assert transport.is_open
        transport.write(b"abc")
    assert transport.closed
    assert system.calls == ["open /dev/usb/lp0", "write 3", "close"]


def test_close_failure_while_an_error_propagates_becomes_a_note(system: FakeSystem) -> None:
    system.writes.extend([_os_error(errno.ENODEV)])
    system.close_error = _os_error(errno.EIO)
    with (
        pytest.raises(TransportConnectionError) as caught,
        DeviceFileTransport(ADDRESS) as transport,
    ):
        transport.write(b"abc")
    assert caught.value.submission is INTERRUPTED
    assert any("closing the transport also failed" in note for note in caught.value.__notes__)


def test_close_failure_without_another_error_is_raised(system: FakeSystem) -> None:
    system.close_error = _os_error(errno.EIO)
    with pytest.raises(TransportError, match="closing"), DeviceFileTransport(ADDRESS):
        pass


# --- With Transmission --------------------------------------------------------------------------


def test_transmission_continues_partial_writes_to_completion(system: FakeSystem) -> None:
    system.writes.extend([3, _os_error(EAGAIN), 4])
    payload = b"0123456789"
    with DeviceFileTransport(ADDRESS) as transport:
        transmission = Transmission(transport, payload)
        transmission.send()
    assert transmission.state is COMPLETED
    assert bytes(system.written) == payload
    assert [call for call in system.calls if call.startswith("write")] == [
        "write 10",
        "write 7",
        "write 7",
        "write 3",
    ]


def test_transmission_timeout_before_any_byte_is_not_started(system: FakeSystem) -> None:
    system.writes.extend([_os_error(EAGAIN)] * 2)
    with DeviceFileTransport(ADDRESS, TransportTimeouts(write=1)) as transport:
        transmission = Transmission(transport, b"payload")
        with pytest.raises(TransportTimeoutError) as caught:
            transmission.send()
    assert caught.value.submission is NOT_STARTED
    assert transmission.state is NOT_STARTED
    with pytest.raises(RuntimeError):
        transmission.send()


def test_transmission_disconnection_mid_job_is_interrupted(system: FakeSystem) -> None:
    system.writes.extend([4, _os_error(errno.ENODEV)])
    with DeviceFileTransport(ADDRESS) as transport:
        transmission = Transmission(transport, b"0123456789")
        with pytest.raises(TransportConnectionError) as caught:
            transmission.send()
    assert caught.value.submission is INTERRUPTED
    assert transmission.state is INTERRUPTED
    assert transmission.bytes_sent == 4
