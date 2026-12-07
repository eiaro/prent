"""Brother QL die-cut and round label jobs (issue #35; D4-FEED, D27-NOPAD, D27-NOFEED,
D29-OEM, D35-FEED, D35-LEN).

Expected bytes are typed from docs/reference/brother-ql/raster-protocol.md §2 and §9 and
models-and-media.md §6.3 and §6.4: ``ESC i z`` with media type ``0Bh``, width and length in
millimetres and the type, width and length validity flags (V6's 29 x 90 mm example: ``0E``);
``ESC i d 00 00``; one raster line per dot of the label's printable length. The expected
values are typed here, never computed by the code under test. The ``ESC i d`` 0 of the four
BR-C07 models and the nominal ``102x152`` and ``60x86`` lengths are the official drivers' values
[B] reported by the maintainer (D35-FEED, D35-LEN). Nothing touches hardware.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from packbits_decoder import decode_raster_section
from PIL import Image

from prent import (
    CompressionMode,
    ImageValidationError,
    InvalidPrintOptionsError,
    Support,
    UnsupportedCapabilityError,
)
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    NO_CUT,
    RasterJobSettings,
    Unresolved,
    encode_prepared_image,
    encode_raster_job,
    get_model,
    list_media,
    list_models,
    media_support,
    prepare_image,
    resolve,
)

SETTINGS = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
CUT_EACH = bytes.fromhex("1b 69 4d 40 1b 69 41 01 1b 69 4b 08")
DIE_CUT_MARGIN = bytes.fromhex("1b 69 64 00 00")
NO_COMPRESSION = bytes.fromhex("4d 00")
END = b"\x1a"

# The four V6 models of BR-C07, resolved for implementation by D35-FEED.
BR_C07_MODELS = ("QL-550", "QL-570", "QL-580N", "QL-700")

# Media width and length bytes of ESC i z, typed from raster-protocol.md §2: the nominal size,
# the diameter twice for round labels, and width 104 for 103 mm media (QL1100's ESC i z
# example). 102x152 and 60x86 send their nominal length on every model, as the official drivers
# do (D35-LEN), whatever the status tables report (BR-C17, BR-C18).
NOMINAL_SIZE_MM = {
    "17x54": (17, 54),
    "17x87": (17, 87),
    "23x23": (23, 23),
    "29x42": (29, 42),
    "29x90": (29, 90),
    "39x48": (39, 48),
    "52x29": (52, 29),
    "54x29": (54, 29),
    "60x86": (60, 86),
    "62x29": (62, 29),
    "62x100": (62, 100),
    "102x51": (102, 51),
    "102x152": (102, 152),
    "103x164": (104, 164),
    "d12": (12, 12),
    "d24": (24, 24),
    "d58": (58, 58),
}

# Printable length in raster lines: the catalogued geometry (models-and-media.md §6.3; D29-OEM
# for 29x42 and 60x86 on the QL-800 and QL-1100 families, 426 and 944 lines).
PRINTABLE_LINES = {
    "17x54": 566,
    "17x87": 956,
    "23x23": 202,
    "29x42": 426,
    "29x90": 991,
    "39x48": 495,
    "52x29": 271,
    "54x29": 271,
    "60x86": 944,
    "62x29": 271,
    "62x100": 1109,
    "102x51": 526,
    "102x152": 1660,
    "103x164": 1822,
    "d12": 94,
    "d24": 236,
    "d58": 618,
}

FIXED_LENGTH_MEDIA = [m.identifier for m in list_media() if m.form.has_fixed_length]
ALL_MODELS = [m.identifier for m in list_models()]
SUPPORTED = [
    (model, media)
    for model in ALL_MODELS
    for media in FIXED_LENGTH_MEDIA
    if media_support(model, media) is Support.SUPPORTED
]


def label_rows(model: str, media: str, length: int | None = None) -> list[bytes]:
    area = resolve(model, media).printable_area
    assert area.length_dots is not None
    count = area.length_dots if length is None else length
    return [bytes([(x + y) % 5 == 0 for x in range(area.width_dots)]) for y in range(count)]


def print_information(data: bytes) -> bytes:
    start = data.index(bytes.fromhex("1b 69 7a"))
    return data[start : start + 13]


def test_combination_lists_are_the_catalogued_ones() -> None:
    assert sorted(FIXED_LENGTH_MEDIA) == sorted(NOMINAL_SIZE_MM)
    assert len(SUPPORTED) == 155
    assert {model for model, _ in SUPPORTED} == set(ALL_MODELS)
    assert all(get_model(model).die_cut_margin_dots == 0 for model in ALL_MODELS)


def test_ql_820nwb_62x29_by_hand() -> None:
    """QL800: 400 invalidate bytes, ESC i a 01, ESC i ! 00; ESC i z 8E 0B 3E 1D, 271 lines
    (0x010F); cut after the label; ESC i d 00 00; M 00; 271 full lines; 1A."""
    rows = label_rows("QL-820NWB", "62x29")
    data = encode_raster_job(resolve("QL-820NWB", "62x29"), rows, SETTINGS)
    control = (
        b"\x00" * 400
        + bytes.fromhex("1b 40 1b 69 61 01 1b 69 21 00")
        + bytes.fromhex("1b 69 7a 8e 0b 3e 1d 0f 01 00 00 00 00")
        + CUT_EACH
        + DIE_CUT_MARGIN
        + NO_COMPRESSION
    )
    assert data.startswith(control)
    assert len(data) == len(control) + 271 * (3 + 90) + 1
    assert data.endswith(END)


def test_ql_650td_d12_by_hand() -> None:
    """V6, QL-650TD: 200 invalidate bytes, ESC i a 01, no ESC i !, no ESC i A, no M; a round
    label sends the diameter as width and length (0C 0C), 94 lines (0x5E)."""
    rows = label_rows("QL-650TD", "d12")
    data = encode_raster_job(resolve("QL-650TD", "d12"), rows, SETTINGS)
    control = (
        b"\x00" * 200
        + bytes.fromhex("1b 40 1b 69 61 01")
        + bytes.fromhex("1b 69 7a 8e 0b 0c 0c 5e 00 00 00 00 00")
        + bytes.fromhex("1b 69 4d 40 1b 69 4b 08")
        + DIE_CUT_MARGIN
    )
    assert data.startswith(control)
    assert data[len(control) : len(control) + 3] == bytes.fromhex("67 00 5a")
    assert len(data) == len(control) + 94 * 93 + 1


def test_ql_700_62x29_by_hand() -> None:
    """V6, QL-700 (D35-FEED): 200 invalidate bytes, no ESC i a, ESC i !, or M; ESC i A and
    ESC i K; ESC i z 8E 0B 3E 1D, 271 lines; ESC i d 00 00."""
    data = encode_raster_job(resolve("QL-700", "62x29"), label_rows("QL-700", "62x29"), SETTINGS)
    control = (
        b"\x00" * 200
        + bytes.fromhex("1b 40")
        + bytes.fromhex("1b 69 7a 8e 0b 3e 1d 0f 01 00 00 00 00")
        + CUT_EACH
        + DIE_CUT_MARGIN
    )
    assert data.startswith(control)
    assert len(data) == len(control) + 271 * (3 + 90) + 1


def test_ql_550_d12_by_hand() -> None:
    """V6, QL-550 (D35-FEED): no ESC i a, ESC i A or ESC i K; the d12 exception of V6 p.10 is
    not applied: ESC i d 00 00, as the official driver sends it [B]."""
    data = encode_raster_job(resolve("QL-550", "d12"), label_rows("QL-550", "d12"), SETTINGS)
    control = (
        b"\x00" * 200
        + bytes.fromhex("1b 40")
        + bytes.fromhex("1b 69 7a 8e 0b 0c 0c 5e 00 00 00 00 00")
        + bytes.fromhex("1b 69 4d 40")
        + DIE_CUT_MARGIN
    )
    assert data.startswith(control)
    assert len(data) == len(control) + 94 * 93 + 1


@pytest.mark.parametrize("model", BR_C07_MODELS)
def test_br_c07_models_send_zero_feed_on_d12(model: str) -> None:
    """V6 p.10 names 35 dots for 12 mm Dia on these models; their drivers send 0 (D35-FEED)."""
    data = encode_raster_job(resolve(model, "d12"), label_rows(model, "d12"), SETTINGS)
    assert data.count(bytes.fromhex("1b 69 64")) == 1
    assert DIE_CUT_MARGIN in data


@pytest.mark.parametrize(
    ("model", "media", "size"),
    [
        ("QL-1050", "102x152", "66 98"),
        ("QL-1060N", "102x152", "66 98"),
        ("QL-1100", "102x152", "66 98"),
        ("QL-1100", "60x86", "3c 56"),
        ("QL-1110NWB", "60x86", "3c 56"),
        ("QL-800", "60x86", "3c 56"),
    ],
)
def test_oem_print_information_sizes(model: str, media: str, size: str) -> None:
    """D35-LEN: 102 x 152 and 60 x 86, as the official drivers send them [B], not the status
    tables' 153 (V6) or 87 (QL1100)."""
    data = encode_raster_job(resolve(model, media), label_rows(model, media), SETTINGS)
    assert print_information(data)[5:7] == bytes.fromhex(size)


