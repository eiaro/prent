"""Brother QL single-page raster job framing (issues #23 and #31; TC-PJ-02, TC-PJ-05,
TC-PJ-07, TC-MD-02; D4-FEED, D4-CMP, D27-ORI, D27-NOFEED, BR-C07, BR-C11).

Expected framing bytes are typed from docs/protocols/brother/raster-protocol.md §1, §2, §6 and §9
and the model differences recorded there: QL-700 (V6) sends 200 invalidate bytes and neither
ESC i a nor ESC i ! nor M; QL-820NWB (QL800) sends 400 invalidate bytes, ESC i a 01, ESC i ! 00
and, after the margin, M 00 (no compression, P25-CMP).
The raster data inside the lines is arithmetic under a named orientation hypothesis, never
verified physical orientation (BR-HW01). The printer recovery flag is an explicit test input,
not an established value (BR-C11). The per-model cutter commands are typed from
raster-protocol.md §6 (V6 p.5, p.20-21): QL-550 has neither ESC i A nor ESC i K, QL-650TD has
no ESC i A, every other model has both. Nothing here touches hardware.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from PIL import Image

from prent import (
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    Support,
    UnsupportedCapabilityError,
)
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    NO_CUT,
    CutterSettings,
    RasterJobSettings,
    encode_prepared_image,
    encode_raster_job,
    get_model,
    list_models,
    orientation_hypothesis,
    prepare_image,
    resolve,
)

LFM = orientation_hypothesis("H-LFM")
SETTINGS = RasterJobSettings(orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=True)
LINE = 3 + 90  # g 00 5A + 90 data bytes

# Control codes typed by hand. ESC i z for 62 mm continuous, 150 lines (0x96), flags
# type + width + recovery = 0x86; auto cut on, every 1 label, cut at end, margin 35 (0x23).
PRINT_INFO_62_150 = bytes.fromhex("1b 69 7a 86 0a 3e 00 96 00 00 00 00 00")
CUT_EACH = bytes.fromhex("1b 69 4d 40 1b 69 41 01 1b 69 4b 08")
MARGIN_35 = bytes.fromhex("1b 69 64 23 00")
NO_COMPRESSION = bytes.fromhex("4d 00")
QL700_HEAD = b"\x00" * 200 + bytes.fromhex("1b 40")
QL820_HEAD = b"\x00" * 400 + bytes.fromhex("1b 40 1b 69 61 01 1b 69 21 00")


def blank_rows(media: str = "62", length: int = 150, model: str = "QL-700") -> list[bytes]:
    width = resolve(model, media).printable_area.width_dots
    return [bytes(width)] * length


def control_length(model: str, cutter: CutterSettings = CUT_EACH_LABEL) -> int:
    head = len(QL700_HEAD if model == "QL-700" else QL820_HEAD)
    cut = 4 + (4 if cutter.auto_cut else 0) + 4
    return head + len(PRINT_INFO_62_150) + cut + len(MARGIN_35) + compression_length(model)


def compression_length(model: str) -> int:
    return 0 if model == "QL-700" else len(NO_COMPRESSION)


def test_ql_700_framing_by_hand() -> None:
    data = encode_raster_job(resolve("QL-700", "62"), blank_rows(), SETTINGS)
    expected = (
        QL700_HEAD
        + PRINT_INFO_62_150
        + CUT_EACH
        + MARGIN_35
        + (bytes.fromhex("67 00 5a") + bytes(90)) * 150
        + b"\x1a"
    )
    assert data == expected


def test_ql_820nwb_framing_by_hand() -> None:
    data = encode_raster_job(resolve("QL-820NWB", "62"), blank_rows(), SETTINGS)
    expected = (
        QL820_HEAD
        + PRINT_INFO_62_150
        + CUT_EACH
        + MARGIN_35
        + NO_COMPRESSION
        + (bytes.fromhex("67 00 5a") + bytes(90)) * 150
        + b"\x1a"
    )
    assert data == expected


@pytest.mark.parametrize("model", ["QL-700", "QL-820NWB"])
def test_model_specific_commands(model: str) -> None:
    """ESC i a, ESC i ! and M 00 only where the reference defines them; never TIFF or Z."""
    data = encode_raster_job(resolve(model, "62"), blank_rows(model=model), SETTINGS)
    control = data[: control_length(model)]
    has_mode_switch = bytes.fromhex("1b 69 61") in control
    has_notification = bytes.fromhex("1b 69 21") in control
    assert has_mode_switch is (model == "QL-820NWB")
    assert has_notification is (model == "QL-820NWB")
    assert bytes.fromhex("4d 02") not in control
    has_no_compression = control.endswith(MARGIN_35 + NO_COMPRESSION)
    assert has_no_compression is (model == "QL-820NWB")
    assert control.count(NO_COMPRESSION) == int(model == "QL-820NWB")
    lines = data[control_length(model) : -1]
    assert len(lines) == 150 * LINE
    assert all(lines[i * LINE : i * LINE + 3] == bytes.fromhex("67 00 5a") for i in range(150))
    assert data.endswith(b"\x1a")
    assert data.count(b"\x1a") == 1


@pytest.mark.parametrize("model", ["QL-700", "QL-820NWB"])
@pytest.mark.parametrize("media", ["12", "29", "38", "50", "54", "62"])
def test_every_continuous_media_encodes_90_byte_lines(model: str, media: str) -> None:
    combination = resolve(model, media)
    width = combination.printable_area.width_dots
    rows = [b"\x01" * width] * 150
    data = encode_raster_job(combination, rows, SETTINGS)
    start = control_length(model)
    tail = 12 + 5 + compression_length(model)
    info = data[start - len(PRINT_INFO_62_150) - tail : start - tail]
    width_mm = int(combination.media.width_mm)
    assert info == bytes.fromhex("1b 69 7a 86 0a") + bytes([width_mm, 0, 150, 0, 0, 0, 0, 0])
    lines = data[start:-1]
    assert len(lines) == 150 * LINE
    first = lines[3:LINE]
    assert len(first) == 90
    assert sum(bin(value).count("1") for value in first) == width


def test_prepared_image_and_rows_encode_identically() -> None:
    """One encoder: the prepared image is used as it is, without thresholding or padding."""
    image = Image.new("L", (306, 40), 255)
    for x in range(0, 306, 5):
        image.putpixel((x, x % 40), 0)
    prepared = prepare_image(image, resolve("QL-820NWB", "29"))
    before = prepared.to_image().tobytes()
    data = encode_prepared_image(prepared, SETTINGS)
    assert prepared.to_image().tobytes() == before
    rows = [
        bytes(
            1 if value == 0 else 0
            for value in prepared.to_image().convert("L").tobytes()[y * 306 : (y + 1) * 306]
        )
        for y in range(150)
    ]
    assert data == encode_raster_job(prepared.combination, rows, SETTINGS)
    count_at = len(QL820_HEAD) + 7  # ESC i z n5..n8
    raster_count = int.from_bytes(data[count_at : count_at + 4], "little")
    assert raster_count == prepared.length_dots == 150


def test_encoding_is_deterministic_and_bytes() -> None:
    image = Image.new("1", (696, 200), 1)
    image.paste(0, (10, 10, 300, 120))
    prepared = prepare_image(image, resolve("QL-700", "62"))
    results = {encode_prepared_image(prepared, SETTINGS) for _ in range(3)}
    assert len(results) == 1
    assert type(next(iter(results))) is bytes


def test_no_cut_omits_cut_every() -> None:
    settings = RasterJobSettings(orientation=LFM, cutter=NO_CUT, printer_recovery=True)
    data = encode_raster_job(resolve("QL-700", "62"), blank_rows(), settings)
    control = data[: control_length("QL-700", NO_CUT)]
    assert control.endswith(
        PRINT_INFO_62_150 + bytes.fromhex("1b 69 4d 00 1b 69 4b 00") + MARGIN_35
    )
    assert bytes.fromhex("1b 69 41") not in control


def test_explicit_cutter_combinations() -> None:
    every_three = CutterSettings(auto_cut=True, cut_every=3, cut_at_end=False)
    settings = RasterJobSettings(orientation=LFM, cutter=every_three, printer_recovery=True)
    data = encode_raster_job(resolve("QL-820NWB", "62"), blank_rows(), settings)
    assert bytes.fromhex("1b 69 4d 40 1b 69 41 03 1b 69 4b 00") in data[:500]


@pytest.mark.parametrize(
    "arguments",
    [
        {"auto_cut": True, "cut_at_end": True},  # cut_every missing
        {"auto_cut": True, "cut_every": 0, "cut_at_end": True},
        {"auto_cut": True, "cut_every": 256, "cut_at_end": True},
        {"auto_cut": False, "cut_every": 1, "cut_at_end": True},
        {"auto_cut": 1, "cut_every": 1, "cut_at_end": True},
        {"auto_cut": False, "cut_at_end": None},
    ],
)
def test_inconsistent_cutter_settings_are_rejected(arguments: dict[str, object]) -> None:
    with pytest.raises(InvalidPrintOptionsError):
        CutterSettings(**arguments)  # type: ignore[arg-type]


def test_printer_recovery_flag_is_explicit() -> None:
    """BR-C11: no default; both choices are encodable and visible in n1."""
    off = RasterJobSettings(orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=False)
    data = encode_raster_job(resolve("QL-700", "62"), blank_rows(), off)
    assert bytes.fromhex("1b 69 7a 06 0a 3e 00 96") in data
    with pytest.raises(TypeError):
        RasterJobSettings(orientation=LFM, cutter=CUT_EACH_LABEL)  # type: ignore[call-arg]
    with pytest.raises(InvalidPrintOptionsError, match="BR-C11"):
        RasterJobSettings(
            orientation=LFM,
            cutter=CUT_EACH_LABEL,
            printer_recovery=None,  # type: ignore[arg-type]
        )


def test_orientation_defaults_to_the_catalogued_rule() -> None:
    """D27-ORI: without a hypothesis the model's H-RLM rule is applied; one given overrides it."""
    rlm = orientation_hypothesis("H-RLM")
    combination = resolve("QL-820NWB", "29")  # asymmetric: H-RLM and H-LFM differ
    rows = [b"\x01" + bytes(305)] * 150
    default = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
    explicit = RasterJobSettings(orientation=rlm, cutter=CUT_EACH_LABEL, printer_recovery=True)
    assert default.orientation is None
    assert encode_raster_job(combination, rows, default) == encode_raster_job(
        combination, rows, explicit
    )
    assert encode_raster_job(combination, rows, default) != encode_raster_job(
        combination, rows, SETTINGS
    )
    with pytest.raises(ConfigurationError, match="RasterOrientation"):
        RasterJobSettings(
            orientation="H-LFM",  # type: ignore[arg-type]
            cutter=CUT_EACH_LABEL,
            printer_recovery=True,
        )


