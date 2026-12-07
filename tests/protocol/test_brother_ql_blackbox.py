"""Regression tests against the Brother QL black-box reference dataset (issue #27).

The dataset holds [B] observations of what 12 official Brother Linux driver sets emit. It is
neither a manufacturer specification [M] nor hardware verification [H]. The review, the
coordinates A1-A2 (confirmed by the laboratory, BR-Q18), the name mapping A3 and every
disposition are explained in
docs/archive/brother-ql/blackbox-reference.md; tests/support/brother_ql_blackbox.py holds the
executable review rules.

What is tested:

1. The fixture is the reviewed file, keeps ``review_required``, and is structurally complete,
   unique and internally consistent.
2. Every one of the 624 observations has exactly one disposition, and the totals and the list
   of conflicts are the reviewed ones.
3. Applicable geometry: for every implemented model and media (issue #29), Prent's catalogue,
   preparation and encoder, fed with independently generated images, reproduce the observed
   raster range, bit order and column order, and only under the orientation hypotheses named
   here.
4. Orientation (D27-ORI): ``H-RLM``, the implementation rule and every model's catalogued
   ``raster_orientation``, reproduces the OEM drivers' raster output on every implemented
   layout of all 12 models; ``H-LLM`` only on the symmetric ones, where the two are
   byte-identical.
   Since issue #35 the production encoder covers the die-cut and round observations of all 12
   models too (D35-FEED).
5. Applicable driver options: the cutter and feed settings change control codes only, never a
   raster line, as the drivers' "no-cut" and "feed-10mm" profiles do, on every model that has
   the observation (QL-550 since issue #31).
6. Compression (issue #33): on every model whose driver offers TIFF compression, Prent's
   compressed job selects mode 2 and its raster decodes, through an independent PackBits
   decoder, to exactly the uncompressed raster, as the drivers' "compressed" profile does;
   Prent compresses on exactly the models whose reference documents it.
7. Quality priority (issue #39): on all 12 models, Prent's quality-priority job differs from its
   speed-priority job only in bit 6 of ``ESC i z`` n1, ``86h`` becoming ``C6h`` on 62 mm
   continuous tape with printer recovery, and its raster is unchanged, as the drivers'
   "quality" profile leaves theirs; Prent offers quality priority on exactly the models whose
   reference defines the flag.
8. The catalogue and the review agree: a combination is supported exactly when the model's
   reference identifies the media; its raster geometry is the documented one, or the drivers'
   consistent output where the two differ (D29-OEM), and the documented discrepancies stay on
   record; pages the reference does not identify stay unknown; every supported combination of
   every model is covered by an applicable observation of that model's driver.
9. Multi-page jobs and copies (issue #37): for every multi-page observation of all 12 models,
   Prent's job for the labels and copies the sequence implies (A4) has exactly the observed page
   sequence, one page per label requested, ``0C`` between pages, ``1A`` at the end and n9 0 then
   1, on continuous and die-cut media, uncompressed and, where documented, compressed.

Deferred and excluded observations are only accounted for (2); they test nothing Prent does.
No test needs CUPS, a driver, a capture or a printer.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from brother_ql_blackbox import (
    COMPRESSION_DOCUMENTED,
    CONTINUOUS,
    DIE_CUT_ENCODER_REJECTS,
    DOCUMENTED_MEDIA,
    DOCUMENTED_PINS,
    ENCODER_REJECTS,
    FAMILIES,
    FIXTURE,
    FIXTURE_SHA256,
    HEAD_PINS,
    IMPLEMENTED_MEDIA,
    IMPLEMENTED_MODELS,
    OBSERVED_GEOMETRY,
    PRINTABLE_LENGTH,
    QUALITY_DOCUMENTED,
    BaselineObservation,
    DatasetError,
    Disposition,
    FunctionalObservation,
    Observation,
    Placement,
    Reason,
    copy_expansion,
    discrepancies,
    documented_pins,
    fixture_sha256,
    implemented,
    load,
    placement,
    review,
)
from brother_ql_job_parser import parse_job
from packbits_decoder import decode_raster_section
from PIL import Image

from prent import (
    CompressionMode,
    IncompatibleMediaError,
    PrintPriority,
    Rounding,
    Support,
    mm_to_dots,
)
from prent.drivers.brother_ql_raster import (
    CUT_EACH_LABEL,
    MEDIA_IDENTIFIERS,
    NO_CUT,
    ORIENTATION_HYPOTHESES,
    BrotherModel,
    CutterSettings,
    PreparedImage,
    RasterJobSettings,
    RasterOrientation,
    encode_prepared_image,
    encode_prepared_images,
    get_model,
    list_models,
    media_support,
    orientation_hypothesis,
    prepare_image,
    resolve,
)
from prent.drivers.brother_ql_raster.raster import pack_raster_line, raster_rows

DATASET = load()

# The reviewed totals (blackbox-reference.md §5). A regenerated dataset that changes them must be
# reviewed again before these numbers are updated.
EXPECTED_SECTIONS = {"baseline": 417, "functional": 153, "multipage": 54}
# Issue #29 activated 396 observations: 314 baseline D-NOT-IMPLEMENTED and 37 conflicting
# baseline observations (D29-OEM), and 45 functional ones. The 10 cross-reference conflicts
# are deferred: the model's reference does not identify those media. Issue #31 activated the
# 3 QL-550 no-cut observations: the encoder no longer rejects QL-550 jobs. Issue #33 activated
# the 21 compressed observations. Issue #37 activated the 54 multipage observations. Issue #39
# activated the 36 quality observations.
EXPECTED_DISPOSITIONS = {
    Disposition.APPLICABLE: 560,
    Disposition.DEFERRED: 28,
    Disposition.EXCLUDED: 36,
}
EXPECTED_REASONS = {
    ("baseline", Reason.A_GEOMETRY): 352,
    ("baseline", Reason.A_GEOMETRY_OEM): 37,
    ("baseline", Reason.D_UNDOCUMENTED): 10,
    ("baseline", Reason.D_NO_IDENTIFIER): 18,
    ("functional", Reason.A_RASTER_INVARIANT): 60,
    ("functional", Reason.A_COMPRESSION): 21,
    ("functional", Reason.A_QUALITY): 36,
    ("functional", Reason.X_MIRROR): 36,
    ("multipage", Reason.A_MULTIPAGE): 54,
}

# Every (model, laboratory media) pair whose driver output differs from the documentation, and
# how (blackbox-reference.md §6; findings BR-C02, BR-C04, BR-C22 to BR-C26). Kept on record
# after D29-OEM resolved them for raster geometry. BR-C21 (margin side) is resolved by D27-ORI:
# its 311 observations are supporting evidence, not discrepancies.
EXPECTED_DISCREPANCIES: dict[tuple[str, str], tuple[Reason, ...]] = {
    # BR-C22: 54x29 on the QL-800 family.
    **{(model, "54x29"): (Reason.C_PINS,) for model in ("QL-800", "QL-810W", "QL-820NWB")},
    # BR-C23 and BR-C24: printable length of 60x86 and 29x42.
    **{
        (model, media): (Reason.C_LENGTH,)
        for model in ("QL-800", "QL-810W", "QL-820NWB", "QL-1100", "QL-1110NWB")
        for media in ("60x86", "29x42")
    },
    # The same lengths from the QL-700 driver, which V6 does not document for these pages:
    # compared with the QL800 reference, the other 720-pin family.
    **{("QL-700", media): (Reason.C_LENGTH_XREF,) for media in ("60x86", "29x42")},
    # BR-C26: the V6-1296 drivers offer 103 mm pages with the 102 mm layout; only the QL1100
    # reference documents 103 mm (58 / 1200 / 38).
    **{
        (model, media): (Reason.C_PINS_XREF,)
        for model in ("QL-1050", "QL-1060N")
        for media in ("103X1", "103x164")
    },
    # BR-C25: 102 mm continuous on 1296-pin heads.
    **{
        (model, "102X1"): (Reason.C_PINS,)
        for model in ("QL-1050", "QL-1060N", "QL-1100", "QL-1110NWB")
    },
    # BR-C02 and BR-C04: the QL-1100 family uses the V6-1296 layout.
    **{
        (model, media): (Reason.C_PINS,)
        for model in ("QL-1100", "QL-1110NWB")
        for media in ("62X1", "62x29", "62x100", "23x23")
    },
}  # fmt: skip

FEED_10MM_DOTS = mm_to_dots(10, 300, rounding=Rounding.HALF_UP)  # 118 dots, an independent choice


def ident(observation: Observation) -> str:
    return observation.ident


def section(observation: Observation) -> str:
    if isinstance(observation, BaselineObservation):
        return "baseline"
    if isinstance(observation, FunctionalObservation):
        return "functional"
    return "multipage"


# ---------------------------------------------------------------------------------------------
# 1. Fixture identity, structure and internal consistency
# ---------------------------------------------------------------------------------------------


def test_fixture_is_the_reviewed_file() -> None:
    assert fixture_sha256() == FIXTURE_SHA256, (
        "the black-box fixture changed: review it again as described in "
        "docs/archive/brother-ql/blackbox-reference.md §2 before updating FIXTURE_SHA256"
    )


def test_review_requirement_is_kept() -> None:
    # Removing it needs explicit maintainer approval (issue #27).
    assert DATASET.review_required is True
    assert DATASET.schema_version == 1
    assert "not a hardware specification" in DATASET.note


def test_section_sizes() -> None:
    sizes = {
        "baseline": len(DATASET.baseline),
        "functional": len(DATASET.functional),
        "multipage": len(DATASET.multipage),
    }
    assert sizes == EXPECTED_SECTIONS
    assert len(DATASET.observations) == 624


def test_observation_keys_are_unique() -> None:
    baseline = Counter((o.model, o.media_name, o.pattern) for o in DATASET.baseline)
    functional = Counter((o.model, o.profile, o.pattern) for o in DATASET.functional)
    multipage = Counter((o.model, o.case) for o in DATASET.multipage)
    for counts in (baseline, functional, multipage):
        assert counts.most_common(1)[0][1] == 1


def test_baseline_is_complete() -> None:
    # Continuous pages carry three patterns, die-cut pages one; every documented media of
    # every model in the dataset is observed (models-and-media.md §4).
    patterns: dict[tuple[str, str], set[str]] = {}
    for o in DATASET.baseline:
        patterns.setdefault((o.model, o.media_name), set()).add(o.pattern)
    for (_, media_name), seen in patterns.items():
        continuous = media_name.endswith("X1")
        assert seen == ({"T01", "T02", "T03"} if continuous else {"T01"}), media_name
    for model, family in FAMILIES.items():
        observed = {o.media for o in DATASET.baseline if o.model == model}
        assert set(DOCUMENTED_PINS[family]) <= observed, model


def test_functional_profiles_are_complete() -> None:
    patterns: dict[tuple[str, str], set[str]] = {}
    for o in DATASET.functional:
        patterns.setdefault((o.model, o.profile), set()).add(o.pattern)
    assert all(seen == {"T01", "T02", "T03"} for seen in patterns.values())
    # mirror, no-cut and quality are observed on every driver set.
    for profile in ("mirror", "no-cut", "quality"):
        assert {m for m, p in patterns if p == profile} == set(FAMILIES)


@pytest.mark.parametrize("observation", DATASET.baseline, ids=ident)
def test_baseline_is_internally_consistent(observation: BaselineObservation) -> None:
    o = observation
    assert o.head_pins == HEAD_PINS[FAMILIES[o.model]]
    assert 0 <= o.first_active_bit <= o.last_active_bit < o.head_pins
    assert o.last_active_bit - o.first_active_bit + 1 == o.active_width
    assert o.active_height > 0
    assert o.observed_orientation == "mirror-horizontal"


def test_identical_captures_have_identical_observations() -> None:
    seen: dict[str, object] = {}
    for o in DATASET.observations:
        if isinstance(o, BaselineObservation):
            value: object = (
                o.media_name,
                o.pattern,
                o.head_pins,
                o.first_active_bit,
                o.last_active_bit,
                o.active_width,
                o.active_height,
            )
        elif isinstance(o, FunctionalObservation):
            value = (o.profile, o.pattern, o.observed_compression, o.raster_relationship)
        else:
            value = (o.case, o.observed_sequence)
        assert seen.setdefault(o.capture_sha256, value) == value, o.ident


def test_each_input_image_belongs_to_one_page_and_pattern() -> None:
    owners: dict[str, set[tuple[str, str]]] = {}
    for o in DATASET.baseline:
        owners.setdefault(o.input_png_sha256, set()).add((o.media_name, o.pattern))
    assert all(len(pages) == 1 for pages in owners.values())


@pytest.mark.parametrize("observation", DATASET.functional, ids=ident)
def test_functional_is_internally_consistent(observation: FunctionalObservation) -> None:
    o = observation
    assert (o.observed_compression == 2) == (o.profile == "compressed")
    assert (o.raster_relationship == "horizontal-mirror") == (o.profile == "mirror")
    if o.profile == "compressed":
        # The drivers offer TIFF compression only where the references document it
        # (raster-protocol.md §4.3). The converse is not inferred (D27-NOINFER).
        assert o.model in COMPRESSION_DOCUMENTED


def test_multipage_sequences() -> None:
    assert {o.observed_sequence for o in DATASET.multipage} == {"ABC", "AAA", "AABBCC"}


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(lambda raw: raw.pop("review_required"), id="missing-key"),
        pytest.param(
            lambda raw: raw["baseline_observations"][0].update(evidence="H"), id="not-black-box"
        ),
        pytest.param(
            lambda raw: raw["baseline_observations"][0].update(hardware_verified=True),
            id="claims-hardware",
        ),
        pytest.param(
            lambda raw: raw["functional_observations"][0].update(observed_compression=1),
            id="reserved-compression",
        ),
        pytest.param(
            lambda raw: raw["multipage_observations"][0].update(model="QL-9999"),
            id="unknown-model",
        ),
    ],
)
def test_loader_rejects_unreviewed_structure(
    tmp_path: Path, mutation: Callable[[dict[str, Any]], object]
) -> None:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    mutation(raw)
    path = tmp_path / "observations.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DatasetError):
        load(path)


# ---------------------------------------------------------------------------------------------
# 2. Dispositions
# ---------------------------------------------------------------------------------------------


def test_every_observation_has_one_disposition() -> None:
    dispositions = Counter(review(o).disposition for o in DATASET.observations)
    assert dispositions == EXPECTED_DISPOSITIONS
    assert sum(dispositions.values()) == 624


def test_reason_totals() -> None:
    reasons = Counter(
        (section(o), reason) for o in DATASET.observations for reason in review(o).reasons
    )
    assert reasons == EXPECTED_REASONS


def test_discrepancies_are_the_reviewed_ones() -> None:
    found = {(o.model, o.media_name): d for o in DATASET.baseline if (d := discrepancies(o))}
    assert found == EXPECTED_DISCREPANCIES
    # D29-OEM: none is left conflicting. Documented media take the driver geometry; the rest
    # are pages the model's reference does not identify.
    for o in DATASET.baseline:
        if discrepancies(o):
            assert review(o).reasons in ((Reason.A_GEOMETRY_OEM,), (Reason.D_UNDOCUMENTED,))


@pytest.mark.parametrize(
    ("raw", "bbox"),
    [
        (bytes.fromhex("8000"), (0, 0, 1, 1)),
        (bytes.fromhex("0100"), (7, 0, 8, 1)),
        (bytes.fromhex("0080"), (8, 0, 9, 1)),
    ],
)
def test_bit_numbering_is_the_laboratory_decoders(raw: bytes, bbox: tuple[int, ...]) -> None:
    # BR-Q18: the laboratory verified its decoder with Pillow, Image.frombytes("1", (16, 1), raw):
    # bit 0 is the MSB of the first byte (A1). These tests count positions the same way.
    assert Image.frombytes("1", (16, 1), raw).getbbox() == bbox
    assert line_range(raw) == (bbox[0], bbox[2] - 1)


def test_no_driver_puts_the_left_margin_at_bit_zero() -> None:
    # BR-C21, resolved by D27-ORI: on every documented asymmetric layout, in all 12 driver sets,
    # Brother's "right" margin is at raster bit 0 (A1). Not one observation has the "left" one.
    placements = Counter(
        placement(o, pins) for o in DATASET.baseline if (pins := documented_pins(o)) is not None
    )
    assert placements == {Placement.RIGHT: 311, Placement.SYMMETRIC: 51, Placement.NEITHER: 27}


def test_documented_tables_match_the_prent_catalogue() -> None:
    # The review compares observations with the same values Prent implements.
    checked = 0
    for model in IMPLEMENTED_MODELS:
        family = FAMILIES[model]
        assert get_model(model).family.name == family
        assert get_model(model).family.head_pins == HEAD_PINS[family]
        for media in IMPLEMENTED_MEDIA:
            if not implemented(model, media):
                continue
            geometry = resolve(model, media).geometry
            pins = geometry.pins
            layout = (pins.left_margin_pins, pins.print_pins, pins.right_margin_pins)
            length = geometry.printable_area.length_dots
            documented = (DOCUMENTED_PINS[family][media], PRINTABLE_LENGTH.get(media))
            if media in OBSERVED_GEOMETRY[family]:
                # D29-OEM: the catalogue differs from the documentation, which stays on record.
                assert (layout, length) != documented
                continue
            assert (layout, length) == documented
            checked += 1
    assert checked == 208


# ---------------------------------------------------------------------------------------------
# 3 and 4. Geometry, bit order and orientation of the implemented combinations
# ---------------------------------------------------------------------------------------------

GEOMETRY_CASES = [
    o for o in DATASET.baseline if o.media is not None and implemented(o.model, o.media)
]


def probe_image(width: int, length: int) -> Image.Image:
    """An independent input: row 0 has only column 0 black, every other row is black.

    The black rows show the print-area range; row 0 shows where logical column 0 lands.
    """
    image = Image.new("1", (width, length), 0)
    image.paste(1, (1, 0, width, 1))
    return image


def line_range(line: bytes) -> tuple[int, int] | None:
    """First and last set bit position, counted MSB first from the first byte (A1)."""
    value = int.from_bytes(line, "big")
    if not value:
        return None
    bits = 8 * len(line)
    return bits - value.bit_length(), bits - (value & -value).bit_length()


def raster_metrics(lines: Sequence[bytes]) -> tuple[int, int, int, int]:
    """``(first, last, height, column 0)`` in the dataset's terms, from raster line data."""
    ranges = [r for line in lines if (r := line_range(line)) is not None]
    column_zero = line_range(lines[0])
    assert column_zero is not None
    assert column_zero[0] == column_zero[1]
    return (
        min(r[0] for r in ranges),
        max(r[1] for r in ranges),
        len(ranges),
        column_zero[0],
    )