@pytest.mark.parametrize("model", ["QL-1100", "QL-1110NWB"])
@pytest.mark.parametrize(
    ("media", "size"),
    [("103", "0a 68 00"), ("103x164", "0b 68 a4")],
)
def test_103_mm_print_information_matches_driver_output(model: str, media: str, size: str) -> None:
    """D35-W104: the official drivers send 103X1 as width 104, length 0 and 103x164 as width 104,
    length 164 [B], as QL1100's ESC i z example documents [M]."""
    combination = resolve(model, media)
    if combination.printable_area.length_dots is None:
        rows = [bytes(1200)] * combination.model.capabilities.min_length_dots
    else:
        rows = label_rows(model, media)
    data = encode_raster_job(combination, rows, SETTINGS)
    assert print_information(data)[4:7] == bytes.fromhex(size)


@pytest.mark.parametrize("model", ["QL-1050", "QL-1060N"])
@pytest.mark.parametrize("media", ["103", "103x164"])
def test_103_mm_driver_evidence_does_not_change_support(model: str, media: str) -> None:
    """D35-W104 confirms the protocol value only: V6 does not identify 103 mm media (BR-C26,
    D27-NOINFER), so the combination stays unknown."""
    assert media_support(model, media) is Support.UNKNOWN


def test_ql_1100_103x164_by_hand() -> None:
    """QL1100's own example: width 104, length 164, 1822 lines (0x071E), 162-byte lines."""
    data = encode_raster_job(
        resolve("QL-1100", "103x164"), label_rows("QL-1100", "103x164"), SETTINGS
    )
    assert print_information(data) == bytes.fromhex("1b 69 7a 8e 0b 68 a4 1e 07 00 00 00 00")
    assert data[data.index(NO_COMPRESSION) + 2 :][:3] == bytes.fromhex("67 00 a2")
    assert len(data) == data.index(NO_COMPRESSION) + 2 + 1822 * (3 + 162) + 1


