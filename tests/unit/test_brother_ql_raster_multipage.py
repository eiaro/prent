"""Brother QL multi-page jobs and copies (issue #37; TC-PJ-01, TC-PJ-02; D27-COPY).

Expected framing is typed from docs/reference/brother-ql/raster-protocol.md §1, §2, §8 and §9:
initialisation once per job; every page carries its own control codes, with n9 of ESC i z 0 on
the first page and 1 on later pages, and its own line count; ``0C`` ends every page except the
last, which ends with ``1A``. No reference defines a native copy count: copies are repeated
pages, in label order with each label's copies consecutive (``AABBCC``, the order of every
multi-page observation of the official drivers). Jobs are split with an independent parser
(tests/support/brother_ql_job_parser.py). Nothing here touches hardware.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import replace

import pytest
from brother_ql_job_parser import Job, Page, parse_job
from PIL import Image

from prent import (
    CompressionMode,
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    Support,
    UnsupportedCapabilityError,
)
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    MEDIA_IDENTIFIERS,
    NO_CUT,
    CutterSettings,
    RasterJobSettings,
    ResolvedCombination,
    encode_prepared_image,
    encode_prepared_images,
    encode_raster_job,
    encode_raster_labels,
    list_models,
    media_support,
    orientation_hypothesis,
    prepare_image,
    resolve,
)
from prent.drivers.brother_ql_raster import job as job_module

SETTINGS = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
ALL_MODELS = [model.identifier for model in list_models()]
NO_ESC_I_A = {"QL-550", "QL-650TD"}

# Hand-typed bytes (raster-protocol.md §1, §2, §6, §9).
QL700_INIT = b"\x00" * 200 + bytes.fromhex("1b 40")
QL820_INIT = b"\x00" * 400 + bytes.fromhex("1b 40")
QL820_MODES = bytes.fromhex("1b 69 61 01 1b 69 21 00")  # ESC i a 01, ESC i ! 00: every page
CUT_EACH = bytes.fromhex("1b 69 4d 40 1b 69 41 01 1b 69 4b 08")
MARGIN_35 = bytes.fromhex("1b 69 64 23 00")
NO_COMPRESSION = bytes.fromhex("4d 00")
BLANK_LINE = bytes.fromhex("67 00 5a") + bytes(90)
# 62 mm: 12 margin pins, 696 print pins, 12 margin pins; all black under any hypothesis.
BLACK_LINE = bytes.fromhex("67 00 5a 00 0f") + b"\xff" * 86 + bytes.fromhex("f0 00")
PRINT_PAGE = b"\x0c"
PRINT_WITH_FEEDING = b"\x1a"


def print_info(lines: int, *, first: bool) -> bytes:
    """ESC i z for 62 mm continuous, flags type + width + recovery (86h)."""
    return (
        bytes.fromhex("1b 69 7a 86 0a 3e 00")
        + lines.to_bytes(4, "little")
        + bytes((0 if first else 1, 0))
    )


def blank(length: int, width: int = 696) -> list[bytes]:
    return [bytes(width)] * length


def black(length: int, width: int = 696) -> list[bytes]:
    return [b"\x01" * width] * length


def marked(combination: ResolvedCombination, mark: int, length: int | None = None) -> list[bytes]:
    """A label that differs from every other *mark*: column *mark* black on row 0, a seeded
    pattern on a few rows, the rest blank."""
    width = combination.printable_area.width_dots
    if length is None:
        length = combination.printable_area.length_dots or min_length(combination)
    rng = random.Random(mark)  # noqa: S311 - seeded, deterministic test data
    rows = [bytes(width)] * length
    first = bytearray(width)
    first[mark % width] = 1
    rows[0] = bytes(first)
    for y in range(1, min(length, 6)):
        rows[y] = bytes(b & 1 for b in rng.randbytes(width))
    return rows


def min_length(combination: ResolvedCombination) -> int:
    return combination.model.capabilities.min_length_dots


def parse(data: bytes, combination: ResolvedCombination) -> Job:
    return parse_job(data, combination.model.family.raster_line_bytes)


def settings_with(**changes: object) -> RasterJobSettings:
    return replace(SETTINGS, **changes)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------------------------
# Framing by hand
# ---------------------------------------------------------------------------------------------


def test_ql_700_two_labels_by_hand() -> None:
    labels = [blank(150), black(151)]
    data = encode_raster_labels(resolve("QL-700", "62"), labels, SETTINGS)
    expected = (
        QL700_INIT
        + print_info(150, first=True)
        + CUT_EACH
        + MARGIN_35
        + BLANK_LINE * 150
        + PRINT_PAGE
        + print_info(151, first=False)
        + CUT_EACH
        + MARGIN_35
        + BLACK_LINE * 151
        + PRINT_WITH_FEEDING
    )
    assert data == expected


def test_ql_820nwb_copies_by_hand() -> None:
    """Every page repeats ESC i a, ESC i !, the cutter commands, the margin and M 00."""
    data = encode_raster_labels(resolve("QL-820NWB", "62"), [black(150)], SETTINGS, copies=3)
    page = CUT_EACH + MARGIN_35 + NO_COMPRESSION + BLACK_LINE * 150
    expected = (
        QL820_INIT
        + QL820_MODES
        + print_info(150, first=True)
        + page
        + PRINT_PAGE
        + QL820_MODES
        + print_info(150, first=False)
        + page
        + PRINT_PAGE
        + QL820_MODES
        + print_info(150, first=False)
        + page
        + PRINT_WITH_FEEDING
    )
    assert data == expected


def test_ql_550_copies_by_hand() -> None:
    """QL-550: auto cut after every label without ESC i A or ESC i K, on every page."""
    data = encode_raster_labels(resolve("QL-550", "62"), [blank(295)], SETTINGS, copies=2)
    page = bytes.fromhex("1b 69 4d 40") + MARGIN_35 + BLANK_LINE * 295
    expected = (
        QL700_INIT
        + print_info(295, first=True)
        + page
        + PRINT_PAGE
        + print_info(295, first=False)
        + page
        + PRINT_WITH_FEEDING
    )
    assert data == expected


# ---------------------------------------------------------------------------------------------
# Single page unchanged
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("model", ALL_MODELS)
@pytest.mark.parametrize("media", ["62", "62x29", "d24"])
def test_one_label_one_copy_is_the_single_page_job(model: str, media: str) -> None:
    combination = resolve(model, media)
    rows = marked(combination, 1)
    for settings in (SETTINGS, settings_with(compression=CompressionMode.PREFERRED)):
        single = encode_raster_job(combination, rows, settings)
        assert encode_raster_labels(combination, [rows], settings) == single
        assert encode_raster_labels(combination, (rows,), settings, copies=1) == single
        assert single.endswith(PRINT_WITH_FEEDING)
        assert len(parse(single, combination).pages) == 1


def test_one_prepared_image_one_copy_is_the_single_page_job() -> None:
    combination = resolve("QL-820NWB", "62")
    image = Image.new("1", (696, 200), 1)
    image.paste(0, (0, 0, 40, 30))
    prepared = prepare_image(image, combination)
    assert encode_prepared_images([prepared], SETTINGS) == encode_prepared_image(prepared, SETTINGS)


# ---------------------------------------------------------------------------------------------
# Pages, copies and their order
# ---------------------------------------------------------------------------------------------


def page_labels(
    job: Job, labels: Sequence[Sequence[bytes]], combination: ResolvedCombination
) -> str:
    """The letter of the label each page carries, from each label's single-page raster."""
    rasters = {
        parse(encode_raster_job(combination, rows, SETTINGS), combination).pages[0].lines: letter
        for rows, letter in zip(labels, "ABCDEFGH", strict=False)
    }
    assert len(rasters) == len(labels), "the test labels must differ"
    return "".join(rasters[page.lines] for page in job.pages)


