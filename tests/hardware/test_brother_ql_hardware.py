"""Brother QL hardware verification (issue #25): QL-700 over USB, QL-820NWB over TCP.

Opt-in and interactive: every test is marked ``hardware`` (deselected by default), needs
``-s``, and prints only after the operator types the test identifier. Run one test at a time;
see docs/hardware-verification.md, "Hardware test suite", for prerequisites and commands.

Each test is one recorded run in ``tests/hardware/output/br-hw-log.jsonl``. Three kinds of
check are recorded and kept apart in the report:

- **automated**: asserted from Prent's result and the recorded status packets;
- **physical**: confirmed by the operator looking at the label or printer (``y``/``n``/``?``);
- **recorded / measured**: an open question being answered; no pass criterion.

A failed automated or physical check fails the test. That is a finding to investigate and
record, not by itself evidence of a driver defect. Nothing here is retried: each print calls
``Printer.print`` once.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

import pytest

from prent import (
    CompressionMode,
    CutMode,
    MediaForm,
    PrintOptions,
    Support,
    TransportTimeoutError,
)
from prent.drivers.brother_ql_raster import DEFAULT_COMPLETION_TIMEOUT
from prent.drivers.brother_ql_raster.status import PACKET_SIZE, StatusType
from prent.transports import Transmission

_STATUS_TYPES = {kind.value: kind.name for kind in StatusType}

if TYPE_CHECKING:
    from conftest import HardwareRun, JobTrace
    from PIL import Image

    from prent import Printer

pytestmark = pytest.mark.hardware

Start = Callable[[str], "HardwareRun"]

_TEXT_SCALE = 3
_CORNER = 48  # solid square at logical row 0, column 0


# -- Test patterns (synthetic; no label content) --------------------------------------------


def pattern(printer: Printer, tag: str, *, length: int | None = None) -> Image.Image:
    """A synthetic label: 3-dot frame, a solid square at the top-left (logical row 0,
    column 0) and *tag* in large text, which reads normally only if nothing is mirrored."""
    from PIL import Image, ImageDraw

    area = printer.printable_area
    height = area.length_dots or length or printer.capabilities.min_length_dots
    image = Image.new("1", (area.width_dots, height), 1)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, area.width_dots - 1, height - 1), outline=0, width=3)
    corner = min(_CORNER, height // 3)
    draw.rectangle((0, 0, corner - 1, corner - 1), fill=0)
    text = Image.new("1", (area.width_dots // _TEXT_SCALE, 14), 1)
    ImageDraw.Draw(text).text((0, 0), tag, fill=0)
    text = text.resize(
        (text.width * _TEXT_SCALE, text.height * _TEXT_SCALE), Image.Resampling.NEAREST
    )
    if height >= corner + 8 + text.height:
        image.paste(text, (corner + 8, corner + 4))
    return image


def compression_pattern(printer: Printer, tag: str) -> Image.Image:
    """:func:`pattern` with a checkerboard band (literal runs) and solid bars (repeat runs)."""
    from PIL import ImageDraw

    image = pattern(printer, tag, length=240)
    draw = ImageDraw.Draw(image)
    width = image.width
    for y in range(110, 170):
        for x in range(8, width - 8):
            if (x + y) % 2 == 0:
                image.putpixel((x, y), 0)
    for i, x in enumerate(range(8, width - 8, 40)):
        draw.rectangle((x, 180, x + 8 + i % 3 * 6, 230), fill=0)
    return image


# -- Shared steps ---------------------------------------------------------------------------


def common_job_checks(run: HardwareRun, trace: JobTrace) -> None:
    """Automated checks every transmitted job must pass, on any transport."""
    run.check(
        "submission",
        "the whole payload was transmitted",
        "completed",
        trace.result.submission.value,
    )
    run.check(
        "never-printed",
        "no job is reported 'printed' (COMPLETION_VERIFIED_MODELS is empty)",
        False,
        trace.result.outcome.value == "printed",
    )
    run.record("timings", "transmission and completion timings, seconds", trace.timings)


def usb_evidence_checks(run: HardwareRun, trace: JobTrace, *, pages: int) -> None:
    """BR-HW06 hypotheses (D4-PRT proposal) for a job that should complete without error."""
    run.check("outcome", "outcome without a printer error", "sent", trace.result.outcome.value)
    run.check(
        "reply-before-job",
        "the status request before the job was answered",
        True,
        trace.evidence is not None,
    )
    if trace.evidence is None:
        return
    evidence = trace.evidence
    run.check("pages-counted", "pages in the payload", pages, evidence.pages)
    run.check(
        "pages-completed",
        "'printing completed' packets attributed to the job",
        pages,
        evidence.pages_completed,
    )
    run.check(
        "complete",
        "completion evidence: every page completed, then phase 'receiving'",
        True,
        evidence.complete,
    )
    run.check(
        "no-errors", "no error condition after the job", [], [c.code for c in evidence.errors]
    )
    run.check("consistent", "no surplus 'printing completed' packets", False, evidence.inconsistent)
    settled = trace.timings["evidence_settled_after_tx_s"]
    run.check(
        "settled-before-timeout",
        f"evidence settled before completion_timeout ({DEFAULT_COMPLETION_TIMEOUT:g} s)",
        True,
        settled is not None and settled < DEFAULT_COMPLETION_TIMEOUT,
    )
    run.record(
        "notices", "notifications during the job (e.g. cooling)", [c.code for c in evidence.notices]
    )
    run.record(
        "packet-sequence",
        "status types after the reply, in order",
        [_STATUS_TYPES.get(p.status_type, hex(p.status_type)) for _, p in trace.after_reply],
    )


def drain_after_job(run: HardwareRun, printer: Printer) -> None:
    """A status query after the job: records any packet queued after completion (BR-HW06:
    can anything, including an error, follow the last 'printing completed'?)."""
    run.instruct("Wait until the printer is idle (about 3 s after the last cut).")
    status = run.status(printer)
    run.check("idle-after", "status read after the job", True, status is not None)
    if status is not None:
        run.record("errors-after", "errors reported after the job", [c.code for c in status.errors])


def physical_label_checks(run: HardwareRun, *, pieces: int, labels: int) -> None:
    run.observe("complete", "Is every label printed completely, frame closed on all four sides?")
    run.observe(
        "pieces",
        f"Did exactly {pieces} separate piece(s) come out, holding {labels} label(s) in total?",
    )


# -- BR-HW03: status packets (USB; no media used) -------------------------------------------


def test_br_hw03_idle(hw: Start) -> None:
    run = hw("BR-HW03-IDLE")
    run.require_scheme("usb")
    printer = run.printer()
    run.instruct(
        f"Printer on and idle, cover closed, roll for media {printer.media.identifier!r} loaded."
    )
    status = run.status(printer)
    run.check("reply", "Printer.status() returned a decoded reply", True, status is not None)
    if status is not None:
        run.check("errors", "no error conditions", [], [c.code for c in status.errors])
        run.check("state", "state", "idle", status.state.value)
        run.check("raw-size", "raw packet size", PACKET_SIZE, len(status.raw))
        expected_form = "continuous" if printer.media.form is MediaForm.CONTINUOUS else "die_cut"
        media = status.media
        run.check(
            "media-form",
            "reported media form (0Ah/0Bh V6, 4Ah/4Bh QL800)",
            expected_form,
            None if media is None or media.form is None else media.form.value,
        )
        run.check(
            "media-width",
            "reported media width, mm",
            round(printer.media.width_mm),
            None if media is None else media.width_mm,
        )
        run.record(
            "media-length",
            "reported media length, mm (0 for continuous)",
            None if media is None else media.length_mm,
        )
    run.conclude()


def test_br_hw03_power_on(hw: Start) -> None:
    """P43-REQ: does the printer answer ESC i S right after power-on, before any job?"""
    run = hw("BR-HW03-POWERON")
    run.require_scheme("usb")
    printer = run.printer()
    run.instruct(
        "Switch the printer off, then on. Wait until it is ready. Send nothing else to it."
    )
    status = run.status(printer)
    run.check(
        "reply",
        "a reply to ESC i S after power-on, before any raster job",
        True,
        status is not None,
    )
    run.conclude()


def test_br_hw03_cover_open(hw: Start) -> None:
    run = hw("BR-HW03-COVER")
    run.require_scheme("usb")
    printer = run.printer()
    run.instruct("Open the printer's cover (roll stays loaded).")
    status = run.status(printer)
    run.check("reply", "a reply with the cover open", True, status is not None)
    if status is not None:
        run.check(
            "cover-open",
            "'cover_open' reported",
            True,
            "cover_open" in [c.code for c in status.errors],
        )
        run.record("all-errors", "every error condition reported", [c.code for c in status.errors])
    run.instruct("Close the cover.")
    after = run.status(printer)
    run.check(
        "cleared",
        "no error after closing the cover",
        [],
        None if after is None else [c.code for c in after.errors],
    )
    run.conclude()


def test_br_hw03_no_media(hw: Start) -> None:
    run = hw("BR-HW03-NOMEDIA")
    run.require_scheme("usb")
    printer = run.printer()
    run.instruct("Remove the roll and close the cover.")
    status = run.status(printer)
    run.check("reply", "a reply with no media", True, status is not None)
    if status is not None:
        run.check(
            "no-media", "'no_media' reported", True, "no_media" in [c.code for c in status.errors]
        )
        run.record("all-errors", "every error condition reported", [c.code for c in status.errors])
        run.record("media", "reported media", None if status.media is None else str(status.media))
    run.instruct("Reload the roll and close the cover.")
    run.conclude()


def test_br_hw03_wrong_media(hw: Start) -> None:
    """A job for media other than the loaded roll. QL-700 (V6): undocumented (BR-C15)."""
    run = hw("BR-HW03-WRONGMEDIA")
    run.require_scheme("usb")
    loaded = run.printer()
    wrong = "29" if loaded.media.identifier != "29" else "62"
    printer = run.printer(media=wrong)
    job = run.prepare(
        printer, pattern(printer, "WRONG MEDIA"), PrintOptions(cut=CutMode.EACH_LABEL)
    )
    trace = run.print_job(
        printer, job, summary=f"job for media {wrong!r} while {loaded.media.identifier!r} is loaded"
    )
    common_job_checks(run, trace)
    conditions = [] if trace.evidence is None else [c.code for c in trace.evidence.errors]
    run.record("outcome", "outcome", trace.result.outcome.value)
    run.record("conditions", "conditions reported after the job", conditions)
    if run.config.model == "QL-820NWB":
        run.check(
            "replace-media",
            "'replace_media' reported (QL800 reference)",
            True,
            "replace_media" in conditions,
        )
    run.measure("printed", "Did anything print? Describe it (or 'nothing'):")
    run.instruct("Clear any error on the printer (open and close the cover if needed).")
    run.conclude()


# -- BR-HW06: status sequence of jobs (USB) -------------------------------------------------


def test_br_hw06_single_page(hw: Start) -> None:
    run = hw("BR-HW06-SINGLE")
    run.require_scheme("usb")
    printer = run.printer()
    job = run.prepare(
        printer, pattern(printer, "HW06 SINGLE"), PrintOptions(cut=CutMode.EACH_LABEL)
    )
    trace = run.print_job(printer, job, summary="one label; status sequence of a single-page job")
    common_job_checks(run, trace)
    usb_evidence_checks(run, trace, pages=1)
    physical_label_checks(run, pieces=1, labels=1)
    drain_after_job(run, printer)
    run.conclude()


def test_br_hw06_copies(hw: Start) -> None:
    run = hw("BR-HW06-COPIES")
    run.require_scheme("usb")
    printer = run.printer()
    job = run.prepare(
        printer, pattern(printer, "HW06 COPY"), PrintOptions(copies=2, cut=CutMode.EACH_LABEL)
    )
    trace = run.print_job(printer, job, summary="one label, 2 copies (2 pages)")
    common_job_checks(run, trace)
    usb_evidence_checks(run, trace, pages=2)
    physical_label_checks(run, pieces=2, labels=2)
    drain_after_job(run, printer)
    run.conclude()


def test_br_hw06_multi_page(hw: Start) -> None:
    run = hw("BR-HW06-MULTI")
    run.require_scheme("usb")
    printer = run.printer()
    labels = [pattern(printer, "HW06 PAGE A"), pattern(printer, "HW06 PAGE B")]
    job = run.prepare(printer, labels, PrintOptions(cut=CutMode.EACH_LABEL))
    trace = run.print_job(printer, job, summary="two different labels (2 pages)")
    common_job_checks(run, trace)
    usb_evidence_checks(run, trace, pages=2)
    physical_label_checks(run, pieces=2, labels=2)
    run.observe("order", "Did label A come out before label B?")
    drain_after_job(run, printer)
    run.conclude()


def test_br_hw06_error_last_page(hw: Start) -> None:
    """Forced error on the last page: the operator opens the cover while page 2 prints."""
    run = hw("BR-HW06-ERROR")
    run.require_scheme("usb")
    printer = run.printer()
    if printer.media.form is not MediaForm.CONTINUOUS:
        pytest.skip("needs continuous media (a long last page gives time to open the cover)")
    labels = [pattern(printer, "HW06 ERR A"), pattern(printer, "HW06 ERR B", length=1200)]
    job = run.prepare(printer, labels, PrintOptions(cut=CutMode.EACH_LABEL))
    print(
        "\nOPERATOR: after confirming, watch the printer. When label A has been cut and label B "
        "(about 100 mm) starts printing, OPEN THE COVER."
    )
    trace = run.print_job(printer, job, summary="2 pages; cover opened during page 2")
    common_job_checks(run, trace)
    run.check("outcome", "outcome with the cover opened", "failed", trace.result.outcome.value)
    conditions = [] if trace.evidence is None else [c.code for c in trace.evidence.errors]
    run.check("cover-open", "'cover_open' reported after the job", True, "cover_open" in conditions)
    run.record("conditions", "every condition reported", conditions)
    run.record(
        "pages-completed",
        "pages reported completed before the error",
        None if trace.evidence is None else trace.evidence.pages_completed,
    )
    run.observe("page-a", "Was label A printed completely and cut?")
    run.measure("page-b", "How much of label B printed (mm, or 'none')?")
    run.instruct("Close the cover; remove any partial label.")
    drain_after_job(run, printer)
    run.conclude()


# -- BR-HW05: cutting (any transport) -------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "options", "pieces", "labels"),
    [
        ("EACH", PrintOptions(copies=2, cut=CutMode.EACH_LABEL), 2, 2),
        ("END", PrintOptions(copies=2, cut=CutMode.END_OF_JOB), 1, 2),
        ("INTERVAL", PrintOptions(copies=3, cut=CutMode.INTERVAL, cut_interval=2), 2, 3),
    ],
    ids=["each", "end", "interval"],
)
def test_br_hw05_cut(hw: Start, name: str, options: PrintOptions, pieces: int, labels: int) -> None:
    run = hw(f"BR-HW05-{name}")
    printer = run.printer()
    job = run.prepare(printer, pattern(printer, f"HW05 {name}"), options)
    trace = run.print_job(
        printer,
        job,
        summary=f"cut mode {options.cut.value}: expect {pieces} piece(s), {labels} labels",
    )
    common_job_checks(run, trace)
    physical_label_checks(run, pieces=pieces, labels=labels)
    run.conclude()


def test_br_hw05_no_cut(hw: Start) -> None:
    run = hw("BR-HW05-NONE")
    printer = run.printer()
    job = run.prepare(printer, pattern(printer, "HW05 NO CUT"), PrintOptions(cut=CutMode.NONE))
    trace = run.print_job(printer, job, summary="no cut: the label must stay attached to the roll")
    common_job_checks(run, trace)
    run.observe("not-cut", "Is the label printed and NOT cut (still attached to the roll)?")
    run.instruct("Cut or tear the label off (use the printer's cut/feed button if it has one).")
    run.conclude()


# -- BR-HW10: feed ---------------------------------------------------------------------------


def test_br_hw10_feed_margin(hw: Start) -> None:
    """Default 35-dot margin on continuous tape (about 3.0 mm at 300 dpi)."""
    run = hw("BR-HW10-MARGIN")
    printer = run.printer()
    if printer.media.form is not MediaForm.CONTINUOUS:
        pytest.skip("continuous media only")
    job = run.prepare(
        printer, pattern(printer, "HW10 MARGIN"), PrintOptions(cut=CutMode.EACH_LABEL)
    )
    trace = run.print_job(printer, job, summary="feed margin: measure the blank at each end")
    common_job_checks(run, trace)
    physical_label_checks(run, pieces=1, labels=1)
    run.measure("lead", "Blank from the leading cut to the frame, mm (35 dots = 3.0 mm)?")
    run.measure("trail", "Blank from the frame to the trailing cut, mm?")
    run.measure(
        "frame",
        f"Frame length along the feed, mm ({job.geometry.length_dots} dots = "
        f"{job.geometry.length_dots * 25.4 / 300:.1f} mm)?",
    )
    run.conclude()


def test_br_hw10_min_length_padding(hw: Start) -> None:
    """A continuous label shorter than the minimum is centred in white padding (TC-IM-05)."""
    run = hw("BR-HW10-PADDING")
    printer = run.printer()
    if printer.media.form is not MediaForm.CONTINUOUS:
        pytest.skip("continuous media only")
    minimum = printer.capabilities.min_length_dots
    job = run.prepare(
        printer, pattern(printer, "PAD", length=60), PrintOptions(cut=CutMode.EACH_LABEL)
    )
    run.check("padded", "prepared length is the model minimum", minimum, job.geometry.length_dots)
    trace = run.print_job(printer, job, summary="60-dot pattern padded to the minimum length")
    common_job_checks(run, trace)
    run.observe("frame", "Is the 60-dot (5.1 mm) frame printed completely?")
    run.measure(
        "total",
        f"Total label length, mm ({minimum} dots = {minimum * 25.4 / 300:.1f} mm plus feed)?",
    )
    run.measure(
        "before-after",
        "Blank before and after the frame, mm (45 dots padding + feed, about 6.8 mm each)?",
    )
    run.conclude()


def test_br_hw10_die_cut(hw: Start) -> None:
    run = hw("BR-HW10-DIECUT")
    printer = run.printer()
    if printer.media.form is MediaForm.CONTINUOUS:
        pytest.skip("die-cut or round media only")
    job = run.prepare(
        printer, pattern(printer, "HW10 DIE"), PrintOptions(copies=2, cut=CutMode.EACH_LABEL)
    )
    trace = run.print_job(printer, job, summary="two die-cut labels: frame at the printable area")
    common_job_checks(run, trace)
    run.observe(
        "on-label", "Is each frame fully on its label, not crossing the gap between labels?"
    )
    run.observe("registration", "Is the frame at the same position on both labels?")
    run.measure(
        "blank", "Blank between label edge and frame: leading / trailing / left / right, mm?"
    )
    run.conclude()


# -- BR-HW01 as an integration test: orientation and alignment ------------------------------


def test_br_hw01_orientation(hw: Start) -> None:
    run = hw("BR-HW01-INTEG")
    printer = run.printer()
    job = run.prepare(printer, pattern(printer, "HW01 F"), PrintOptions(cut=CutMode.EACH_LABEL))
    trace = run.print_job(printer, job, summary="orientation under H-RLM (D27-ORI) through Printer")
    common_job_checks(run, trace)
    run.instruct(
        "Mark the label's leading edge (first out of the printer). Hold it printed side up, "
        "leading edge at the top."
    )
    run.observe("reads", "Does the text read normally (not mirrored, not upside down)?")
    run.observe("corner", "Is the solid square at the top-left corner?")
    run.observe("frame", "Is the frame complete, with roughly equal blank to both tape edges?")
    run.conclude()


# -- BR-HW11: compression --------------------------------------------------------------------


def test_br_hw11_compression(hw: Start) -> None:
    """The same image uncompressed and TIFF-compressed must print identically."""
    run = hw("BR-HW11-TIFF")
    printer = run.printer()
    if printer.capabilities.compression is not Support.SUPPORTED:
        run.record("skipped", "compression support", printer.capabilities.compression.value)
        pytest.skip(
            f"{printer.model.identifier} has no established compression "
            "(QL-700: every print is uncompressed)"
        )
    plain = run.prepare(
        printer,
        compression_pattern(printer, "HW11"),
        PrintOptions(cut=CutMode.EACH_LABEL, compression=CompressionMode.DISABLED),
    )
    packed = run.prepare(
        printer,
        compression_pattern(printer, "HW11"),
        PrintOptions(cut=CutMode.EACH_LABEL, compression=CompressionMode.REQUIRED),
    )
    run.check(
        "smaller",
        "the compressed payload is smaller",
        True,
        len(packed.payload) < len(plain.payload),
    )
    common_job_checks(run, run.print_job(printer, plain, summary="label 1 of 2: uncompressed"))
    common_job_checks(run, run.print_job(printer, packed, summary="label 2 of 2: TIFF compressed"))
    run.observe(
        "identical",
        "Are the two labels identical (text, checkerboard band, bars, frame; no shifted or "
        "garbled lines)?",
    )
    run.conclude()


# -- BR-HW08: status over TCP (optional; prints nothing) ------------------------------------


def test_br_hw08_tcp_status_probe(hw: Start) -> None:
    """Does ESC i S return anything over raw TCP port 9100? Undocumented; recorded only."""
    run = hw("BR-HW08-PROBE")
    run.require_scheme("tcp")
    run.printer()  # validates the configuration
    run.confirm(
        f"\nSends ESC i S (3 bytes, prints nothing) to {run.config.connection} and reads "
        "until 32 bytes arrive or one read times out (5 s).",
        action="send the status request once",
    )
    transport = run.transport()
    received = b""
    with transport:
        transmission = Transmission(transport, b"\x1biS")
        transmission.send()
        try:
            while len(received) < PACKET_SIZE:
                received += transmission.read(PACKET_SIZE - len(received))
        except TransportTimeoutError:
            pass
    run.record("reply", "bytes received after ESC i S over TCP", received.hex(" "))
    run.conclude()