def test_without_printer_recovery_the_flags_are_0e() -> None:
    """V6's 29 x 90 mm example: n1 = 0E, width 29, length 90, 991 lines (0x03DF)."""
    settings = replace(SETTINGS, printer_recovery=False)
    data = encode_raster_job(resolve("QL-1050", "29x90"), label_rows("QL-1050", "29x90"), settings)
    assert print_information(data) == bytes.fromhex("1b 69 7a 0e 0b 1d 5a df 03 00 00 00 00")


@pytest.mark.parametrize(("model", "media"), SUPPORTED)
def test_every_catalogued_combination_encodes(model: str, media: str) -> None:
    """Acceptance: each of the 155 die-cut and round combinations of the 12 models encodes,
    with type 0Bh, its size, its printable length and ESC i d 0."""
    combination = resolve(model, media)
    area = combination.printable_area
    assert area.length_dots == PRINTABLE_LINES[media]
    image = Image.new("1", (area.width_dots, PRINTABLE_LINES[media]), 1)
    image.paste(0, (0, 0, 7, 3))
    prepared = prepare_image(image, combination)
    assert prepared.padding_dots == 0
    data = encode_prepared_image(prepared, SETTINGS)
    width, length = NOMINAL_SIZE_MM[media]
    lines = PRINTABLE_LINES[media]
    assert print_information(data) == (
        bytes.fromhex("1b 69 7a 8e 0b")
        + bytes((width, length))
        + lines.to_bytes(4, "little")
        + b"\x00\x00"
    )
    assert data.count(DIE_CUT_MARGIN) == 1
    line_bytes = combination.model.family.raster_line_bytes
    assert data.endswith(END)
    raster = data[len(data) - 1 - lines * (3 + line_bytes) : -1]
    assert raster[:3] == bytes((0x67, 0x00, line_bytes))
    assert data[: len(data) - len(raster) - 1].endswith(
        DIE_CUT_MARGIN + (NO_COMPRESSION if combination.model.commands.select_compression else b"")
    )