def observed_metrics(o: BaselineObservation) -> tuple[int, int, int, int]:
    # A2: mirror-horizontal puts the input's column 0 at the last active bit.
    return (o.first_active_bit, o.last_active_bit, o.active_height, o.last_active_bit)


def prepared_probe(o: BaselineObservation) -> PreparedImage:
    assert o.media is not None
    combination = resolve(o.model, o.media)
    length = o.active_height
    prepared = prepare_image(
        probe_image(combination.printable_area.width_dots, length), combination
    )
    assert prepared.padding_dots == 0  # every observed length is at least the minimum
    return prepared


def packed_lines(prepared: PreparedImage, orientation: RasterOrientation) -> Iterator[bytes]:
    combination = prepared.combination
    cache: dict[bytes, bytes] = {}
    for row in raster_rows(prepared):
        if row not in cache:
            cache[row] = pack_raster_line(
                row,
                layout=combination.geometry.pins,
                family=combination.model.family,
                orientation=orientation,
            )
        yield cache[row]


def job_raster_lines(job: bytes, count: int, model: BrotherModel) -> list[bytes]:
    """The data of the *count* ``g`` lines that precede the final ``1A`` of a job."""
    data_bytes = model.family.raster_line_bytes
    size = 3 + data_bytes  # g 00 n + n data bytes, uncompressed
    assert job[-1:] == b"\x1a"
    block = job[-1 - count * size : -1]
    lines = [block[i : i + size] for i in range(0, len(block), size)]
    assert all(line[:3] == bytes((0x67, 0x00, data_bytes)) for line in lines)
    return [line[3:] for line in lines]