@pytest.mark.parametrize("count", [1, 2, 3])
@pytest.mark.parametrize("copies", [1, 2, 3, 4])
def test_page_count_and_order(count: int, copies: int) -> None:
    combination = resolve("QL-820NWB", "62")
    labels = [marked(combination, mark) for mark in range(count)]
    data = encode_raster_labels(combination, labels, SETTINGS, copies=copies)
    job = parse(data, combination)
    assert len(job.pages) == count * copies
    expected = "".join(letter * copies for letter in "ABC"[:count])
    assert page_labels(job, labels, combination) == expected
    assert [page.page_flag for page in job.pages] == [0] + [1] * (len(job.pages) - 1)
    assert data.count(PRINT_PAGE + QL820_MODES) == len(job.pages) - 1
    assert job.invalidate_bytes == 400


def test_observed_sequences() -> None:
    """The three sequences of the official drivers' multi-page captures (blackbox §8.2)."""
    combination = resolve("QL-700", "62")
    labels = [marked(combination, mark) for mark in range(3)]
    cases = {"ABC": (labels, 1), "AAA": (labels[:1], 3), "AABBCC": (labels, 2)}
    for sequence, (chosen, copies) in cases.items():
        data = encode_raster_labels(combination, chosen, SETTINGS, copies=copies)
        assert page_labels(parse(data, combination), labels, combination) == sequence