def test_a_model_without_an_orientation_rule_needs_an_explicit_one() -> None:
    combination = resolve("QL-700", "62")
    unruled = replace(combination, model=replace(combination.model, raster_orientation=None))
    default = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
    with pytest.raises(ConfigurationError, match="BR-HW01"):
        encode_raster_job(unruled, blank_rows(), default)
    assert encode_raster_job(unruled, blank_rows(), SETTINGS)


def test_margin_defaults_to_the_documented_minimum_and_is_range_checked() -> None:
    combination = resolve("QL-700", "62")
    for margin, encoded in ((None, "23 00"), (35, "23 00"), (1500, "dc 05"), (100, "64 00")):
        settings = RasterJobSettings(
            orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=True, margin_dots=margin
        )
        data = encode_raster_job(combination, blank_rows(), settings)
        assert bytes.fromhex("1b 69 64 " + encoded + " 67 00 5a") in data
    for margin in (34, 1501, 0):
        settings = RasterJobSettings(
            orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=True, margin_dots=margin
        )
        with pytest.raises(InvalidPrintOptionsError, match="35 to 1500"):
            encode_raster_job(combination, blank_rows(), settings)
    with pytest.raises(InvalidPrintOptionsError):
        RasterJobSettings(
            orientation=LFM,
            cutter=CUT_EACH_LABEL,
            printer_recovery=True,
            margin_dots=35.0,  # type: ignore[arg-type]
        )


