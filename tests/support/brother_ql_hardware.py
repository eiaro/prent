"""The harness of the opt-in Brother QL hardware suite (issues #25 and #48).

Used by ``tests/hardware/conftest.py`` and ``tests/hardware/test_brother_ql_hardware.py``, and
copied into the portable bundle as ``tests/brother_ql_hardware.py``. Test support only:
nothing here is imported by ``src/prent``. It is importable without a printer, so its logic is
covered by ordinary tests (``tests/unit/test_hardware_harness.py``).

What it provides:

- :func:`recording_transport` wraps a production transport and records every operation
  (open, write, read, poll, close) with timestamps, the bytes received and the bytes accepted.
  The wrapper implements **exactly** the transport protocols of the transport it wraps
  (write-only, :class:`~prent.transports.ReadableTransport`,
  :class:`~prent.transports.PollableTransport`), because the driver decides by those protocols
  whether to read status between a job's writes (decision 59). It never changes what it
  carries, and buffers its records in memory during a print so that it adds no file I/O
  between the driver's writes and polls.
- :class:`HardwareRun` is one recorded test: the printer through the public :class:`Printer`
  API, operator prompts, checks and a final verdict.
- Every print attempt ends with a durable ``print-result`` record, whether ``Printer.print``
  returned or raised, so that only a killed process leaves an unresolved intent. The record
  separates a **confirmed non-submission** (``NOT_STARTED``) from an **uncertain** one
  (``INTERRUPTED``, or an exception that does not establish what was sent).
- Each run ends with one :class:`Verdict`. A run whose intended fault did not occur, whose
  preconditions did not hold, or that has unanswered observations is *inconclusive*, never a
  driver failure. A defect of the harness itself is a *harness failure*.

Records are JSON lines in ``br-hw-log.jsonl``; ``br_hw_report.py`` summarises them.
"""

from __future__ import annotations

import datetime
import enum
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Protocol, Self, TypeVar

import prent
from prent import (
    DriverRegistry,
    MediaForm,
    PrentError,
    PreparedJob,
    Printer,
    PrinterError,
    PrinterStatus,
    PrintOptions,
    PrintResult,
    ProtocolError,
    Support,
    TransportError,
)
from prent.drivers.brother_ql_raster import BrotherQLRasterDriver, get_model
from prent.drivers.brother_ql_raster.status import (
    JobEvidence,
    PacketReader,
    StatusPacket,
    StatusType,
    completion_support,
    count_pages,
    error_conditions,
    printer_status,
)
from prent.transports import (
    ConnectionAddress,
    PollableTransport,
    ReadableTransport,
    Transport,
    TransportCapabilities,
    TransportFactory,
    TransportTimeouts,
    default_transport_factory,
    parse_connection,
)

if TYPE_CHECKING:
    from PIL import Image

__all__ = [
    "BATCH_PROMPT",
    "Batch",
    "Category",
    "Console",
    "EventLog",
    "HardwareConfig",
    "HardwareRun",
    "JobTrace",
    "Operator",
    "PacketRecord",
    "Recorder",
    "RunEnded",
    "Session",
    "StatusRecord",
    "Step",
    "Terminal",
    "Verdict",
    "Window",
    "analyse_job",
    "frame_closed",
    "hardware_step",
    "is_continuous",
    "motif",
    "printer_motif",
    "recording_transport",
    "step_of",
    "unresolved_intents",
    "verdict",
]

DRIVER = "brother_ql_raster"
MODELS = ("QL-700", "QL-820NWB")
STATUS_REQUEST = b"\x1biS"
LOG_NAME = "br-hw-log.jsonl"
DEFAULT_COUNTDOWN_S = 20
DEFAULT_FAULT_PAGES = 8
_SMALL_WRITE = 16  # writes up to this size are logged in hex; job data only by size and hash


def _utc() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds")


# -- Operator --------------------------------------------------------------------------------


class Operator(Protocol):
    """The operator's terminal. Injected, so that tests can script the answers."""

    def ask(self, prompt: str) -> str:
        """Show *prompt* and return the operator's answer, stripped."""
        ...

    def say(self, text: str) -> None:
        """Show *text*."""
        ...

    def sleep(self, seconds: float) -> None:
        """Wait *seconds* (the countdown before a fault-injection job)."""
        ...


class Console:
    """The real terminal: :func:`input`, :func:`print` and :func:`time.sleep`."""

    def ask(self, prompt: str) -> str:
        return input(prompt).strip()

    def say(self, text: str) -> None:
        print(text, flush=True)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


# -- Log -------------------------------------------------------------------------------------


class EventLog:
    """``br-hw-log.jsonl`` in *directory*: one JSON object per line, appended."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.path = directory / LOG_NAME

    def append(self, records: Iterable[dict[str, Any]], *, durable: bool = False) -> None:
        """Append *records*; with *durable*, force them to disk before returning."""
        lines = [json.dumps(record, default=str) + "\n" for record in records]
        if not lines:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as log:
            log.writelines(lines)
            log.flush()
            if durable:
                os.fsync(log.fileno())

    def read(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line]


def unresolved_intents(events: Sequence[dict[str, Any]]) -> list[str]:
    """Runs with a ``print-intent`` that has neither a ``print-result`` nor an operator's
    acknowledgement: the process ended while a print may have been in progress."""
    settled = {
        e["run"] for e in events if e.get("event") in ("print-result", "intent-acknowledged")
    }
    return [
        e["run"] for e in events if e.get("event") == "print-intent" and e["run"] not in settled
    ]


# -- Configuration ---------------------------------------------------------------------------


def _positive_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if not value:
        return default
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number < 1:
        raise ValueError(f"{name} must be a positive whole number, got {value!r}")
    return number


@dataclass(frozen=True)
class HardwareConfig:
    """The printer under test, named explicitly by the operator (never discovered)."""

    model: str
    connection: str
    media: str
    die_cut_media: str | None = None
    roll: str = "not recorded"
    die_cut_roll: str = "not recorded"
    printer_serial: str = "not recorded"
    firmware: str = "not recorded"
    tester: str = "not recorded"
    countdown_s: int = DEFAULT_COUNTDOWN_S
    fault_pages: int = DEFAULT_FAULT_PAGES
    diagnostics: bool = False

    @property
    def scheme(self) -> str:
        return self.connection.split("://", 1)[0]

    @classmethod
    def from_environment(cls) -> HardwareConfig:
        """From ``PRENT_HW_*``.

        Raises:
            ValueError: if a required variable is missing or a value is invalid.
        """
        required = ("PRENT_HW_MODEL", "PRENT_HW_CONNECTION", "PRENT_HW_MEDIA")
        missing = [name for name in required if not os.environ.get(name)]
        if missing:
            raise ValueError(
                f"hardware tests need {', '.join(missing)}: name the printer explicitly "
                "(see docs/hardware-verification.md, Hardware test suite)"
            )
        model = os.environ["PRENT_HW_MODEL"]
        if model not in MODELS:
            raise ValueError(f"PRENT_HW_MODEL must be one of {MODELS}, got {model!r}")
        return cls(
            model=model,
            connection=os.environ["PRENT_HW_CONNECTION"],
            media=os.environ["PRENT_HW_MEDIA"],
            die_cut_media=os.environ.get("PRENT_HW_DIE_CUT_MEDIA") or None,
            roll=os.environ.get("PRENT_HW_ROLL", "not recorded"),
            die_cut_roll=os.environ.get("PRENT_HW_DIE_CUT_ROLL", "not recorded"),
            printer_serial=os.environ.get("PRENT_HW_PRINTER_SERIAL", "not recorded"),
            firmware=os.environ.get("PRENT_HW_FIRMWARE", "not recorded"),
            tester=os.environ.get("PRENT_HW_TESTER", "not recorded"),
            countdown_s=_positive_int("PRENT_HW_COUNTDOWN", DEFAULT_COUNTDOWN_S),
            fault_pages=_positive_int("PRENT_HW_FAULT_PAGES", DEFAULT_FAULT_PAGES),
            diagnostics=os.environ.get("PRENT_HW_DIAGNOSTICS") == "1",
        )


# -- Recording transport ---------------------------------------------------------------------


class Window(enum.StrEnum):
    """When, relative to a print job's transmission, bytes were received."""

    STATUS_QUERY = "status-query"
    """During ``Printer.status()``: no job involved."""

    BEFORE_JOB = "before-job"
    """During a print, before any job data was written (the status request and its reply)."""

    DURING = "during-transmission"
    """After the first job write began, before every job byte was accepted."""

    AFTER = "after-transmission"
    """After every job byte was accepted."""