def test_continuous_labels_may_differ_in_length() -> None:
    combination = resolve("QL-1100", "62")
    low = min_length(combination)
    lengths = [low, low + 250, low + 1]
    labels = [marked(combination, mark, length) for mark, length in enumerate(lengths)]
    job = parse(encode_raster_labels(combination, labels, SETTINGS, copies=2), combination)
    expected = [length for length in lengths for _ in range(2)]
    assert [page.line_count for page in job.pages] == expected
    assert [len(page.lines) for page in job.pages] == expected


def test_every_page_repeats_the_control_codes() -> None:
    """Only n9 and the line count of ESC i z differ between pages (§1, §8)."""
    combination = resolve("QL-1110NWB", "62")
    low = min_length(combination)
    labels = [marked(combination, 0, low), marked(combination, 1, low + 150)]
    cutter = CutterSettings(auto_cut=True, cut_every=3, cut_at_end=True)
    settings = settings_with(cutter=cutter, margin_dots=100)
    job = parse(encode_raster_labels(combination, labels, settings, copies=2), combination)
    first = job.pages[0].commands
    for page in job.pages:
        assert len(page.commands) == len(first)
        for command, reference in zip(page.commands, first, strict=True):
            if command.startswith(b"\x1b\x69\x7a"):
                assert command[:7] == reference[:7]
                assert command[12:] == reference[12:]
            else:
                assert command == reference


def test_encoding_is_deterministic() -> None:
    combination = resolve("QL-810W", "29x90")
    labels = [marked(combination, 3), marked(combination, 4)]
    settings = settings_with(compression=CompressionMode.REQUIRED)
    first = encode_raster_labels(combination, labels, settings, copies=3)
    assert encode_raster_labels(combination, labels, settings, copies=3) == first
    assert type(first) is bytes


# ---------------------------------------------------------------------------------------------
# Raster reuse (D27-COPY)
# ---------------------------------------------------------------------------------------------


def counting(monkeypatch: pytest.MonkeyPatch, name: str) -> list[object]:
    """Count the calls of the job module's *name*, still calling it."""
    calls: list[object] = []
    original: Callable[..., object] = getattr(job_module, name)

    def wrapper(*args: object, **kwargs: object) -> object:
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(job_module, name, wrapper)
    return calls


def test_each_label_is_packed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    combination = resolve("QL-1050", "62")
    low = min_length(combination)
    labels = [marked(combination, 0, low), marked(combination, 1, low + 10)]
    packed = counting(monkeypatch, "pack_raster_line")
    compressed = counting(monkeypatch, "compress_raster_line")
    settings = settings_with(compression=CompressionMode.REQUIRED)
    encode_raster_labels(combination, labels, settings, copies=5)
    assert len(packed) == 2 * low + 10
    # Blank lines are sent as Z and never compressed; every other line once.
    assert 0 < len(compressed) <= 2 * low + 10
    assert len(compressed) == sum(any(row) for label in labels for row in label)


def test_a_label_listed_twice_is_packed_once(monkeypatch: pytest.MonkeyPatch) -> None:
    combination = resolve("QL-700", "62")
    a, b = marked(combination, 0), marked(combination, 1)
    packed = counting(monkeypatch, "pack_raster_line")
    job = parse(encode_raster_labels(combination, [a, b, a], SETTINGS), combination)
    assert len(packed) == 2 * 150
    assert page_labels(job, [a, b], combination) == "ABA"