def test_ql_700_die_cut_is_rejected_while_br_c07_is_unresolved() -> None:
    combination = resolve("QL-700", "62x29")
    rows = [bytes(696)] * 271
    with pytest.raises(UnsupportedCapabilityError, match=r"BR-C07.*BR-HW10") as caught:
        encode_raster_job(combination, rows, SETTINGS)
    assert caught.value.support is Support.UNKNOWN


def test_ql_820nwb_die_cut_is_outside_this_release() -> None:
    combination = resolve("QL-820NWB", "62x29")
    with pytest.raises(UnsupportedCapabilityError, match="continuous media only"):
        encode_raster_job(combination, [bytes(696)] * 271, SETTINGS)
    prepared = prepare_image(Image.new("1", (696, 271), 1), combination)
    with pytest.raises(UnsupportedCapabilityError):
        encode_prepared_image(prepared, SETTINGS)


@pytest.mark.parametrize("length", [149, 11812, 0])
def test_rows_must_already_have_the_prepared_length(length: int) -> None:
    """The encoder does not pad (TC-IM-05 belongs to preparation)."""
    with pytest.raises(ImageValidationError):
        encode_raster_job(resolve("QL-700", "62"), blank_rows(length=length), SETTINGS)


def test_rows_must_have_the_printable_width() -> None:
    with pytest.raises(ImageValidationError):
        encode_raster_job(resolve("QL-700", "29"), blank_rows("62"), SETTINGS)


