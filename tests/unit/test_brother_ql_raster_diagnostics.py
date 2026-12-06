"""Brother QL orientation diagnostics for BR-HW01 (issue #23; D4-ORI).

The patterns are Prent's own design (docs/hardware-verification.md). The expected bytes are
worked out by hand from the documented 62 mm pin layout (12 / 696 / 12: whole data bytes 2 to
87 lie in the print area) and the 29 mm layout (408 / 306 / 6). They are arithmetic under
named hypotheses: these tests show that each payload carries the intended marks, not how the
printer prints them. Nothing is sent to a printer; the only transmission uses the mock
transport.
"""

from __future__ import annotations

import hashlib

import pytest
from PIL import Image

from prent import ConfigurationError, SubmissionState, UnsupportedCapabilityError
from prent.core.exceptions import UnsupportedMediaError
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    NO_CUT,
    ORIENTATION_HYPOTHESES,
    RasterJobSettings,
    encode_prepared_image,
    encode_raster_job,
    orientation_hypothesis,
    prepare_image,
    resolve,
)
from prent.drivers.brother_ql_raster.diagnostics import (
    ALIGNMENT_PATTERN,
    ORIENTATION_PATTERN,
    alignment_pattern,
    diagnostic_payload,
    orientation_pattern,
)
from prent.drivers.brother_ql_raster.raster import pack_raster_line, position_mask
from prent.transports import Transmission, TransportTimeouts, parse_connection
from prent.transports.mock import MockTransport, MockTransportFactory

LFM = orientation_hypothesis("H-LFM")
MODELS = ("QL-700", "QL-820NWB")
CONTINUOUS = ("12", "29", "38", "50", "54", "62")
HATCH = (0xF0, 0x78, 0x3C, 0x1E, 0x0F, 0x87, 0xC3, 0xE1)  # F0h rotated right by 0..7


def lines(model: str, media: str, name: str, pattern: str = ORIENTATION_PATTERN) -> list[bytes]:
    combination = resolve(model, media)
    orientation = orientation_hypothesis(name)
    make = orientation_pattern if pattern == ORIENTATION_PATTERN else alignment_pattern
    generated = make(combination, orientation)
    return [
        pack_raster_line(
            row,
            layout=combination.geometry.pins,
            family=combination.model.family,
            orientation=orientation,
        )
        for row in generated.rows
    ]


def expected_whole_bytes(row: int) -> bytes:
    """Data bytes 2..87 of 62 mm ORI row *row*, by hand (the same under every hypothesis)."""
    middle = bytearray(86)  # index 0 is data byte 2
    if 150 <= row < 190:  # one block at the first-byte end, two at the last-byte end
        for byte in (2, 3, 4, 87, 86, 85, 83, 82, 81):
            middle[byte - 2] = 0xFF
    elif 210 <= row < 240:  # ruler: bytes 2, 4, ..., 86
        for byte in range(2, 88, 2):
            middle[byte - 2] = 0xFF
    elif 240 <= row < 260:
        middle[:] = b"\x80" * 86
    elif 260 <= row < 280:
        middle[:] = b"\x01" * 86
    elif 300 <= row < 380:
        middle[:] = bytes([HATCH[(row - 300) % 8]]) * 86
    return bytes(middle)


@pytest.mark.parametrize("model", MODELS)
def test_orientation_pattern_geometry(model: str) -> None:
    pattern = orientation_pattern(resolve(model, "62"), LFM)
    assert pattern.identifier == ORIENTATION_PATTERN == "BR-HW01-ORI-1"
    assert (pattern.width_dots, pattern.length_dots) == (696, 400)
    assert all(set(row) <= {0, 1} for row in pattern.rows)


@pytest.mark.parametrize("name", [item.name for item in ORIENTATION_HYPOTHESES])
def test_byte_features_are_the_same_under_every_hypothesis(name: str) -> None:
    """Markers, ruler, combs and hatch are data byte values; on 62 mm (equal margins) only the
    frame and the F depend on the hypothesis."""
    packed = lines("QL-820NWB", "62", name)
    for row in range(150, 380):
        assert packed[row][2:88] == expected_whole_bytes(row), row
        # Bytes 1 and 88 carry only the 3-dot frame at positions 12-14 and 705-707.
        msb = name.endswith("M")
        assert packed[row][1] == (0x0E if msb else 0x70)
        assert packed[row][88] == (0x70 if msb else 0x0E)
        assert packed[row][0] == packed[row][89] == 0