@dataclass(frozen=True)
class Received:
    """One chunk returned by ``read`` or ``poll``."""

    t: float
    op: str
    window: Window
    job_bytes_accepted: int
    data: bytes


class Recorder:
    """Collects one run's transport operations in memory, in order.

    Nothing is written to disk while a print is in progress; :meth:`drain` hands the records
    to the run, which appends them to the log afterwards.
    """

    def __init__(self, clock: Callable[[], float]) -> None:
        self.now = clock
        self.events: list[dict[str, Any]] = []
        self.received: list[Received] = []
        self._job_total: int | None = None
        self._job_started = False
        self.job_bytes_accepted = 0

    def begin_job(self, total_bytes: int) -> None:
        self._job_total = total_bytes
        self._job_started = False
        self.job_bytes_accepted = 0

    def end_job(self) -> None:
        self._job_total = None

    @property
    def window(self) -> Window:
        if self._job_total is None:
            return Window.STATUS_QUERY
        if not self._job_started:
            return Window.BEFORE_JOB
        if self.job_bytes_accepted < self._job_total:
            return Window.DURING
        return Window.AFTER

    def classify_write(self, chunk: bytes) -> str:
        """``status-request`` for ``ESC i S`` before any job data, otherwise ``job-data``
        (during a print) or ``other`` (outside one)."""
        if self._job_total is None:
            return "status-request" if chunk == STATUS_REQUEST else "other"
        if not self._job_started and chunk == STATUS_REQUEST:
            return "status-request"
        self._job_started = True
        return "job-data"

    def io(self, op: str, start: float, **data: Any) -> None:
        self.events.append({"op": op, "start": start, "end": self.now(), **data})

    def receive(self, op: str, data: bytes) -> None:
        self.received.append(
            Received(self.now(), op, self.window, self.job_bytes_accepted, bytes(data))
        )

    def drain(self) -> tuple[list[dict[str, Any]], list[Received]]:
        events, received = self.events, self.received
        self.events, self.received = [], []
        return events, received


def _error(exc: BaseException) -> dict[str, Any]:
    submission = getattr(exc, "submission", None)
    return {
        "type": type(exc).__name__,
        "message": str(exc),
        "submission": None if submission is None else str(submission),
    }


class _Recording:
    """Write-only recording wrapper; base of the readable and pollable ones."""

    def __init__(self, inner: Transport, recorder: Recorder, address: ConnectionAddress) -> None:
        self._inner = inner
        self._recorder = recorder
        recorder.io(
            "create",
            recorder.now(),
            transport=type(inner).__name__,
            address=address.identifier,
            wrapper=type(self).__name__,
        )

    @property
    def inner(self) -> Transport:
        return self._inner

    @property
    def capabilities(self) -> TransportCapabilities:
        return self._inner.capabilities

    def open(self) -> None:
        start = self._recorder.now()
        try:
            self._inner.open()
        except BaseException as exc:
            self._recorder.io("open", start, error=_error(exc))
            raise
        self._recorder.io("open", start, reading=self._inner.capabilities.reading.value)

    def write(self, data: bytes | memoryview) -> int:
        chunk = bytes(data)
        recorder = self._recorder
        kind = recorder.classify_write(chunk)
        before = recorder.job_bytes_accepted
        start = recorder.now()
        try:
            count = self._inner.write(data)
        except BaseException as exc:
            recorder.io(
                "write",
                start,
                kind=kind,
                offered=len(chunk),
                job_bytes_before=before,
                error=_error(exc),
            )
            raise
        if kind == "job-data" and isinstance(count, int):
            recorder.job_bytes_accepted += count
        detail: dict[str, Any] = {
            "kind": kind,
            "offered": len(chunk),
            "accepted": count,
            "job_bytes_before": before,
        }
        if len(chunk) <= _SMALL_WRITE:
            detail["hex"] = chunk.hex(" ")
        recorder.io("write", start, **detail)
        return count

    def close(self) -> None:
        start = self._recorder.now()
        try:
            self._inner.close()
        except BaseException as exc:
            self._recorder.io("close", start, error=_error(exc))
            raise
        self._recorder.io("close", start)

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
            exc.add_note(f"closing the transport also failed: {close_error}")


class _RecordingReadable(_Recording):
    """Recording wrapper of a :class:`ReadableTransport` that cannot poll."""

    _inner: ReadableTransport

    def read(self, max_bytes: int) -> bytes:
        recorder = self._recorder
        window = recorder.window.value
        start = recorder.now()
        try:
            data = self._inner.read(max_bytes)
        except BaseException as exc:
            recorder.io("read", start, max_bytes=max_bytes, window=window, error=_error(exc))
            raise
        recorder.io(
            "read", start, max_bytes=max_bytes, window=window, size=len(data), hex=data.hex(" ")
        )
        recorder.receive("read", data)
        return data


