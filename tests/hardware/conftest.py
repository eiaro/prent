"""Fixtures for the opt-in Brother QL hardware suite (issue #25).

Nothing here runs during an ordinary ``pytest`` invocation: every test in this directory is
marked ``hardware``, which the project configuration deselects. See
``docs/hardware-verification.md`` ("Hardware test suite") for prerequisites and commands.

The suite drives the public :class:`prent.Printer` API. The only addition is a **recording
transport factory**: the production :class:`BrotherQLRasterDriver` is constructed with a
factory that wraps the production transports and records every open, write, read and close
with timestamps. It is registered in a private :class:`prent.DriverRegistry` passed to
``Printer``. Transmitted bytes, timeouts and outcomes are those of the production code; the
wrapper only observes.

Records go to ``br-hw-log.jsonl`` in the results directory, one JSON object per line:
``$PRENT_HW_RESULTS`` if set (the standalone bundle sets it), otherwise
``tests/hardware/output/`` (git-ignored). ``br_hw_report.py`` turns them into a Markdown report.
The source revision is read from ``$PRENT_HW_BUILD_INFO`` (the bundle's ``BUILD_INFO.json``) if
set, otherwise from git.
"""

from __future__ import annotations

import datetime
import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

import pytest

import prent
from prent import (
    DriverRegistry,
    PreparedJob,
    Printer,
    PrinterError,
    PrinterStatus,
    PrintOptions,
    PrintResult,
    TransportError,
)
from prent.drivers.brother_ql_raster import BrotherQLRasterDriver, get_model
from prent.drivers.brother_ql_raster.status import (
    JobEvidence,
    PacketReader,
    StatusPacket,
    StatusType,
    count_pages,
    printer_status,
)
from prent.transports import (
    ConnectionAddress,
    ReadableTransport,
    Transport,
    TransportCapabilities,
    TransportTimeouts,
    default_transport_factory,
    parse_connection,
)

OUTPUT = Path(os.environ.get("PRENT_HW_RESULTS") or Path(__file__).parent / "output")
LOG = OUTPUT / "br-hw-log.jsonl"
DRIVER = "brother_ql_raster"
MODELS = ("QL-700", "QL-820NWB")
STATUS_REQUEST = b"\x1biS"
_SMALL_WRITE = 16  # writes up to this size are logged in hex; job data only by size and hash


# -- Log ------------------------------------------------------------------------------------


def _utc() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="milliseconds")


def append_event(record: dict[str, Any], *, durable: bool = False) -> None:
    """Append *record* to the log; with *durable*, force it to disk before returning."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps(record, default=str) + "\n")
        log.flush()
        if durable:
            os.fsync(log.fileno())


def read_events() -> list[dict[str, Any]]:
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line]


def _git(*args: str) -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    # Fixed arguments, no shell: records which source ran the test.
    result = subprocess.run([git, *args], capture_output=True, text=True, check=False)  # noqa: S603
    return result.stdout.strip() if result.returncode == 0 else "unknown"


def source_revision() -> dict[str, Any]:
    """Which source revision of Prent and of this suite is running.

    In the standalone bundle, from its ``BUILD_INFO.json`` (written by ``build_bundle.py``);
    in a repository checkout, from git.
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


# -- Configuration --------------------------------------------------------------------------


@dataclass(frozen=True)
class HardwareConfig:
    """The printer under test, named explicitly by the operator (never discovered)."""

    model: str
    connection: str
    media: str
    roll: str
    printer_serial: str
    firmware: str
    tester: str

    @property
    def scheme(self) -> str:
        return self.connection.split("://", 1)[0]

    @classmethod
    def from_environment(cls) -> HardwareConfig:
        missing = [
            name
            for name in ("PRENT_HW_MODEL", "PRENT_HW_CONNECTION", "PRENT_HW_MEDIA")
            if not os.environ.get(name)
        ]
        if missing:
            pytest.fail(
                f"hardware tests need {', '.join(missing)}: name the printer explicitly "
                "(see docs/hardware-verification.md, Hardware test suite)",
                pytrace=False,
            )
        model = os.environ["PRENT_HW_MODEL"]
        if model not in MODELS:
            pytest.fail(f"PRENT_HW_MODEL must be one of {MODELS}, got {model!r}", pytrace=False)
        return cls(
            model=model,
            connection=os.environ["PRENT_HW_CONNECTION"],
            media=os.environ["PRENT_HW_MEDIA"],
            roll=os.environ.get("PRENT_HW_ROLL", "not recorded"),
            printer_serial=os.environ.get("PRENT_HW_PRINTER_SERIAL", "not recorded"),
            firmware=os.environ.get("PRENT_HW_FIRMWARE", "not recorded"),
            tester=os.environ.get("PRENT_HW_TESTER", "not recorded"),
        )