def test_frame_rows_cover_the_whole_print_area() -> None:
    packed = lines("QL-700", "62", "H-LFM")
    full = bytes([0x00, 0x0F]) + b"\xff" * 86 + bytes([0xF0, 0x00])
    assert packed[0] == packed[2] == packed[397] == packed[399] == full


def test_letter_f_is_mirrored_by_the_column_hypothesis() -> None:
    """Top bar of the F (rows 12-35, logical columns 12-107): positions 24-119 (bytes 3-14)
    with column 0 at the first-byte end, positions 600-695 (bytes 75-86) at the last-byte
    end."""
    first = lines("QL-700", "62", "H-LFM")[20]
    last = lines("QL-700", "62", "H-LLM")[20]
    assert first[3:15] == b"\xff" * 12
    assert not any(first[15:88])
    assert last[75:87] == b"\xff" * 12
    assert not any(last[2:75])
    # The stem (columns 12-35) continues below the top bar; the middle bar is shorter (12-83).
    stem = lines("QL-700", "62", "H-LFM")[100]
    assert stem[3:6] == b"\xff" * 3
    assert not any(stem[6:88])
    middle = lines("QL-700", "62", "H-LFM")[70]
    assert middle[3:12] == b"\xff" * 9
    assert not any(middle[12:88])


def test_hatch_leans_towards_the_last_byte_end_when_read_msb_first() -> None:
    """Under MSB-first reading the set positions move one step towards the last byte per row;
    read LSB-first, the same bytes move towards the first byte."""
    packed = lines("QL-820NWB", "62", "H-LFM")

    def positions(data: bytes, name: str) -> set[int]:
        orientation = orientation_hypothesis(name)
        result = set()
        for position in range(16, 704):  # whole bytes 2..87
            index, mask = position_mask(position, orientation)
            if data[index] & mask:
                result.add(position)
        return result

    for row in range(300, 379):
        msb_now, msb_next = positions(packed[row], "H-LFM"), positions(packed[row + 1], "H-LFM")
        assert {p + 1 for p in msb_now if p + 1 < 704} <= msb_next | {16}
        lsb_now, lsb_next = positions(packed[row], "H-LFL"), positions(packed[row + 1], "H-LFL")
        assert {p - 1 for p in lsb_now if p - 1 >= 16} <= lsb_next | {703}


@pytest.mark.parametrize("media", ["12", "29", "38", "50", "54"])
def test_orientation_pattern_needs_equal_margins(media: str) -> None:
    with pytest.raises(UnsupportedMediaError, match="equal left and right pin margins"):
        orientation_pattern(resolve("QL-700", media), LFM)


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("media", CONTINUOUS)
def test_alignment_pattern_on_every_continuous_media(model: str, media: str) -> None:
    combination = resolve(model, media)
    pattern = alignment_pattern(combination, LFM)
    width = combination.printable_area.width_dots
    assert pattern.identifier == ALIGNMENT_PATTERN == "BR-HW01-ALN-1"
    assert (pattern.width_dots, pattern.length_dots) == (width, 200)
    assert pattern.rows[0] == pattern.rows[199] == b"\x01" * width  # frame
    assert pattern.rows[100][:3] == pattern.rows[100][-3:] == b"\x01\x01\x01"
    assert pattern.rows[20][12:36] == b"\x01" * 24  # the F's top bar
    assert pattern.rows[150][3:-3] == bytes(width - 6)  # below the F: empty


@pytest.mark.parametrize("model", MODELS)
def test_wrong_margin_hypothesis_moves_29_mm_off_its_pins(model: str) -> None:
    """On 29 mm the two margin hypotheses use disjoint pins (408-713 and 6-311): printed under
    the wrong one, the label is blank, which is what the alignment test observes."""

    def used(name: str) -> set[int]:
        orientation = orientation_hypothesis(name)
        result = set()
        for data in lines(model, "29", name, ALIGNMENT_PATTERN):
            for position in range(720):
                index, mask = position_mask(position, orientation)
                if data[index] & mask:
                    result.add(position)
        return result

    left, right = used("H-LFM"), used("H-RFM")
    assert left == set(range(408, 714))
    assert right == set(range(6, 312))
    assert not left & right