class _RecordingPollable(_RecordingReadable):
    """Recording wrapper of a :class:`PollableTransport`."""

    _inner: PollableTransport

    def poll(self, max_bytes: int, timeout: float) -> bytes:
        recorder = self._recorder
        window = recorder.window.value
        start = recorder.now()
        try:
            data = self._inner.poll(max_bytes, timeout)
        except BaseException as exc:
            recorder.io(
                "poll",
                start,
                max_bytes=max_bytes,
                timeout=timeout,
                window=window,
                error=_error(exc),
            )
            raise
        recorder.io(
            "poll",
            start,
            max_bytes=max_bytes,
            timeout=timeout,
            window=window,
            size=len(data),
            hex=data.hex(" "),
        )
        if data:
            recorder.receive("poll", data)
        return data


def recording_transport(
    inner: Transport, recorder: Recorder, address: ConnectionAddress
) -> Transport:
    """Wrap *inner* so that every operation is recorded.

    The wrapper implements the same transport protocols as *inner*, no more and no fewer: a
    write-only transport stays write-only, a readable one is not made pollable, and a pollable
    one (the USB transport) stays pollable, so the driver reads status between a job's parts
    exactly as it does without the wrapper.
    """
    if isinstance(inner, PollableTransport):
        return _RecordingPollable(inner, recorder, address)
    if isinstance(inner, ReadableTransport):
        return _RecordingReadable(inner, recorder, address)
    return _Recording(inner, recorder, address)


# -- Status packets --------------------------------------------------------------------------


@dataclass(frozen=True)
class PacketRecord:
    """One status packet, when it was received and in which window."""

    t: float
    window: Window
    job_bytes_accepted: int
    packet: StatusPacket


def split_packets(
    received: Sequence[Received],
) -> tuple[list[PacketRecord], str | None, int]:
    """The packets in *received*, in order; a malformed-data error, if any; and the number of
    bytes of an incomplete packet left at the end."""
    reader = PacketReader()
    packets: list[PacketRecord] = []
    for chunk in received:
        try:
            for packet in reader.feed(chunk.data):
                packets.append(
                    PacketRecord(chunk.t, chunk.window, chunk.job_bytes_accepted, packet)
                )
        except ProtocolError as exc:
            return packets, str(exc), 0
    return packets, None, reader.pending


def _enum_name(value: int) -> str:
    try:
        return f"{StatusType(value).name} ({value:02X}h)"
    except ValueError:
        return f"undefined ({value:02X}h)"


def describe_status(status: PrinterStatus) -> dict[str, Any]:
    media = status.media
    return {
        "state": status.state.value,
        "errors": [c.code for c in status.errors],
        "notices": [c.code for c in status.notices],
        "media": None
        if media is None
        else {
            "form": None if media.form is None else media.form.value,
            "width_mm": media.width_mm,
            "length_mm": media.length_mm,
        },
        "raw": status.raw.hex(" "),
    }


def describe_packet(record: PacketRecord, model: str) -> dict[str, Any]:
    """The documented fields of one packet, the driver's decoding and its timing."""
    packet = record.packet
    status = printer_status(packet, get_model(model))
    return {
        "t": record.t,
        "window": record.window.value,
        "job_bytes_accepted": record.job_bytes_accepted,
        "hex": packet.raw.hex(" "),
        "error_information_1": f"{packet.error_information_1:08b}",
        "error_information_2": f"{packet.error_information_2:08b}",
        "media_width_mm": packet.media_width_mm,
        "media_type": f"{packet.media_type:02X}h",
        "media_length_mm": packet.media_length_mm,
        "status_type": _enum_name(packet.status_type),
        "phase": f"{packet.phase:02X}h",
        "phase_number": f"{packet.phase_number:04X}h",
        "decoded": describe_status(status),
    }


# -- Job analysis ----------------------------------------------------------------------------


class Terminal(enum.StrEnum):
    """How ``Printer.print`` ended."""

    RETURNED = "returned"
    """It returned a :class:`PrintResult`."""

    REFUSED = "refused"
    """It raised with ``NOT_STARTED``: confirmed that no job data was sent."""

    RAISED = "raised"
    """It raised an exception that does not establish that nothing was sent."""


class Submission(enum.StrEnum):
    """What is known about the job's transmission, for the record."""

    NOT_SUBMITTED = "not-submitted"
    """Confirmed: no job data was sent. The job cannot have printed."""

    SUBMITTED = "submitted"
    """Every byte of the job was sent."""

    UNCERTAIN = "uncertain"
    """Part, all or none of the job may have reached the printer."""


@dataclass
class JobTrace:
    """What the recorded I/O and Prent's answer show about one print attempt."""

    terminal: Terminal
    submission: Submission
    result: PrintResult | None
    error: BaseException | None
    pages: int | None
    payload_bytes: int
    job_bytes_accepted: int
    job_writes: list[dict[str, Any]]
    polls: list[dict[str, Any]]
    packets: list[PacketRecord]
    evidence: JobEvidence | None
    first_error: PacketRecord | None
    writes_after_first_error: int
    malformed: str | None
    incomplete_bytes: int
    timings: dict[str, float | None] = field(default_factory=dict)

    @property
    def outcome(self) -> str | None:
        return None if self.result is None else self.result.outcome.value

    @property
    def conditions(self) -> list[str]:
        """The printer conditions Prent reported (from the result's or the raised error)."""
        error = self.error if self.result is None else self.result.error
        return [c.code for c in error.conditions] if isinstance(error, PrinterError) else []

    def window(self, window: Window) -> list[PacketRecord]:
        return [p for p in self.packets if p.window is window]


def _submission(terminal: Terminal, result: PrintResult | None) -> Submission:
    if terminal is Terminal.REFUSED:
        return Submission.NOT_SUBMITTED
    if result is not None and result.submission.value == "completed":
        return Submission.SUBMITTED
    return Submission.UNCERTAIN


