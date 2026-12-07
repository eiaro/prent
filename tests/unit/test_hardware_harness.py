"""Regression tests of the Brother QL hardware-test harness (issue #48).

The harness (``tests/support/brother_ql_hardware.py``) records what the production driver does
on a real printer. These tests run it against scripted mock transports and a scripted operator,
so that its own behaviour is checked in CI: that recording changes nothing the driver does
(in particular, that it keeps interleaved USB polling), that every print attempt ends with a
terminal record, that wrong-media instructions name the right roll, that the motif matches its
visual criteria, that verdicts are classified correctly, and that the report and the portable
bundle layout work. Simulation only: nothing here is evidence about a printer.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any, Self

import pytest
from brother_ql_hardware import (
    Batch,
    Category,
    EventLog,
    HardwareConfig,
    RunEnded,
    Session,
    Step,
    Submission,
    Terminal,
    Verdict,
    Window,
    frame_closed,
    hardware_step,
    motif,
    printer_motif,
    recording_transport,
    step_of,
    unresolved_intents,
    verdict,
)
from brother_ql_status_captures import QL700_CAPTURES
from PIL import Image

from prent import (
    CutMode,
    DriverRegistry,
    Printer,
    PrintOptions,
    PrintOutcome,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportTimeoutError,
)
from prent.drivers.brother_ql_raster import BrotherQLRasterDriver
from prent.drivers.brother_ql_raster import driver as driver_module
from prent.transports import (
    PollableTransport,
    ReadableTransport,
    TransportCapabilities,
    parse_connection,
)
from prent.transports.mock import MockFailure, MockTransport, MockTransportFactory

ROOT = Path(__file__).resolve().parents[2]
USB = "usb://0x04f9:0x2042"
EACH = PrintOptions(cut=CutMode.EACH_LABEL)
PART = 4096  # job part size in the polling tests, so that a small job has several parts

IDLE = QL700_CAPTURES["idle"]
COVER_OPEN = QL700_CAPTURES["cover_open"]
WRONG_MEDIA = QL700_CAPTURES["media_mismatch"]
SILENCE = MockFailure(error=TransportTimeoutError, message="nothing within the wait")


def ql700_packet(*, status_type: int, phase: int) -> bytes:
    """A synthetic QL-700 packet, 62 mm continuous (status-and-transports.md §1)."""
    data = bytearray(QL700_CAPTURES["idle"])
    data[18], data[19] = status_type, phase
    return bytes(data)


STARTED = ql700_packet(status_type=0x06, phase=0x01)
COMPLETED_PAGE = ql700_packet(status_type=0x01, phase=0x01)
RECEIVING_AGAIN = ql700_packet(status_type=0x06, phase=0x00)
BUSY_REPLY = ql700_packet(status_type=0x00, phase=0x01)

PLAN = Batch("T-PLAN", "test batch")
OTHER = Batch("T-OTHER", "another batch")
STEP = Step(PLAN, "T-STEP", "1 label")


class ScriptedOperator:
    """Answers prompts from a script; records what was said and slept."""

    def __init__(self, answers: list[str] | None = None) -> None:
        self.answers = list(answers or [])
        self.prompts: list[str] = []
        self.said: list[str] = []
        self.slept: list[float] = []

    def ask(self, prompt: str) -> str:
        self.prompts.append(prompt)
        assert self.answers, f"unexpected prompt: {prompt!r}"
        return self.answers.pop(0)

    def say(self, text: str) -> None:
        self.said.append(text)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


Make = Callable[..., tuple[Session, ScriptedOperator]]


@pytest.fixture
def make(tmp_path: Path) -> Make:
    def build(
        *transports: MockTransport,
        answers: list[str] | None = None,
        planned: list[Step] | None = None,
        countdown_s: int = 3,
        die_cut_media: str | None = None,
    ) -> tuple[Session, ScriptedOperator]:
        operator = ScriptedOperator(answers)
        config = HardwareConfig(
            model="QL-700",
            connection=USB,
            media="62",
            die_cut_media=die_cut_media,
            countdown_s=countdown_s,
        )
        session = Session(
            config,
            operator,
            EventLog(tmp_path),
            planned or [STEP],
            transport_factory=MockTransportFactory(*transports),
        )
        return session, operator

    return build


@pytest.fixture
def small_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(driver_module, "_PART_BYTES", PART)


def events(session: Session, kind: str) -> list[dict[str, Any]]:
    return [e for e in session.log.read() if e.get("event") == kind]


def small_image(printer: Printer, length: int = 150) -> Image.Image:
    return printer_motif(printer, "TEST", length=length)


# -- Recording transport ---------------------------------------------------------------------


class ReadableOnly:
    """A readable transport without ``poll`` (like the TCP transport)."""

    def __init__(self, inner: MockTransport) -> None:
        self._inner = inner

    @property
    def capabilities(self) -> TransportCapabilities:
        return self._inner.capabilities

    def open(self) -> None:
        self._inner.open()

    def write(self, data: bytes | memoryview) -> int:
        return self._inner.write(data)

    def read(self, max_bytes: int) -> bytes:
        return self._inner.read(max_bytes)

    def close(self) -> None:
        self._inner.close()

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class WriteOnly(ReadableOnly):
    """A write-only transport (like the device file): no ``read``."""

    read = None  # type: ignore[assignment]


def test_the_wrapper_implements_exactly_the_protocols_of_the_wrapped_transport() -> None:
    from brother_ql_hardware import Recorder

    address = parse_connection(USB)
    recorder = Recorder(lambda: 0.0)
    pollable = recording_transport(MockTransport(), recorder, address)
    readable = recording_transport(ReadableOnly(MockTransport()), recorder, address)
    write_only_inner = MockTransport(reading=Support.UNSUPPORTED)
    write_only = recording_transport(WriteOnly(write_only_inner), recorder, address)
    assert isinstance(pollable, PollableTransport)
    assert isinstance(readable, ReadableTransport)
    assert not isinstance(readable, PollableTransport)
    assert not isinstance(write_only, ReadableTransport)
    assert write_only.capabilities is write_only_inner.capabilities


def polling_script() -> list[bytes | MockFailure]:
    """The reply, packets read between the parts of a one-page job, then its completion."""
    return [IDLE, SILENCE, STARTED, SILENCE, SILENCE, COMPLETED_PAGE, RECEIVING_AGAIN]


def direct_print(image_length: int) -> tuple[MockTransport, PrintOutcome]:
    transport = MockTransport(reads=polling_script())
    registry = DriverRegistry()
    registry.register(BrotherQLRasterDriver(MockTransportFactory(transport)))
    printer = Printer(
        driver="brother_ql_raster", model="QL-700", media="62", connection=USB, registry=registry
    )
    result = printer.print(printer.prepare(small_image(printer, image_length), EACH))
    return transport, result.outcome


def test_recording_changes_nothing_the_driver_does_and_keeps_interleaved_polling(
    make: Make, small_parts: None
) -> None:
    expected_transport, expected_outcome = direct_print(150)
    transport = MockTransport(reads=polling_script())
    session, _ = make(transport)
    run = session.start(STEP)
    printer = run.printer()
    trace = run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    assert transport.calls == expected_transport.calls
    assert transport.written == expected_transport.written
    assert trace.outcome == expected_outcome.value == "printed"  # QL-700 verified (#49)
    assert transport.calls.count("poll") >= 3  # between the parts, as without the wrapper
    assert len(trace.job_writes) > 1
    assert trace.job_bytes_accepted == trace.payload_bytes


def test_polls_received_packets_timestamps_and_windows_are_recorded(
    make: Make, small_parts: None
) -> None:
    session, _ = make(MockTransport(reads=polling_script()))
    run = session.start(STEP)
    printer = run.printer()
    trace = run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    polls = [e for e in events(session, "io") if e["op"] == "poll"]
    assert len(polls) == len(trace.polls) == 4
    assert all(p["timeout"] > 0 and p["start"] <= p["end"] for p in polls)
    assert [p["size"] for p in polls] == [0, 32, 0, 0]
    assert {p["window"] for p in polls} == {Window.DURING.value}
    writes = [e for e in events(session, "io") if e["op"] == "write"]
    assert writes[0]["kind"] == "status-request"
    assert sum(w["accepted"] for w in writes[1:]) == trace.payload_bytes
    assert [p.window for p in trace.packets] == [
        Window.BEFORE_JOB,
        Window.DURING,
        Window.AFTER,
        Window.AFTER,
    ]
    (result,) = events(session, "print-result")
    assert [p["window"] for p in result["packets"]] == [w.value for w in
                                                         (Window.BEFORE_JOB, Window.DURING,
                                                          Window.AFTER, Window.AFTER)]  # fmt: skip
    assert result["evidence"]["complete"] is True
    assert result["polls_with_data"] == 1
    assert run.recorder.events == []
    assert run.recorder.received == []


# -- Terminal results ------------------------------------------------------------------------


def test_a_refused_print_is_recorded_as_confirmed_non_submission(make: Make) -> None:
    session, _ = make(MockTransport(reads=[COVER_OPEN]))
    run = session.start(STEP)
    printer = run.printer()
    trace = run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    assert trace.terminal is Terminal.REFUSED
    assert trace.submission is Submission.NOT_SUBMITTED
    assert trace.job_bytes_accepted == 0
    assert trace.conditions == ["cover_open"]
    (result,) = events(session, "print-result")
    assert result["terminal"] == "refused"
    assert result["submission"] == "not-submitted"
    assert result["error"]["submission"] == "not_started"
    assert unresolved_intents(session.log.read()) == []
    run.refusal_checks(trace, "cover_open")
    run.conclude()  # passes: every refusal check holds


def test_an_interrupted_transmission_is_recorded_as_uncertain(make: Make) -> None:
    broken = MockFailure(error=TransportConnectionError, message="lost", ambiguous=True)
    session, _ = make(MockTransport(reads=[IDLE], writes=[3, broken]))
    run = session.start(STEP)
    printer = run.printer()
    trace = run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    assert trace.terminal is Terminal.RETURNED
    assert trace.result is not None
    assert trace.result.submission is SubmissionState.INTERRUPTED
    assert trace.submission is Submission.UNCERTAIN
    (result,) = events(session, "print-result")
    assert result["submission"] == "uncertain"
    assert result["prent_submission"] == "interrupted"


def test_an_unexpected_exception_is_recorded_as_uncertain_and_re_raised(make: Make) -> None:
    session, _ = make()  # no transport left: the factory raises RuntimeError in the driver
    run = session.start(STEP)
    printer = run.printer()
    job = run.prepare(printer, small_image(printer), EACH)
    with pytest.raises(RuntimeError, match="no scripted transport"):
        run.print_job(printer, job, summary="t")
    (result,) = events(session, "print-result")
    assert result["terminal"] == "raised"
    assert result["submission"] == "uncertain"
    assert result["error"]["type"] == "RuntimeError"
    assert unresolved_intents(session.log.read()) == []


def test_an_intent_without_result_is_unresolved_until_acknowledged(make: Make) -> None:
    session, operator = make(answers=[PLAN.id])
    session.log.append([{"event": "print-intent", "run": "earlier"}])
    assert unresolved_intents(session.log.read()) == ["earlier"]
    assert session.approve(PLAN)
    assert "earlier" in operator.said[-1]
    assert "WARNING" in operator.said[-1]
    assert unresolved_intents(session.log.read()) == []


# -- Operator instructions -------------------------------------------------------------------


def test_wrong_media_instructions_name_the_loaded_roll_not_the_job_media(make: Make) -> None:
    session, operator = make(MockTransport(reads=[IDLE, WRONG_MEDIA]))
    run = session.start(STEP)
    printer = run.printer(media="29")
    trace = run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    notice = operator.said[-1]
    assert "Leave the '62' roll loaded" in notice
    assert "do NOT load '29'" in notice
    assert "loaded media: '62'; job media: '29'" in notice
    assert trace.outcome == "failed"
    assert trace.conditions == ["replace_media"]
    (intent,) = events(session, "print-intent")
    assert intent["job_media"] == "29"
    assert intent["loaded_media"] == "62"


def test_matching_media_gets_no_mismatch_warning(make: Make) -> None:
    session, _operator = make()
    run = session.start(STEP)
    printer = run.printer()
    assert "ON PURPOSE" not in run._print_notice(
        run.prepare(printer, small_image(printer), EACH), "62", "t"
    )


def test_a_batch_is_approved_once_and_lists_only_the_selected_steps(make: Make) -> None:
    planned = [Step(PLAN, "A", "1 label"), Step(PLAN, "B", "2 labels", "open the cover"),
               Step(OTHER, "C", "nothing")]  # fmt: skip
    session, operator = make(answers=[PLAN.id, "no"], planned=planned)
    assert session.approve(PLAN)
    assert session.approve(PLAN)  # no second prompt
    assert not session.approve(OTHER)
    assert len(operator.prompts) == 2
    listing = operator.said[0]
    assert "- A: 1 label" in listing
    assert "you: open the cover" in listing
    assert "- C" not in listing
    assert "LOAD      media '62'" in listing
    approvals = events(session, "batch-approval")
    assert [(a["batch"], a["approved"], a["steps"]) for a in approvals] == [
        (PLAN.id, True, ["A", "B"]),
        (OTHER.id, False, ["C"]),
    ]


def test_an_automatic_batch_is_approved_by_the_invocation_without_asking(make: Make) -> None:
    automatic = Batch("T-AUTO", "automatic", automatic=True)
    session, operator = make(answers=[], planned=[Step(automatic, "A", "2 labels")])
    session.log.append([{"event": "print-intent", "run": "earlier"}])
    assert session.approve(automatic)
    assert operator.prompts == []
    assert "- A: 2 labels" in operator.said[0]
    assert "WARNING" in operator.said[0]
    (approval,) = events(session, "batch-approval")
    assert approval["approved"] is True
    assert approval["approved_by"] == "invocation"
    assert unresolved_intents(session.log.read()) == ["earlier"]  # not acknowledged


def test_a_die_cut_batch_needs_its_media_configured(make: Make) -> None:
    die_cut = Batch("T-DIE", "die-cut", media="die-cut")
    session, _ = make()
    assert session.unavailable(die_cut) == "PRENT_HW_DIE_CUT_MEDIA is not set"
    session, _ = make(die_cut_media="29x90")
    assert session.unavailable(die_cut) is None
    assert session.loaded_media(die_cut)[0] == "29x90"


def test_the_countdown_waits_for_enter_then_counts_the_configured_seconds(make: Make) -> None:
    session, operator = make(answers=[""], countdown_s=7)
    session.start(STEP).countdown()
    assert operator.slept == [1] * 7
    assert "sent in 7 s" in operator.prompts[0]
    assert operator.said[-1].strip() == "sending now"


def test_a_countdown_print_counts_down_before_anything_is_sent(make: Make) -> None:
    transport = MockTransport(reads=[COVER_OPEN])
    session, operator = make(transport, answers=[""], countdown_s=2)
    run = session.start(STEP)
    printer = run.printer()
    job = run.prepare(printer, small_image(printer), EACH)
    run.print_job(printer, job, summary="t", countdown=True)
    assert operator.slept == [1, 1]
    intent = events(session, "print-intent")[0]
    countdown = events(session, "countdown")[0]
    assert countdown["t"] <= intent["t"]


def test_configuration_reads_countdown_and_fault_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {"PRENT_HW_MODEL": "QL-700", "PRENT_HW_CONNECTION": USB,
                        "PRENT_HW_MEDIA": "62", "PRENT_HW_COUNTDOWN": "45",
                        "PRENT_HW_FAULT_PAGES": "10"}.items():  # fmt: skip
        monkeypatch.setenv(name, value)
    config = HardwareConfig.from_environment()
    assert (config.countdown_s, config.fault_pages) == (45, 10)
    monkeypatch.setenv("PRENT_HW_COUNTDOWN", "0")
    with pytest.raises(ValueError, match="PRENT_HW_COUNTDOWN"):
        HardwareConfig.from_environment()


# -- Motif -----------------------------------------------------------------------------------


@pytest.mark.parametrize("width", [696, 306, 106, 1164])
@pytest.mark.parametrize("length", [60, 150, 300, 1200])
def test_the_motif_frame_is_closed_on_all_four_sides(width: int, length: int) -> None:
    """TEST-03: the old motif pasted its text with a white background over the right frame."""
    image = motif(width, length, "A LONG TAG THAT RUNS PAST THE FRAME 0123456789")
    assert frame_closed(image)
    assert image.getpixel((10, 10)) == 0  # the solid square, top-left


def test_frame_closed_detects_an_open_frame() -> None:
    image = motif(696, 150, "T")
    image.putpixel((695, 70), 1)
    assert not frame_closed(image)


def test_preparing_a_motif_records_a_closed_frame_check_and_saves_previews(make: Make) -> None:
    session, _ = make()
    run = session.start(STEP)
    printer = run.printer()
    run.prepare(printer, [small_image(printer), small_image(printer)], EACH)
    (check,) = [c for c in events(session, "check") if c["id"] == "motif-frame-closed"]
    assert check["passed"] is True
    assert check["category"] == "harness"
    (prepared,) = events(session, "prepared")
    assert len(prepared["previews"]) == 2
    assert all((session.log.directory / p).is_file() for p in prepared["previews"])


# -- Verdicts --------------------------------------------------------------------------------


def check(category: Category, passed: bool | None, kind: str = "automated") -> dict[str, Any]:
    return {"id": "x", "description": "d", "category": category.value, "passed": passed,
            "kind": kind}  # fmt: skip


@pytest.mark.parametrize(
    ("checks", "expected"),
    [
        ([], Verdict.PASS),
        ([check(Category.DRIVER, True)], Verdict.PASS),
        ([check(Category.DRIVER, False)], Verdict.DRIVER_FAILURE),
        ([check(Category.FAULT, False), check(Category.DRIVER, False)], Verdict.INCONCLUSIVE),
        ([check(Category.PRECONDITION, False), check(Category.DRIVER, False)],
         Verdict.INCONCLUSIVE),
        ([check(Category.HARNESS, False), check(Category.FAULT, False)], Verdict.HARNESS_FAILURE),
        ([check(Category.DRIVER, None, "physical")], Verdict.INCONCLUSIVE),
        ([check(Category.DRIVER, False), check(Category.DRIVER, None, "physical")],
         Verdict.DRIVER_FAILURE),
    ],
)  # fmt: skip
def test_verdict_precedence(checks: list[dict[str, Any]], expected: Verdict) -> None:
    assert verdict(checks)[0] is expected


def test_a_fault_that_did_not_occur_is_inconclusive_not_a_driver_failure(make: Make) -> None:
    session, _ = make()
    run = session.start(STEP)
    run.check("fault-occurred", "the cover was reported open", True, False, category=Category.FAULT)
    run.check("outcome", "the job failed", "failed", "sent")
    with pytest.raises(RunEnded) as ended:
        run.conclude()
    assert ended.value.verdict is Verdict.INCONCLUSIVE
    (end,) = events(session, "run-end")
    assert end["verdict"] == "inconclusive"
    assert "fault-occurred" in end["reasons"][0]


def test_an_exception_in_a_test_is_a_harness_failure(make: Make) -> None:
    session, _ = make()
    run = session.start(STEP)
    run.harness_error("the test raised: AttributeError")
    assert run.concluded is Verdict.HARNESS_FAILURE
    (end,) = events(session, "run-end")
    assert end["verdict"] == "harness-failure"


def test_an_unanswered_observation_is_inconclusive(make: Make) -> None:
    session, _ = make(answers=["maybe", "?"])
    run = session.start(STEP)
    assert run.observe("ok", "Does it match?") is None
    with pytest.raises(RunEnded) as ended:
        run.conclude()
    assert ended.value.verdict is Verdict.INCONCLUSIVE


def test_recovery_records_the_step_that_restored_the_printer(make: Make) -> None:
    session, operator = make(
        MockTransport(reads=[BUSY_REPLY]),  # still in the printing phase, no error bits
        MockTransport(reads=[BUSY_REPLY]),  # after opening and closing the cover
        MockTransport(reads=[IDLE]),  # after power-cycling
        answers=["", ""],
    )
    run = session.start(STEP)
    assert run.recover(run.printer(), after="media-mismatch")
    (record,) = [c for c in events(session, "check") if c["id"] == "recovery-after-media-mismatch"]
    assert record["actual"]["restored_by"] == "power"
    assert [a["step"] for a in record["actual"]["attempts"]] == ["none", "cover", "power"]
    assert len(operator.prompts) == 2


def test_hardware_step_is_read_back_from_the_test_function() -> None:
    @hardware_step(PLAN, "T-1", "nothing")
    def test_x() -> None:
        pass

    step = step_of(test_x)
    assert step is not None
    assert step.test_id == "T-1"
    assert step.batch is PLAN
    assert step_of(lambda: None) is None


# -- Report ----------------------------------------------------------------------------------


def load_script(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def report() -> ModuleType:
    return load_script(ROOT / "tests" / "hardware" / "br_hw_report.py", "br_hw_report")


def run_events(run: str, test: str, end: dict[str, Any] | None) -> list[dict[str, Any]]:
    start = {"event": "run-start", "run": run, "test": test, "utc": "now"}
    return [start] + ([{"event": "run-end", "run": run, "test": test, **end}] if end else [])


def test_the_report_summary_separates_failures_by_category(
    report: ModuleType, tmp_path: Path
) -> None:
    log = EventLog(tmp_path)
    log.append(
        run_events("r1", "A", {"verdict": "pass", "reasons": []})
        + run_events("r2", "B", {"verdict": "driver-failure", "reasons": ["outcome: wrong"]})
        + run_events("r3", "C", {"verdict": "harness-failure", "reasons": ["motif: open"]})
        + run_events("r4", "D", {"verdict": "inconclusive", "reasons": ["fault-occurred"]})
        + run_events("r5", "E", None)
        + [{"event": "print-intent", "run": "r5", "test": "E"}]
    )
    text = report.build(report.load(log.path), log.read())
    summary = text.split("## Runs")[0]
    assert (
        "5 runs: 1 pass, 1 driver-failure, 2 harness-failure, 1 inconclusive, 0 not-run" in summary
    )
    driver = summary.split("### Driver failures")[1].split("###")[0]
    harness = summary.split("### Test harness failures")[1].split("###")[0]
    inconclusive = summary.split("### Inconclusive")[1].split("###")[0]
    assert "**B**" in driver
    assert "outcome: wrong" in driver
    assert "**C**" in harness
    assert "**E**" in harness
    assert "without a verdict" in harness
    assert "**D**" in inconclusive
    assert "Print intents without a result" in summary
    assert "`r5`" in summary


def test_the_report_keeps_packets_during_and_after_transmission_apart(
    make: Make, small_parts: None, report: ModuleType
) -> None:
    session, _ = make(MockTransport(reads=polling_script()))
    run = session.start(STEP)
    printer = run.printer()
    run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    text = report.build(report.load(session.log.path), session.log.read())
    assert "*During transmission* (1 packets)" in text
    assert "*After transmission* (2 packets)" in text
    assert "*Before the job (status request and reply)* (1 packets)" in text


def test_the_report_reads_a_log_recorded_before_issue_48(
    report: ModuleType, tmp_path: Path
) -> None:
    log = EventLog(tmp_path)
    log.append(run_events("old", "BR-HW06-SINGLE", {"failures": ["[physical] complete"]}))
    text = report.build(report.load(log.path), log.read())
    assert "recorded before issue #48" in text


# -- Portable bundle -------------------------------------------------------------------------


@pytest.fixture(scope="module")
def bundle_files() -> dict[str, str]:
    module = load_script(ROOT / "tests" / "hardware" / "bundle" / "build_bundle.py", "bb")
    files: dict[str, str] = module.FILES
    return files


def test_every_bundled_file_exists(bundle_files: dict[str, str]) -> None:
    assert "tests/support/brother_ql_hardware.py" in bundle_files
    for source in bundle_files:
        assert (ROOT / source).is_file(), source


@pytest.fixture
def bundle(bundle_files: dict[str, str], tmp_path: Path) -> Path:
    folder = tmp_path / "bundle"
    for source, dest in bundle_files.items():
        (folder / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, folder / dest)
    return folder


def test_the_bundle_layout_collects_the_retest_sequence_without_the_repository(
    bundle: Path,
) -> None:
    """The bundle's tests import the harness from their own folder (no tests/support)."""
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", "pytest.ini", "--collect-only", "-q",
         "-m", "hardware and retest", "tests/test_brother_ql_hardware.py"],
        cwd=bundle, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    collected = [line.split("::")[1] for line in result.stdout.splitlines() if "::" in line]
    assert collected == [
        "test_br_hw03_idle",
        "test_br_hw03_cover_open",
        "test_br_hw03_no_media",
        "test_br_hw06_single",
        "test_br_hw05_interval",
        "test_br_hw06_long_each",
        "test_br_hw06_long_interval",
        "test_br_hw03_wrong_media",
        "test_br_hw06_interrupt",
        "test_br_hw10_die_cut",
    ]


