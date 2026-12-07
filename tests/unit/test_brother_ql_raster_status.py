"""Brother QL status packets, conditions and print-job evidence (issue #43).

Fixture packets are built here from the documented layout in
docs/reference/brother-ql/status-and-transports.md §1 (offsets, codes and bit tables), not from
Prent's decoder, except for the issue #46 regression tests: those decode the four packets
captured from a QL-700 over USB on 2026-12-07 (tests/fixtures/brother_ql/status/, with their
provenance record). Decoding captured packets in a test is simulation: it is not verification of
the corrected driver on hardware (BR-HW03, BR-HW06).

Requirements: TC-ST-02, TC-ST-03, TC-ST-06.
"""

from __future__ import annotations

import pytest
from brother_ql_status_captures import QL700_CAPTURES
from PIL import Image

from prent import (
    CompressionMode,
    MediaForm,
    PrinterError,
    PrinterState,
    PrintOptions,
    PrintOutcome,
    PrintResult,
    ProtocolError,
    SubmissionState,
    Support,
)
from prent.drivers.brother_ql_raster import (
    BrotherModel,
    encode_prepared_images,
    get_model,
    job_settings,
    list_models,
    prepare_image,
    resolve,
)
from prent.drivers.brother_ql_raster import status as status_module
from prent.drivers.brother_ql_raster.commands import status_information_request
from prent.drivers.brother_ql_raster.identifiers import BRO_QL_V6
from prent.drivers.brother_ql_raster.status import (
    ABSENT_MEDIA_VERIFIED_MODELS,
    COMPLETION_VERIFIED_MODELS,
    HARDWARE_ERROR_2,
    PACKET_SIZE,
    JobEvidence,
    PacketReader,
    StatusType,
    completion_support,
    count_pages,
    decode_status_packet,
    error_conditions,
    job_result,
    media_absent,
    printer_conditions,
    printer_status,
)

V6 = get_model("QL-700")  # BRO-QL-V6
R101 = get_model("QL-820NWB")  # BRO-QL800-R101
R100 = get_model("QL-1100")  # BRO-QL1100-R100
COMPLETED = SubmissionState.COMPLETED

# Status types, phases and notifications (§1.4-§1.6).
REPLY, PRINTING_COMPLETED, ERROR_OCCURRED, TURNED_OFF, NOTIFICATION, PHASE_CHANGE = (
    0x00,
    0x01,
    0x02,
    0x04,
    0x05,
    0x06,
)
RECEIVING, PRINTING = 0x00, 0x01


def packet(
    *,
    status_type: int = REPLY,
    error_1: int = 0,
    error_2: int = 0,
    media_width: int = 62,
    media_type: int = 0x0A,
    media_length: int = 0,
    phase: int = RECEIVING,
    notification: int = 0,
    series: int = 0x34,
    model: int = 0x35,
    filler: int = 0x00,
) -> bytes:
    """A 32-byte status packet laid out as in §1. *filler* fills the fixed, reserved and
    "not set" bytes, which a decoder must not check (BR-Q15)."""
    data = bytearray([filler] * PACKET_SIZE)
    data[0:3] = b"\x80\x20\x42"
    data[3], data[4] = series, model
    data[8], data[9] = error_1, error_2
    data[10], data[11] = media_width, media_type
    data[17], data[18], data[19] = media_length, status_type, phase
    data[20:22] = b"\x00\x00"
    data[22] = notification
    return bytes(data)


def decoded(**kwargs: int) -> status_module.StatusPacket:
    return decode_status_packet(packet(**kwargs))


def codes(model: BrotherModel, **kwargs: int) -> list[str]:
    return [condition.code for condition in error_conditions(decoded(**kwargs), model)]


# -- The request and the packet -------------------------------------------------------------


def test_status_request_is_esc_i_s() -> None:
    """raster-protocol.md §1.2: ``1B 69 53``."""
    assert status_information_request() == b"\x1b\x69\x53"


def test_documented_fields_are_read_from_their_offsets() -> None:
    raw = packet(
        status_type=PHASE_CHANGE,
        error_1=0x01,
        error_2=0x10,
        media_width=29,
        media_type=0x0B,
        media_length=90,
        phase=PRINTING,
        notification=0x03,
        series=0x34,
        model=0x41,  # QL-820NWB: "4", "A" (§1.1)
    )
    result = decode_status_packet(raw)
    assert result.raw == raw
    assert (result.series_code, result.model_code) == (ord("4"), ord("A"))
    assert (result.error_information_1, result.error_information_2) == (0x01, 0x10)
    assert (result.media_width_mm, result.media_type, result.media_length_mm) == (29, 0x0B, 90)
    assert (result.status_type, result.phase, result.phase_number) == (0x06, 0x01, 0)
    assert result.notification == 0x03
    assert result.mode == 0