def cutting(model: BrotherModel) -> CutterSettings:
    """Cut after each label: one setting for every model since issue #31. The encoder omits
    ``ESC i A`` on QL-550 and QL-650TD and ``ESC i K`` on QL-550, where they are not defined."""
    return CUT_EACH_LABEL


@cache
def consistent_hypotheses(o: BaselineObservation) -> frozenset[str]:
    prepared = prepared_probe(o)
    expected = observed_metrics(o)
    return frozenset(
        hypothesis.name
        for hypothesis in ORIENTATION_HYPOTHESES
        if raster_metrics(list(packed_lines(prepared, hypothesis))) == expected
    )


def is_symmetric(o: BaselineObservation) -> bool:
    assert o.media is not None
    pins = resolve(o.model, o.media).geometry.pins
    return pins.left_margin_pins == pins.right_margin_pins


@pytest.mark.parametrize("observation", GEOMETRY_CASES, ids=ident)
def test_prent_reproduces_observed_geometry(observation: BaselineObservation) -> None:
    """Prent reproduces the observation under exactly the hypotheses named here.

    Width and bit order leave only MSB first; the mirrored input leaves column 0 at the
    last-byte end; the margin at bit 0 is Brother's "right" one wherever the margins differ.
    """
    consistent = consistent_hypotheses(observation)
    assert consistent == ({"H-LLM", "H-RLM"} if is_symmetric(observation) else {"H-RLM"})


