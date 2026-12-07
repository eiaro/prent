"""Brother QL speed and quality priority (issue #39).

Expected bytes are typed from docs/reference/brother-ql/raster-protocol.md §2: n1 of ``ESC i z``
carries the print-quality priority flag ``40h`` (bit 6) next to the media type (``02h``), width
(``04h``), length (``08h``) and printer recovery (``80h``) flags. Speed priority leaves bit 6
clear. Quality priority must change that bit and nothing else: no other command, raster line,
line count, dimension, orientation or resolution. Jobs are split with the independent parser
(tests/support/brother_ql_job_parser.py). Nothing here touches hardware.
"""

from __future__ import annotations

import random
from dataclasses import replace

import pytest
from brother_ql_job_parser import Job, parse_job
from PIL import Image

from prent import (
    CompressionMode,
    InvalidPrintOptionsError,
    ModelProfile,
    PrintPriority,
    Support,
    UnsupportedCapabilityError,
)
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    MEDIA_IDENTIFIERS,
    NO_CUT,
    ORIENTATION_HYPOTHESES,
    RasterJobSettings,
    RasterOrientation,
    ResolvedCombination,
    encode_prepared_image,
    encode_prepared_images,
    encode_raster_job,
    encode_raster_labels,
    list_models,
    media_support,
    prepare_image,
    resolve,
)

SPEED = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
QUALITY = replace(SPEED, priority=PrintPriority.QUALITY)
ALL_MODELS = [model.identifier for model in list_models()]
COMBINATIONS = [
    (model, entry.identifier)
    for model in ALL_MODELS
    for entry in MEDIA_IDENTIFIERS
    if media_support(model, entry.identifier) is Support.SUPPORTED
]
ESC_I_Z = b"\x1b\x69\x7a"

# Hand-typed bytes for QL-700 on 62 mm continuous tape (raster-protocol.md §1, §2, §6, §9).
QL700_INIT = b"\x00" * 200 + bytes.fromhex("1b 40")
CUT_EACH = bytes.fromhex("1b 69 4d 40 1b 69 41 01 1b 69 4b 08")
MARGIN_35 = bytes.fromhex("1b 69 64 23 00")
BLANK_LINE = bytes.fromhex("67 00 5a") + bytes(90)


def label(combination: ResolvedCombination, seed: int) -> list[bytes]:
    """Seeded rows with the combination's prepared geometry, with some blank rows."""
    width = combination.printable_area.width_dots
    length = (
        combination.printable_area.length_dots or combination.model.capabilities.min_length_dots
    )
    rng = random.Random(seed)  # noqa: S311 - seeded, deterministic test data
    rows = [bytes(width)] * length
    for y in range(0, length, 3):
        rows[y] = bytes(b & 1 for b in rng.randbytes(width))
    return rows


def parse(data: bytes, combination: ResolvedCombination) -> Job:
    return parse_job(data, combination.model.family.raster_line_bytes)


def with_quality_support(combination: ResolvedCombination, support: Support) -> ResolvedCombination:
    """*combination* with its model's ``quality_priority`` capability replaced."""
    model = combination.model
    capabilities = replace(model.capabilities, quality_priority=support)
    profile = ModelProfile(model.identifier, capabilities)
    return replace(combination, model=replace(model, profile=profile))


def assert_only_quality_flag_differs(speed: bytes, quality: bytes, pages: int) -> None:
    """The two jobs differ in exactly one byte per page: n1 of ``ESC i z``, by bit 6."""
    assert len(quality) == len(speed)
    differing = [i for i, (a, b) in enumerate(zip(speed, quality, strict=True)) if a != b]
    assert len(differing) == pages
    for index in differing:
        assert speed[index - 3 : index] == ESC_I_Z
        assert speed[index] & 0x40 == 0
        assert quality[index] == speed[index] | 0x40


# ---------------------------------------------------------------------------------------------
# Defaults and settings
# ---------------------------------------------------------------------------------------------


def test_default_is_speed_priority() -> None:
    assert SPEED.priority is PrintPriority.SPEED
    assert RasterJobSettings(cutter=NO_CUT, printer_recovery=False).priority is PrintPriority.SPEED


@pytest.mark.parametrize("value", ["quality", "speed", 1, None, True])
def test_priority_setting_is_type_checked(value: object) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        replace(SPEED, priority=value)  # type: ignore[arg-type]


def test_every_catalogued_model_supports_quality_priority() -> None:
    """ESC i z n1 bit 6 is defined in V6, QL800 and QL1100 for all their models (§2)."""
    for model in list_models():
        assert model.capabilities.quality_priority is Support.SUPPORTED


# ---------------------------------------------------------------------------------------------
# By hand
# ---------------------------------------------------------------------------------------------


def print_info(flags: int, lines: int) -> bytes:
    """ESC i z for 62 mm continuous on the first page."""
    return bytes((0x1B, 0x69, 0x7A, flags, 0x0A, 62, 0)) + lines.to_bytes(4, "little") + b"\0\0"