def test_reserved_and_not_set_bytes_are_not_checked() -> None:
    """BR-Q15: only bytes 0-2 and the length are checked."""
    result = decode_status_packet(packet(filler=0xFF))
    assert result.status_type == REPLY


@pytest.mark.parametrize(
    "data",
    [
        b"",
        packet()[:31],
        packet() + b"\x00",
        b"\x81" + packet()[1:],
        b"\x80\x21" + packet()[2:],
        b"\x80\x20\x43" + packet()[3:],
        bytearray(packet()),
        "not bytes",
    ],
)
def test_malformed_packets_are_rejected(data: object) -> None:
    with pytest.raises(ProtocolError) as info:
        decode_status_packet(data)  # type: ignore[arg-type]
    assert info.value.submission is SubmissionState.NOT_STARTED


# -- Error conditions (TC-ST-03) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "byte", "bit", "code"),
    [
        # V6 (§1.2, V6 column)
        (V6, 1, 0, "no_media"),
        (V6, 1, 1, "end_of_media"),
        (V6, 1, 2, "cutter_jam"),
        (V6, 1, 4, "printer_in_use"),
        (V6, 1, 7, "fan_error"),
        (V6, 2, 2, "communication_error"),
        (V6, 2, 4, "cover_open"),
        (V6, 2, 6, "feed_error"),
        (V6, 2, 7, "system_error"),
        # QL800 (§1.2, QL600/QL800 column)
        (R101, 1, 0, "no_media"),
        (R101, 1, 1, "end_of_media"),
        (R101, 1, 2, "cutter_jam"),
        (R101, 1, 4, "printer_in_use"),
        (R101, 1, 5, "printer_turned_off"),
        (R101, 2, 0, "replace_media"),
        (R101, 2, 1, "expansion_buffer_full"),
        (R101, 2, 2, "communication_error"),
        (R101, 2, 4, "cover_open"),
        (R101, 2, 6, "feed_error"),
        (R101, 2, 7, "system_error"),
        # QL1100 (§1.2, QL1100 column)
        (R100, 1, 0, "no_media"),
        (R100, 1, 2, "cutter_jam"),
        (R100, 1, 5, "printer_turned_off"),
        (R100, 2, 0, "replace_media"),
        (R100, 2, 1, "expansion_buffer_full"),
        (R100, 2, 2, "communication_error"),
        (R100, 2, 4, "cover_open"),
        (R100, 2, 6, "feed_error"),
        (R100, 2, 7, "system_error"),
    ],
)
def test_documented_error_bits(model: BrotherModel, byte: int, bit: int, code: str) -> None:
    field = {"error_1": 1 << bit} if byte == 1 else {"error_2": 1 << bit}
    (condition,) = error_conditions(decoded(status_type=ERROR_OCCURRED, **field), model)
    assert condition.code == code
    assert condition.description.endswith(".")


@pytest.mark.parametrize(
    ("model", "byte", "bit"),
    [
        (V6, 1, 3),
        (V6, 1, 5),
        (V6, 1, 6),
        (V6, 2, 1),
        (V6, 2, 3),
        (V6, 2, 5),
        (R101, 1, 3),
        (R101, 1, 6),  # marked "not used" (high-voltage adapter)
        (R101, 1, 7),  # marked "not used" (fan motor)
        (R101, 2, 3),  # marked "not used" (communication buffer full)
        (R101, 2, 5),  # marked "not used" (cancel key)
        (R100, 1, 1),
        (R100, 1, 3),
        (R100, 1, 4),
        (R100, 1, 6),
        (R100, 1, 7),
        (R100, 2, 3),
        (R100, 2, 5),
    ],
)
def test_undefined_error_bits_are_reported_as_unknown(
    model: BrotherModel, byte: int, bit: int
) -> None:
    """BR-Q15: a set bit the reference does not define is reported, never dropped."""
    field = {"error_1": 1 << bit} if byte == 1 else {"error_2": 1 << bit}
    (condition,) = error_conditions(decoded(status_type=ERROR_OCCURRED, **field), model)
    assert condition.code == f"unknown_error_{byte}_bit_{bit}"
    assert f"error information {byte}, bit {bit}" in condition.description


