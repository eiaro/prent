"""The device-file transport on real Linux descriptors, using a local named pipe (issue #15).

``DeviceFileTransport`` accepts only ``/dev/usb/lpN`` paths, so these tests redirect its
``os.open`` call to a FIFO in a temporary directory, with the transport's own flags. Everything
else is real: non-blocking open, ``os.write``, ``EAGAIN``, ``poll`` and ``os.close`` on Linux.
No printer and no ``/dev/usb/lpN`` device is touched, and nothing needs privileges.

A FIFO is not the ``usblp`` driver: these tests establish the transport's behaviour on Linux
descriptors, not with a printer (decision 42).

Requirements: TC-CN-03, TC-CN-08, TC-CN-09, TC-ST-04.
"""

from __future__ import annotations

import contextlib
import errno
import os
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from prent import (
    SubmissionState,
    TransportConnectionError,
    TransportTimeoutError,
)
from prent.transports import (
    DeviceFileAddress,
    DeviceFileTransport,
    Transmission,
    TransportTimeouts,
)
from prent.transports import device_file as device_module

pytestmark = pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="the device-file transport is Linux only"
)

ADDRESS = DeviceFileAddress("file:///dev/usb/lp0")
TIMEOUTS = TransportTimeouts(connect=2, write=0.2, read=1)
# Generous upper bound for a 0.2 s wait on a loaded CI runner; it only catches a missing bound.
SLACK = 5.0


@pytest.fixture
def fifo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A named pipe that the transport opens in place of ``/dev/usb/lp0``."""
    path = tmp_path / "lp0"
    os.mkfifo(path, 0o600)  # type: ignore[attr-defined,unused-ignore]
    real_open = os.open

    def redirect(target: str, flags: int) -> int:
        assert target == "/dev/usb/lp0"
        return real_open(path, flags)

    monkeypatch.setattr(device_module, "_os_open", redirect)
    return path


@pytest.fixture
def reader(fifo: Path) -> Iterator[int]:
    """The reading end, opened first so that the transport's non-blocking open succeeds."""
    fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)  # type: ignore[attr-defined,unused-ignore]
    try:
        yield fd
    finally:
        with contextlib.suppress(OSError):  # a test may have closed it already
            os.close(fd)


def _read_all(fd: int) -> bytes:
    chunks: list[bytes] = []
    while True:
        try:
            chunk = os.read(fd, 1 << 16)
        except BlockingIOError:
            return b"".join(chunks)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _fill(fifo: Path) -> int:
    """Fill the pipe through a second writer; return how many bytes it holds."""
    fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)  # type: ignore[attr-defined,unused-ignore]
    total = 0
    try:
        while True:
            try:
                total += os.write(fd, b"\0" * 4096)
            except BlockingIOError:
                return total
    finally:
        os.close(fd)


def test_open_without_a_reader_is_a_connection_error(fifo: Path) -> None:
    """A real non-blocking open fails at once (ENXIO) instead of waiting for a reader."""
    transport = DeviceFileTransport(ADDRESS, TIMEOUTS)
    with pytest.raises(TransportConnectionError) as caught:
        transport.open()
    assert caught.value.submission is SubmissionState.NOT_STARTED
    assert isinstance(caught.value.__cause__, OSError)
    assert caught.value.__cause__.errno == errno.ENXIO
    assert transport.closed


def test_missing_device_is_a_connection_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "lp9"
    real_open = os.open
    monkeypatch.setattr(device_module, "_os_open", lambda _path, flags: real_open(missing, flags))
    with pytest.raises(TransportConnectionError) as caught:
        DeviceFileTransport(ADDRESS, TIMEOUTS).open()
    assert caught.value.submission is SubmissionState.NOT_STARTED
    assert isinstance(caught.value.__cause__, FileNotFoundError)
    assert not missing.exists()  # never created