def analyse_job(
    model: str,
    payload: bytes,
    *,
    terminal: Terminal,
    result: PrintResult | None,
    error: BaseException | None,
    io: Sequence[dict[str, Any]],
    received: Sequence[Received],
    call_start: float,
    call_end: float,
) -> JobTrace:
    """Interpret the recorded operations of one ``Printer.print`` call."""
    writes = [e for e in io if e.get("op") == "write" and e.get("kind") == "job-data"]
    accepted = sum(e["accepted"] for e in writes if isinstance(e.get("accepted"), int))
    polls = [e for e in io if e.get("op") == "poll"]
    packets, malformed, incomplete = split_packets(received)
    pages = count_pages(payload)
    first_error = next((p for p in packets if error_conditions(p.packet, get_model(model))), None)
    after_error = (
        0 if first_error is None else sum(1 for e in writes if e["start"] >= first_error.t)
    )
    # The driver's evidence rule replayed on the recorded packets: everything after the reply
    # to the status request sent before the job.
    reply = next(
        (
            i
            for i, p in enumerate(packets)
            if p.window is Window.BEFORE_JOB and p.packet.status_type == StatusType.REPLY
        ),
        None,
    )
    evidence = None
    settled: float | None = None
    if reply is not None and pages is not None:
        evidence = JobEvidence(get_model(model), pages)
        for p in packets[reply + 1 :]:
            evidence.observe(p.packet)
            if settled is None and evidence.finished:
                settled = p.t
    tx_start = writes[0]["start"] if writes else None
    tx_end = writes[-1]["end"] if writes and accepted == len(payload) else None
    completed = [
        p.t
        for p in (packets[reply + 1 :] if reply is not None else [])
        if p.packet.status_type == StatusType.PRINTING_COMPLETED
    ]

    def since_tx(t: float | None) -> float | None:
        return None if t is None or tx_end is None else round(t - tx_end, 4)

    timings: dict[str, float | None] = {
        "print_call_s": round(call_end - call_start, 4),
        "transmission_s": None
        if tx_start is None or tx_end is None
        else round(tx_end - tx_start, 4),
        "first_page_completed_after_tx_s": since_tx(completed[0] if completed else None),
        "last_page_completed_after_tx_s": since_tx(completed[-1] if completed else None),
        "evidence_settled_after_tx_s": since_tx(settled),
        "call_returned_after_tx_s": since_tx(call_end),
    }
    return JobTrace(
        terminal=terminal,
        submission=_submission(terminal, result),
        result=result,
        error=error,
        pages=pages,
        payload_bytes=len(payload),
        job_bytes_accepted=accepted,
        job_writes=writes,
        polls=polls,
        packets=packets,
        evidence=evidence,
        first_error=first_error,
        writes_after_first_error=after_error,
        malformed=malformed,
        incomplete_bytes=incomplete,
        timings=timings,
    )


# -- Checks and verdicts ---------------------------------------------------------------------


class Category(enum.StrEnum):
    """Who a failed check points at."""

    DRIVER = "driver"
    """Prent's behaviour (or the printed result) differs from what is expected."""

    HARNESS = "harness"
    """The test harness itself is wrong (for example a motif that contradicts its criteria)."""

    PRECONDITION = "precondition"
    """The printer was not in the state the test needs: the run is inconclusive."""

    FAULT = "fault"
    """The fault the test injects: if it did not occur, the run is inconclusive."""


class Verdict(enum.StrEnum):
    PASS = "pass"  # noqa: S105 - a verdict, not a password
    DRIVER_FAILURE = "driver-failure"
    HARNESS_FAILURE = "harness-failure"
    INCONCLUSIVE = "inconclusive"
    NOT_RUN = "not-run"


def verdict(checks: Sequence[dict[str, Any]]) -> tuple[Verdict, list[str]]:
    """The run's verdict from its ``check`` records, and the reasons for it.

    A harness failure outranks everything (no other result can be trusted); then an unmet
    precondition or a fault that did not occur makes the run inconclusive, even if checks of
    Prent's behaviour failed, because those checks assumed the condition; then any failed
    driver check; then an unanswered (``?``) observation is inconclusive.
    """

    def failed(category: Category) -> list[str]:
        return [
            f"{c['id']}: {c['description']} (expected {c.get('expected')!r}, "
            f"got {c.get('actual')!r})"
            for c in checks
            if c.get("category", Category.DRIVER.value) == category.value
            and c.get("passed") is False
        ]

    if harness := failed(Category.HARNESS):
        return Verdict.HARNESS_FAILURE, harness
    if unmet := failed(Category.PRECONDITION) + failed(Category.FAULT):
        return Verdict.INCONCLUSIVE, unmet
    if driver := failed(Category.DRIVER):
        return Verdict.DRIVER_FAILURE, driver
    open_ = [
        f"{c['id']}: {c['description']} (not answered)"
        for c in checks
        if c.get("kind") == "physical" and c.get("passed") is None
    ]
    if open_:
        return Verdict.INCONCLUSIVE, open_
    return Verdict.PASS, []


# -- Test plan: batches and steps ------------------------------------------------------------


@dataclass(frozen=True)
class Batch:
    """Tests that run with the same roll loaded and are approved together, once.

    ``media`` is ``"configured"`` (``PRENT_HW_MEDIA``) or ``"die-cut"``
    (``PRENT_HW_DIE_CUT_MEDIA``). An ``automatic`` batch is approved by the explicit command
    that selected it (the smoke test): it never asks the operator anything, and every verdict
    other than pass is a failure.
    """

    id: str
    title: str
    media: str = "configured"
    diagnostic: bool = False
    automatic: bool = False


@dataclass(frozen=True)
class Step:
    """One test of a batch, as the operator approves it: what it prints and what the operator
    does."""

    batch: Batch
    test_id: str
    prints: str
    operator: str = ""


_STEP_ATTRIBUTE = "hardware_step"
F = TypeVar("F", bound=Callable[..., object])


def hardware_step(batch: Batch, test_id: str, prints: str, operator: str = "") -> Callable[[F], F]:
    """Declare a test's place in a batch; read back with :func:`step_of`."""

    def mark(function: F) -> F:
        setattr(function, _STEP_ATTRIBUTE, Step(batch, test_id, prints, operator))
        return function

    return mark


def step_of(item: object) -> Step | None:
    """The :class:`Step` of a pytest item (or test function), if it declares one."""
    function = getattr(item, "function", item)
    step = getattr(function, _STEP_ATTRIBUTE, None)
    return step if isinstance(step, Step) else None


BATCH_PROMPT = "Type {batch} to run this batch, anything else to skip it: "


# -- Session ---------------------------------------------------------------------------------


def _git(*args: str) -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    # Fixed arguments, no shell: records which source ran the test.
    result = subprocess.run([git, *args], capture_output=True, text=True, check=False)  # noqa: S603
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def source_revision() -> dict[str, Any]:
    """Which source revision of Prent and of this suite is running.

    In the portable bundle, from its ``BUILD_INFO.json`` (no git needed); in a repository
    checkout, from git.
    """
    build_info = os.environ.get("PRENT_HW_BUILD_INFO")
    if build_info:
        info = json.loads(Path(build_info).read_text(encoding="utf-8"))
        return {
            "source": "bundle",
            "commit": info["commit"],
            "uncommitted_changes": info["uncommitted_changes"],
            "wheel": info["prent_wheel"]["file"],
            "wheel_sha256": info["prent_wheel"]["sha256"],
            "bundle_prent_version": info["prent_version"],
        }
    return {
        "source": "git",
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": _git("status", "--porcelain", "--untracked-files=no") != "",
    }


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