UNOBSERVED_V6 = [
    model
    for model in list_models()
    if model.family.reference == BRO_QL_V6 and model.identifier != "QL-700"
]


@pytest.mark.parametrize("model", UNOBSERVED_V6, ids=lambda model: model.identifier)
def test_v6_error_2_bit_0_stays_unknown_on_unobserved_models(model: BrotherModel) -> None:
    """BR-C15 stays unresolved for V6 models not observed on hardware (issue #46): the QL-700
    observation is not extrapolated to them."""
    (condition,) = error_conditions(decoded(status_type=ERROR_OCCURRED, error_2=0x01), model)
    assert condition.code == "unknown_error_2_bit_0"
    assert "does not match" in condition.description


def test_ql700_error_2_bit_0_is_a_media_mismatch() -> None:
    """BR-HW03-WRONGMEDIA (issue #46): a 29 mm job with 62 mm media loaded set error 2 bit 0."""
    observed = decode_status_packet(QL700_CAPTURES["media_mismatch"])
    (condition,) = error_conditions(observed, V6)
    assert condition.code == "replace_media"
    assert "does not match" in condition.description


def test_hardware_error_meanings_are_only_the_observed_ones() -> None:
    """Changing this table needs a recorded hardware observation (issue #46)."""
    assert HARDWARE_ERROR_2 == {"QL-700": {0: "replace_media"}}
    assert frozenset({"QL-700"}) == ABSENT_MEDIA_VERIFIED_MODELS


def test_ql700_other_error_2_bits_keep_the_v6_meanings() -> None:
    assert codes(V6, status_type=ERROR_OCCURRED, error_2=0x11) == ["replace_media", "cover_open"]
    assert codes(V6, status_type=ERROR_OCCURRED, error_2=0x02) == ["unknown_error_2_bit_1"]


def test_every_set_bit_is_reported_in_bit_order() -> None:
    assert codes(R101, status_type=ERROR_OCCURRED, error_1=0x85, error_2=0x11) == [
        "no_media",
        "cutter_jam",
        "unknown_error_1_bit_7",
        "replace_media",
        "cover_open",
    ]


def test_error_status_without_bits_is_an_unspecified_error() -> None:
    assert codes(R101, status_type=ERROR_OCCURRED) == ["unspecified_error"]


def test_turned_off_status_is_a_condition_once() -> None:
    assert codes(R101, status_type=TURNED_OFF) == ["printer_turned_off"]
    assert codes(R101, status_type=TURNED_OFF, error_1=0x20) == ["printer_turned_off"]


def test_packets_without_bits_report_no_error() -> None:
    for kind in (REPLY, PRINTING_COMPLETED, PHASE_CHANGE, NOTIFICATION, 0x03, 0x21):
        assert codes(R101, status_type=kind) == []


# -- PrinterStatus (media, state, notices) --------------------------------------------------


@pytest.mark.parametrize(
    ("model", "media_type", "form"),
    [
        (V6, 0x0A, MediaForm.CONTINUOUS),
        (V6, 0x0B, MediaForm.DIE_CUT),
        (R100, 0x0A, MediaForm.CONTINUOUS),
        (R100, 0x0B, MediaForm.DIE_CUT),
        (R101, 0x4A, MediaForm.CONTINUOUS),
        (R101, 0x4B, MediaForm.DIE_CUT),
        # BR-C16: the other family's codes are not guessed (D4-CONF)
        (V6, 0x4A, None),
        (R100, 0x4B, None),
        (R101, 0x0A, None),
        (R101, 0x0B, None),
        (R101, 0x99, None),
    ],
)
def test_media_type_is_decoded_per_family(
    model: BrotherModel, media_type: int, form: MediaForm | None
) -> None:
    status = printer_status(decoded(media_type=media_type, media_width=62, media_length=29), model)
    assert status.media is not None
    assert (status.media.form, status.media.width_mm, status.media.length_mm) == (form, 62, 29)


def test_no_media_reports_no_media_object() -> None:
    assert printer_status(decoded(media_type=0x00, media_width=0), R101).media is None


# -- Absent media (issue #46) ---------------------------------------------------------------

# BR-HW03-NOMEDIA, captured: a QL-700 without a roll replied with media type, width and length 0
# and both error information bytes 0.
QL700_NO_MEDIA = QL700_CAPTURES["no_media"]