@pytest.mark.parametrize("rows", [b"\x00" * 696, "rows", 150, None])
def test_rows_must_be_a_sequence(rows: object) -> None:
    with pytest.raises(ConfigurationError):
        encode_raster_job(resolve("QL-700", "62"), rows, SETTINGS)  # type: ignore[arg-type]


def test_arguments_are_type_checked() -> None:
    with pytest.raises(ConfigurationError):
        encode_raster_job(object(), blank_rows(), SETTINGS)  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        encode_raster_job(resolve("QL-700", "62"), blank_rows(), object())  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        encode_prepared_image(object(), SETTINGS)  # type: ignore[arg-type]


def test_documented_framing_parameters() -> None:
    """The model data the framing uses, typed from raster-protocol.md §1.1 and §1.2."""
    ql700 = get_model("QL-700").commands
    ql820 = get_model("QL-820NWB").commands
    assert (ql700.invalidate_bytes, ql820.invalidate_bytes) == (200, 400)
    assert (ql700.command_mode_switch, ql820.command_mode_switch) == (False, True)
    assert (ql700.status_notification, ql820.status_notification) == (False, True)
    assert ql700.cut_every
    assert ql820.cut_every
    assert ql700.expanded_mode
    assert ql820.expanded_mode


# ---------------------------------------------------------------------------------------------
# Models added in issue #29
# ---------------------------------------------------------------------------------------------