@pytest.mark.skipif(
    getattr(os, "geteuid", lambda: 0)() == 0, reason="root bypasses file permissions"
)
def test_permission_denied_is_a_connection_error(fifo: Path, reader: int) -> None:
    fifo.chmod(0o000)
    with pytest.raises(TransportConnectionError) as caught:
        DeviceFileTransport(ADDRESS, TIMEOUTS).open()
    assert caught.value.submission is SubmissionState.NOT_STARTED
    assert isinstance(caught.value.__cause__, PermissionError)


def test_written_bytes_arrive_unchanged(fifo: Path, reader: int) -> None:
    with DeviceFileTransport(ADDRESS, TIMEOUTS) as transport:
        assert transport.write(b"\x1b@hello") == 7
        assert transport.write(memoryview(b"--world")[2:]) == 5
    assert _read_all(reader) == b"\x1b@helloworld"


def test_full_device_returns_a_partial_count_then_times_out(fifo: Path, reader: int) -> None:
    """A partial write returns at once; the next write waits only the write timeout."""
    payload = b"x" * (4 << 20)
    with DeviceFileTransport(ADDRESS, TIMEOUTS) as transport:
        accepted = transport.write(payload)
        assert 0 < accepted < len(payload)
        started = time.monotonic()
        with pytest.raises(TransportTimeoutError) as caught:
            transport.write(payload[accepted:])
        elapsed = time.monotonic() - started
    assert caught.value.submission is SubmissionState.INTERRUPTED
    assert TIMEOUTS.write <= elapsed < TIMEOUTS.write + SLACK
    assert len(_read_all(reader)) == accepted


def test_full_device_before_any_byte_times_out_not_started(fifo: Path, reader: int) -> None:
    held = _fill(fifo)
    with DeviceFileTransport(ADDRESS, TIMEOUTS) as transport:
        transmission = Transmission(transport, b"job")
        with pytest.raises(TransportTimeoutError) as caught:
            transmission.send()
    assert caught.value.submission is SubmissionState.NOT_STARTED
    assert transmission.state is SubmissionState.NOT_STARTED
    assert len(_read_all(reader)) == held  # the job's bytes never entered the pipe


def test_waiting_for_readiness_completes_a_large_job(fifo: Path, reader: int) -> None:
    """Real EAGAIN and poll() cycles while a slow reader drains the pipe."""
    payload = bytes(range(256)) * 8192  # 2 MiB, many times the pipe's capacity
    received = bytearray()
    done = threading.Event()

    def drain() -> None:
        while not done.is_set() or len(received) < len(payload):
            try:
                chunk = os.read(reader, 1 << 14)
            except BlockingIOError:
                time.sleep(0.001)
                continue
            if not chunk:
                return
            received.extend(chunk)

    thread = threading.Thread(target=drain, daemon=True)
    with DeviceFileTransport(ADDRESS, TransportTimeouts(write=10)) as transport:
        # Started once a writer exists: before that, reading the FIFO returns end of file.
        thread.start()
        transmission = Transmission(transport, payload)
        transmission.send()
    done.set()
    thread.join(timeout=30)
    assert not thread.is_alive()
    assert transmission.state is SubmissionState.COMPLETED
    assert bytes(received) == payload


def test_reader_gone_while_writing_is_interrupted(fifo: Path, reader: int) -> None:
    with DeviceFileTransport(ADDRESS, TIMEOUTS) as transport:
        assert transport.write(b"first") == 5
        os.close(reader)
        with pytest.raises(TransportConnectionError) as caught:
            transport.write(b"second")
    assert caught.value.submission is SubmissionState.INTERRUPTED
    assert isinstance(caught.value.__cause__, BrokenPipeError)


def test_close_releases_the_descriptor(fifo: Path, reader: int) -> None:
    transport = DeviceFileTransport(ADDRESS, TIMEOUTS)
    transport.open()
    fd = transport._fd
    assert fd is not None
    os.fstat(fd)
    transport.close()
    with pytest.raises(OSError, match="Bad file descriptor"):
        os.fstat(fd)