def test_captured_ql700_packets_decode_as_observed() -> None:
    """The four captures (issue #46): status type, phase, error bytes and media fields, and the
    undocumented bytes 5 (``30h``) and 14 (``15h``) that the decoder must not check (BR-Q15)."""
    fields = {
        name: (
            item.status_type,
            item.phase,
            item.error_information_1,
            item.error_information_2,
            item.media_type,
            item.media_width_mm,
            item.media_length_mm,
        )
        for name, item in (
            (name, decode_status_packet(raw)) for name, raw in QL700_CAPTURES.items()
        )
    }
    assert fields == {
        "idle": (REPLY, RECEIVING, 0, 0, 0x0A, 62, 0),
        "cover_open": (ERROR_OCCURRED, RECEIVING, 0, 0x10, 0x0A, 62, 0),
        "no_media": (REPLY, RECEIVING, 0, 0, 0x00, 0, 0),
        "media_mismatch": (ERROR_OCCURRED, PRINTING, 0, 0x01, 0x0A, 62, 0),
    }
    assert all(raw[3:5] == b"45" for raw in QL700_CAPTURES.values())  # QL-700 (§1.1)


@pytest.mark.parametrize(
    ("name", "errors", "state", "media"),
    [
        ("idle", [], PrinterState.IDLE, (MediaForm.CONTINUOUS, 62, 0)),
        ("cover_open", ["cover_open"], PrinterState.IDLE, (MediaForm.CONTINUOUS, 62, 0)),
        ("no_media", ["no_media"], PrinterState.IDLE, None),
        ("media_mismatch", ["replace_media"], PrinterState.PRINTING, (MediaForm.CONTINUOUS, 62, 0)),
    ],
)
def test_captured_ql700_packets_as_printer_status(
    name: str,
    errors: list[str],
    state: PrinterState,
    media: tuple[MediaForm, int, int] | None,
) -> None:
    raw = QL700_CAPTURES[name]
    status = printer_status(decode_status_packet(raw), V6)
    assert [condition.code for condition in status.errors] == errors
    assert status.state is state
    reported = status.media
    assert (
        None if reported is None else (reported.form, reported.width_mm, reported.length_mm)
    ) == media
    assert status.raw == raw


def test_ql700_absent_media_signature_is_no_media() -> None:
    status = printer_status(decode_status_packet(QL700_NO_MEDIA), V6)
    assert [condition.code for condition in status.errors] == ["no_media"]
    assert status.media is None
    assert status.state is PrinterState.IDLE
    assert status.raw == QL700_NO_MEDIA


def test_absent_media_with_the_error_bit_is_reported_once() -> None:
    reply = decoded(media_type=0x00, media_width=0, error_1=0x01)
    assert [condition.code for condition in printer_conditions(reply, V6)] == ["no_media"]


def test_absent_media_comes_before_other_errors() -> None:
    reply = decoded(media_type=0x00, media_width=0, error_2=0x10)
    assert [condition.code for condition in printer_conditions(reply, V6)] == [
        "no_media",
        "cover_open",
    ]


@pytest.mark.parametrize(
    "model",
    [model for model in list_models() if model.identifier != "QL-700"],
    ids=lambda model: model.identifier,
)
def test_absent_media_signature_is_not_extrapolated(model: BrotherModel) -> None:
    """Unverified models: the media is reported as absent, but no condition is invented."""
    status = printer_status(decode_status_packet(QL700_NO_MEDIA), model)
    assert status.media is None
    assert status.errors == ()


@pytest.mark.parametrize(
    ("media_type", "width", "length", "absent"),
    [
        (0x00, 0, 0, True),
        (0x00, 62, 0, False),
        (0x00, 0, 29, False),
        (0x0A, 0, 0, False),
        (0x99, 0, 0, False),
    ],
)
def test_absent_media_signature(media_type: int, width: int, length: int, absent: bool) -> None:
    reply = decoded(media_type=media_type, media_width=width, media_length=length)
    assert media_absent(reply) is absent


@pytest.mark.parametrize(
    ("media_type", "width", "length"),
    [(0x00, 62, 0), (0x00, 0, 29), (0x4A, 62, 0), (0x99, 0, 0)],
)
def test_unknown_media_is_not_absent_media(media_type: int, width: int, length: int) -> None:
    """Media the driver cannot identify is reported with ``form=None``, not as absent."""
    status = printer_status(
        decoded(media_type=media_type, media_width=width, media_length=length), V6
    )
    assert status.errors == ()
    assert status.media is not None
    assert (status.media.form, status.media.width_mm, status.media.length_mm) == (
        None,
        width,
        length,
    )