def test_ql_1100_103_mm_by_hand() -> None:
    """R100-1296: 350 invalidate bytes, ESC i a 01, ESC i ! 00, ESC i z width 104 for 103 mm
    media (raster-protocol.md §2), M 00, and 162-byte lines (g 00 A2)."""
    rows = blank_rows("103", 301, "QL-1100")
    data = encode_raster_job(resolve("QL-1100", "103"), rows, SETTINGS)
    expected = (
        b"\x00" * 350
        + bytes.fromhex("1b 40 1b 69 61 01 1b 69 21 00")
        # flags 86, continuous, width 104 (0x68), length 0, 301 lines (0x012d), first page
        + bytes.fromhex("1b 69 7a 86 0a 68 00 2d 01 00 00 00 00")
        + CUT_EACH
        + MARGIN_35
        + NO_COMPRESSION
        + (bytes.fromhex("67 00 a2") + bytes(162)) * 301
        + b"\x1a"
    )
    assert data == expected


@pytest.mark.parametrize(
    ("model", "invalidate", "mode", "compression"),
    [
        ("QL-550", 200, False, False),
        ("QL-570", 200, False, False),
        ("QL-580N", 200, True, True),
        ("QL-650TD", 200, True, False),
        ("QL-1050", 350, True, True),
        ("QL-1060N", 200, True, True),
        ("QL-800", 400, True, False),
        ("QL-810W", 400, True, True),
        ("QL-1110NWB", 350, True, True),
    ],
)
def test_documented_framing_of_the_added_models(
    model: str, invalidate: int, mode: bool, compression: bool
) -> None:
    """raster-protocol.md §1.1, §1.2, §4.3: invalidate count, ESC i a and M per model."""
    combination = resolve(model, "12")
    settings = RasterJobSettings(orientation=LFM, cutter=CUT_EACH_LABEL, printer_recovery=True)
    rows = blank_rows("12", combination.model.capabilities.min_length_dots, model)
    data = encode_raster_job(combination, rows, settings)
    head = data[invalidate:]
    assert data[:invalidate] == bytes(invalidate)
    assert head.startswith(bytes.fromhex("1b 40"))
    assert (head[2:6] == bytes.fromhex("1b 69 61 01")) is mode
    notification = model in ("QL-800", "QL-810W", "QL-1110NWB")
    assert (bytes.fromhex("1b 69 21 00") in head[:16]) is notification
    line = bytes((0x67, 0x00, combination.model.family.raster_line_bytes))
    controls = head[: head.index(line)]
    assert controls.endswith(MARGIN_35 + NO_COMPRESSION) is compression
    assert controls.endswith(MARGIN_35) is not compression


# ---------------------------------------------------------------------------------------------
# Issue #31: every catalogued model, cutter commands per model, non-destructive feed
# ---------------------------------------------------------------------------------------------

ALL_MODELS = [model.identifier for model in list_models()]

# The cutter commands each model's reference defines (raster-protocol.md §6), typed by hand.
NO_ESC_I_A = {"QL-550", "QL-650TD"}
NO_ESC_I_K = {"QL-550"}


def cutter_codes(data: bytes) -> bytes:
    """The bytes between ESC i z (13 bytes) and ESC i d: ESC i M, A and K."""
    start = data.index(bytes.fromhex("1b 69 7a")) + 13
    return data[start : data.index(bytes.fromhex("1b 69 64"), start)]


def expected_cutter_codes(model: str, cutter: CutterSettings) -> bytes:
    codes = bytes.fromhex("1b 69 4d") + bytes([0x40 if cutter.auto_cut else 0x00])
    if cutter.auto_cut and model not in NO_ESC_I_A:
        assert cutter.cut_every is not None
        codes += bytes.fromhex("1b 69 41") + bytes([cutter.cut_every])
    if model not in NO_ESC_I_K:
        codes += bytes.fromhex("1b 69 4b") + bytes([0x08 if cutter.cut_at_end else 0x00])
    return codes


def min_rows(model: str, media: str = "62") -> list[bytes]:
    return blank_rows(media, get_model(model).capabilities.min_length_dots, model)


def test_every_catalogued_model_is_covered() -> None:
    assert len(ALL_MODELS) == 12
    assert {m for m in ALL_MODELS if not get_model(m).commands.cut_every} == NO_ESC_I_A
    assert {m for m in ALL_MODELS if not get_model(m).commands.expanded_mode} == NO_ESC_I_K