def test_the_bundle_layout_collects_the_smoke_test_alone(bundle: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", "pytest.ini", "--collect-only", "-q",
         "-m", "hardware and smoke", "tests/test_brother_ql_hardware.py"],
        cwd=bundle, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    collected = [line.split("::")[1] for line in result.stdout.splitlines() if "::" in line]
    assert collected == ["test_br_hw_smoke"]


def test_every_hardware_test_declares_a_step_with_a_unique_identifier(bundle: Path) -> None:
    module = load_script(bundle / "tests" / "test_brother_ql_hardware.py", "hw_tests")
    steps = [step_of(v) for k, v in vars(module).items() if k.startswith("test_")]
    assert all(step is not None for step in steps)
    ids = [step.test_id for step in steps if step is not None]
    assert len(ids) == len(set(ids))


def test_a_printer_that_cannot_be_reached_makes_the_run_inconclusive(make: Make) -> None:
    """No device, no permission or no libusb is the environment, never a driver failure."""
    unreachable = MockFailure(error=TransportConnectionError, message="no device")
    session, _ = make(MockTransport(open_failure=unreachable))
    run = session.start(STEP)
    state = run.status(run.printer())
    run.check("reply", "a decoded status", True, state.status is not None)
    with pytest.raises(RunEnded) as ended:
        run.conclude()
    assert ended.value.verdict is Verdict.INCONCLUSIVE
    assert "printer-reachable" in ended.value.reasons[0]