def test_an_unresolved_die_cut_margin_is_still_rejected() -> None:
    """The guard stays for a future model whose die-cut margin is not established: rejected
    before any pixel is read, never guessed (D4-CONF). No catalogued model has one."""
    combination = resolve("QL-700", "62x29")
    unresolved = Unresolved(finding="BR-X", verification="BR-HW-X")
    model = replace(combination.model, die_cut_margin_dots=unresolved)
    with pytest.raises(UnsupportedCapabilityError, match=r"BR-X.*BR-HW-X") as caught:
        encode_raster_job(replace(combination, model=model), [b"bad"], SETTINGS)
    assert caught.value.support is Support.UNKNOWN


@pytest.mark.parametrize(("model", "media"), [("QL-820NWB", "62x29"), ("QL-1100", "d12")])
@pytest.mark.parametrize("delta", [-1, 1])
def test_rows_must_be_exactly_the_printable_length(model: str, media: str, delta: int) -> None:
    """No padding to the continuous minimum and no cropping (D27-NOPAD)."""
    length = PRINTABLE_LINES[media] + delta
    with pytest.raises(ImageValidationError, match="printable length"):
        encode_raster_job(resolve(model, media), label_rows(model, media, length), SETTINGS)


def test_short_label_is_not_padded_to_the_continuous_minimum() -> None:
    """d12 has 94 lines, below the 150-line continuous minimum: sent as 94 lines."""
    combination = resolve("QL-820NWB", "d12")
    prepared = prepare_image(Image.new("1", (94, 94), 1), combination)
    data = encode_prepared_image(prepared, SETTINGS)
    assert print_information(data)[7:11] == (94).to_bytes(4, "little")
    assert len(data) == data.index(NO_COMPRESSION) + 2 + 94 * 93 + 1


def test_image_of_the_wrong_size_is_rejected_by_preparation() -> None:
    combination = resolve("QL-820NWB", "62x29")
    for size in ((696, 270), (696, 272), (695, 271), (696, 150)):
        with pytest.raises(ImageValidationError):
            prepare_image(Image.new("1", size, 1), combination)