@pytest.mark.parametrize("model", ALL_MODELS)
def test_every_model_encodes_a_basic_continuous_job(model: str) -> None:
    """Acceptance (#31): one page of 62 mm continuous tape on each of the 12 models, with the
    catalogued orientation, cut after the label and the default margin."""
    combination = resolve(model, "62")
    width = combination.printable_area.width_dots
    length = combination.model.capabilities.min_length_dots
    image = Image.new("1", (width, length), 1)
    image.paste(0, (0, 0, 40, 24))
    prepared = prepare_image(image, combination)
    settings = RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True)
    data = encode_prepared_image(prepared, settings)
    commands = combination.model.commands
    assert data[: commands.invalidate_bytes] == bytes(commands.invalidate_bytes)
    assert data[commands.invalidate_bytes :].startswith(bytes.fromhex("1b 40"))
    count_at = data.index(bytes.fromhex("1b 69 7a")) + 7
    assert int.from_bytes(data[count_at : count_at + 4], "little") == length
    assert cutter_codes(data) == expected_cutter_codes(model, CUT_EACH_LABEL)
    line = bytes((0x67, 0x00, combination.model.family.raster_line_bytes))
    assert data.count(line) >= length
    assert data.endswith(b"\x1a")


@pytest.mark.parametrize("model", ALL_MODELS)
@pytest.mark.parametrize(
    "cutter",
    [
        CUT_EACH_LABEL,
        NO_CUT,
        CutterSettings(auto_cut=True, cut_every=1, cut_at_end=False),
    ],
    ids=["cut-each-label", "no-cut", "auto-each-no-end"],
)
def test_cutter_commands_follow_the_model(model: str, cutter: CutterSettings) -> None:
    """ESC i M on every model; ESC i A and ESC i K only where the reference defines them."""
    data = encode_raster_job(resolve(model, "62"), min_rows(model), settings_with(cutter))
    assert cutter_codes(data) == expected_cutter_codes(model, cutter)


def settings_with(cutter: CutterSettings) -> RasterJobSettings:
    return RasterJobSettings(orientation=LFM, cutter=cutter, printer_recovery=True)


def test_ql_550_framing_by_hand() -> None:
    """QL-550: 200 invalidate bytes, ESC @, no ESC i a, auto cut without ESC i A or ESC i K."""
    data = encode_raster_job(resolve("QL-550", "62"), min_rows("QL-550"), SETTINGS)
    expected = (
        QL700_HEAD
        # flags 86, continuous, 62 mm, 295 lines (0x0127), first page
        + bytes.fromhex("1b 69 7a 86 0a 3e 00 27 01 00 00 00 00")
        + bytes.fromhex("1b 69 4d 40")
        + MARGIN_35
        + (bytes.fromhex("67 00 5a") + bytes(90)) * 295
        + b"\x1a"
    )
    assert data == expected


def test_ql_650td_framing_by_hand() -> None:
    """QL-650TD: ESC i a 01, auto cut without ESC i A, cut at end with ESC i K, no M."""
    data = encode_raster_job(resolve("QL-650TD", "62"), min_rows("QL-650TD"), SETTINGS)
    expected = (
        QL700_HEAD
        + bytes.fromhex("1b 69 61 01")
        + bytes.fromhex("1b 69 7a 86 0a 3e 00 27 01 00 00 00 00")
        + bytes.fromhex("1b 69 4d 40 1b 69 4b 08")
        + MARGIN_35
        + (bytes.fromhex("67 00 5a") + bytes(90)) * 295
        + b"\x1a"
    )
    assert data == expected