@pytest.mark.parametrize("kind", [PRINTING_COMPLETED, PHASE_CHANGE, NOTIFICATION])
def test_absent_media_signature_is_established_for_replies_only(kind: int) -> None:
    """Job evidence decodes error bits only: a non-error packet without media is not a failure."""
    other = decoded(status_type=kind, media_type=0x00, media_width=0)
    assert printer_conditions(other, V6) == ()
    evidence = evidence_after(V6, 1, packet(status_type=kind, media_type=0x00, media_width=0))
    assert evidence.errors == ()


def test_media_sizes_are_the_printers_own_values() -> None:
    """§1.3: 103 mm media reports 104; values are not mapped to identifiers."""
    status = printer_status(decoded(media_type=0x0A, media_width=104), R100)
    assert status.media is not None
    assert status.media.width_mm == 104


@pytest.mark.parametrize(
    ("phase", "state"),
    [
        (RECEIVING, PrinterState.IDLE),
        (PRINTING, PrinterState.PRINTING),
        (0x07, PrinterState.UNKNOWN),
    ],
)
def test_phase_is_the_printer_state(phase: int, state: PrinterState) -> None:
    assert printer_status(decoded(phase=phase), V6).state is state


@pytest.mark.parametrize(
    ("value", "code"),
    [(0x03, "cooling"), (0x04, "cooling_finished"), (0x07, "unknown_notification_07")],
)
def test_notifications_are_notices_not_errors(value: int, code: str) -> None:
    status = printer_status(decoded(status_type=NOTIFICATION, notification=value), R101)
    assert [notice.code for notice in status.notices] == [code]
    assert not status.has_errors


def test_printer_status_keeps_the_raw_packet_and_errors() -> None:
    raw = packet(status_type=REPLY, error_2=0x10)
    status = printer_status(decode_status_packet(raw), R101)
    assert status.raw == raw
    assert [error.code for error in status.errors] == ["cover_open"]
    assert status.notices == ()


# -- PacketReader: fragmented, combined and malformed data ----------------------------------


def test_fragments_are_assembled() -> None:
    reader = PacketReader()
    raw = packet(status_type=PHASE_CHANGE)
    for byte in raw[:-1]:
        assert reader.feed(bytes([byte])) == []
    assert reader.pending == PACKET_SIZE - 1
    (result,) = reader.feed(raw[-1:])
    assert result.raw == raw
    assert reader.pending == 0


def test_several_packets_and_a_fragment_in_one_read() -> None:
    first, second = packet(status_type=PHASE_CHANGE), packet(status_type=PRINTING_COMPLETED)
    reader = PacketReader()
    packets = reader.feed(first + second + second[:5])
    assert [item.raw for item in packets] == [first, second]
    assert reader.pending == 5


@pytest.mark.parametrize(
    "data", [b"\x00", b"\x80\x00", b"\x80\x20\x00", packet() + b"\x81", b"garbage" + packet()]
)
def test_malformed_streams_are_rejected_without_resynchronising(data: bytes) -> None:
    reader = PacketReader()
    with pytest.raises(ProtocolError) as info:
        reader.feed(data)
    assert info.value.submission is SubmissionState.NOT_STARTED


# -- Page counting --------------------------------------------------------------------------


def encoded(model: str, media: str, labels: int, copies: int, **options: object) -> bytes:
    combination = resolve(model, media)
    area = combination.printable_area
    length = area.length_dots or 200
    prepared = [
        prepare_image(Image.new("1", (area.width_dots, length), 1), combination)
        for _ in range(labels)
    ]
    settings = job_settings(PrintOptions(**options))  # type: ignore[arg-type]
    return encode_prepared_images(prepared, settings, copies=copies)