def test_diagnostic_payload_is_explicitly_identified() -> None:
    payload = diagnostic_payload(
        "QL-820NWB", "62", ORIENTATION_PATTERN, orientation=LFM, cutter=CUT_EACH_LABEL,
        printer_recovery=True,
    )  # fmt: skip
    assert payload.identifier == (
        "BR-HW01-ORI-1/QL-820NWB/62/H-LFM/recovery-on/cut-auto1-end/margin-35"
    )
    assert payload.sha256 == hashlib.sha256(payload.data).hexdigest()
    assert type(payload.data) is bytes
    assert len(payload.data) == 410 + 13 + 12 + 5 + 2 + 400 * 93 + 1
    assert payload.data == encode_raster_job(
        resolve("QL-820NWB", "62"), payload.pattern.rows, payload.settings
    )
    other = diagnostic_payload(
        "QL-700", "29", ALIGNMENT_PATTERN, orientation=orientation_hypothesis("H-RFL"),
        cutter=NO_CUT, printer_recovery=False, margin_dots=100,
    )  # fmt: skip
    assert other.identifier == (
        "BR-HW01-ALN-1/QL-700/29/H-RFL/recovery-off/cut-noauto-noend/margin-100"
    )


def test_diagnostic_payloads_are_deterministic() -> None:
    def make() -> bytes:
        return diagnostic_payload(
            "QL-700", "62", ORIENTATION_PATTERN, orientation=LFM, cutter=CUT_EACH_LABEL,
            printer_recovery=True,
        ).data  # fmt: skip

    assert make() == make()


def test_diagnostics_use_the_production_encoder() -> None:
    """The pattern drawn as an image and prepared like any label encodes to the same bytes."""
    payload = diagnostic_payload(
        "QL-700", "62", ORIENTATION_PATTERN, orientation=LFM, cutter=CUT_EACH_LABEL,
        printer_recovery=True,
    )  # fmt: skip
    pattern = payload.pattern
    levels = b"".join(
        row.translate(bytes.maketrans(b"\x00\x01", b"\xff\x00")) for row in pattern.rows
    )
    image = Image.frombytes("L", (pattern.width_dots, pattern.length_dots), levels)
    prepared = prepare_image(image, resolve("QL-700", "62"))
    assert encode_prepared_image(prepared, payload.settings) == payload.data


def test_unknown_pattern_and_unencodable_combinations_are_rejected() -> None:
    with pytest.raises(ConfigurationError, match="BR-HW01-ORI-1"):
        diagnostic_payload(
            "QL-700", "62", "ORI", orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=True
        )
    with pytest.raises(UnsupportedMediaError):  # die-cut: no diagnostic pattern
        diagnostic_payload(
            "QL-700", "62x29", ALIGNMENT_PATTERN, orientation=LFM, cutter=CUT_EACH_LABEL,
            printer_recovery=True,
        )  # fmt: skip
    with pytest.raises(UnsupportedMediaError):
        diagnostic_payload(
            "QL-820NWB", "29", ORIENTATION_PATTERN, orientation=LFM, cutter=CUT_EACH_LABEL,
            printer_recovery=True,
        )  # fmt: skip
    with pytest.raises(ConfigurationError):
        diagnostic_payload(
            "QL-700", "62", ORIENTATION_PATTERN, orientation=None,  # type: ignore[arg-type]
            cutter=CUT_EACH_LABEL, printer_recovery=True,
        )  # fmt: skip


def test_ql_700_die_cut_stays_unencodable() -> None:
    """Even with rows of the right size, BR-C07 blocks QL-700 die-cut encoding."""
    settings = RasterJobSettings(orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=True)
    with pytest.raises(UnsupportedCapabilityError, match="BR-C07"):
        encode_raster_job(resolve("QL-700", "62x29"), [bytes(696)] * 271, settings)


def test_documented_send_once_procedure_with_the_mock_transport() -> None:
    """The procedure in docs/hardware-verification.md, with a mock instead of a printer: one
    transport, one Transmission, the payload written once and nothing else."""
    payload = diagnostic_payload(
        "QL-820NWB", "62", ORIENTATION_PATTERN, orientation=LFM, cutter=CUT_EACH_LABEL,
        printer_recovery=True,
    )  # fmt: skip
    mock = MockTransport()
    factory = MockTransportFactory(mock)
    transport = factory(parse_connection("tcp://192.0.2.1:9100"), TransportTimeouts())
    transmission = Transmission(transport, payload.data)
    with transport:
        transmission.send()
    assert transmission.state is SubmissionState.COMPLETED
    assert mock.written == payload.data
    assert mock.calls.count("open") == 1