# -- Recording transport --------------------------------------------------------------------


class RecordingTransport:
    """Wraps a production transport and records each operation; changes nothing it carries."""

    def __init__(self, inner: Transport, run: HardwareRun, address: ConnectionAddress) -> None:
        self._inner = inner
        self._run = run
        self._run.io("create", transport=type(inner).__name__, address=address.identifier)

    @property
    def capabilities(self) -> TransportCapabilities:
        return self._inner.capabilities

    def open(self) -> None:
        start = self._run.now()
        try:
            self._inner.open()
        except BaseException as exc:
            self._run.io("open", start=start, error=_error(exc))
            raise
        self._run.io("open", start=start, reading=self._inner.capabilities.reading.value)

    def write(self, data: bytes | memoryview) -> int:
        chunk = bytes(data)
        kind = "status-request" if chunk == STATUS_REQUEST else "job-data"
        start = self._run.now()
        try:
            count = self._inner.write(data)
        except BaseException as exc:
            self._run.io("write", start=start, kind=kind, offered=len(chunk), error=_error(exc))
            raise
        detail: dict[str, Any] = {"kind": kind, "offered": len(chunk), "accepted": count}
        if len(chunk) <= _SMALL_WRITE:
            detail["hex"] = chunk.hex(" ")
        self._run.io("write", start=start, **detail)
        return count

    def read(self, max_bytes: int) -> bytes:
        start = self._run.now()
        try:
            data = cast("ReadableTransport", self._inner).read(max_bytes)
        except BaseException as exc:
            self._run.io("read", start=start, max_bytes=max_bytes, error=_error(exc))
            raise
        self._run.io("read", start=start, max_bytes=max_bytes, hex=data.hex(" "))
        self._run.received.append((self._run.now(), data))
        return data

    def close(self) -> None:
        start = self._run.now()
        try:
            self._inner.close()
        except BaseException as exc:
            self._run.io("close", start=start, error=_error(exc))
            raise
        self._run.io("close", start=start)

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


def _error(exc: BaseException) -> dict[str, Any]:
    submission = getattr(exc, "submission", None)
    return {
        "type": type(exc).__name__,
        "message": str(exc),
        "submission": None if submission is None else str(submission),
    }


# -- Status decoding for the record ---------------------------------------------------------


def describe_packet(packet: StatusPacket, model: str) -> dict[str, Any]:
    """The documented fields of one packet and the driver's decoding of it."""
    status = printer_status(packet, get_model(model))
    return {
        "hex": packet.raw.hex(" "),
        "series_code": f"{packet.series_code:02X}h",
        "model_code": f"{packet.model_code:02X}h",
        "error_information_1": f"{packet.error_information_1:08b}",
        "error_information_2": f"{packet.error_information_2:08b}",
        "media_width_mm": packet.media_width_mm,
        "media_type": f"{packet.media_type:02X}h",
        "media_length_mm": packet.media_length_mm,
        "mode": f"{packet.mode:02X}h",
        "status_type": _enum_name(StatusType, packet.status_type),
        "phase": f"{packet.phase:02X}h",
        "phase_number": f"{packet.phase_number:04X}h",
        "notification": f"{packet.notification:02X}h",
        "decoded": describe_status(status),
    }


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


def _enum_name(kind: type[StatusType], value: int) -> str:
    try:
        return f"{kind(value).name} ({value:02X}h)"
    except ValueError:
        return f"undefined ({value:02X}h)"


# -- One test run ---------------------------------------------------------------------------