class Session:
    """One pytest session: the configuration, the log, and the batches approved so far.

    *planned* are the steps of the tests selected in this session, in run order; a batch's
    approval prompt lists only those.
    """

    def __init__(
        self,
        config: HardwareConfig,
        operator: Operator,
        log: EventLog,
        planned: Sequence[Step],
        *,
        transport_factory: TransportFactory = default_transport_factory,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.operator = operator
        self.log = log
        self.planned = list(planned)
        self.transport_factory = transport_factory
        self.clock = clock
        self._approved: dict[str, bool] = {}
        self.software = {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "prent": prent.__version__,
            "prent_location": str(Path(prent.__file__).parent),
            **source_revision(),
            "pyusb": _version("pyusb"),
            "pillow": _version("pillow"),
        }

    def loaded_media(self, batch: Batch) -> tuple[str | None, str]:
        """The media identifier and roll description loaded for *batch*."""
        if batch.media == "die-cut":
            return self.config.die_cut_media, self.config.die_cut_roll
        return self.config.media, self.config.roll

    def unavailable(self, batch: Batch) -> str | None:
        """Why *batch* cannot run with this configuration, or ``None``."""
        if batch.media == "die-cut" and self.config.die_cut_media is None:
            return "PRENT_HW_DIE_CUT_MEDIA is not set"
        if batch.diagnostic and not self.config.diagnostics:
            return "diagnostic: set PRENT_HW_DIAGNOSTICS=1 to run it"
        return None

    def approve(self, batch: Batch) -> bool:
        """Ask the operator once per session to run *batch*, listing what it prints.

        An automatic batch is approved without asking: its explicit invocation is the
        authorisation to print. It only lists what it prints, and does not acknowledge earlier
        prints without a result (it warns about them; they stay unresolved in the log).
        """
        if batch.id in self._approved:
            return self._approved[batch.id]
        steps = [s for s in self.planned if s.batch == batch]
        media, roll = self.loaded_media(batch)
        if batch.automatic:
            return self._approve_automatic(batch, steps, media, roll)
        lines = [
            "",
            "=" * 78,
            f"BATCH {batch.id}: {batch.title}",
            f"  printer   {self.config.model} at {self.config.connection}",
            f"  LOAD      media {media!r} (roll: {roll}). It stays loaded for the whole batch,",
            "            unless a step below tells you otherwise.",
            "  Each step below runs once, in this order; nothing is retried:",
        ]
        for step in steps:
            lines.append(f"  - {step.test_id}: {step.prints}")
            if step.operator:
                lines.append(f"      you: {step.operator}")
        lines.append(
            "  Steps that need you at the printer say so and wait for Enter. Fault-injection "
            f"steps count down {self.config.countdown_s} s before sending, so you can walk "
            "to the printer."
        )
        unresolved = unresolved_intents(self.log.read())
        if unresolved:
            lines.append(
                f"  WARNING   {len(unresolved)} earlier print(s) have no recorded result "
                f"({', '.join(unresolved)}): they may have printed. Inspect the printer first; "
                "approving this batch records them as acknowledged."
            )
        self.operator.say("\n".join(lines))
        answer = self.operator.ask(BATCH_PROMPT.format(batch=batch.id))
        approved = answer == batch.id
        self._approved[batch.id] = approved
        records: list[dict[str, Any]] = [
            {
                "event": "batch-approval",
                "batch": batch.id,
                "utc": _utc(),
                "approved": approved,
                "steps": [s.test_id for s in steps],
                "media": media,
            }
        ]
        if approved:
            records += [
                {"event": "intent-acknowledged", "run": run, "utc": _utc(), "batch": batch.id}
                for run in unresolved
            ]
        self.log.append(records, durable=True)
        return approved

    def _approve_automatic(
        self, batch: Batch, steps: Sequence[Step], media: str | None, roll: str
    ) -> bool:
        lines = [
            "",
            "=" * 78,
            f"BATCH {batch.id}: {batch.title}",
            f"  printer   {self.config.model} at {self.config.connection}",
            f"  media     {media!r} (roll: {roll})",
            "  Approved by this invocation; no questions are asked. Each step runs once:",
            *(f"  - {step.test_id}: {step.prints}" for step in steps),
        ]
        unresolved = unresolved_intents(self.log.read())
        if unresolved:
            lines.append(
                f"  WARNING   {len(unresolved)} earlier print(s) in this log have no recorded "
                f"result ({', '.join(unresolved)}); they stay unacknowledged."
            )
        self.operator.say("\n".join(lines))
        self._approved[batch.id] = True
        self.log.append(
            [
                {
                    "event": "batch-approval",
                    "batch": batch.id,
                    "utc": _utc(),
                    "approved": True,
                    "approved_by": "invocation",
                    "steps": [s.test_id for s in steps],
                    "media": media,
                }
            ],
            durable=True,
        )
        return True

    def start(self, step: Step) -> HardwareRun:
        return HardwareRun(self, step)


# -- One test run ----------------------------------------------------------------------------


class RunEnded(Exception):
    """Raised by :meth:`HardwareRun.conclude` for a run that did not pass; the pytest layer
    turns it into a failure or a skip."""

    def __init__(self, verdict: Verdict, reasons: Sequence[str]) -> None:
        super().__init__(f"{verdict.value}: " + "; ".join(reasons))
        self.verdict = verdict
        self.reasons = list(reasons)


@dataclass
class StatusRecord:
    status: PrinterStatus | None
    error: BaseException | None
    packets: list[PacketRecord]

    @property
    def errors(self) -> list[str] | None:
        return None if self.status is None else [c.code for c in self.status.errors]

    @property
    def ready(self) -> bool:
        """Idle with no error (what a job's preflight needs)."""
        status = self.status
        return status is not None and not status.errors and status.state.value == "idle"


class HardwareRun:
    """One hardware test: its printer, operator interaction, recording, checks and verdict."""

    def __init__(self, session: Session, step: Step) -> None:
        self.session = session
        self.step = step
        self.config = session.config
        self.operator = session.operator
        self.test_id = step.test_id
        self._clock = session.clock
        self._t0 = self._clock()
        self.run_id = f"{datetime.datetime.now(datetime.UTC):%Y%m%dT%H%M%SZ}-{step.test_id}"
        self.recorder = Recorder(self.now)
        self.loaded_media, self.loaded_roll = session.loaded_media(step.batch)
        self._checks: list[dict[str, Any]] = []
        self.concluded: Verdict | None = None
        self._unreachable = False
        self._print_index = 0
        self.event(
            "run-start",
            batch=step.batch.id,
            model=self.config.model,
            connection=self.config.connection,
            media=self.loaded_media,
            roll=self.loaded_roll,
            printer_serial=self.config.printer_serial,
            firmware=self.config.firmware,
            tester=self.config.tester,
            **session.software,
        )
        self.operator.say(f"\n--- {self.test_id} ({self.run_id}) ---")

    # Recording

    def now(self) -> float:
        """Seconds since the run started (monotonic clock)."""
        return round(self._clock() - self._t0, 4)

    def event(self, name: str, /, *, durable: bool = False, **data: Any) -> None:
        self.session.log.append([self._record(name, data)], durable=durable)

    def _record(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        return {
            "event": name,
            "run": self.run_id,
            "test": self.test_id,
            "utc": _utc(),
            "t": self.now(),
            **data,
        }

    def _flush_io(self) -> tuple[list[dict[str, Any]], list[Received]]:
        events, received = self.recorder.drain()
        self.session.log.append(self._record("io", e) for e in events)
        failed = [e for e in events if e.get("op") == "open" and e.get("error")]
        if failed and not self._unreachable:
            # The printer's connection could not be opened (no device, no permission, no
            # libusb): the environment, not Prent. Any check that follows is inconclusive.
            self._unreachable = True
            self._add_check(
                "printer-reachable",
                "the printer's connection could be opened",
                kind="automated",
                category=Category.PRECONDITION,
                expected=True,
                actual=failed[0]["error"]["message"],
                passed=False,
            )
        return events, received

    # Printer

    def factory(self, address: ConnectionAddress, timeouts: TransportTimeouts) -> Transport:
        return recording_transport(
            self.session.transport_factory(address, timeouts), self.recorder, address
        )

    def printer(self, *, media: str | None = None) -> Printer:
        """The configured printer through the public API, with the recording factory, for
        *media* (default: the loaded media)."""
        registry = DriverRegistry()
        registry.register(BrotherQLRasterDriver(transport_factory=self.factory))
        printer = Printer(
            driver=DRIVER,
            model=self.config.model,
            media=media or self.loaded_media or self.config.media,
            connection=self.config.connection,
            registry=registry,
        )
        self.event(
            "printer",
            media=printer.media.identifier,
            printable_area=str(printer.printable_area),
            status_capabilities=str(printer.status_capabilities()),
        )
        return printer

    def transport(self) -> Transport:
        """A recorded, unopened production transport (default timeouts), for probes outside
        the driver (BR-HW08)."""
        address = parse_connection(self.config.connection)
        return self.factory(address, TransportTimeouts())

    def require_scheme(self, *schemes: str) -> None:
        if self.config.scheme not in schemes:
            self.not_run(f"needs a {' or '.join(schemes)} connection")

    def status(self, printer: Printer, label: str = "status") -> StatusRecord:
        """``Printer.status()`` once, recorded with every packet read."""
        start = self.now()
        status: PrinterStatus | None = None
        error: PrentError | None = None
        try:
            status = printer.status()
        except PrentError as exc:
            error = exc
        finally:
            _, received = self._flush_io()
        packets, malformed, _ = split_packets(received)
        self.event(
            "status",
            label=label,
            start=start,
            end=self.now(),
            status=None if status is None else describe_status(status),
            error=None if error is None else _error(error),
            malformed=malformed,
            packets_read=[describe_packet(p, self.config.model) for p in packets],
        )
        return StatusRecord(status, error, packets)

    def prepare(
        self, printer: Printer, images: Image.Image | Sequence[Image.Image], options: PrintOptions
    ) -> PreparedJob:
        """Prepare *images* (motifs), check each motif's frame is closed, save the previews."""
        sources = list(images) if isinstance(images, Sequence) else [images]
        self.check(
            "motif-frame-closed",
            "every motif's frame is closed on all four sides, as the visual criteria require",
            True,
            all(frame_closed(image) for image in sources),
            category=Category.HARNESS,
        )
        job = printer.prepare(sources if len(sources) > 1 else sources[0], options)
        previews = job.image if isinstance(job.image, tuple) else (job.image,)
        paths = []
        self._print_index += 1
        for index, preview in enumerate(previews):
            path = (
                self.session.log.directory
                / "previews"
                / (f"{self.run_id}-{self._print_index}-{index}.png")
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            preview.save(path)
            paths.append(path.relative_to(self.session.log.directory).as_posix())
        self.event(
            "prepared",
            media=printer.media.identifier,
            options=repr(options),
            labels=len(previews),
            pages=count_pages(job.payload),
            geometry=str(job.geometry),
            payload_bytes=len(job.payload),
            payload_sha256=hashlib.sha256(job.payload).hexdigest(),
            previews=paths,
        )
        return job

    def print_job(
        self, printer: Printer, job: PreparedJob, *, summary: str, countdown: bool = False
    ) -> JobTrace:
        """Call ``Printer.print`` exactly once (never retried) and record how it ended.

        The batch approval is the operator's confirmation. With *countdown*, the operator is
        told what to do, presses Enter and gets ``countdown_s`` seconds to reach the printer.
        A ``print-result`` is written durably whether ``print`` returned or raised.
        """
        if self._precondition_failed():
            # Never print when the printer was not in the state the test needs.
            self.conclude()
        sha = hashlib.sha256(job.payload).hexdigest()
        job_media = printer.media.identifier
        self.operator.say(self._print_notice(job, job_media, summary))
        if countdown:
            self.countdown()
        self.recorder.begin_job(len(job.payload))
        self.event(
            "print-intent",
            durable=True,
            payload_sha256=sha,
            job_media=job_media,
            loaded_media=self.loaded_media,
            summary=summary,
        )
        call_start = self.now()
        result: PrintResult | None = None
        error: BaseException | None = None
        terminal = Terminal.RAISED
        try:
            result = printer.print(job)  # once; Prent never retries and neither does this suite
            terminal = Terminal.RETURNED
        except PrentError as exc:
            error = exc
            if not exc.submission.may_have_reached_printer:
                terminal = Terminal.REFUSED
        except BaseException as exc:  # noqa: BLE001 - recorded, then re-raised
            # Not a Prent outcome (a programming error, Ctrl-C): it does not establish what was
            # sent. Recorded as uncertain, then re-raised below.
            error = exc
        call_end = self.now()
        self.recorder.end_job()
        io, received = self._flush_io()
        trace = analyse_job(
            self.config.model,
            job.payload,
            terminal=terminal,
            result=result,
            error=error,
            io=io,
            received=received,
            call_start=call_start,
            call_end=call_end,
        )
        self._record_result(trace, sha)
        if trace.submission is Submission.SUBMITTED:
            # Prent says every byte was sent: the recording must have seen exactly that.
            self.check(
                "recorded-bytes",
                "job bytes recorded as accepted equal the payload Prent reports as sent",
                trace.payload_bytes,
                trace.job_bytes_accepted,
                category=Category.HARNESS,
            )
        if self._unreachable:
            self.conclude()
        if error is not None and not isinstance(error, PrentError):
            raise error
        return trace

    def _print_notice(self, job: PreparedJob, job_media: str, summary: str) -> str:
        lines = [
            f"PRINT  {self.test_id}: {summary}",
            f"  job: {count_pages(job.payload) or '?'} page(s), {len(job.payload)} bytes, "
            f"options {job.options!r}",
            f"  loaded media: {self.loaded_media!r}; job media: {job_media!r}",
        ]
        if job_media != self.loaded_media:
            lines.append(
                f"  The job is for {job_media!r} ON PURPOSE. Leave the {self.loaded_media!r} "
                f"roll loaded; do NOT load {job_media!r} media."
            )
        return "\n".join(lines)

    def _record_result(self, trace: JobTrace, sha: str) -> None:
        error = trace.error if trace.result is None else trace.result.error
        evidence = trace.evidence
        self.event(
            "print-result",
            durable=True,
            payload_sha256=sha,
            terminal=trace.terminal.value,
            submission=trace.submission.value,
            prent_submission=None if trace.result is None else trace.result.submission.value,
            outcome=trace.outcome,
            error=None if error is None else _error(error),
            conditions=trace.conditions,
            pages=trace.pages,
            payload_bytes=trace.payload_bytes,
            job_bytes_accepted=trace.job_bytes_accepted,
            job_writes=len(trace.job_writes),
            polls=len(trace.polls),
            polls_with_data=sum(1 for p in trace.polls if p.get("size")),
            first_error=None
            if trace.first_error is None
            else {"t": trace.first_error.t, "window": trace.first_error.window.value},
            writes_after_first_error=trace.writes_after_first_error,
            malformed=trace.malformed,
            incomplete_bytes=trace.incomplete_bytes,
            timings=trace.timings,
            packets=[describe_packet(p, self.config.model) for p in trace.packets],
            evidence=None
            if evidence is None
            else {
                "pages": evidence.pages,
                "pages_completed": evidence.pages_completed,
                "complete": evidence.complete,
                "errors": [c.code for c in evidence.errors],
                "inconsistent": evidence.inconsistent,
                "notices": [c.code for c in evidence.notices],
                "unrelated": len(evidence.unrelated),
            },
        )

    # Operator

    def instruct(self, text: str) -> None:
        """Ask the operator to do something at the printer, then press Enter."""
        self.operator.ask(f"\n[{self.test_id}] AT THE PRINTER: {text}\nPress Enter when done: ")
        self.event("operator-action", text=text)

    def countdown(self) -> None:
        """Wait for Enter, then count ``countdown_s`` seconds down, so that the operator can
        reach the printer before anything is sent."""
        seconds = self.config.countdown_s
        self.operator.ask(
            f"[{self.test_id}] Press Enter, then go to the printer: the job is sent in "
            f"{seconds} s. "
        )
        self.event("countdown", seconds=seconds)
        for remaining in range(seconds, 0, -1):
            if remaining <= 5 or remaining % 5 == 0:
                self.operator.say(f"  sending in {remaining} s")
            self.operator.sleep(1)
        self.operator.say("  sending now")

    def observe(
        self, check_id: str, question: str, *, category: Category = Category.DRIVER
    ) -> bool | None:
        """A yes/no physical observation (``y`` passes); ``?`` leaves it open."""
        answer = ""
        while answer not in ("y", "n", "?"):
            answer = self.operator.ask(f"[{self.test_id}] {question} [y/n/?] ").lower()
        passed = None if answer == "?" else answer == "y"
        self._add_check(
            check_id,
            question,
            kind="physical",
            category=category,
            expected="y",
            actual=answer,
            passed=passed,
        )
        return passed

    def choose(self, check_id: str, question: str, options: dict[str, str]) -> str:
        """A recorded physical observation without a pass criterion: one of *options*."""
        menu = ", ".join(f"{key}={text}" for key, text in options.items())
        answer = ""
        while answer not in options:
            answer = self.operator.ask(f"[{self.test_id}] {question} ({menu}) ").lower()
        self.record(check_id, question, options[answer], kind="observed")
        return answer

    def measure(self, check_id: str, question: str) -> None:
        """A typed measurement: dedicated diagnostics only (never in routine tests)."""
        value = self.operator.ask(f"[{self.test_id}] MEASURE {check_id}: {question} ")
        self.record(check_id, question, value, kind="measured")

    # Checks

    def check(
        self,
        check_id: str,
        description: str,
        expected: object,
        actual: object,
        *,
        category: Category = Category.DRIVER,
    ) -> bool:
        """An automated check; recorded, and decided in the verdict at :meth:`conclude`."""
        passed = expected == actual
        self._add_check(
            check_id,
            description,
            kind="automated",
            category=category,
            expected=expected,
            actual=actual,
            passed=passed,
        )
        return passed

    def require(
        self,
        check_id: str,
        description: str,
        expected: object,
        actual: object,
        *,
        stop: bool = False,
    ) -> bool:
        """A precondition: if it fails, the run is inconclusive, not a driver failure. With
        *stop*, a failure ends the run at once (inconclusive), sparing the operator the rest."""
        held = self.check(check_id, description, expected, actual, category=Category.PRECONDITION)
        if not held and stop:
            self.conclude()
        return held

    def _precondition_failed(self) -> bool:
        return any(
            c["category"] == Category.PRECONDITION.value and c["passed"] is False
            for c in self._checks
        )

    def record(
        self, check_id: str, description: str, actual: object, *, kind: str = "recorded"
    ) -> None:
        """An observation without a pass criterion (an open question being answered)."""
        self.event("check", kind=kind, id=check_id, description=description, actual=actual)

    def _add_check(self, check_id: str, description: str, **data: Any) -> None:
        data["category"] = data["category"].value
        record = {"id": check_id, "description": description, **data}
        self._checks.append(record)
        self.event("check", **record)

    # Shared checks

    def evidence_checks(self, trace: JobTrace, *, pages: int, prefix: str = "") -> None:
        """A job that should print without error, over a transport with status (USB).

        The expected outcome is ``printed`` for a model whose completion is verified (the
        QL-700, issue #49), otherwise ``sent`` (D4-PRT)."""
        self.check(
            f"{prefix}submission",
            "the whole payload was transmitted",
            "submitted",
            trace.submission.value,
        )
        verified = completion_support(get_model(self.config.model)) is Support.SUPPORTED
        self.check(
            f"{prefix}outcome",
            "outcome without a printer error",
            "printed" if verified else "sent",
            trace.outcome,
        )
        evidence = trace.evidence
        if not self.check(
            f"{prefix}reply-before-job",
            "the status request before the job was answered",
            True,
            evidence is not None,
        ):
            return
        assert evidence is not None
        self.check(f"{prefix}pages-counted", "pages in the payload", pages, evidence.pages)
        self.check(
            f"{prefix}pages-completed",
            "'printing completed' packets attributed to the job",
            pages,
            evidence.pages_completed,
        )
        self.check(
            f"{prefix}complete",
            "every page completed, then phase 'receiving'",
            True,
            evidence.complete,
        )
        self.check(
            f"{prefix}no-errors", "no error condition", [], [c.code for c in evidence.errors]
        )
        self.check(
            f"{prefix}consistent",
            "no surplus 'printing completed' packets",
            False,
            evidence.inconsistent,
        )
        settled = trace.timings["evidence_settled_after_tx_s"]
        self.check(
            f"{prefix}settled-promptly",
            "the evidence settled within 30 s of transmission",
            True,
            settled is not None and settled < 30,
        )
        if len(trace.job_writes) > 1:
            self.check(
                f"{prefix}polled-between-parts",
                "status was polled between the job's parts (decision 59)",
                True,
                bool(trace.polls),
            )
        self.record_windows(trace, prefix=prefix)

    def record_windows(self, trace: JobTrace, *, prefix: str = "") -> None:
        """Status packets received during and after transmission, kept apart."""
        for window in (Window.DURING, Window.AFTER):
            self.record(
                f"{prefix}packets-{window.value}",
                f"status types received {window.value.replace('-', ' ')}",
                [_enum_name(p.packet.status_type) for p in trace.window(window)],
            )
        self.record(
            f"{prefix}timings", "transmission and completion timings, seconds", trace.timings
        )

    def refusal_checks(self, trace: JobTrace, condition: str, prefix: str = "") -> None:
        """A print the driver must refuse before sending anything."""
        self.check(
            f"{prefix}refused",
            "Printer.print raised before sending (NOT_STARTED)",
            "refused",
            trace.terminal.value,
        )
        self.check(
            f"{prefix}not-submitted",
            "recorded as confirmed non-submission",
            "not-submitted",
            trace.submission.value,
        )
        self.check(
            f"{prefix}no-job-bytes",
            "no job byte was written to the transport",
            0,
            trace.job_bytes_accepted,
        )
        self.check(
            f"{prefix}condition-{condition}",
            f"'{condition}' reported",
            True,
            condition in trace.conditions,
        )

    def recover(self, printer: Printer, *, after: str) -> bool:
        """Bring the printer back to idle after an error, recording what it took.

        Queries status; if the printer is not idle without errors, asks the operator to open
        and close the cover, then to power-cycle it, querying after each. Records the first
        step that restored it (issue #48: after a media mismatch a QL-700 kept reporting the
        printing phase until power-cycled). Returns ``True`` if the printer is ready.
        """
        steps = [
            ("none", ""),
            ("cover", "Open the printer's cover and close it again. Remove any loose label."),
            ("power", "Switch the printer off, then on; wait until it is ready."),
        ]
        attempts = []
        for name, action in steps:
            if action:
                self.instruct(action)
            state = self.status(printer, label=f"recovery-{name}")
            status = state.status
            attempts.append(
                {
                    "step": name,
                    "state": None if status is None else status.state.value,
                    "errors": state.errors,
                    "error": None if state.error is None else type(state.error).__name__,
                }
            )
            if state.ready:
                break
        ready = bool(attempts) and attempts[-1]["state"] == "idle" and not attempts[-1]["errors"]
        self.record(
            f"recovery-after-{after}",
            f"what restored the printer after {after}",
            {"restored_by": attempts[-1]["step"] if ready else None, "attempts": attempts},
        )
        return ready

    # End

    def not_run(self, reason: str) -> None:
        self._end(Verdict.NOT_RUN, [reason])

    def conclude(self) -> None:
        """Decide and record the verdict; raises :class:`RunEnded` unless it is a pass."""
        result, reasons = verdict(self._checks)
        self._end(result, reasons)

    def harness_error(self, description: str) -> None:
        """Record that the run ended through an exception of the harness or test code."""
        if self.concluded is None:
            self._flush_io()
            self._add_check(
                "harness-exception",
                description,
                kind="automated",
                category=Category.HARNESS,
                expected=None,
                actual="raised",
                passed=False,
            )
            result, reasons = verdict(self._checks)
            self.concluded = result
            self.event("run-end", durable=True, verdict=result.value, reasons=reasons)

    def _end(self, result: Verdict, reasons: Sequence[str]) -> None:
        self._flush_io()
        self.concluded = result
        self.event("run-end", durable=True, verdict=result.value, reasons=list(reasons))
        if result is not Verdict.PASS:
            raise RunEnded(result, reasons)


# -- Test motif ------------------------------------------------------------------------------

FRAME = 3  # frame width, dots
CORNER = 48  # solid square at logical row 0, column 0
_TEXT_SCALE = 3


def motif(width: int, length: int, tag: str) -> Image.Image:
    """A synthetic label: a closed 3-dot frame, a solid square in the top-left corner (logical
    row 0, column 0), and *tag* in large text, which reads normally only if nothing is
    mirrored. Only the text's black pixels are drawn, clipped to the inside of the frame, so
    the frame stays closed on all four sides (TEST-03)."""
    from PIL import Image, ImageDraw

    image = Image.new("1", (width, length), 1)
    draw = ImageDraw.Draw(image)
    corner = max(1, min(CORNER, length // 3, width // 3))
    draw.rectangle((0, 0, corner - 1, corner - 1), fill=0)
    inner_right, inner_bottom = width - FRAME, length - FRAME
    x, y = corner + 8, corner + 4
    if x < inner_right and y < inner_bottom:
        text = Image.new("1", (max(1, (inner_right - x) // _TEXT_SCALE), 14), 1)
        ImageDraw.Draw(text).text((0, 0), tag, fill=0)
        text = text.resize(
            (text.width * _TEXT_SCALE, text.height * _TEXT_SCALE), Image.Resampling.NEAREST
        )
        text = text.crop(
            (0, 0, min(text.width, inner_right - x), min(text.height, inner_bottom - y))
        )
        ink = text.convert("L").point(lambda value: 255 if value == 0 else 0)
        image.paste(0, (x, y), ink)
    draw.rectangle((0, 0, width - 1, length - 1), outline=0, width=FRAME)
    return image


def frame_closed(image: Image.Image) -> bool:
    """``True`` if the outermost :data:`FRAME` rows and columns of *image* are all black."""
    width, length = image.size
    pixels = image.convert("1").load()
    assert pixels is not None
    for offset in range(FRAME):
        for x in range(width):
            if pixels[x, offset] != 0 or pixels[x, length - 1 - offset] != 0:
                return False
        for y in range(length):
            if pixels[offset, y] != 0 or pixels[width - 1 - offset, y] != 0:
                return False
    return True


def label_length(printer: Printer, wanted: int | None = None) -> int:
    """The motif length for *printer*'s media: the die-cut length, else *wanted*, else the
    model's minimum."""
    area = printer.printable_area
    if area.length_dots is not None:
        return area.length_dots
    minimum = printer.capabilities.min_length_dots
    return max(wanted or minimum, minimum)


def printer_motif(printer: Printer, tag: str, *, length: int | None = None) -> Image.Image:
    """:func:`motif` sized for *printer*'s printable area."""
    return motif(printer.printable_area.width_dots, label_length(printer, length), tag)


def is_continuous(printer: Printer) -> bool:
    return printer.media.form is MediaForm.CONTINUOUS
