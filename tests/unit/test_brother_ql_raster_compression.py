"""Brother QL PackBits compression and compressed job framing (issue #33; TC-PJ-04, TC-PJ-05,
TC-PJ-08; D4-CMP, BR-Q08, BR-C27).

Expected bytes are typed by hand from the run rules in docs/reference/brother-ql/raster-protocol.md
§4.1 and the command bytes of §1.2 (``M 02``, ``Z``). Round trips go through the independent
decoder in tests/support/packbits_decoder.py, never through Prent's encoder. Compressed bytes
need not match an official driver's; the decoded line must match exactly. Nothing here touches
hardware (BR-HW11).
"""

from __future__ import annotations

import random
from dataclasses import replace

import pytest
from packbits_decoder import (
    DecodeError,
    count_bytes,
    decode_raster_section,
    packbits_decode,
)

from prent import (
    CompressionMode,
    ConfigurationError,
    InvalidPrintOptionsError,
    Support,
    UnsupportedCapabilityError,
)
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    RasterJobSettings,
    commands,
    encode_raster_job,
    list_models,
    resolve,
)
from prent.drivers.brother_ql_raster.compression import (
    MAX_RUN,
    compress_raster_line,
    packbits_encode,
    packbits_literal,
)

SETTINGS = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
COMPRESSED = replace(SETTINGS, compression=CompressionMode.REQUIRED)
PREFERRED = replace(SETTINGS, compression=CompressionMode.PREFERRED)

SUPPORTED = sorted(
    m.identifier for m in list_models() if m.capabilities.compression is Support.SUPPORTED
)
UNSUPPORTED = sorted(
    m.identifier for m in list_models() if m.capabilities.compression is Support.UNSUPPORTED
)
UNKNOWN = sorted(
    m.identifier for m in list_models() if m.capabilities.compression is Support.UNKNOWN
)


def roundtrip(data: bytes) -> bytes:
    encoded = packbits_encode(data)
    assert packbits_decode(encoded) == data
    assert 0x80 not in count_bytes(encoded)  # BR-Q08
    return encoded


# ---------------------------------------------------------------------------------------------
# The test decoder itself
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("encoded", "decoded"),
    [
        (bytes.fromhex("00 aa"), b"\xaa"),
        (bytes.fromhex("02 01 02 03"), b"\x01\x02\x03"),
        (bytes.fromhex("ff 07"), b"\x07\x07"),
        (bytes.fromhex("81 00"), bytes(128)),
        (bytes.fromhex("fe 11 01 22 33"), b"\x11\x11\x11\x22\x33"),
    ],
)
def test_decoder_follows_the_documented_rules(encoded: bytes, decoded: bytes) -> None:
    assert packbits_decode(encoded) == decoded


@pytest.mark.parametrize("encoded", [b"\x80\x00", b"\x02\x01", b"\xff"])
def test_decoder_rejects_invalid_data(encoded: bytes) -> None:
    with pytest.raises(DecodeError):
        packbits_decode(encoded)


# ---------------------------------------------------------------------------------------------
# Encoder: exact bytes
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(b"", "", id="empty"),
        pytest.param(b"\x00", "00 00", id="single-zero"),
        pytest.param(b"\xff", "00 ff", id="single-ff"),
        pytest.param(b"\x11\x11", "01 11 11", id="pair-stays-literal"),
        pytest.param(b"\x11" * 3, "fe 11", id="three-repeat"),
        pytest.param(b"\x01\x02\x03", "02 01 02 03", id="literal"),
        pytest.param(b"\x55\xaa" * 3, "05 55 aa 55 aa 55 aa", id="alternating"),
        pytest.param(
            b"\x01\x02\x09\x09\x09\x03", "01 01 02 fe 09 00 03", id="literal-repeat-literal"
        ),
        pytest.param(b"\x09\x09\x01\x09\x09", "04 09 09 01 09 09", id="pairs-inside-literal"),
        pytest.param(b"\x00" * 127, "82 00", id="repeat-127"),
        pytest.param(b"\x00" * 128, "81 00", id="repeat-128"),
        pytest.param(b"\x00" * 129, "81 00 00 00", id="repeat-129"),
        pytest.param(b"\x00" * 130, "81 00 01 00 00", id="repeat-130"),
        pytest.param(b"\x00" * 131, "81 00 fe 00", id="repeat-131"),
        pytest.param(b"\x00" * 256, "81 00 81 00", id="repeat-256"),
    ],
)
def test_exact_encoding(data: bytes, expected: str) -> None:
    assert roundtrip(data) == bytes.fromhex(expected)


