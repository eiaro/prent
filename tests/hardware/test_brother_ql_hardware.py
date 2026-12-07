"""Brother QL hardware acceptance tests (issues #25 and #48): QL-700 over USB, QL-820NWB over TCP.

Opt-in: every test is marked ``hardware`` (deselected by default) and needs ``-s``. Tests are
grouped in **batches** by the roll they need. See docs/hardware-verification.md, "Hardware test
suite", for the procedure.

The **smoke test** (marker ``smoke``, ``sh run.sh smoke`` in the bundle) is the normal hardware
acceptance procedure. It is fully automated: its batch is approved by the invocation, it asks
nothing, and it passes only on complete completion evidence without errors (anything else
fails). Everything below it is a specialised diagnostic, run separately and interactively: the
operator approves each batch once, after a list of every print it makes.

The **targeted retest** (marker ``retest``, ``sh run.sh retest`` in the bundle) is the first
part of this file, in run order:

1. ``RT-STATUS`` (configured continuous roll; nothing prints): idle status; cover open with
   repeated queries and a print that must be refused; no roll and a print that must be refused.
2. ``RT-PRINT`` (same roll): a single label; three pages with interval cutting; two longer
   multi-page jobs, cut each label and by interval; a media mismatch and recovery; a
   controlled interruption (cover opened during a long job after a countdown) and recovery.
3. ``RT-DIECUT`` (die-cut roll, ``PRENT_HW_DIE_CUT_MEDIA``): two die-cut labels.

Labels are checked by eye against the saved preview (pass/fail), never measured; protocol
evidence is recorded automatically. Each run ends with a verdict: pass, driver failure,
harness failure, inconclusive (a precondition or the intended fault did not hold, or an
observation was left open) or not run. Nothing is retried: each print calls ``Printer.print``
once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from brother_ql_hardware import (
    Batch,
    Category,
    HardwareRun,
    JobTrace,
    StatusRecord,
    Terminal,
    Window,
    hardware_step,
    is_continuous,
    motif,
    printer_motif,
)

from prent import CompressionMode, CutMode, MediaForm, PrintOptions, Support, TransportTimeoutError
from prent.drivers.brother_ql_raster import get_model
from prent.drivers.brother_ql_raster.status import PACKET_SIZE, error_conditions
from prent.transports import Transmission

if TYPE_CHECKING:
    from PIL import Image

    from prent import Printer

pytestmark = pytest.mark.hardware
retest = pytest.mark.retest
smoke = pytest.mark.smoke

SMOKE = Batch(
    "SMOKE",
    "automated smoke test: status, one multi-page job with interval cutting",
    automatic=True,
)
RT_STATUS = Batch("RT-STATUS", "status and refused prints; nothing prints")
RT_PRINT = Batch("RT-PRINT", "printing, cutting, media mismatch, interruption and recovery")
RT_DIECUT = Batch("RT-DIECUT", "die-cut regression", media="die-cut")
EXTRA = Batch("EXTRA", "supplementary integration tests")
DIAGNOSTIC = Batch("DIAG", "dedicated diagnostics with measurements", diagnostic=True)

EACH = PrintOptions(cut=CutMode.EACH_LABEL)
LONG_PAGES = 6
LONG_LENGTH = 300  # dots, about 25 mm at 300 dpi: several 16 KiB parts for six pages
FAULT_LENGTH = 1200  # dots, about 100 mm per label of the interruption job
SMOKE_PAGES = 4


# -- Shared steps ----------------------------------------------------------------------------


def job_checks(run: HardwareRun, trace: JobTrace, *, pages: int, prefix: str = "") -> None:
    """Automated checks of a job that should print without error."""
    if run.config.scheme == "usb":
        run.evidence_checks(trace, pages=pages, prefix=prefix)
        return
    # Without a status channel the job is SENT once transmitted (D4-SENT).
    run.check(
        f"{prefix}submission",
        "the whole payload was transmitted",
        "submitted",
        trace.submission.value,
    )
    run.check(f"{prefix}outcome", "outcome without status", "sent", trace.outcome)
    run.record(f"{prefix}timings", "timings, seconds", trace.timings)


def visual(run: HardwareRun, *, labels: int, pieces: int, prefix: str = "") -> None:
    """Pass/fail by eye against the preview; no measurement."""
    run.observe(
        f"{prefix}matches-preview",
        f"Hold the label(s) printed side up, first-out edge at the top. Do all {labels} match "
        "the preview: frame closed on all four sides, solid square top-left, text readable "
        "(not mirrored) and in order?",
    )
    run.observe(f"{prefix}pieces", f"Did exactly {pieces} separate piece(s) come out?")


def require_ready(run: HardwareRun, printer: Printer) -> None:
    """Precondition over USB: the printer is idle without error before the test."""
    if run.config.scheme == "usb":
        before = run.status(printer, "before")
        run.require(
            "ready-before",
            "printer idle without error before the test",
            True,
            before.ready,
            stop=True,
        )


def labels(printer: Printer, tag: str, count: int, length: int) -> list[Image.Image]:
    return [
        printer_motif(printer, f"{tag} {i} OF {count}", length=length) for i in range(1, count + 1)
    ]


def state_of(record: StatusRecord) -> dict[str, object]:
    """A status query's state and error codes, or the error that prevented a decoded status."""
    if record.status is None:
        return {"state": None, "errors": None, "error": repr(record.error)}
    return {"state": record.status.state.value, "errors": record.errors}


