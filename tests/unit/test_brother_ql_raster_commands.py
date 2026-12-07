"""Brother QL raster command primitives (issue #23; TC-PJ-05).

Expected bytes are typed from docs/reference/brother-ql/raster-protocol.md §1.2, §2, §3.1 and §6,
independently of the implementation. They are the documented command values [M] with Prent's
arithmetic for little-endian fields [D]; none is a captured or hardware-verified sequence.
"""

from __future__ import annotations

import pytest

from prent import ConfigurationError
from prent.drivers.brother_ql_raster import commands
from prent.drivers.brother_ql_raster.commands import MediaTypeCode


def test_invalidate_is_that_many_zero_bytes() -> None:
    assert commands.invalidate(0) == b""
    assert commands.invalidate(200) == b"\x00" * 200
    assert commands.invalidate(400) == b"\x00" * 400


@pytest.mark.parametrize("count", [-1, 1.0, True, "200", None])
def test_invalidate_rejects_invalid_counts(count: object) -> None:
    with pytest.raises(ConfigurationError):
        commands.invalidate(count)  # type: ignore[arg-type]


def test_fixed_commands() -> None:
    assert commands.initialize() == bytes.fromhex("1b 40")
    assert commands.switch_to_raster_mode() == bytes.fromhex("1b 69 61 01")
    assert commands.print_page() == bytes.fromhex("0c")
    assert commands.print_with_feeding() == bytes.fromhex("1a")


def test_automatic_status_notification() -> None:
    assert commands.automatic_status_notification(enabled=True) == bytes.fromhex("1b 69 21 00")
    assert commands.automatic_status_notification(enabled=False) == bytes.fromhex("1b 69 21 01")


def test_print_information_layout() -> None:
    """n1 flags, n2 type, n3 width, n4 length, n5-n8 little-endian count, n9 page, n10 0."""
    data = commands.print_information(
        media_type=MediaTypeCode.CONTINUOUS,
        width_mm=62,
        length_mm=0,
        raster_lines=400,  # 0x0190
        first_page=True,
        flags=0x86,
    )
    assert data == bytes.fromhex("1b 69 7a 86 0a 3e 00 90 01 00 00 00 00")
    later = commands.print_information(
        media_type=MediaTypeCode.DIE_CUT,
        width_mm=62,
        length_mm=29,
        raster_lines=0x01020304,
        first_page=False,
        flags=0x0E,
    )
    assert later == bytes.fromhex("1b 69 7a 0e 0b 3e 1d 04 03 02 01 01 00")


def test_print_information_constants() -> None:
    assert int(MediaTypeCode.CONTINUOUS) == 0x0A
    assert int(MediaTypeCode.DIE_CUT) == 0x0B
    assert commands.PRINT_INFORMATION_MEDIA_TYPE == 0x02
    assert commands.PRINT_INFORMATION_MEDIA_WIDTH == 0x04
    assert commands.PRINT_INFORMATION_MEDIA_LENGTH == 0x08
    assert commands.PRINT_INFORMATION_PRINTER_RECOVERY == 0x80
    assert commands.PRINT_INFORMATION_QUALITY_PRIORITY == 0x40


def test_print_information_quality_priority_is_bit_6() -> None:
    """n1 bit 6 (40h) is print-quality priority (raster-protocol.md §2, issue #39). It is only a
    flag: every other byte is the same as with speed priority."""
    arguments: dict[str, object] = {
        "media_type": MediaTypeCode.CONTINUOUS,
        "width_mm": 62,
        "length_mm": 0,
        "raster_lines": 400,
        "first_page": True,
    }
    speed = commands.print_information(**arguments, flags=0x86)  # type: ignore[arg-type]
    quality = commands.print_information(**arguments, flags=0xC6)  # type: ignore[arg-type]
    assert quality == bytes.fromhex("1b 69 7a c6 0a 3e 00 90 01 00 00 00 00")
    assert quality[:3] + quality[4:] == speed[:3] + speed[4:]
    die_cut = commands.print_information(
        media_type=MediaTypeCode.DIE_CUT,
        width_mm=62,
        length_mm=29,
        raster_lines=271,
        first_page=False,
        flags=0x4E,
    )
    assert die_cut == bytes.fromhex("1b 69 7a 4e 0b 3e 1d 0f 01 00 00 01 00")