@dataclass
class JobTrace:
    """What the recorded I/O shows about one print job."""

    result: PrintResult
    pages: int | None
    call_s: float
    transmit_start_s: float | None
    transmit_end_s: float | None
    packets: list[tuple[float, StatusPacket]]
    before_reply: list[tuple[float, StatusPacket]]
    after_reply: list[tuple[float, StatusPacket]]
    evidence: JobEvidence | None
    timings: dict[str, float | None] = field(default_factory=dict)


class HardwareRun:
    """One hardware test: configuration, operator interaction, recording and checks."""

    def __init__(self, test_id: str, config: HardwareConfig) -> None:
        self.test_id = test_id
        self.config = config
        self.run_id = f"{datetime.datetime.now(datetime.UTC):%Y%m%dT%H%M%SZ}-{test_id}"
        self._t0 = time.monotonic()
        self.received: list[tuple[float, bytes]] = []
        self._failures: list[str] = []
        self._printer: Printer | None = None
        self.event(
            "run-start",
            model=config.model,
            connection=config.connection,
            media=config.media,
            roll=config.roll,
            printer_serial=config.printer_serial,
            firmware=config.firmware,
            tester=config.tester,
            platform=platform.platform(),
            python=sys.version.split()[0],
            prent=prent.__version__,
            prent_location=str(Path(prent.__file__).parent),
            **source_revision(),
            pyusb=_version("pyusb"),
            pillow=_version("pillow"),
        )

    # Recording

    def now(self) -> float:
        """Seconds since the run started (monotonic clock)."""
        return round(time.monotonic() - self._t0, 4)

    def event(self, name: str, /, *, durable: bool = False, **data: Any) -> None:
        record: dict[str, Any] = {
            "event": name,
            "run": self.run_id,
            "test": self.test_id,
            "utc": _utc(),
        }
        record["t"] = self.now()
        record.update(data)
        append_event(record, durable=durable)

    def io(self, op: str, *, start: float | None = None, **data: Any) -> None:
        self.event("io", op=op, start=start, **data)

    # Printer

    def printer(self, *, media: str | None = None) -> Printer:
        """The configured printer through the public API, with the recording factory."""

        def factory(address: ConnectionAddress, timeouts: TransportTimeouts) -> Transport:
            return RecordingTransport(default_transport_factory(address, timeouts), self, address)

        registry = DriverRegistry()
        registry.register(BrotherQLRasterDriver(transport_factory=factory))
        printer = Printer(
            driver=DRIVER,
            model=self.config.model,
            media=media or self.config.media,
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

    def transport(self) -> RecordingTransport:
        """A recorded, unopened production transport for the configured connection, for
        probes outside the driver (BR-HW08). Default timeouts."""
        address = parse_connection(self.config.connection)
        return RecordingTransport(
            default_transport_factory(address, TransportTimeouts()), self, address
        )

    def require_scheme(self, *schemes: str) -> None:
        if self.config.scheme not in schemes:
            self.event("skipped", reason=f"needs {'/'.join(schemes)}")
            pytest.skip(f"{self.test_id} needs a {' or '.join(schemes)} connection")

    def status(self, printer: Printer) -> PrinterStatus | None:
        """``Printer.status()`` once, recorded. ``None`` if it raised (recorded too)."""
        self.received.clear()
        start = self.now()
        try:
            status = printer.status()
        except prent.PrentError as exc:
            self.event("status", start=start, end=self.now(), error=_error(exc))
            return None
        # Every packet read, including any queued before the reply (for example late packets
        # from an earlier job), which the driver discards.
        packets = self._packets(self.received)
        self.event(
            "status",
            start=start,
            end=self.now(),
            status=describe_status(status),
            packets_read=[{"t": t, **describe_packet(p, self.config.model)} for t, p in packets],
        )
        self.received.clear()
        return status

    def prepare(self, printer: Printer, image: object, options: PrintOptions) -> PreparedJob:
        job = printer.prepare(image, options)
        previews = job.image if isinstance(job.image, tuple) else (job.image,)
        paths = []
        for index, preview in enumerate(previews):
            path = OUTPUT / "previews" / f"{self.run_id}-{index}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            cast("Any", preview).save(path)
            paths.append(path.relative_to(OUTPUT).as_posix())
        self.event(
            "prepared",
            options=repr(options),
            labels=len(previews),
            pages=count_pages(job.payload),
            geometry=str(job.geometry),
            payload_bytes=len(job.payload),
            payload_sha256=hashlib.sha256(job.payload).hexdigest(),
            previews=paths,
        )
        return job

    def print_job(self, printer: Printer, job: PreparedJob, *, summary: str) -> JobTrace:
        """Ask the operator, then call ``Printer.print`` exactly once. Never retried."""
        self._confirm_print(printer, job, summary)
        self.received.clear()
        self.event("print-intent", durable=True, payload_sha256=_sha(job))
        call_start = self.now()
        result = printer.print(job)  # once; Prent never retries and neither does this suite
        call_end = self.now()
        trace = self._trace(job, result, call_start, call_end)
        error = result.error
        self.event(
            "print-result",
            durable=True,
            payload_sha256=_sha(job),
            outcome=result.outcome.value,
            submission=result.submission.value,
            error=None if error is None else _error(error),
            conditions=[c.code for c in error.conditions]
            if isinstance(error, PrinterError)
            else [],
            pages=trace.pages,
            timings=trace.timings,
            packets=[
                {
                    "t": t,
                    "relative_to_transmit_end": None
                    if trace.transmit_end_s is None
                    else round(t - trace.transmit_end_s, 4),
                    "attributed_to_job": any(p is q for _, q in trace.after_reply),
                    **describe_packet(p, self.config.model),
                }
                for t, p in trace.packets
            ],
            evidence=None
            if trace.evidence is None
            else {
                "pages": trace.evidence.pages,
                "pages_completed": trace.evidence.pages_completed,
                "complete": trace.evidence.complete,
                "errors": [c.code for c in trace.evidence.errors],
                "inconsistent": trace.evidence.inconsistent,
                "notices": [c.code for c in trace.evidence.notices],
                "unrelated": len(trace.evidence.unrelated),
            },
        )
        self.received.clear()
        return trace

    def _confirm_print(self, printer: Printer, job: PreparedJob, summary: str) -> None:
        unresolved = _unresolved_intents()
        lines = [
            "",
            "=" * 78,
            f"PRINT REQUEST  {self.test_id}",
            f"  printer     {self.config.model} at {self.config.connection}",
            f"  media       {printer.media.identifier} (roll: {self.config.roll})",
            f"  options     {job.options!r}",
            f"  job         {count_pages(job.payload) or '?'} page(s), "
            f"{job.geometry.length_dots} dots longest label, {len(job.payload)} bytes",
            f"  purpose     {summary}",
        ]
        if unresolved:
            lines.append(
                f"  WARNING     {len(unresolved)} earlier print(s) have an intent but no recorded "
                f"result ({', '.join(unresolved)}); they may have printed. Inspect the printer."
            )
        lines.append("Check the printer is ready and the media above is loaded.")
        self.confirm("\n".join(lines), action="print once", unresolved=unresolved)

    def confirm(self, text: str, *, action: str, **record: Any) -> None:
        """Show *text*; continue only if the operator types the test identifier."""
        print(text)
        answer = input(f"Type {self.test_id} to {action}, anything else to skip: ").strip()
        accepted = answer == self.test_id
        self.event("operator-confirmation", action=action, accepted=accepted, **record)
        if not accepted:
            self.event("run-end", failures=[], skipped="operator did not start it")
            pytest.skip(f"operator did not {action}")

    def _packets(self, chunks: list[tuple[float, bytes]]) -> list[tuple[float, StatusPacket]]:
        reader = PacketReader()
        packets: list[tuple[float, StatusPacket]] = []
        for t, data in chunks:
            try:
                packets.extend((t, p) for p in reader.feed(data))
            except prent.ProtocolError as exc:
                self.event("malformed-status", error=_error(exc), at=t)
                break
        if reader.pending:
            self.event("incomplete-status", pending=reader.pending)
        return packets

    def _trace(
        self, job: PreparedJob, result: PrintResult, call_start: float, call_end: float
    ) -> JobTrace:
        writes = [e for e in _run_events(self.run_id, "io") if e.get("op") == "write"]
        job_writes = [e for e in writes if e.get("kind") == "job-data" and e["start"] >= call_start]
        tx_start = job_writes[0]["start"] if job_writes else None
        tx_end = job_writes[-1]["t"] if job_writes else None
        packets = self._packets(self.received)
        pages = count_pages(job.payload)
        reply_index = next(
            (i for i, (_, p) in enumerate(packets) if p.status_type == StatusType.REPLY), None
        )
        before = packets[: reply_index + 1] if reply_index is not None else []
        after = packets[reply_index + 1 :] if reply_index is not None else []
        # Replays the driver's evidence rule on the recorded packets, to time when it settled.
        evidence = None
        settled = None
        if reply_index is not None and pages is not None:
            evidence = JobEvidence(get_model(self.config.model), pages)
            for t, packet in after:
                evidence.observe(packet)
                if settled is None and evidence.finished:
                    settled = t
        completed = [t for t, p in after if p.status_type == StatusType.PRINTING_COMPLETED]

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
            result=result,
            pages=pages,
            call_s=call_end - call_start,
            transmit_start_s=tx_start,
            transmit_end_s=tx_end,
            packets=packets,
            before_reply=before,
            after_reply=after,
            evidence=evidence,
            timings=timings,
        )

    # Checks and operator observations

    def check(self, check_id: str, description: str, expected: object, actual: object) -> bool:
        """An automated assertion: recorded, and the test fails at :meth:`conclude` if false."""
        passed = expected == actual
        self.event(
            "check",
            kind="automated",
            id=check_id,
            description=description,
            expected=expected,
            actual=actual,
            passed=passed,
        )
        if not passed:
            self._failures.append(f"[automated] {check_id}: expected {expected!r}, got {actual!r}")
        return passed

    def record(self, check_id: str, description: str, actual: object) -> None:
        """A measurement with no pass criterion (an open question being answered)."""
        self.event("check", kind="recorded", id=check_id, description=description, actual=actual)

    def instruct(self, text: str) -> None:
        """Ask the operator to do something to the printer, then press Enter."""
        input(f"\n[{self.test_id}] OPERATOR: {text}\nPress Enter when done: ")
        self.event("operator-action", text=text)

    def observe(self, check_id: str, question: str, expected: str = "y") -> None:
        """A physical observation confirmed by the operator: ``y``, ``n`` or ``?``."""
        answer = ""
        while answer not in ("y", "n", "?"):
            answer = input(f"[{self.test_id}] OBSERVE {check_id}: {question} [y/n/?] ").strip()
        note = input("  note (optional): ").strip()
        passed = None if answer == "?" else answer == expected
        self.event(
            "check",
            kind="physical",
            id=check_id,
            description=question,
            expected=expected,
            actual=answer,
            note=note,
            passed=passed,
        )
        if passed is False:
            self._failures.append(f"[physical] {check_id}: {question} answered {answer!r}")

    def measure(self, check_id: str, question: str) -> None:
        """A physical measurement typed by the operator; recorded without a pass criterion."""
        value = input(f"[{self.test_id}] MEASURE {check_id}: {question} ").strip()
        self.event("check", kind="measured", id=check_id, description=question, actual=value)

    def conclude(self) -> None:
        self.event("run-end", failures=self._failures)
        if self._failures:
            pytest.fail("\n".join(self._failures), pytrace=False)


def _sha(job: PreparedJob) -> str:
    return hashlib.sha256(job.payload).hexdigest()


def _run_events(run_id: str, kind: str) -> list[dict[str, Any]]:
    return [e for e in read_events() if e.get("run") == run_id and e.get("event") == kind]


def _unresolved_intents() -> list[str]:
    events = read_events()
    done = {e["run"] for e in events if e.get("event") == "print-result"}
    return [e["run"] for e in events if e.get("event") == "print-intent" and e["run"] not in done]


# -- Fixtures -------------------------------------------------------------------------------


@pytest.fixture
def hw(request: pytest.FixtureRequest) -> Callable[[str], HardwareRun]:
    """Start one recorded hardware run: ``run = hw("BR-HW03-IDLE")``.

    Needs ``-s``: the operator answers prompts on stdin.
    """
    if request.config.getoption("capture") != "no":
        pytest.fail("hardware tests are interactive: run pytest with -s", pytrace=False)
    config = HardwareConfig.from_environment()

    def start(test_id: str) -> HardwareRun:
        run = HardwareRun(test_id, config)
        print(f"\n--- {run.test_id} ({run.run_id}) ---")
        return run

    return start