# -- SMOKE: the automated hardware smoke test --------------------------------------------------


@smoke
@hardware_step(
    SMOKE,
    "BR-HW-SMOKE",
    f"{SMOKE_PAGES} different labels in one job, cut after every 2nd: {SMOKE_PAGES // 2} pieces",
)
def test_br_hw_smoke(run: HardwareRun) -> None:
    """Query the printer, print one multi-page job with interval cutting, and decide from the
    recorded evidence alone: no operator, no observation, no fault injection.

    Completion evidence needs the status channel, so the smoke test needs ``usb://``; over
    ``tcp://`` it is *not run*, which an automatic batch reports as a failure.
    """
    run.require_scheme("usb")
    printer = run.printer()
    options = PrintOptions(cut=CutMode.INTERVAL, cut_interval=2)
    job = run.prepare(printer, labels(printer, "SMOKE", SMOKE_PAGES, LONG_LENGTH), options)
    idle = {"state": "idle", "errors": []}
    before = run.status(printer, "before")
    run.require(
        "ready-before", "printer idle without error before the job", idle, state_of(before),
        stop=True,
    )  # fmt: skip
    trace = run.print_job(
        printer, job, summary=f"{SMOKE_PAGES} pages, interval cutting (smoke test)"
    )
    run.evidence_checks(trace, pages=SMOKE_PAGES)
    after = run.status(printer, "after")
    run.check("no-errors-after", "no error reported after the job", [], after.errors)
    run.record("state-after", "printer state after the job", state_of(after))
    run.conclude()


# -- RT-STATUS: status and refused prints (USB) ----------------------------------------------


@retest
@hardware_step(RT_STATUS, "BR-HW03-IDLE", "nothing (status query only)")
def test_br_hw03_idle(run: HardwareRun) -> None:
    run.require_scheme("usb")
    printer = run.printer()
    state = run.status(printer)
    status = state.status
    run.check("reply", "Printer.status() returned a decoded status", True, status is not None)
    if status is not None:
        run.check("errors", "no error conditions", [], state.errors)
        run.check("state", "state", "idle", status.state.value)
        run.check("raw-size", "raw packet size", PACKET_SIZE, len(status.raw))
        expected = "continuous" if printer.media.form is MediaForm.CONTINUOUS else "die_cut"
        media = status.media
        run.check(
            "media-form",
            "reported media form",
            expected,
            None if media is None or media.form is None else media.form.value,
        )
        run.check(
            "media-width",
            "reported media width, mm",
            round(printer.media.width_mm),
            None if media is None else media.width_mm,
        )
    run.conclude()