def test_each_prepared_image_is_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    combination = resolve("QL-820NWB", "62")
    images = []
    for mark in range(2):
        image = Image.new("1", (696, 150), 1)
        image.putpixel((mark, 0), 0)
        images.append(prepare_image(image, combination))
    read = counting(monkeypatch, "raster_rows")
    packed = counting(monkeypatch, "pack_raster_line")
    data = encode_prepared_images([images[0], images[1], images[0]], SETTINGS, copies=2)
    assert len(read) == 2
    assert len(packed) == 2 * 150
    assert len(parse(data, combination).pages) == 6


# ---------------------------------------------------------------------------------------------
# Cutter across the expanded job
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("model", sorted(set(ALL_MODELS) - NO_ESC_I_A))
@pytest.mark.parametrize("every", [1, 2, 4, 255])
def test_cut_interval_counts_the_expanded_pages(model: str, every: int) -> None:
    """ESC i A n is sent on every page: the printer counts pages, copies included (§6, §8)."""
    combination = resolve(model, "62")
    cutter = CutterSettings(auto_cut=True, cut_every=every, cut_at_end=True)
    labels = [marked(combination, 0), marked(combination, 1)]
    job = parse(
        encode_raster_labels(combination, labels, settings_with(cutter=cutter), copies=3),
        combination,
    )
    assert len(job.pages) == 6
    for page in job.pages:
        assert page.command(b"\x1b\x69\x4d") == bytes.fromhex("1b 69 4d 40")
        assert page.command(b"\x1b\x69\x41") == bytes.fromhex("1b 69 41") + bytes([every])
        assert page.command(b"\x1b\x69\x4b") == bytes.fromhex("1b 69 4b 08")


@pytest.mark.parametrize("model", sorted(NO_ESC_I_A))
def test_cut_intervals_without_esc_i_a_are_rejected_for_multi_page_jobs(model: str) -> None:
    combination = resolve(model, "62")
    cutter = CutterSettings(auto_cut=True, cut_every=2, cut_at_end=True)
    with pytest.raises(UnsupportedCapabilityError, match="ESC i A") as caught:
        encode_raster_labels(
            combination, [marked(combination, 0)], settings_with(cutter=cutter), copies=4
        )
    assert caught.value.support is Support.UNSUPPORTED


@pytest.mark.parametrize("model", ALL_MODELS)
@pytest.mark.parametrize("cutter", [CUT_EACH_LABEL, NO_CUT], ids=["each", "none"])
def test_documented_cutter_settings_encode_on_every_page(
    model: str, cutter: CutterSettings
) -> None:
    combination = resolve(model, "62")
    settings = settings_with(cutter=cutter)
    single = parse(encode_raster_job(combination, marked(combination, 0), settings), combination)
    job = parse(
        encode_raster_labels(combination, [marked(combination, 0)], settings, copies=3),
        combination,
    )
    cut = [c for c in single.pages[0].commands if c[:3] in (b"\x1bi\x4d", b"\x1biA", b"\x1biK")]
    for page in job.pages:
        assert [c for c in page.commands if c[:3] in (b"\x1bi\x4d", b"\x1biA", b"\x1biK")] == cut


# ---------------------------------------------------------------------------------------------
# Every supported combination
# ---------------------------------------------------------------------------------------------

COMBINATIONS = [
    (model, entry.identifier)
    for model in ALL_MODELS
    for entry in MEDIA_IDENTIFIERS
    if media_support(model, entry.identifier) is Support.SUPPORTED
]


def test_combinations_are_the_supported_ones() -> None:
    assert len(COMBINATIONS) == 233


@pytest.mark.parametrize(("model", "media"), COMBINATIONS)
@pytest.mark.parametrize(
    "compression", [CompressionMode.DISABLED, CompressionMode.PREFERRED], ids=["raw", "preferred"]
)
def test_every_combination_encodes_labels_and_copies(
    model: str, media: str, compression: CompressionMode
) -> None:
    """Two labels, two copies each: four pages, A A B B; every page is its label's single-page
    job, with n9 set from the second page on."""
    combination = resolve(model, media)
    settings = settings_with(compression=compression)
    labels = [marked(combination, 0), marked(combination, 1)]
    data = encode_raster_labels(combination, labels, settings, copies=2)
    job = parse(data, combination)
    singles = [
        parse(encode_raster_job(combination, rows, settings), combination) for rows in labels
    ]
    assert job.invalidate_bytes == combination.model.commands.invalidate_bytes
    assert len(job.pages) == 4
    assert [page.page_flag for page in job.pages] == [0, 1, 1, 1]
    for page, single in zip(
        job.pages, [singles[0], singles[0], singles[1], singles[1]], strict=True
    ):
        reference: Page = single.pages[0]
        assert page.lines == reference.lines
        assert page.raw_lines == reference.raw_lines
        assert page.line_count == len(page.lines)
        info = page.print_information
        assert info[:11] == reference.print_information[:11]
        assert info[12:] == reference.print_information[12:]
        assert [c for c in page.commands if not c.startswith(b"\x1biz")] == [
            c for c in reference.commands if not c.startswith(b"\x1biz")
        ]