def test_nothing_is_printed_after_a_failed_precondition(make: Make) -> None:
    transport = MockTransport(reads=[IDLE])
    session, _ = make(transport)
    run = session.start(STEP)
    printer = run.printer()
    job = run.prepare(printer, small_image(printer), EACH)
    run.require("ready-before", "printer ready", True, False)
    with pytest.raises(RunEnded) as ended:
        run.print_job(printer, job, summary="t")
    assert ended.value.verdict is Verdict.INCONCLUSIVE
    assert transport.calls == []  # never opened
    assert events(session, "print-intent") == []


def test_a_stopping_precondition_ends_the_run_at_once(make: Make) -> None:
    session, _ = make()
    run = session.start(STEP)
    assert run.require("a", "holds", 1, 1, stop=True)
    with pytest.raises(RunEnded):
        run.require("b", "fails", 1, 2, stop=True)
    assert run.concluded is Verdict.INCONCLUSIVE


def test_a_completed_job_cross_checks_the_recorded_bytes(make: Make, small_parts: None) -> None:
    session, _ = make(MockTransport(reads=polling_script()))
    run = session.start(STEP)
    printer = run.printer()
    run.print_job(printer, run.prepare(printer, small_image(printer), EACH), summary="t")
    (check,) = [c for c in events(session, "check") if c["id"] == "recorded-bytes"]
    assert check["passed"] is True
    assert check["category"] == "harness"