@retest
@hardware_step(
    RT_STATUS,
    "BR-HW03-COVER",
    "nothing: one print attempt with the cover open, which must be refused",
    "open the cover when asked, close it when asked",
)
def test_br_hw03_cover_open(run: HardwareRun) -> None:
    run.require_scheme("usb")
    printer = run.printer()
    job = run.prepare(printer, printer_motif(printer, "COVER OPEN"), EACH)
    require_ready(run, printer)
    run.instruct("Open the printer's cover and leave it open (the roll stays loaded).")
    first = run.status(printer, "cover-open-1")
    run.check(
        "cover-open", "status() reports cover_open", True, "cover_open" in (first.errors or [])
    )
    second = run.status(printer, "cover-open-2")
    run.record(
        "cover-open-repeat",
        "a second status query with the cover still open: is it answered again?",
        {
            "errors": second.errors,
            "error": None if second.error is None else str(second.error),
            "packets": len(second.packets),
        },
    )
    trace = run.print_job(
        printer, job, summary="print attempt with the cover open: must be refused"
    )
    run.refusal_checks(trace, "cover_open")
    run.instruct("Close the cover.")
    run.require(
        "recovered",
        "printer ready after closing the cover",
        True,
        run.recover(printer, after="cover-open"),
    )
    run.conclude()


@retest
@hardware_step(
    RT_STATUS,
    "BR-HW03-NOMEDIA",
    "nothing: one print attempt without a roll, which must be refused",
    "remove the roll when asked, reload it when asked",
)
def test_br_hw03_no_media(run: HardwareRun) -> None:
    run.require_scheme("usb")
    printer = run.printer()
    job = run.prepare(printer, printer_motif(printer, "NO MEDIA"), EACH)
    require_ready(run, printer)
    run.instruct("Remove the roll and close the cover.")
    state = run.status(printer, "no-roll")
    run.check("no-media", "status() reports no_media", True, "no_media" in (state.errors or []))
    run.check(
        "media-none",
        "no media reported",
        True,
        state.status is not None and state.status.media is None,
    )
    trace = run.print_job(printer, job, summary="print attempt without a roll: must be refused")
    run.refusal_checks(trace, "no_media")
    run.instruct(f"Reload the {run.loaded_media!r} roll and close the cover.")
    run.require(
        "recovered",
        "printer ready after reloading the roll",
        True,
        run.recover(printer, after="no-media"),
    )
    run.conclude()


# -- RT-PRINT: printing, cutting, mismatch, interruption, recovery ---------------------------


@retest
@hardware_step(RT_PRINT, "BR-HW06-SINGLE", "1 label")
def test_br_hw06_single(run: HardwareRun) -> None:
    printer = run.printer()
    job = run.prepare(printer, printer_motif(printer, "SINGLE"), EACH)
    require_ready(run, printer)
    trace = run.print_job(printer, job, summary="one label")
    job_checks(run, trace, pages=1)
    visual(run, labels=1, pieces=1)
    run.conclude()


@retest
@hardware_step(RT_PRINT, "BR-HW05-INTERVAL", "1 label x 3 copies, cut after every 2nd: 2 pieces")
def test_br_hw05_interval(run: HardwareRun) -> None:
    printer = run.printer()
    options = PrintOptions(copies=3, cut=CutMode.INTERVAL, cut_interval=2)
    job = run.prepare(printer, printer_motif(printer, "INTERVAL"), options)
    require_ready(run, printer)
    trace = run.print_job(printer, job, summary="3 pages, interval cutting (issue #47)")
    job_checks(run, trace, pages=3)
    visual(run, labels=3, pieces=2)
    run.conclude()


@retest
@hardware_step(RT_PRINT, "BR-HW06-LONG-EACH", f"{LONG_PAGES} different labels, each cut")
def test_br_hw06_long_each(run: HardwareRun) -> None:
    printer = run.printer()
    job = run.prepare(printer, labels(printer, "EACH", LONG_PAGES, LONG_LENGTH), EACH)
    require_ready(run, printer)
    trace = run.print_job(printer, job, summary=f"{LONG_PAGES} pages, cut each label")
    job_checks(run, trace, pages=LONG_PAGES)
    visual(run, labels=LONG_PAGES, pieces=LONG_PAGES)
    run.conclude()