def test_literal_block_boundaries() -> None:
    distinct = bytes(i % 2 * 0x80 + i // 2 for i in range(256))  # no two neighbours equal
    for size in (127, 128, 129, 255, 256):
        data = distinct[:size]
        encoded = roundtrip(data)
        expected = bytearray()
        for start in range(0, size, MAX_RUN):
            chunk = data[start : start + MAX_RUN]
            expected += bytes([len(chunk) - 1]) + chunk
        assert encoded == bytes(expected), size


def test_runs_of_every_length_roundtrip() -> None:
    for length in range(1, 400):
        roundtrip(b"\x01\x02" + b"\x7f" * length + b"\x03")


def test_never_emits_the_undefined_count_byte() -> None:
    for length in range(1, 600):
        assert 0x80 not in count_bytes(packbits_encode(b"\xaa" * length))


def test_deterministic_randomized_roundtrip() -> None:
    rng = random.Random(0x33)  # noqa: S311 - seeded, deterministic test data
    for _ in range(2000):
        size = rng.randint(1, 400)
        alphabet = rng.choice([b"\x00", b"\x00\xff", bytes(range(4)), bytes(range(256))])
        data = bytearray()
        while len(data) < size:
            data += bytes([rng.choice(alphabet)]) * rng.choice([1, 1, 2, 3, 5, 64, 200])
        sample = bytes(data[:size])
        encoded = roundtrip(sample)
        assert encoded == packbits_encode(sample)  # deterministic
        assert len(encoded) <= len(packbits_literal(sample))


@pytest.mark.parametrize("data", [bytearray(3), memoryview(bytes(3)), "abc", None, [0, 1]])
def test_encoder_rejects_non_bytes(data: object) -> None:
    with pytest.raises(ConfigurationError):
        packbits_encode(data)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        compress_raster_line(data)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------------------------
# Raster lines: both head widths
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("width", [90, 162])
def test_blank_and_black_lines(width: int) -> None:
    for value in (0x00, 0xFF):
        line = bytes([value]) * width
        encoded = compress_raster_line(line)
        assert packbits_decode(encoded) == line
        if width == 90:
            assert encoded == bytes([0xA7, value])  # -(90 - 1)
        else:
            assert encoded == bytes([0x81, value, 0xDF, value])  # 128 + 34


@pytest.mark.parametrize("width", [90, 162])
def test_incompressible_line_falls_back_to_literal(width: int) -> None:
    line = bytes(range(1, width + 1))  # no two neighbours equal
    encoded = compress_raster_line(line)
    assert packbits_decode(encoded) == line
    if width == 90:
        # One literal run of 91 bytes, as the references describe (raster-protocol.md §4.1).
        assert encoded == bytes([89]) + line
    else:
        # A count byte holds at most 128 literal bytes: two runs, 164 bytes (BR-C27).
        assert encoded == bytes([127]) + line[:128] + bytes([33]) + line[128:]


@pytest.mark.parametrize("width", [90, 162])
def test_line_that_would_grow_is_sent_as_literal(width: int) -> None:
    # Single bytes between short repeats, ending in a pair: one byte longer than the line.
    line = (b"\x01\xaa\xaa\xaa" * 41)[:width]
    assert len(packbits_encode(line)) == width + 1
    encoded = compress_raster_line(line)
    assert encoded == packbits_literal(line)
    assert packbits_decode(encoded) == line


@pytest.mark.parametrize("width", [90, 162])
def test_randomized_lines_fit_a_g_command(width: int) -> None:
    rng = random.Random(width)  # noqa: S311 - seeded, deterministic test data
    for _ in range(500):
        density = rng.random()
        line = bytes(
            rng.choice([0x00, 0xFF]) if rng.random() < density else rng.getrandbits(8)
            for _ in range(width)
        )
        encoded = compress_raster_line(line)
        assert packbits_decode(encoded) == line
        assert len(encoded) <= len(packbits_literal(line)) <= 255
        assert commands.raster_graphics(encoded)[2] == len(encoded)


def test_empty_line_is_rejected() -> None:
    with pytest.raises(ConfigurationError):
        compress_raster_line(b"")


# ---------------------------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------------------------


def test_compression_commands() -> None:
    """M 02 selects TIFF; Z is one blank line (raster-protocol.md §1.2)."""
    assert commands.select_tiff_compression() == bytes.fromhex("4d 02")
    assert commands.zero_raster_graphics() == bytes.fromhex("5a")
    assert type(commands.select_tiff_compression()) is bytes
    assert type(commands.zero_raster_graphics()) is bytes


# ---------------------------------------------------------------------------------------------
# Job framing
# ---------------------------------------------------------------------------------------------

QL820_HEAD = b"\x00" * 400 + bytes.fromhex("1b 40 1b 69 61 01 1b 69 21 00")
PRINT_INFO_62_150 = bytes.fromhex("1b 69 7a 86 0a 3e 00 96 00 00 00 00 00")
CUT_EACH = bytes.fromhex("1b 69 4d 40 1b 69 41 01 1b 69 4b 08")
MARGIN_35 = bytes.fromhex("1b 69 64 23 00")


def rows(model: str, length: int | None = None, media: str = "62") -> list[bytes]:
    """A black first row and blank rows after it."""
    combination = resolve(model, media)
    width = combination.printable_area.width_dots
    count = combination.model.capabilities.min_length_dots if length is None else length
    return [b"\x01" * width] + [bytes(width)] * (count - 1)


def test_ql_820nwb_compressed_job_by_hand() -> None:
    """62 mm on R101-720 is 12 / 696 / 12 pins: bytes 00 0F, 86 x FF, F0 00."""
    data = encode_raster_job(resolve("QL-820NWB", "62"), rows("QL-820NWB", 150), COMPRESSED)
    black = bytes.fromhex("67 00 08 01 00 0f ab ff 01 f0 00")
    expected = (
        QL820_HEAD
        + PRINT_INFO_62_150
        + CUT_EACH
        + MARGIN_35
        + bytes.fromhex("4d 02")
        + black
        + b"\x5a" * 149
        + b"\x1a"
    )
    assert data == expected


@pytest.mark.parametrize("model", SUPPORTED)
@pytest.mark.parametrize("mode", [CompressionMode.PREFERRED, CompressionMode.REQUIRED])
def test_supported_models_compress(model: str, mode: CompressionMode) -> None:
    combination = resolve(model, "62")
    line_bytes = combination.model.family.raster_line_bytes
    rng = random.Random(model)  # noqa: S311 - seeded, deterministic test data
    width = combination.printable_area.width_dots
    length = combination.model.capabilities.min_length_dots
    content = [bytes(rng.getrandbits(1) for _ in range(width)) for _ in range(8)]
    content += rows(model, length - 8)
    uncompressed = encode_raster_job(combination, content, SETTINGS)
    compressed = encode_raster_job(combination, content, replace(SETTINGS, compression=mode))
    control = uncompressed[: len(uncompressed) - 1 - length * (3 + line_bytes)]
    assert control.endswith(bytes.fromhex("4d 00"))
    assert compressed.startswith(control[:-2] + bytes.fromhex("4d 02"))
    lines, raw = decode_raster_section(compressed[len(control) :], line_bytes)
    expected = [
        uncompressed[
            len(control) + i * (3 + line_bytes) + 3 : len(control) + (i + 1) * (3 + line_bytes)
        ]
        for i in range(length)
    ]
    assert lines == expected
    assert raw.count(b"\x5a") == length - 9  # every blank row, and only those
    assert (
        encode_raster_job(combination, content, replace(SETTINGS, compression=mode)) == compressed
    )


@pytest.mark.parametrize("model", UNSUPPORTED + UNKNOWN)
def test_preferred_falls_back_to_the_unchanged_uncompressed_job(model: str) -> None:
    combination = resolve(model, "62")
    content = rows(model)
    reference = encode_raster_job(combination, content, SETTINGS)
    assert encode_raster_job(combination, content, PREFERRED) == reference
    assert bytes.fromhex("4d 02") not in reference
    # Without compression, blank lines are full g lines, never Z.
    line_bytes = combination.model.family.raster_line_bytes
    blank = bytes((0x67, 0x00, line_bytes)) + bytes(line_bytes)
    assert reference.endswith(blank * (len(content) - 1) + b"\x1a")


@pytest.mark.parametrize(
    ("model", "support"),
    [(m, Support.UNSUPPORTED) for m in UNSUPPORTED] + [(m, Support.UNKNOWN) for m in UNKNOWN],
)
def test_required_compression_is_rejected_where_not_supported(model: str, support: Support) -> None:
    with pytest.raises(UnsupportedCapabilityError) as caught:
        encode_raster_job(resolve(model, "62"), ["not read"], COMPRESSED)  # type: ignore[list-item]
    assert caught.value.capability == "compression"
    assert caught.value.support is support


def test_support_partitions_the_catalogue() -> None:
    assert SUPPORTED == [
        "QL-1050", "QL-1060N", "QL-1100", "QL-1110NWB", "QL-580N", "QL-810W", "QL-820NWB",
    ]  # fmt: skip
    assert UNSUPPORTED == ["QL-550", "QL-700", "QL-800"]
    assert UNKNOWN == ["QL-570", "QL-650TD"]


@pytest.mark.parametrize("model", [m.identifier for m in list_models()])
def test_default_is_disabled_and_unchanged(model: str) -> None:
    assert SETTINGS.compression is CompressionMode.DISABLED
    combination = resolve(model, "62")
    disabled = replace(SETTINGS, compression=CompressionMode.DISABLED)
    content = rows(model)
    assert encode_raster_job(combination, content, SETTINGS) == encode_raster_job(
        combination, content, disabled
    )


@pytest.mark.parametrize("value", ["required", 2, True, None])
def test_compression_setting_is_type_checked(value: object) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True, compression=value)  # type: ignore[arg-type]