# -- Smoke test ------------------------------------------------------------------------------

PAGE_BOUNDARY = [COMPLETED_PAGE, RECEIVING_AGAIN, STARTED]


@pytest.fixture(scope="module")
def hardware_tests() -> ModuleType:
    return load_script(ROOT / "tests" / "hardware" / "test_brother_ql_hardware.py", "hw_smoke")


def smoke(
    make: Make, hardware_tests: ModuleType, *transports: MockTransport, connection: str = USB
) -> tuple[Session, ScriptedOperator, RunEnded | None]:
    """Run the smoke test function against *transports*; no operator answers are scripted, so
    any prompt fails the test."""
    step = step_of(hardware_tests.test_br_hw_smoke)
    assert step is not None
    assert step.batch.automatic
    session, operator = make(*transports, planned=[step])
    if connection != USB:
        session.config = HardwareConfig(model="QL-700", connection=connection, media="62")
    assert session.approve(step.batch)
    run = session.start(step)
    try:
        hardware_tests.test_br_hw_smoke(run)
    except RunEnded as ended:
        return session, operator, ended
    return session, operator, None


def smoke_job(pages: int) -> list[bytes | MockFailure]:
    return [IDLE, STARTED, *PAGE_BOUNDARY * (pages - 1), COMPLETED_PAGE, RECEIVING_AGAIN]