@pytest.mark.parametrize(
    ("recovery", "speed_flags", "quality_flags"),
    [(True, 0x86, 0xC6), (False, 0x06, 0x46)],
    ids=["recovery", "no-recovery"],
)
def test_ql_700_continuous_by_hand(recovery: bool, speed_flags: int, quality_flags: int) -> None:
    """On 62 mm continuous tape with printer recovery, speed is 86h and quality C6h, as the
    official drivers send them [B]."""
    combination = resolve("QL-700", "62")
    rows = [bytes(696)] * 150
    tail = CUT_EACH + MARGIN_35 + BLANK_LINE * 150 + b"\x1a"
    speed = replace(SPEED, printer_recovery=recovery)
    quality = replace(speed, priority=PrintPriority.QUALITY)
    assert encode_raster_job(combination, rows, speed) == (
        QL700_INIT + print_info(speed_flags, 150) + tail
    )
    assert encode_raster_job(combination, rows, quality) == (
        QL700_INIT + print_info(quality_flags, 150) + tail
    )


@pytest.mark.parametrize("media", ["62x29", "d24"])
@pytest.mark.parametrize(("recovery", "expected"), [(True, 0xCE), (False, 0x4E)])
def test_fixed_length_media_keep_the_length_flag(media: str, recovery: bool, expected: int) -> None:
    """Die-cut and round labels: type, width and length flags (0Eh) plus 40h, not C6h."""
    combination = resolve("QL-820NWB", media)
    settings = replace(QUALITY, printer_recovery=recovery)
    page = parse(encode_raster_job(combination, label(combination, 0), settings), combination)
    information = page.pages[0].print_information
    assert information[3] == expected
    assert information[4] == 0x0B


# ---------------------------------------------------------------------------------------------
# Every supported combination
# ---------------------------------------------------------------------------------------------


def test_combinations_are_the_supported_ones() -> None:
    assert len(COMBINATIONS) == 233


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
@pytest.mark.parametrize(
    "compression", [CompressionMode.DISABLED, CompressionMode.PREFERRED], ids=["raw", "preferred"]
)
@pytest.mark.parametrize("recovery", [True, False], ids=["recovery", "no-recovery"])
def test_quality_changes_only_the_flag(
    model: str, media: str, compression: CompressionMode, recovery: bool
) -> None:
    """Single page and two labels with two copies: quality sets bit 6 of n1 on every page and
    leaves every other byte, raster line and line count as with speed priority."""
    combination = resolve(model, media)
    speed = replace(SPEED, compression=compression, printer_recovery=recovery)
    quality = replace(speed, priority=PrintPriority.QUALITY)
    first = label(combination, 0)
    single_speed = encode_raster_job(combination, first, speed)
    single_quality = encode_raster_job(combination, first, quality)
    assert_only_quality_flag_differs(single_speed, single_quality, pages=1)

    labels = [first, label(combination, 1)]
    multi_speed = encode_raster_labels(combination, labels, speed, copies=2)
    multi_quality = encode_raster_labels(combination, labels, quality, copies=2)
    assert_only_quality_flag_differs(multi_speed, multi_quality, pages=4)
    speed_job, quality_job = parse(multi_speed, combination), parse(multi_quality, combination)
    for speed_page, quality_page in zip(speed_job.pages, quality_job.pages, strict=True):
        assert quality_page.lines == speed_page.lines
        assert quality_page.line_count == speed_page.line_count == len(speed_page.lines)
        assert quality_page.print_information[3] == speed_page.print_information[3] | 0x40


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
def test_explicit_speed_is_the_default_output(model: str, media: str) -> None:
    combination = resolve(model, media)
    rows = label(combination, 7)
    explicit = replace(SPEED, priority=PrintPriority.SPEED)
    assert encode_raster_job(combination, rows, explicit) == encode_raster_job(
        combination, rows, SPEED
    )


@pytest.mark.parametrize("hypothesis", ORIENTATION_HYPOTHESES, ids=lambda h: h.name)
def test_quality_keeps_an_explicit_orientation(hypothesis: RasterOrientation) -> None:
    combination = resolve("QL-1100", "62")
    rows = label(combination, 3)
    speed = replace(SPEED, orientation=hypothesis)
    quality = replace(speed, priority=PrintPriority.QUALITY)
    assert_only_quality_flag_differs(
        encode_raster_job(combination, rows, speed),
        encode_raster_job(combination, rows, quality),
        pages=1,
    )


def test_prepared_images_carry_the_priority() -> None:
    combination = resolve("QL-820NWB", "62x29")
    width = combination.printable_area.width_dots
    length = combination.printable_area.length_dots
    assert length is not None
    image = Image.new("1", (width, length), 1)
    image.paste(0, (0, 0, width // 3, length // 2))
    prepared = prepare_image(image, combination)
    assert_only_quality_flag_differs(
        encode_prepared_image(prepared, SPEED), encode_prepared_image(prepared, QUALITY), pages=1
    )
    assert_only_quality_flag_differs(
        encode_prepared_images([prepared], SPEED, copies=3),
        encode_prepared_images([prepared], QUALITY, copies=3),
        pages=3,
    )


# ---------------------------------------------------------------------------------------------
# Rejection
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("support", [Support.UNKNOWN, Support.UNSUPPORTED])
@pytest.mark.parametrize("media", ["62", "62x29"])
def test_quality_is_rejected_without_established_support(support: Support, media: str) -> None:
    combination = with_quality_support(resolve("QL-700", media), support)
    rows = label(combination, 0)
    with pytest.raises(UnsupportedCapabilityError) as raised:
        encode_raster_job(combination, rows, QUALITY)
    assert raised.value.support is support
    with pytest.raises(UnsupportedCapabilityError):
        encode_raster_labels(combination, [rows], QUALITY, copies=2)
    # Speed priority needs no capability: the unchanged default job.
    assert encode_raster_job(combination, rows, SPEED) == encode_raster_job(
        resolve("QL-700", media), rows, SPEED
    )
