"""Brother QL full-head raster lines under explicit orientation hypotheses (issue #23;
TC-PJ-05, TC-IM-13 in part; BR-HW01, D4-ORI).

Every expected byte below is arithmetic **under a named hypothesis**, worked out by hand from
the documented pin tables (models-and-media.md §6.2: `62` = 12 / 696 / 12, `29` = 408 / 306 / 6,
`12` = 585 / 106 / 29 on the 720-pin head) and the documented facts that a line is 90 bytes and
that 1 prints (raster-protocol.md §3). None of these expectations is verified Brother physical
orientation: which hypothesis holds is BR-HW01.
"""

from __future__ import annotations

import pytest
from PIL import Image

from prent import ConfigurationError, ImageValidationError, Threshold
from prent.drivers.brother_ql_raster import (
    ORIENTATION_HYPOTHESES,
    BitOrder,
    LineEnd,
    MarginSide,
    PinLayout,
    RasterOrientation,
    orientation_hypothesis,
    prepare_image,
    resolve,
)
from prent.drivers.brother_ql_raster.raster import (
    line_position,
    logical_column,
    pack_raster_line,
    position_mask,
    raster_rows,
)

LINE_BYTES = 90
HYPOTHESES = [item.name for item in ORIENTATION_HYPOTHESES]
CONTINUOUS = ("12", "29", "38", "50", "54", "62")


def pack(media: str, row: bytes, name: str, model: str = "QL-700") -> bytes:
    combination = resolve(model, media)
    return pack_raster_line(
        row,
        layout=combination.geometry.pins,
        family=combination.model.family,
        orientation=orientation_hypothesis(name),
    )


def single(width: int, column: int) -> bytes:
    row = bytearray(width)
    row[column] = 1
    return bytes(row)


def set_positions(data: bytes, name: str) -> list[int]:
    """Line positions (from the first byte) whose bit is set, read under hypothesis *name*."""
    orientation = orientation_hypothesis(name)
    return [
        position
        for position in range(8 * len(data))
        if data[position_mask(position, orientation)[0]] & position_mask(position, orientation)[1]
    ]


def test_eight_named_hypotheses() -> None:
    assert sorted(HYPOTHESES) == sorted(f"H-{m}{c}{b}" for m in "LR" for c in "FL" for b in "ML")
    assert len(set(ORIENTATION_HYPOTHESES)) == 8
    lfm = orientation_hypothesis("H-LFM")
    assert lfm == RasterOrientation(
        first_byte_margin=MarginSide.LEFT,
        column_zero=LineEnd.FIRST_BYTE,
        bit_order=BitOrder.MSB_FIRST,
    )
    assert "left margin at the first data byte" in lfm.description


def test_unknown_hypothesis_and_invalid_fields_are_rejected() -> None:
    with pytest.raises(ConfigurationError, match="H-LFM"):
        orientation_hypothesis("msb")
    with pytest.raises(ConfigurationError):
        RasterOrientation(
            first_byte_margin="left",  # type: ignore[arg-type]
            column_zero=LineEnd.FIRST_BYTE,
            bit_order=BitOrder.MSB_FIRST,
        )