ENCODER_CASES = [
    o
    for o in GEOMETRY_CASES
    if o.model not in ENCODER_REJECTS
    and (o.media in CONTINUOUS or o.model not in DIE_CUT_ENCODER_REJECTS)
]


def test_encoder_cases_are_the_reviewed_ones() -> None:
    # 234 continuous observations on all 12 models (#31) and, since issue #35, 155 die-cut and
    # round observations, also on all 12 models (D35-FEED).
    continuous = [o for o in ENCODER_CASES if o.media in CONTINUOUS]
    fixed = [o for o in ENCODER_CASES if o.media not in CONTINUOUS]
    assert (len(continuous), len(fixed)) == (234, 155)
    assert {o.model for o in fixed} == IMPLEMENTED_MODELS - DIE_CUT_ENCODER_REJECTS


def test_die_cut_encoder_rejects_exactly_the_unresolved_margins() -> None:
    unresolved = {
        model.identifier
        for model in list_models()
        if not isinstance(model.die_cut_margin_dots, int)
    }
    assert unresolved == DIE_CUT_ENCODER_REJECTS


@pytest.mark.parametrize("observation", ENCODER_CASES, ids=ident)
def test_production_encoder_reproduces_observed_geometry(observation: BaselineObservation) -> None:
    # End to end through the job encoder, on all 12 models (#31) for continuous media and, since
    # #35, for die-cut and round media on all 12 models (D35-FEED). The die-cut
    # job's line count is the printable length, which the observation's height confirms.
    prepared = prepared_probe(observation)
    model = prepared.combination.model
    for name in consistent_hypotheses(observation):
        settings = RasterJobSettings(
            orientation=orientation_hypothesis(name), cutter=cutting(model), printer_recovery=True
        )
        job = encode_prepared_image(prepared, settings)
        lines = job_raster_lines(job, prepared.length_dots, model)
        assert raster_metrics(lines) == observed_metrics(observation)
    # Without a hypothesis the encoder applies the model's catalogued rule, H-RLM (D27-ORI).
    default = RasterJobSettings(cutter=cutting(model), printer_recovery=True)
    job = encode_prepared_image(prepared, default)
    lines = job_raster_lines(job, prepared.length_dots, model)
    assert raster_metrics(lines) == observed_metrics(observation)