@pytest.mark.parametrize(
    ("model", "media", "labels", "copies", "compression"),
    [
        ("QL-700", "62", 1, 1, CompressionMode.DISABLED),
        ("QL-700", "62x29", 2, 3, CompressionMode.DISABLED),
        ("QL-820NWB", "62", 1, 4, CompressionMode.REQUIRED),
        ("QL-820NWB", "29x90", 3, 1, CompressionMode.PREFERRED),
        ("QL-800", "62", 2, 2, CompressionMode.PREFERRED),
        ("QL-1100", "102", 1, 2, CompressionMode.REQUIRED),
        ("QL-550", "29", 2, 1, CompressionMode.PREFERRED),
    ],
)
def test_pages_are_counted_from_the_encoded_job(
    model: str, media: str, labels: int, copies: int, compression: CompressionMode
) -> None:
    payload = encoded(model, media, labels, copies, compression=compression)
    assert count_pages(payload) == labels * copies


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x00" * 10,
        b"\x1b\x40",  # no page
        b"\x1b\x40\x0c",  # no last page
        b"\x1b\x40\x1a\x00",  # data after the end
        b"\x1b\x40\x1b\x69\x53\x1a",  # ESC i S is not a job command
        b"\x1b\x40\x1b\x40\x1a",  # ESC @ inside a page
        b"\x1b\x40\x67\x00\x05\x00\x1a",  # truncated raster line swallows the end
        b"\x1b\x40\x77\x01\x01\x00\x1a",  # two-colour lines are not encoded by Prent
    ],
)
def test_data_that_is_not_a_documented_job_has_no_page_count(data: bytes) -> None:
    assert count_pages(data) is None


# -- Job evidence and outcome (TC-ST-02, D4-PRT) --------------------------------------------


def evidence_after(model: BrotherModel, pages: int, *raw: bytes) -> JobEvidence:
    evidence = JobEvidence(model, pages)
    for data in raw:
        evidence.observe(decode_status_packet(data))
    return evidence


def page_sequence() -> list[bytes]:
    """§1.5, §2: printing starts, printing completed, back to waiting to receive."""
    return [
        packet(status_type=PHASE_CHANGE, phase=PRINTING),
        packet(status_type=PRINTING_COMPLETED, phase=PRINTING),
        packet(status_type=PHASE_CHANGE, phase=RECEIVING),
    ]


@pytest.mark.parametrize("pages", [1, 2, 5])
def test_completion_needs_every_page_then_the_receiving_state(pages: int) -> None:
    sequence = page_sequence() * pages
    evidence = evidence_after(R101, pages, *sequence[:-1])
    assert (evidence.complete, evidence.finished) == (False, False)
    evidence.observe(decode_status_packet(sequence[-1]))
    assert evidence.complete
    assert evidence.pages_completed == pages
    assert evidence.errors == ()


def test_receiving_state_alone_is_not_completion() -> None:
    """An idle printer is not evidence of printing."""
    evidence = evidence_after(R101, 1, packet(status_type=PHASE_CHANGE, phase=RECEIVING))
    assert not evidence.finished


def test_error_during_a_multipage_job_ends_the_evidence() -> None:
    evidence = evidence_after(
        V6,
        3,
        *page_sequence(),
        packet(status_type=PHASE_CHANGE, phase=PRINTING),
        packet(status_type=ERROR_OCCURRED, error_1=0x01),
    )
    assert [error.code for error in evidence.errors] == ["no_media"]
    assert evidence.pages_completed == 1
    assert not evidence.complete


def test_an_error_after_completion_is_not_attributed_to_the_job() -> None:
    evidence = evidence_after(R101, 1, *page_sequence())
    late = packet(status_type=ERROR_OCCURRED, error_2=0x10)
    evidence.observe(decode_status_packet(late))
    assert evidence.complete
    assert evidence.errors == ()
    assert [item.raw for item in evidence.unrelated] == [late]


def test_more_completions_than_pages_are_inconsistent() -> None:
    completed = packet(status_type=PRINTING_COMPLETED)
    evidence = evidence_after(R101, 1, completed, completed)
    assert evidence.inconsistent
    assert evidence.finished
    assert not evidence.complete


def test_replies_and_undefined_status_types_are_unrelated() -> None:
    unrelated = [packet(status_type=REPLY), packet(status_type=0x03), packet(status_type=0x21)]
    evidence = evidence_after(R101, 1, *unrelated)
    assert [item.raw for item in evidence.unrelated] == unrelated
    assert not evidence.finished


def test_cooling_notifications_are_recorded() -> None:
    evidence = evidence_after(
        R101,
        1,
        packet(status_type=NOTIFICATION, notification=0x03),
        packet(status_type=NOTIFICATION, notification=0x04),
    )
    assert [notice.code for notice in evidence.notices] == ["cooling", "cooling_finished"]
    assert not evidence.finished