# ---------------------------------------------------------------------------------------------
# Validation before any byte
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("copies", [0, -1, True, 1.0, "2", None])
def test_invalid_copies_are_rejected(copies: object) -> None:
    combination = resolve("QL-700", "62")
    with pytest.raises(InvalidPrintOptionsError, match="copies"):
        encode_raster_labels(combination, [blank(150)], SETTINGS, copies=copies)  # type: ignore[arg-type]


@pytest.mark.parametrize("labels", [[], (), b"\x00" * 696, "labels", None, 3])
def test_labels_must_be_a_non_empty_sequence(labels: object) -> None:
    with pytest.raises(ConfigurationError, match="labels"):
        encode_raster_labels(resolve("QL-700", "62"), labels, SETTINGS)  # type: ignore[arg-type]


def test_an_invalid_label_anywhere_rejects_the_whole_job() -> None:
    combination = resolve("QL-700", "62")
    with pytest.raises(ImageValidationError, match="label 2: 149 raster lines"):
        encode_raster_labels(combination, [blank(150), blank(150), blank(149)], SETTINGS)
    with pytest.raises(ImageValidationError, match="length 695"):
        encode_raster_labels(combination, [blank(150), blank(150, width=695)], SETTINGS)
    with pytest.raises(ConfigurationError, match="label 1: rows"):
        encode_raster_labels(combination, [blank(150), b"\x00"], SETTINGS)  # type: ignore[list-item]


def test_die_cut_labels_must_each_have_the_printable_length() -> None:
    combination = resolve("QL-820NWB", "62x29")
    with pytest.raises(ImageValidationError, match="label 1: 272 raster lines"):
        encode_raster_labels(combination, [blank(271), blank(272)], SETTINGS, copies=2)


def test_settings_are_rejected_before_any_label_is_read() -> None:
    cutter = CutterSettings(auto_cut=True, cut_every=3, cut_at_end=False)
    with pytest.raises(UnsupportedCapabilityError):
        encode_raster_labels(
            resolve("QL-650TD", "62"), [[b"bad"]], settings_with(cutter=cutter), copies=2
        )
    with pytest.raises(InvalidPrintOptionsError, match="copies"):
        encode_raster_labels(resolve("QL-700", "62"), [[b"bad"]], SETTINGS, copies=0)


def test_mixed_media_are_rejected() -> None:
    images = [
        prepare_image(Image.new("1", (696, 150), 1), resolve("QL-820NWB", "62")),
        prepare_image(Image.new("1", (696, 271), 1), resolve("QL-820NWB", "62x29")),
    ]
    with pytest.raises(ConfigurationError, match="same model and media"):
        encode_prepared_images(images, SETTINGS)
    other_model = prepare_image(Image.new("1", (696, 150), 1), resolve("QL-810W", "62"))
    with pytest.raises(ConfigurationError, match="same model and media"):
        encode_prepared_images([images[0], other_model], SETTINGS, copies=2)


@pytest.mark.parametrize("prepared", [[], "x", None, [object()]])
def test_prepared_images_are_type_checked(prepared: object) -> None:
    with pytest.raises(ConfigurationError):
        encode_prepared_images(prepared, SETTINGS)  # type: ignore[arg-type]


def test_explicit_orientation_applies_to_every_page() -> None:
    combination = resolve("QL-820NWB", "29")
    labels = [marked(combination, 0), marked(combination, 1)]
    settings = settings_with(orientation=orientation_hypothesis("H-LFM"))
    job = parse(encode_raster_labels(combination, labels, settings, copies=2), combination)
    singles = [
        parse(encode_raster_job(combination, rows, settings), combination).pages[0].lines
        for rows in labels
    ]
    assert [page.lines for page in job.pages] == [singles[0], singles[0], singles[1], singles[1]]