@pytest.mark.parametrize("observation", GEOMETRY_CASES, ids=ident)
def test_implementation_rule_reproduces_the_drivers(observation: BaselineObservation) -> None:
    """``H-RLM`` (D27-ORI) reproduces every implemented layout of the OEM drivers; ``H-LLM``
    only the symmetric ones, where the two give identical bytes.

    The OEM driver's raster output is the reference (D27-ORI): physical prints are integration
    tests, not part of this check.
    """
    consistent = consistent_hypotheses(observation)
    assert "H-RLM" in consistent
    assert ("H-LLM" in consistent) is is_symmetric(observation)
    assert review(observation).disposition is Disposition.APPLICABLE


@pytest.mark.parametrize("observation", GEOMETRY_CASES, ids=ident)
def test_catalogued_orientation_reproduces_the_drivers(observation: BaselineObservation) -> None:
    """Every implemented model carries D27-ORI's rule, and it reproduces its driver's output."""
    prepared = prepared_probe(observation)
    orientation = prepared.combination.model.raster_orientation
    assert orientation is not None
    assert orientation.name == "H-RLM"
    lines = list(packed_lines(prepared, orientation))
    assert raster_metrics(lines) == observed_metrics(observation)


# ---------------------------------------------------------------------------------------------
# 5. Driver options that leave the raster unchanged
# ---------------------------------------------------------------------------------------------