@pytest.mark.parametrize(
    "changes",
    [
        {"media_type": 0x0A},
        {"width_mm": 256},
        {"width_mm": -1},
        {"length_mm": 256},
        {"raster_lines": 0},
        {"raster_lines": 2**32},
        {"first_page": 1},
        {"flags": 0x01},
        {"flags": 0x10},
        {"flags": 0x20},
        {"flags": 0x100},
    ],
)
def test_print_information_rejects_invalid_values(changes: dict[str, object]) -> None:
    arguments: dict[str, object] = {
        "media_type": MediaTypeCode.CONTINUOUS,
        "width_mm": 62,
        "length_mm": 0,
        "raster_lines": 150,
        "first_page": True,
        "flags": 0x06,
    }
    arguments.update(changes)
    with pytest.raises(ConfigurationError):
        commands.print_information(**arguments)  # type: ignore[arg-type]


def test_cutter_commands() -> None:
    assert commands.various_mode(auto_cut=True) == bytes.fromhex("1b 69 4d 40")
    assert commands.various_mode(auto_cut=False) == bytes.fromhex("1b 69 4d 00")
    assert commands.cut_every(1) == bytes.fromhex("1b 69 41 01")
    assert commands.cut_every(255) == bytes.fromhex("1b 69 41 ff")
    assert commands.expanded_mode(cut_at_end=True) == bytes.fromhex("1b 69 4b 08")
    assert commands.expanded_mode(cut_at_end=False) == bytes.fromhex("1b 69 4b 00")


@pytest.mark.parametrize("labels", [0, 256, -1, True])
def test_cut_every_range(labels: object) -> None:
    with pytest.raises(ConfigurationError):
        commands.cut_every(labels)  # type: ignore[arg-type]


def test_margin_is_little_endian_dots() -> None:
    assert commands.margin(35) == bytes.fromhex("1b 69 64 23 00")
    assert commands.margin(1500) == bytes.fromhex("1b 69 64 dc 05")
    assert commands.margin(0) == bytes.fromhex("1b 69 64 00 00")
    with pytest.raises(ConfigurationError):
        commands.margin(0x10000)


def test_select_no_compression() -> None:
    """M 00 (QL800 p.33): value 0 is no compression."""
    assert commands.select_no_compression() == bytes.fromhex("4d 00")


def test_raster_graphics_prefixes_the_length() -> None:
    data = bytes(range(90))
    assert commands.raster_graphics(data) == bytes.fromhex("67 00 5a") + data
    assert commands.raster_graphics(b"\xff") == bytes.fromhex("67 00 01 ff")


@pytest.mark.parametrize("data", [b"", bytes(256), bytearray(90), memoryview(bytes(90)), "x"])
def test_raster_graphics_rejects_invalid_data(data: object) -> None:
    with pytest.raises(ConfigurationError):
        commands.raster_graphics(data)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "call",
    [
        lambda: commands.automatic_status_notification(enabled=1),  # type: ignore[arg-type]
        lambda: commands.various_mode(auto_cut=None),  # type: ignore[arg-type]
        lambda: commands.expanded_mode(cut_at_end="yes"),  # type: ignore[arg-type]
    ],
)
def test_flags_must_be_bools(call: object) -> None:
    with pytest.raises(ConfigurationError):
        call()  # type: ignore[operator]


def test_commands_return_immutable_bytes() -> None:
    assert type(commands.initialize()) is bytes
    assert type(commands.raster_graphics(bytes(90))) is bytes
    assert type(commands.margin(35)) is bytes
    assert type(commands.select_no_compression()) is bytes