@retest
@hardware_step(
    RT_PRINT, "BR-HW06-LONG-INTERVAL", f"{LONG_PAGES} different labels, cut after every 2nd"
)
def test_br_hw06_long_interval(run: HardwareRun) -> None:
    printer = run.printer()
    options = PrintOptions(cut=CutMode.INTERVAL, cut_interval=2)
    job = run.prepare(printer, labels(printer, "INTERVAL", LONG_PAGES, LONG_LENGTH), options)
    require_ready(run, printer)
    trace = run.print_job(printer, job, summary=f"{LONG_PAGES} pages, interval cutting")
    job_checks(run, trace, pages=LONG_PAGES)
    visual(run, labels=LONG_PAGES, pieces=LONG_PAGES // 2)
    run.conclude()


@retest
@hardware_step(
    RT_PRINT,
    "BR-HW03-WRONGMEDIA",
    "a job for other media than the loaded roll; little or nothing prints",
    "keep the loaded roll; help the printer recover if asked",
)
def test_br_hw03_wrong_media(run: HardwareRun) -> None:
    run.require_scheme("usb")
    loaded = run.printer()
    wrong = "29" if loaded.media.identifier != "29" else "62"
    require_ready(run, loaded)
    printer = run.printer(media=wrong)
    job = run.prepare(printer, printer_motif(printer, "WRONG MEDIA"), EACH)
    trace = run.print_job(
        printer, job, summary=f"job for {wrong!r} with {run.loaded_media!r} loaded"
    )
    run.check("outcome", "the mismatch is a failed job", "failed", trace.outcome)
    run.check(
        "replace-media", "'replace_media' reported", True, "replace_media" in trace.conditions
    )
    run.record("submission", "how much of the job was sent", trace.submission.value)
    run.record_windows(trace)
    run.choose(
        "printed",
        "What came out of the printer?",
        {"n": "nothing", "b": "blank tape", "p": "part of a label", "l": "a whole label"},
    )
    run.require(
        "recovered",
        "printer ready after the mismatch",
        True,
        run.recover(loaded, after="media-mismatch"),
    )
    run.conclude()


@retest
@hardware_step(
    RT_PRINT,
    "BR-HW06-INTERRUPT",
    "a long job (PRENT_HW_FAULT_PAGES labels of about 100 mm) that you interrupt, "
    "then 1 check label",
    "after the countdown, open the cover as soon as the 2nd label starts printing",
)
def test_br_hw06_interrupt(run: HardwareRun) -> None:
    run.require_scheme("usb")
    printer = run.printer()
    if not is_continuous(printer):
        run.not_run("needs continuous media")
    pages = run.config.fault_pages
    job = run.prepare(printer, labels(printer, "FAULT", pages, FAULT_LENGTH), EACH)
    require_ready(run, printer)
    run.operator.say(
        f"\nFAULT INJECTION: {pages} labels of about 100 mm. When the countdown ends the job is "
        "sent. At the printer, OPEN THE COVER as soon as the SECOND label starts coming out, "
        "and leave it open until you are asked to close it."
    )
    trace = run.print_job(
        printer, job, summary="long job, cover opened during printing", countdown=True
    )
    run.require(
        "not-refused",
        "the job passed the status check (cover not opened too early)",
        True,
        trace.terminal is not Terminal.REFUSED,
    )
    model = get_model(run.config.model)
    cover = [
        p
        for p in trace.packets
        if "cover_open" in [c.code for c in error_conditions(p.packet, model)]
    ]
    if run.check(
        "fault-occurred",
        "the printer reported the cover open during the job",
        True,
        bool(cover),
        category=Category.FAULT,
    ):
        run.check("outcome", "the interrupted job failed", "failed", trace.outcome)
        run.check("cover-open", "'cover_open' reported", True, "cover_open" in trace.conditions)
        during = cover[0].window is Window.DURING
        run.record("error-window", "when the error arrived", cover[0].window.value)
        if during:
            run.check(
                "stopped",
                "no job data written after the error was read",
                0,
                trace.writes_after_first_error,
            )
            run.check(
                "interrupted",
                "recorded as uncertain (INTERRUPTED)",
                "uncertain",
                trace.submission.value,
            )
        else:
            run.check(
                "submitted", "the job was sent completely", "submitted", trace.submission.value
            )
        run.record(
            "pages-completed",
            "pages reported completed before the error",
            None if trace.evidence is None else trace.evidence.pages_completed,
        )
    run.record_windows(trace)
    run.instruct("Close the cover, then watch the printer for 5 seconds.")
    run.choose(
        "after-close",
        "After you closed the cover, what did the printer do by itself?",
        {
            "n": "nothing",
            "f": "fed or cut blank tape",
            "p": "printed part of a label",
            "r": "printed the remaining labels",
            "?": "not sure",
        },
    )
    run.require(
        "recovered",
        "printer ready after the interruption",
        True,
        run.recover(printer, after="interruption"),
        stop=True,
    )
    check = run.prepare(printer, printer_motif(printer, "AFTER FAULT"), EACH)
    after = run.print_job(printer, check, summary="check label after recovery")
    job_checks(run, after, pages=1, prefix="check-label/")
    visual(run, labels=1, pieces=1, prefix="check-label/")
    run.conclude()


# -- RT-DIECUT: die-cut regression -----------------------------------------------------------


@retest
@hardware_step(RT_DIECUT, "BR-HW10-DIECUT", "2 die-cut labels")
def test_br_hw10_die_cut(run: HardwareRun) -> None:
    printer = run.printer()
    if is_continuous(printer):
        run.not_run("PRENT_HW_DIE_CUT_MEDIA names continuous media")
    job = run.prepare(
        printer, printer_motif(printer, "DIE CUT"), PrintOptions(copies=2, cut=CutMode.EACH_LABEL)
    )
    require_ready(run, printer)
    trace = run.print_job(printer, job, summary="two die-cut labels")
    job_checks(run, trace, pages=2)
    run.observe("on-label", "Is each frame fully on its label, not crossing the gap?")
    visual(run, labels=2, pieces=2)
    run.conclude()


# -- EXTRA: supplementary integration tests (not part of the retest) -------------------------


@hardware_step(
    EXTRA, "BR-HW03-POWERON", "nothing (status after power-on)", "power-cycle the printer"
)
def test_br_hw03_power_on(run: HardwareRun) -> None:
    """P43-REQ: does the printer answer ESC i S right after power-on, before any job?"""
    run.require_scheme("usb")
    printer = run.printer()
    run.instruct("Switch the printer off, then on. Wait until it is ready.")
    state = run.status(printer)
    run.check(
        "reply", "a status after power-on, before any raster job", True, state.status is not None
    )
    run.conclude()


@hardware_step(EXTRA, "BR-HW06-COPIES", "1 label x 2 copies")
def test_br_hw06_copies(run: HardwareRun) -> None:
    printer = run.printer()
    job = run.prepare(
        printer, printer_motif(printer, "COPY"), PrintOptions(copies=2, cut=CutMode.EACH_LABEL)
    )
    require_ready(run, printer)
    job_checks(run, run.print_job(printer, job, summary="one label, 2 copies"), pages=2)
    visual(run, labels=2, pieces=2)
    run.conclude()


@hardware_step(EXTRA, "BR-HW05-END", "1 label x 2 copies, one cut at the end: 1 piece")
def test_br_hw05_end(run: HardwareRun) -> None:
    printer = run.printer()
    options = PrintOptions(copies=2, cut=CutMode.END_OF_JOB)
    job = run.prepare(printer, printer_motif(printer, "END CUT"), options)
    require_ready(run, printer)
    job_checks(run, run.print_job(printer, job, summary="cut at the end of the job"), pages=2)
    visual(run, labels=2, pieces=1)
    run.conclude()


@hardware_step(EXTRA, "BR-HW05-NONE", "1 label, not cut", "tear or cut the label off afterwards")
def test_br_hw05_no_cut(run: HardwareRun) -> None:
    printer = run.printer()
    job = run.prepare(printer, printer_motif(printer, "NO CUT"), PrintOptions(cut=CutMode.NONE))
    require_ready(run, printer)
    job_checks(run, run.print_job(printer, job, summary="no cut"), pages=1)
    run.observe("not-cut", "Is the label printed and still attached to the roll (not cut)?")
    run.observe("matches-preview", "Does the label match the preview?")
    run.instruct("Cut or tear the label off.")
    run.conclude()


@hardware_step(EXTRA, "BR-HW10-PADDING", "1 short label padded to the minimum length")
def test_br_hw10_min_length_padding(run: HardwareRun) -> None:
    """A continuous label shorter than the minimum is centred in white padding (TC-IM-05)."""
    printer = run.printer()
    if not is_continuous(printer):
        run.not_run("continuous media only")
    job = run.prepare(printer, motif(printer.printable_area.width_dots, 60, "PAD"), EACH)
    run.check(
        "padded",
        "prepared length is the model minimum",
        printer.capabilities.min_length_dots,
        job.geometry.length_dots,
    )
    require_ready(run, printer)
    job_checks(run, run.print_job(printer, job, summary="60-dot motif padded"), pages=1)
    run.observe(
        "matches-preview",
        "Is the short framed motif complete, with blank tape before "
        "and after it, as in the preview?",
    )
    run.conclude()


@hardware_step(EXTRA, "BR-HW11-TIFF", "2 labels (uncompressed, compressed), QL-820NWB only")
def test_br_hw11_compression(run: HardwareRun) -> None:
    """The same image uncompressed and TIFF-compressed must print identically."""
    printer = run.printer()
    if printer.capabilities.compression is not Support.SUPPORTED:
        run.not_run(f"{printer.model.identifier} has no established compression")
    image = printer_motif(printer, "TIFF", length=240)
    plain = run.prepare(
        printer, image, PrintOptions(cut=CutMode.EACH_LABEL, compression=CompressionMode.DISABLED)
    )
    packed = run.prepare(
        printer, image, PrintOptions(cut=CutMode.EACH_LABEL, compression=CompressionMode.REQUIRED)
    )
    run.check(
        "smaller",
        "the compressed payload is smaller",
        True,
        len(packed.payload) < len(plain.payload),
    )
    require_ready(run, printer)
    job_checks(run, run.print_job(printer, plain, summary="uncompressed"), pages=1, prefix="plain/")
    job_checks(
        run, run.print_job(printer, packed, summary="TIFF compressed"), pages=1, prefix="packed/"
    )
    run.observe("identical", "Are the two labels identical, and do both match the preview?")
    run.conclude()


@hardware_step(EXTRA, "BR-HW08-PROBE", "nothing: sends ESC i S (3 bytes) over TCP")
def test_br_hw08_tcp_status_probe(run: HardwareRun) -> None:
    """Does ESC i S return anything over raw TCP port 9100? Undocumented; recorded only."""
    run.require_scheme("tcp")
    run.printer()  # validates the configuration
    received = b""
    with run.transport() as transport:
        transmission = Transmission(transport, b"\x1biS")
        transmission.send()
        try:
            while len(received) < PACKET_SIZE:
                received += transmission.read(PACKET_SIZE - len(received))
        except TransportTimeoutError:
            pass
    run.record("reply", "bytes received after ESC i S over TCP", received.hex(" "))
    run.conclude()


# -- DIAG: dedicated diagnostics (measurements; PRENT_HW_DIAGNOSTICS=1) ----------------------


@hardware_step(DIAGNOSTIC, "BR-HW10-MARGIN", "1 label; you measure the blank at each end")
def test_br_hw10_feed_margin(run: HardwareRun) -> None:
    """BR-HW10: the blank before and after a continuous label with the default 35-dot margin.

    Kept as a measurement because no recorded print has measured it (the 2026-12-05 QL-820NWB
    labels note it as "not measured"); the visual tests cannot establish a length. Run it only
    when that evidence is needed.
    """
    printer = run.printer()
    if not is_continuous(printer):
        run.not_run("continuous media only")
    job = run.prepare(printer, printer_motif(printer, "MARGIN"), EACH)
    require_ready(run, printer)
    job_checks(run, run.print_job(printer, job, summary="feed margin"), pages=1)
    run.measure("lead", "Blank from the leading cut to the frame, mm (35 dots = 3.0 mm)?")
    run.measure("trail", "Blank from the frame to the trailing cut, mm?")
    run.conclude()