def test_no_default_orientation_exists() -> None:
    """The orientation is a required argument everywhere (D4-ORI)."""
    combination = resolve("QL-700", "62")
    with pytest.raises(ConfigurationError, match="BR-HW01"):
        pack_raster_line(
            bytes(696),
            layout=combination.geometry.pins,
            family=combination.model.family,
            orientation=None,  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        pack_raster_line(  # type: ignore[call-arg]
            bytes(696), layout=combination.geometry.pins, family=combination.model.family
        )


@pytest.mark.parametrize("model", ["QL-700", "QL-820NWB"])
@pytest.mark.parametrize("media", CONTINUOUS)
@pytest.mark.parametrize("name", HYPOTHESES)
def test_every_line_is_90_bytes_with_blank_margins(model: str, media: str, name: str) -> None:
    combination = resolve(model, media)
    width = combination.printable_area.width_dots
    data = pack(media, b"\x01" * width, name, model)
    assert type(data) is bytes
    assert len(data) == LINE_BYTES
    positions = set_positions(data, name)
    pins = combination.geometry.pins
    start = pins.left_margin_pins if name[2] == "L" else pins.right_margin_pins
    # Exactly the print area is set; every margin pin is 0.
    assert positions == list(range(start, start + width))
    assert pack(media, bytes(width), name, model) == bytes(LINE_BYTES)


# Column 0 alone, by hand. 62 mm: print area 12..707. 29 mm: 408..713 (left margin first) or
# 6..311 (right margin first).
@pytest.mark.parametrize(
    ("media", "name", "index", "mask"),
    [
        ("62", "H-LFM", 1, 0x08),  # position 12: byte 1, 5th position
        ("62", "H-LFL", 1, 0x10),
        ("62", "H-LLM", 88, 0x10),  # position 707: byte 88, 4th position
        ("62", "H-LLL", 88, 0x08),
        ("62", "H-RFM", 1, 0x08),  # equal margins: same pins as H-LFM
        ("62", "H-RLL", 88, 0x08),
        ("29", "H-LFM", 51, 0x80),  # position 408: byte 51, 1st position
        ("29", "H-LFL", 51, 0x01),
        ("29", "H-LLM", 89, 0x40),  # position 713: byte 89, 2nd position
        ("29", "H-RFM", 0, 0x02),  # position 6: byte 0, 7th position
        ("29", "H-RLM", 38, 0x01),  # position 311: byte 38, 8th position
        ("29", "H-RLL", 38, 0x80),
        ("12", "H-LFM", 73, 0x40),  # position 585: byte 73, 2nd position
        ("12", "H-RFM", 3, 0x04),  # position 29: byte 3, 6th position
    ],
)
def test_column_zero_lands_where_the_hypothesis_says(
    media: str, name: str, index: int, mask: int
) -> None:
    width = resolve("QL-700", media).printable_area.width_dots
    expected = bytearray(LINE_BYTES)
    expected[index] = mask
    assert pack(media, single(width, 0), name) == bytes(expected)


def test_full_62_mm_row_by_hand() -> None:
    """Pins 12..707 black: byte 1 holds pins 12-15, bytes 2..87 are whole, byte 88 holds
    704-707."""
    msb = bytes([0x00, 0x0F]) + b"\xff" * 86 + bytes([0xF0, 0x00])
    lsb = bytes([0x00, 0xF0]) + b"\xff" * 86 + bytes([0x0F, 0x00])
    for name in ("H-LFM", "H-LLM", "H-RFM", "H-RLM"):
        assert pack("62", b"\x01" * 696, name) == msb
    for name in ("H-LFL", "H-LLL", "H-RFL", "H-RLL"):
        assert pack("62", b"\x01" * 696, name) == lsb


def test_full_29_mm_row_by_hand() -> None:
    """Left margin first: pins 408..713 (bytes 51..88 whole, byte 89 pins 712-713). Right
    margin first: pins 6..311 (byte 0 pins 6-7, bytes 1..38 whole)."""
    left = bytes(51) + b"\xff" * 38 + bytes([0xC0])
    right = bytes([0x03]) + b"\xff" * 38 + bytes(51)
    assert pack("29", b"\x01" * 306, "H-LFM") == left
    assert pack("29", b"\x01" * 306, "H-RFM") == right
    assert pack("29", b"\x01" * 306, "H-LFL") == bytes(51) + b"\xff" * 38 + bytes([0x03])


def test_bit_order_reverses_each_byte_and_column_end_mirrors_the_print_area() -> None:
    row = bytes((x * 7 + x // 3) % 2 for x in range(696))
    msb = pack("62", row, "H-LFM")
    lsb = pack("62", row, "H-LFL")
    assert lsb == bytes(int(f"{value:08b}"[::-1], 2) for value in msb)
    mirrored = pack("62", row[::-1], "H-LLM")
    assert mirrored == msb


def test_positions_and_columns_are_inverse() -> None:
    for media in ("62", "29"):
        pins = resolve("QL-700", media).geometry.pins
        for orientation in ORIENTATION_HYPOTHESES:
            for column in (0, 1, pins.print_pins // 2, pins.print_pins - 1):
                position = line_position(column, pins, orientation)
                assert logical_column(position, pins, orientation) == column
            # Both margins of 62 and 29 are at least 6 pins wide: position 0 is a margin pin.
            assert logical_column(0, pins, orientation) is None
        with pytest.raises(ConfigurationError):
            line_position(pins.print_pins, pins, ORIENTATION_HYPOTHESES[0])
        with pytest.raises(ConfigurationError):
            logical_column(720, pins, ORIENTATION_HYPOTHESES[0])


@pytest.mark.parametrize(
    "row",
    [bytes(695), bytes(697), b"\x02" + bytes(695), bytearray(696), b"\xff" * 696, "0" * 696],
)
def test_invalid_rows_are_rejected(row: object) -> None:
    with pytest.raises(ImageValidationError):
        pack("62", row, "H-LFM")  # type: ignore[arg-type]


def test_inconsistent_layout_is_rejected() -> None:
    combination = resolve("QL-700", "62")
    with pytest.raises(ConfigurationError):
        pack_raster_line(
            bytes(696),
            layout=PinLayout(10, 696, 12),
            family=combination.model.family,
            orientation=ORIENTATION_HYPOTHESES[0],
        )


def test_packing_is_deterministic() -> None:
    row = bytes((x % 3 == 0) for x in range(306))
    assert {pack("29", row, name) for name in ("H-RFM",) * 5} == {pack("29", row, "H-RFM")}


def test_raster_rows_read_the_prepared_image_without_changing_it() -> None:
    """Black is 1 and white is 0; no thresholding or padding is applied again."""
    image = Image.new("L", (696, 150), 255)
    image.putpixel((0, 0), 0)
    image.putpixel((695, 149), 0)
    image.putpixel((10, 5), 179)  # black at the Tusj threshold (179 < 180)
    prepared = prepare_image(
        image, resolve("QL-820NWB", "62"), threshold=Threshold.from_luminance(180)
    )
    before = prepared.to_image().tobytes()
    rows = raster_rows(prepared)
    assert prepared.to_image().tobytes() == before
    assert len(rows) == 150
    assert all(type(row) is bytes and len(row) == 696 for row in rows)
    assert rows[0][0] == 1
    assert rows[149][695] == 1
    assert rows[5][10] == 1
    assert sum(sum(row) for row in rows) == 3


def test_raster_rows_follow_the_prepared_padding() -> None:
    """A 10-row image centred to 150 rows: content starts at row 70 (TC-IM-05)."""
    image = Image.new("1", (306, 10), 0)  # all black
    prepared = prepare_image(image, resolve("QL-700", "29"))
    rows = raster_rows(prepared)
    black = [index for index, row in enumerate(rows) if any(row)]
    assert black == list(range(70, 80))