@pytest.mark.parametrize("model", sorted(NO_ESC_I_A))
@pytest.mark.parametrize("every", [2, 255])
def test_cut_intervals_need_esc_i_a(model: str, every: int) -> None:
    cutter = CutterSettings(auto_cut=True, cut_every=every, cut_at_end=True)
    with pytest.raises(UnsupportedCapabilityError, match="ESC i A") as caught:
        encode_raster_job(resolve(model, "62"), min_rows(model), settings_with(cutter))
    assert caught.value.support is Support.UNSUPPORTED
    assert caught.value.capability == "cut every n labels"


@pytest.mark.parametrize("model", sorted(set(ALL_MODELS) - NO_ESC_I_A))
@pytest.mark.parametrize("every", [1, 2, 255])
def test_cut_intervals_are_encoded_where_documented(model: str, every: int) -> None:
    cutter = CutterSettings(auto_cut=True, cut_every=every, cut_at_end=False)
    data = encode_raster_job(resolve(model, "62"), min_rows(model), settings_with(cutter))
    assert cutter_codes(data) == bytes.fromhex("1b 69 4d 40 1b 69 41") + bytes(
        [every]
    ) + bytes.fromhex("1b 69 4b 00")


def test_ql_550_cut_at_end_without_auto_cut_is_rejected() -> None:
    """QL-550 has no ESC i K; only auto cut after every label cuts a single page's end."""
    cutter = CutterSettings(auto_cut=False, cut_at_end=True)
    with pytest.raises(UnsupportedCapabilityError, match="ESC i K") as caught:
        encode_raster_job(resolve("QL-550", "62"), min_rows("QL-550"), settings_with(cutter))
    assert caught.value.support is Support.UNSUPPORTED
    assert caught.value.capability == "cut at end"


@pytest.mark.parametrize("model", sorted(set(ALL_MODELS) - NO_ESC_I_K))
def test_cut_at_end_only_is_encoded_where_documented(model: str) -> None:
    cutter = CutterSettings(auto_cut=False, cut_at_end=True)
    data = encode_raster_job(resolve(model, "62"), min_rows(model), settings_with(cutter))
    assert cutter_codes(data) == bytes.fromhex("1b 69 4d 00 1b 69 4b 08")


def test_rejections_happen_before_any_pixel_is_read() -> None:
    cutter = CutterSettings(auto_cut=True, cut_every=3, cut_at_end=False)
    with pytest.raises(UnsupportedCapabilityError):
        encode_raster_job(resolve("QL-650TD", "62"), [b"bad"], settings_with(cutter))


@pytest.mark.parametrize("model", ALL_MODELS)
def test_feed_margin_changes_only_esc_i_d(model: str) -> None:
    """D27-NOFEED: the margin is the ESC i d value only. It adds, removes and changes no raster
    line, and the ESC i z line count stays the prepared length."""
    combination = resolve(model, "62")
    rows = [bytes([(x + y) % 3 == 0 for x in range(696)]) for y in range(len(min_rows(model)))]
    jobs = {
        margin: encode_raster_job(
            combination,
            rows,
            RasterJobSettings(cutter=CUT_EACH_LABEL, printer_recovery=True, margin_dots=margin),
        )
        for margin in (None, 35, 118, 1500)
    }
    assert jobs[None] == jobs[35]
    for margin, data in jobs.items():
        value = 35 if margin is None else margin
        encoded = bytes.fromhex("1b 69 64") + value.to_bytes(2, "little")
        assert data.count(encoded) == 1
        assert data.replace(encoded, MARGIN_35) == jobs[35]
        assert len(data) == len(jobs[35])


@pytest.mark.parametrize("model", ALL_MODELS)
@pytest.mark.parametrize("margin", [0, 34, 1501, 65535])
def test_feed_margin_outside_the_documented_range_is_rejected_not_clamped(
    model: str, margin: int
) -> None:
    settings = RasterJobSettings(cutter=NO_CUT, printer_recovery=True, margin_dots=margin)
    with pytest.raises(InvalidPrintOptionsError, match="35 to 1500"):
        encode_raster_job(resolve(model, "62"), min_rows(model), settings)