def test_the_smoke_test_passes_on_complete_evidence_without_asking(
    make: Make, hardware_tests: ModuleType
) -> None:
    pages = hardware_tests.SMOKE_PAGES
    session, operator, ended = smoke(
        make,
        hardware_tests,
        MockTransport(reads=[IDLE]),
        MockTransport(reads=smoke_job(pages)),
        MockTransport(reads=[IDLE]),
    )
    assert ended is None
    assert operator.prompts == []
    (result,) = events(session, "print-result")
    assert result["evidence"]["pages_completed"] == pages
    assert result["evidence"]["complete"] is True
    assert "interval" in next(iter(events(session, "prepared")))["options"].lower()
    (end,) = events(session, "run-end")
    assert end["verdict"] == "pass"


def test_the_smoke_test_fails_on_incomplete_completion_evidence(
    make: Make, hardware_tests: ModuleType
) -> None:
    _, operator, ended = smoke(
        make,
        hardware_tests,
        MockTransport(reads=[IDLE]),
        MockTransport(reads=[IDLE, STARTED, COMPLETED_PAGE, RECEIVING_AGAIN]),
        MockTransport(reads=[IDLE]),
    )
    assert ended is not None
    assert ended.verdict is Verdict.DRIVER_FAILURE
    assert any("pages-completed" in reason for reason in ended.reasons)
    assert operator.prompts == []


def test_the_smoke_test_prints_nothing_when_the_printer_is_not_ready(
    make: Make, hardware_tests: ModuleType
) -> None:
    job = MockTransport(reads=smoke_job(4))
    session, _, ended = smoke(make, hardware_tests, MockTransport(reads=[COVER_OPEN]), job)
    assert ended is not None
    assert ended.verdict is Verdict.INCONCLUSIVE  # an automatic batch reports it as FAIL
    assert "cover_open" in ended.reasons[0]
    assert job.calls == []
    assert events(session, "print-intent") == []


def test_the_smoke_test_is_not_run_without_a_status_channel(
    make: Make, hardware_tests: ModuleType
) -> None:
    _, _, ended = smoke(make, hardware_tests, connection="tcp://192.0.2.1:9100")
    assert ended is not None
    assert ended.verdict is Verdict.NOT_RUN