INVARIANT_CASES = [
    o for o in DATASET.functional if review(o).reasons == (Reason.A_RASTER_INVARIANT,)
]


def asymmetric_label(width: int, length: int) -> Image.Image:
    """An independent 62 mm input with no symmetry: a diagonal and a solid corner block."""
    image = Image.new("1", (width, length), 1)
    for y in range(length):
        image.putpixel((y * (width - 1) // (length - 1), y), 0)
    image.paste(0, (0, 0, 40, 24))
    return image


@pytest.mark.parametrize("observation", INVARIANT_CASES, ids=ident)
def test_option_changes_control_codes_only(observation: FunctionalObservation) -> None:
    assert observation.raster_relationship == "unchanged"
    assert observation.observed_compression == 0
    combination = resolve(observation.model, "62")
    model = combination.model
    prepared = prepare_image(
        asymmetric_label(combination.printable_area.width_dots, model.capabilities.min_length_dots),
        combination,
    )
    for hypothesis in ORIENTATION_HYPOTHESES:
        baseline = RasterJobSettings(
            orientation=hypothesis, cutter=cutting(model), printer_recovery=True
        )
        if observation.profile == "no-cut":
            variant = replace(baseline, cutter=NO_CUT)
        else:
            assert observation.profile == "feed-10mm"
            variant = replace(baseline, margin_dots=FEED_10MM_DOTS)
        reference = encode_prepared_image(prepared, baseline)
        changed = encode_prepared_image(prepared, variant)
        assert changed != reference
        lines = prepared.length_dots
        assert job_raster_lines(changed, lines, model) == job_raster_lines(reference, lines, model)


# ---------------------------------------------------------------------------------------------
# 6. Compression (issue #33)
# ---------------------------------------------------------------------------------------------

COMPRESSION_CASES = [o for o in DATASET.functional if review(o).reasons == (Reason.A_COMPRESSION,)]


def compression_label(width: int, length: int) -> Image.Image:
    """An independent input with every kind of raster line: the asymmetric label, a white band
    (blank lines, sent as Z), a black band and a band of seeded noise (incompressible)."""
    image = asymmetric_label(width, length)
    image.paste(1, (0, 40, width, 60))
    image.paste(0, (0, 60, width, 70))
    noise = random.Random(33)  # noqa: S311 - seeded, deterministic test data
    for y in range(70, 80):
        for x in range(width):
            image.putpixel((x, y), noise.getrandbits(1))
    return image


def test_compression_cases_are_the_reviewed_ones() -> None:
    assert len(COMPRESSION_CASES) == 21
    assert {o.model for o in COMPRESSION_CASES} == COMPRESSION_DOCUMENTED
    assert all(o.profile == "compressed" for o in COMPRESSION_CASES)


def test_prent_compresses_exactly_where_the_reference_documents_it() -> None:
    """D27-NOINFER both ways: the catalogue's SUPPORTED set is the documented one, not the
    drivers' option list, and every documented model has a driver observation."""
    supported = {
        model.identifier
        for model in list_models()
        if model.capabilities.compression is Support.SUPPORTED
    }
    assert supported == COMPRESSION_DOCUMENTED
    for model in list_models():
        assert model.commands.select_compression is (model.identifier in supported)


@pytest.mark.parametrize("observation", COMPRESSION_CASES, ids=ident)
def test_compression_preserves_the_raster(observation: FunctionalObservation) -> None:
    assert observation.observed_compression == 2
    assert observation.raster_relationship == "unchanged"
    combination = resolve(observation.model, "62")
    model = combination.model
    line_bytes = model.family.raster_line_bytes
    prepared = prepare_image(
        compression_label(
            combination.printable_area.width_dots, model.capabilities.min_length_dots
        ),
        combination,
    )
    lines = prepared.length_dots
    for mode in (CompressionMode.PREFERRED, CompressionMode.REQUIRED):
        reference_settings = RasterJobSettings(cutter=cutting(model), printer_recovery=True)
        reference = encode_prepared_image(prepared, reference_settings)
        compressed = encode_prepared_image(prepared, replace(reference_settings, compression=mode))
        # The control codes differ only in the compression mode: M 00 becomes M 02.
        control = reference[: len(reference) - 1 - lines * (3 + line_bytes)]
        assert control.endswith(bytes.fromhex("4d 00"))
        assert compressed.startswith(control[:-2] + bytes.fromhex("4d 02"))
        decoded, raw = decode_raster_section(compressed[len(control) :], line_bytes)
        assert decoded == job_raster_lines(reference, lines, model)
        assert len(compressed) < len(reference)
        blank = [line for line in decoded if not any(line)]
        assert blank
        assert raw.count(b"Z") == len(blank)


# ---------------------------------------------------------------------------------------------
# 7. Quality priority (issue #39)
# ---------------------------------------------------------------------------------------------

QUALITY_CASES = [o for o in DATASET.functional if review(o).reasons == (Reason.A_QUALITY,)]
SPEED_FLAGS_62 = 0x86  # ESC i z n1 on 62 mm continuous with printer recovery [B]
QUALITY_FLAGS_62 = 0xC6


def test_quality_cases_are_the_reviewed_ones() -> None:
    assert len(QUALITY_CASES) == 36
    assert {o.model for o in QUALITY_CASES} == QUALITY_DOCUMENTED == IMPLEMENTED_MODELS
    assert all(o.profile == "quality" for o in QUALITY_CASES)


def test_prent_offers_quality_exactly_where_the_reference_defines_it() -> None:
    supported = {
        model.identifier
        for model in list_models()
        if model.capabilities.quality_priority is Support.SUPPORTED
    }
    assert supported == QUALITY_DOCUMENTED


@pytest.mark.parametrize("observation", QUALITY_CASES, ids=ident)
def test_quality_priority_preserves_the_raster(observation: FunctionalObservation) -> None:
    """Quality sets bit 6 of n1 (86h becomes C6h) and changes nothing else: no other byte, no
    raster line, line count or resolution, under every orientation hypothesis and, where
    documented, compressed."""
    assert observation.observed_compression == 0
    assert observation.raster_relationship == "unchanged"
    combination = resolve(observation.model, "62")
    model = combination.model
    line_bytes = model.family.raster_line_bytes
    prepared = prepare_image(
        compression_label(
            combination.printable_area.width_dots, model.capabilities.min_length_dots
        ),
        combination,
    )
    modes = [CompressionMode.DISABLED]
    if model.capabilities.compression is Support.SUPPORTED:
        modes.append(CompressionMode.REQUIRED)
    for hypothesis in ORIENTATION_HYPOTHESES:
        for mode in modes:
            speed_settings = RasterJobSettings(
                orientation=hypothesis,
                cutter=cutting(model),
                printer_recovery=True,
                compression=mode,
            )
            quality_settings = replace(speed_settings, priority=PrintPriority.QUALITY)
            speed = encode_prepared_image(prepared, speed_settings)
            quality = encode_prepared_image(prepared, quality_settings)
            speed_page = parse_job(speed, line_bytes).pages[0]
            quality_page = parse_job(quality, line_bytes).pages[0]
            assert speed_page.print_information[3] == SPEED_FLAGS_62
            assert quality_page.print_information[3] == QUALITY_FLAGS_62
            offset = speed.index(speed_page.print_information) + 3
            assert quality == speed[:offset] + bytes((QUALITY_FLAGS_62,)) + speed[offset + 1 :]
            assert quality_page.lines == speed_page.lines
            assert quality_page.line_count == prepared.length_dots
            for command in quality_page.commands:
                if command.startswith(b"\x1b\x69\x4b"):
                    assert command[3] & 0x40 == 0  # ESC i K high resolution stays off


# ---------------------------------------------------------------------------------------------
# 8. Catalogue and review agree (issue #29)
# ---------------------------------------------------------------------------------------------

ALL_MEDIA = [entry.identifier for entry in MEDIA_IDENTIFIERS]


def test_catalogue_implements_exactly_the_dataset_models() -> None:
    assert {model.identifier for model in list_models()} == IMPLEMENTED_MODELS
    for model in list_models():
        assert model.family.observed_geometry == OBSERVED_GEOMETRY[model.family.name]


@pytest.mark.parametrize("model", sorted(IMPLEMENTED_MODELS))
def test_supported_exactly_where_the_review_finds_it_implemented(model: str) -> None:
    for media in ALL_MEDIA:
        support = media_support(model, media)
        assert (support is Support.SUPPORTED) is implemented(model, media), media


def test_driver_geometry_is_used_only_where_the_documentation_differs() -> None:
    # D29-OEM applies to consistent, model-specific driver output that differs from the
    # documentation; every other combination keeps documented geometry.
    differing = {(FAMILIES[o.model], o.media) for o in DATASET.baseline if discrepancies(o)}
    observed = {(f, m) for f, media in OBSERVED_GEOMETRY.items() for m in media}
    documented = {(f, m) for f, m in differing if m in DOCUMENTED_MEDIA[f]}
    assert observed == documented


@pytest.mark.parametrize(
    ("model", "media"),
    [
        ("QL-1050", "103"),
        ("QL-1050", "103x164"),
        ("QL-1060N", "103"),
        ("QL-1060N", "103x164"),
        ("QL-700", "29x42"),
        ("QL-700", "60x86"),
    ],
)
def test_pages_the_reference_does_not_identify_stay_unknown(model: str, media: str) -> None:
    """BR-C26 and the QL-700 driver's 29x42 and 60x86 pages: the drivers' raster geometry is
    observed, but the model's reference does not identify the media (D27-NOINFER, D7-Q05)."""
    assert media_support(model, media) is Support.UNKNOWN
    with pytest.raises(IncompatibleMediaError):
        resolve(model, media)


@pytest.mark.parametrize("model", sorted(IMPLEMENTED_MODELS))
def test_every_supported_combination_is_observed(model: str) -> None:
    # No geometry is inherited from another model: each supported combination is reproduced
    # from the model's own driver output (V-6 notes which driver sets share bytes).
    applicable = {
        o.media
        for o in DATASET.baseline
        if o.model == model and review(o).disposition is Disposition.APPLICABLE
    }
    supported = {m for m in ALL_MEDIA if media_support(model, m) is Support.SUPPORTED}
    assert supported == applicable


# ---------------------------------------------------------------------------------------------
# 9. Multi-page jobs and copies (issue #37)
# ---------------------------------------------------------------------------------------------

MULTIPAGE_CASES = [o for o in DATASET.multipage if review(o).reasons == (Reason.A_MULTIPAGE,)]


@pytest.mark.parametrize(
    ("sequence", "expansion"),
    [
        ("A", (1, 1)),
        ("ABC", (3, 1)),
        ("AAA", (1, 3)),
        ("AABBCC", (3, 2)),
        ("ABCABC", None),  # collated: not D27-COPY's order
        ("AABC", None),  # unequal copies
        ("ABA", None),  # a label after another has begun
        ("", None),
    ],
)
def test_copy_expansion_rule(sequence: str, expansion: tuple[int, int] | None) -> None:
    assert copy_expansion(sequence) == expansion


def test_multipage_cases_are_the_reviewed_ones() -> None:
    # All 54 exported sequences are D27-COPY's label-major order; none is excluded.
    assert len(MULTIPAGE_CASES) == len(DATASET.multipage) == 54
    assert {o.model for o in MULTIPAGE_CASES} == IMPLEMENTED_MODELS
    expansions = Counter(copy_expansion(o.observed_sequence) for o in MULTIPAGE_CASES)
    assert expansions == {(3, 1): 45, (1, 3): 4, (3, 2): 5}


def multipage_label(width: int, length: int, mark: int) -> Image.Image:
    """An independent input for label *mark*: a black block whose column and length depend on
    the mark, so that no two labels share a raster line."""
    image = Image.new("1", (width, length), 1)
    image.paste(0, (8 * mark, 0, 8 * mark + 40, 12 + 4 * mark))
    return image


def page_sequence(data: bytes, labels: dict[tuple[bytes, ...], str], line_bytes: int) -> str:
    job = parse_job(data, line_bytes)
    pages = job.pages
    assert [page.page_flag for page in pages] == [0] + [1] * (len(pages) - 1)
    assert all(page.line_count == len(page.lines) for page in pages)
    return "".join(labels[page.lines] for page in pages)


@pytest.mark.parametrize("observation", MULTIPAGE_CASES, ids=ident)
def test_prent_reproduces_the_observed_page_sequence(observation: Observation) -> None:
    """The case's input is not exported (A4): the labels and copies are those the sequence
    implies. The media is not exported either, so continuous 62 mm and die-cut 62x29, which
    every model supports, are both encoded."""
    assert not isinstance(observation, (BaselineObservation, FunctionalObservation))
    sequence = observation.observed_sequence
    expansion = copy_expansion(sequence)
    assert expansion is not None
    count, copies = expansion
    modes = [CompressionMode.DISABLED]
    if observation.model in COMPRESSION_DOCUMENTED:
        modes.append(CompressionMode.REQUIRED)
    for media in ("62", "62x29"):
        combination = resolve(observation.model, media)
        model = combination.model
        area = combination.printable_area
        length = area.length_dots or model.capabilities.min_length_dots
        prepared = [
            prepare_image(multipage_label(area.width_dots, length, mark), combination)
            for mark in range(count)
        ]
        for mode in modes:
            settings = RasterJobSettings(
                cutter=cutting(model), printer_recovery=True, compression=mode
            )
            # Each label's own single-page raster identifies it in the multi-page job.
            labels = {
                parse_job(encode_prepared_image(image, settings), model.family.raster_line_bytes)
                .pages[0]
                .lines: letter
                for image, letter in zip(prepared, "ABC", strict=False)
            }
            assert len(labels) == count
            data = encode_prepared_images(prepared, settings, copies=copies)
            observed = page_sequence(data, labels, model.family.raster_line_bytes)
            assert observed == sequence
            assert len(observed) == count * copies