@pytest.mark.parametrize("pages", [0, -1, True, 1.0, None])
def test_evidence_needs_a_positive_page_count(pages: object) -> None:
    with pytest.raises(ValueError, match="pages"):
        JobEvidence(R101, pages)  # type: ignore[arg-type]


def test_a_printer_error_fails_the_job() -> None:
    evidence = evidence_after(
        R101, 2, *page_sequence(), packet(status_type=ERROR_OCCURRED, error_2=0x10)
    )
    result = job_result(evidence)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is COMPLETED
    assert isinstance(result.error, PrinterError)
    assert [condition.code for condition in result.error.conditions] == ["cover_open"]
    assert "1 of 2 pages" in str(result.error)
    assert result.may_have_printed


def test_a_printer_error_during_transmission_fails_an_interrupted_job() -> None:
    """Issue #47: an error read while the job was being sent ends it with INTERRUPTED."""
    evidence = evidence_after(
        V6,
        3,
        *page_sequence(),
        packet(status_type=PHASE_CHANGE, phase=PRINTING),
        packet(status_type=ERROR_OCCURRED, error_2=0x10),
    )
    result = job_result(evidence, submission=SubmissionState.INTERRUPTED)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is SubmissionState.INTERRUPTED
    assert isinstance(result.error, PrinterError)
    assert result.error.submission is SubmissionState.INTERRUPTED
    assert [condition.code for condition in result.error.conditions] == ["cover_open"]
    assert "while the job was being sent" in str(result.error)
    assert "1 of 3 pages" in str(result.error)
    assert result.may_have_printed


@pytest.mark.parametrize(
    ("submission", "with_error"),
    [
        (SubmissionState.INTERRUPTED, False),
        (SubmissionState.NOT_STARTED, False),
        (SubmissionState.NOT_STARTED, True),
    ],
)
def test_a_result_from_evidence_needs_a_sent_or_stopped_job(
    submission: SubmissionState, with_error: bool
) -> None:
    """Only a printer error can stop a transmission; nothing sent is not a status result."""
    raw = [packet(status_type=ERROR_OCCURRED, error_2=0x10)] if with_error else []
    evidence = evidence_after(V6, 1, *raw)
    with pytest.raises(ValueError, match="submission"):
        job_result(evidence, submission=submission)


def test_completion_is_sent_for_an_unverified_model() -> None:
    """D4-PRT, BR-HW06: completion evidence is proof of printing only for a verified model."""
    assert frozenset({"QL-700"}) == COMPLETION_VERIFIED_MODELS
    evidence = evidence_after(R101, 1, *page_sequence())
    assert evidence.complete
    assert job_result(evidence) == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_completion_is_printed_for_a_verified_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulates a future BR-HW06 result for QL-820NWB: only then is completion PRINTED."""
    monkeypatch.setattr(status_module, "COMPLETION_VERIFIED_MODELS", frozenset({"QL-820NWB"}))
    assert completion_support(R101) is Support.SUPPORTED
    assert completion_support(V6) is Support.UNKNOWN
    complete = evidence_after(R101, 2, *(page_sequence() * 2))
    assert job_result(complete) == PrintResult(PrintOutcome.PRINTED, COMPLETED)
    partial = evidence_after(R101, 2, *page_sequence())
    assert job_result(partial) == PrintResult(PrintOutcome.SENT, COMPLETED)
    inconsistent = evidence_after(R101, 1, *([packet(status_type=PRINTING_COMPLETED)] * 2))
    assert job_result(inconsistent) == PrintResult(PrintOutcome.SENT, COMPLETED)


def test_no_evidence_is_sent() -> None:
    assert job_result(JobEvidence(V6, 1)) == PrintResult(PrintOutcome.SENT, COMPLETED)


@pytest.mark.parametrize("model", [model.identifier for model in list_models()])
def test_completion_is_supported_only_for_the_ql700(model: str) -> None:
    """Issue #49: only the QL-700 is qualified; every other model, including the other V6
    models and the QL-800 series, stays UNKNOWN."""
    expected = Support.SUPPORTED if model == "QL-700" else Support.UNKNOWN
    assert completion_support(get_model(model)) is expected


def test_status_type_values_are_the_documented_ones() -> None:
    assert [int(member) for member in StatusType] == [0x00, 0x01, 0x02, 0x04, 0x05, 0x06]