def test_round_labels_are_not_masked() -> None:
    """No circular masking: a black square fills every printable dot of every line."""
    combination = resolve("QL-820NWB", "d24")
    prepared = prepare_image(Image.new("1", (236, 236), 0), combination)
    data = encode_prepared_image(prepared, SETTINGS)
    raster = data[data.index(NO_COMPRESSION) + 2 : -1]
    lines = [raster[i + 3 : i + 93] for i in range(0, len(raster), 93)]
    assert len(lines) == 236
    assert all(sum(bin(byte).count("1") for byte in line) == 236 for line in lines)


@pytest.mark.parametrize("margin", [1, 35, 118, 1500])
def test_die_cut_margin_other_than_zero_is_rejected(margin: int) -> None:
    """D4-FEED: on die-cut media the margin command value is 0; no other value is sent."""
    settings = replace(SETTINGS, margin_dots=margin)
    with pytest.raises(InvalidPrintOptionsError, match="die-cut"):
        encode_raster_job(resolve("QL-820NWB", "62x29"), label_rows("QL-820NWB", "62x29"), settings)


def test_explicit_zero_margin_is_the_default() -> None:
    combination = resolve("QL-800", "29x42")
    rows = label_rows("QL-800", "29x42")
    explicit = encode_raster_job(combination, rows, replace(SETTINGS, margin_dots=0))
    assert explicit == encode_raster_job(combination, rows, SETTINGS)


def test_cutter_settings_change_control_codes_only() -> None:
    combination = resolve("QL-1060N", "102x51")
    rows = label_rows("QL-1060N", "102x51")
    cut = encode_raster_job(combination, rows, SETTINGS)
    uncut = encode_raster_job(combination, rows, replace(SETTINGS, cutter=NO_CUT))
    assert uncut == cut.replace(CUT_EACH, bytes.fromhex("1b 69 4d 00 1b 69 4b 00"))


@pytest.mark.parametrize(
    ("model", "media"),
    [
        ("QL-820NWB", "62x29"),
        ("QL-1100", "103x164"),
        ("QL-1050", "d58"),
        ("QL-810W", "d12"),
        ("QL-580N", "29x90"),
    ],
)
def test_compressed_fixed_length_job_decodes_to_the_uncompressed_raster(
    model: str, media: str
) -> None:
    """D4-CMP on fixed-length media: only M 00 becomes M 02, and the PackBits lines decode to
    exactly the uncompressed lines, with blank lines sent as Z."""
    combination = resolve(model, media)
    rows = label_rows(model, media)
    rows[1] = bytes(len(rows[1]))  # a blank line
    plain = encode_raster_job(combination, rows, SETTINGS)
    packed = encode_raster_job(
        combination, rows, replace(SETTINGS, compression=CompressionMode.REQUIRED)
    )
    head = plain.index(NO_COMPRESSION) + 2
    assert packed[:head] == plain[: head - 2] + bytes.fromhex("4d 02")
    line_bytes = combination.model.family.raster_line_bytes
    decoded, raw = decode_raster_section(packed[head:], line_bytes)
    expected = [
        plain[i + 3 : i + 3 + line_bytes] for i in range(head, len(plain) - 1, 3 + line_bytes)
    ]
    assert decoded == expected
    assert b"Z" in raw


def test_compression_falls_back_where_it_is_not_documented() -> None:
    combination = resolve("QL-650TD", "62x100")
    rows = label_rows("QL-650TD", "62x100")
    plain = encode_raster_job(combination, rows, SETTINGS)
    preferred = replace(SETTINGS, compression=CompressionMode.PREFERRED)
    assert encode_raster_job(combination, rows, preferred) == plain
    required = replace(SETTINGS, compression=CompressionMode.REQUIRED)
    with pytest.raises(UnsupportedCapabilityError):
        encode_raster_job(combination, rows, required)


def test_encoding_is_deterministic() -> None:
    combination = resolve("QL-1110NWB", "60x86")
    rows = label_rows("QL-1110NWB", "60x86")
    assert encode_raster_job(combination, rows, SETTINGS) == encode_raster_job(
        combination, list(rows), SETTINGS
    )
