"""Loader, validation and review rules for the Brother QL black-box reference dataset (#27).

The dataset ``tests/fixtures/brother_ql/blackbox/observations.json`` was exported by Prent's
private black-box laboratory from 12 official Brother Linux driver sets. It holds [B]
observations of what those drivers emit: never hardware verification [H], never a manufacturer
specification [M]. Its provenance, interpretation and review are in
``docs/archive/brother-ql/blackbox-reference.md``; this module is the executable form of that
review:

- :func:`load` parses the file strictly (schema version 1) into typed observations;
- the documented tables below restate
``docs/archive/brother-ql/model-and-media-investigation.md`` §4, §6.2
  and §6.3 (documented values [M], under provenance decision 5), so that every observation can
  be compared with the documentation, not with itself;
- :func:`review` gives each of the 624 observations exactly one disposition with its reasons.

Coordinates (blackbox-reference.md §3; BR-Q18, confirmed by the laboratory 2026-12-06):

- A1: bit positions count along the uncompressed raster line in transmission order, position
  0 being the most significant bit of the first data byte.
- A2: ``mirror-horizontal`` reverses the image columns, not the raster row order: the input
  image's column 0 lies at ``last_active_bit``.
- A3 (a name correspondence, not confirmed by the export): the laboratory's media and model
  names map to Prent identifiers as in
  :data:`MEDIA_NAMES` and :data:`MODEL_NAMES` (a name correspondence [D], BR-Q02).

Test support only: nothing here is imported by ``src/prent``.
"""

from __future__ import annotations

import enum
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "brother_ql"
    / "blackbox"
    / "observations.json"
)

FIXTURE_SHA256 = "69b4b23557b8cabd015fd93c70d1c5669c168b43cf2f57ccfdb425318032fddf"
"""SHA-256 of the reviewed fixture file. A regenerated dataset changes it: review it again."""

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------------------------
# Names (assumption A3)
# ---------------------------------------------------------------------------------------------

MODEL_NAMES: Mapping[str, str] = MappingProxyType(
    {
        "QL-550": "QL-550",
        "QL-570": "QL-570",
        "QL-580N": "QL-580N",
        "QL-650TD": "QL-650TD",
        "QL700": "QL-700",
        "QL-1050": "QL-1050",
        "QL-1060N": "QL-1060N",
        "QL800": "QL-800",
        "QL810W": "QL-810W",
        "QL820NWB": "QL-820NWB",
        "QL-1100": "QL-1100",
        "QL-1110NWB": "QL-1110NWB",
    }
)
"""Laboratory model name to Prent model identifier. The export spells four names without the
hyphen (finding V-1)."""

MEDIA_NAMES: Mapping[str, str | None] = MappingProxyType(
    {
        "12X1": "12",
        "29X1": "29",
        "38X1": "38",
        "50X1": "50",
        "54X1": "54",
        "62X1": "62",
        "102X1": "102",
        "103X1": "103",
        "90X1": None,  # 90 mm continuous: no compatibility identifier
        "12Dia": "d12",
        "24Dia": "d24",
        "58Dia": "d58",
        "17x54": "17x54",
        "17x87": "17x87",
        "23x23": "23x23",
        "29x42": "29x42",
        "29x90": "29x90",
        "38x90": None,  # 38 x 90 mm: no identifier; never read as 39x90 (BR-Q02)
        "39x48": "39x48",
        "52x29": "52x29",
        "54x29": "54x29",
        "60x86": "60x86",
        "62x29": "62x29",
        "62x100": "62x100",
        "102x51": "102x51",
        "102x152": "102x152",
        "103x164": "103x164",
    }
)
"""Laboratory media (page) name to Prent media identifier, or ``None`` without one."""

CONTINUOUS = frozenset({"12", "29", "38", "50", "54", "62", "102", "103"})

# ---------------------------------------------------------------------------------------------
# Documented values [M] (models-and-media.md §1, §4, §6.2, §6.3)
# ---------------------------------------------------------------------------------------------

FAMILIES: Mapping[str, str] = MappingProxyType(
    {
        "QL-550": "V6-720",
        "QL-570": "V6-720",
        "QL-580N": "V6-720",
        "QL-650TD": "V6-720",
        "QL-700": "V6-720",
        "QL-1050": "V6-1296",
        "QL-1060N": "V6-1296",
        "QL-800": "R101-720",
        "QL-810W": "R101-720",
        "QL-820NWB": "R101-720",
        "QL-1100": "R100-1296",
        "QL-1110NWB": "R100-1296",
    }
)
"""Head family of each model in the dataset (models-and-media.md §1)."""

HEAD_PINS: Mapping[str, int] = MappingProxyType(
    {"V6-720": 720, "V6-1296": 1296, "R101-720": 720, "R100-1296": 1296}
)

_V6_720_MEDIA = frozenset(
    {
        "12", "29", "38", "50", "54", "62",
        "17x54", "17x87", "23x23", "29x90", "39x48", "52x29", "62x29", "62x100",
        "d12", "d24", "d58",
    }
)  # fmt: skip

DOCUMENTED_MEDIA: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "V6-720": _V6_720_MEDIA,
        "V6-1296": _V6_720_MEDIA | {"102", "102x51", "102x152"},
        "R101-720": _V6_720_MEDIA | {"29x42", "60x86", "54x29"},
        "R100-1296": _V6_720_MEDIA
        | {"102", "103", "29x42", "60x86", "102x51", "102x152", "103x164"},
    }
)
"""Media each family's reference lists (models-and-media.md §4). QL-1115NWB is not in the
dataset, so its exclusions do not matter here."""

Pins = tuple[int, int, int]
"""Documented left margin, print area and right margin pins [M]."""

_PINS_720: dict[str, Pins] = {
    "12": (585, 106, 29),
    "29": (408, 306, 6),
    "38": (295, 413, 12),
    "50": (154, 554, 12),
    "54": (130, 590, 0),
    "62": (12, 696, 12),
    "17x54": (555, 165, 0),
    "17x87": (555, 165, 0),
    "23x23": (442, 236, 42),
    "29x42": (408, 306, 6),
    "29x90": (408, 306, 6),
    "39x48": (289, 425, 6),
    "52x29": (142, 578, 0),
    "54x29": (59, 602, 59),
    "60x86": (24, 672, 24),
    "62x29": (12, 696, 12),
    "62x100": (12, 696, 12),
    "d12": (513, 94, 113),
    "d24": (442, 236, 42),
    "d58": (51, 618, 51),
}
_PINS_V6_1296: dict[str, Pins] = {
    "12": (1116, 106, 74),
    "29": (940, 306, 50),
    "38": (827, 413, 56),
    "50": (686, 554, 56),
    "54": (662, 590, 44),
    "62": (544, 696, 56),
    "102": (76, 1164, 56),
    "17x54": (1087, 165, 44),
    "17x87": (1087, 165, 44),
    "23x23": (976, 236, 84),
    "29x90": (940, 306, 50),
    "39x48": (821, 425, 50),
    "52x29": (674, 578, 44),
    "62x29": (544, 696, 56),
    "62x100": (544, 696, 56),
    "102x51": (76, 1164, 56),
    "102x152": (76, 1164, 56),
    "d12": (1046, 94, 156),
    "d24": (975, 236, 85),
    "d58": (584, 618, 94),
}
_PINS_R100_1296: dict[str, Pins] = {
    **_PINS_V6_1296,
    "62": (544, 696, 44),  # sums to 1284 (BR-C02)
    "62x29": (554, 696, 56),  # sums to 1306 (BR-C02)
    "62x100": (554, 696, 56),  # sums to 1306 (BR-C02)
    "23x23": (975, 236, 85),  # V6: 976 / 236 / 84 (BR-C04)
    "29x42": (940, 306, 50),
    "60x86": (556, 672, 68),
    "103": (58, 1200, 38),
    "103x164": (58, 1200, 38),
}

DOCUMENTED_PINS: Mapping[str, Mapping[str, Pins]] = MappingProxyType(
    {
        "V6-720": MappingProxyType({k: v for k, v in _PINS_720.items() if k in _V6_720_MEDIA}),
        "V6-1296": MappingProxyType(_PINS_V6_1296),
        "R101-720": MappingProxyType(_PINS_720),
        "R100-1296": MappingProxyType(_PINS_R100_1296),
    }
)
"""Documented pin layouts per family (models-and-media.md §6.2)."""

PRINTABLE_LENGTH: Mapping[str, int] = MappingProxyType(
    {
        "17x54": 566,
        "17x87": 956,
        "23x23": 202,
        "29x42": 425,
        "29x90": 991,
        "39x48": 495,
        "52x29": 271,
        "54x29": 271,
        "60x86": 954,
        "62x29": 271,
        "62x100": 1109,
        "102x51": 526,
        "102x152": 1660,
        "103x164": 1822,
        "d12": 94,
        "d24": 236,
        "d58": 618,
    }
)
"""Documented printable length of die-cut and round labels, in dots (models-and-media.md §6.3).
The same in every reference that lists the media."""

COMPRESSION_DOCUMENTED: frozenset[str] = frozenset(
    {"QL-580N", "QL-1050", "QL-1060N", "QL-810W", "QL-820NWB", "QL-1100", "QL-1110NWB"}
)
"""Dataset models whose reference documents TIFF compression on every interface
(raster-protocol.md §4.3). QL-650TD (serial only) and QL-570 (BR-C13) are not in it. Prent
compresses on exactly these models (issue #33)."""

QUALITY_DOCUMENTED: frozenset[str] = frozenset(FAMILIES)
"""Dataset models whose reference defines the print-quality priority flag (``40h``) of ``ESC i z``
n1: all 12, because V6, QL800 and QL1100 define it for every model (raster-protocol.md §2).
Prent sends quality priority on exactly these models (issue #39)."""

# ---------------------------------------------------------------------------------------------
# Prent's implementation scope (catalogue, issues #19 and #29; encoder, issues #23 and #31)
# ---------------------------------------------------------------------------------------------

IMPLEMENTED_MODELS = frozenset(FAMILIES)
"""Every model of the dataset is in Prent's catalogue (issue #29)."""

IMPLEMENTED_MEDIA = frozenset(
    {
        "12", "29", "38", "50", "54", "62", "102", "103",
        "17x54", "17x87", "23x23", "29x42", "29x90", "39x48", "52x29", "54x29", "60x86",
        "62x29", "62x100", "102x51", "102x152", "103x164",
        "d12", "d24", "d58",
    }
)  # fmt: skip
"""Media with a definition in Prent's catalogue (issue #29): every documented media."""

OBSERVED_GEOMETRY: Mapping[str, Mapping[str, str]] = MappingProxyType(
    {
        "V6-720": MappingProxyType({}),
        "V6-1296": MappingProxyType({"102": "BR-C25"}),
        "R101-720": MappingProxyType({"29x42": "BR-C24", "54x29": "BR-C22", "60x86": "BR-C23"}),
        "R100-1296": MappingProxyType(
            {
                "62": "BR-C02",
                "62x29": "BR-C02",
                "62x100": "BR-C02",
                "23x23": "BR-C04",
                "102": "BR-C25",
                "29x42": "BR-C24",
                "60x86": "BR-C23",
            }
        ),
    }
)
"""Documented media whose raster geometry Prent takes from the drivers' consistent output
instead of the conflicting documentation (D29-OEM), per family, with the finding that records
the documented value (blackbox-reference.md §13)."""

ENCODER_REJECTS: frozenset[str] = frozenset()
"""Models for which Prent's job encoder rejects every job. Empty since issue #31: QL-550, which
has no ``ESC i K``, was rejected until then (issue #23)."""

DIE_CUT_ENCODER_REJECTS: frozenset[str] = frozenset()
"""Models for which Prent's job encoder rejects die-cut and round jobs. Empty since D35-FEED
(issue #35): the official drivers of QL-550, QL-570, QL-580N and QL-700 send ``ESC i d`` 0 on
fixed-length media [B], which resolved BR-C07 for implementation."""


def implemented(model: str, media: str) -> bool:
    """Whether Prent implements the geometry of *media* on *model*, by this review's rules."""
    return (
        model in IMPLEMENTED_MODELS
        and media in IMPLEMENTED_MEDIA
        and media in DOCUMENTED_MEDIA[FAMILIES[model]]
    )


# ---------------------------------------------------------------------------------------------
# Observations
# ---------------------------------------------------------------------------------------------

_SHA256 = re.compile(r"[0-9a-f]{64}")
_PATTERNS = frozenset({"T01", "T02", "T03"})
_PROFILES = frozenset({"compressed", "feed-10mm", "mirror", "no-cut", "quality"})
_RELATIONSHIPS = frozenset({"unchanged", "horizontal-mirror"})
_CASES = frozenset({"M01", "M02", "M03", "M04", "M05", "M06"})
_SEQUENCE = re.compile(r"[A-C]+")


@dataclass(frozen=True, slots=True)
class BaselineObservation:
    """Raster geometry the driver produced for one input pattern on one media (section
    ``baseline_observations``)."""

    index: int
    model: str
    media_name: str
    pattern: str
    head_pins: int
    first_active_bit: int
    last_active_bit: int
    active_width: int
    active_height: int
    observed_orientation: str
    capture_sha256: str
    input_png_sha256: str

    @property
    def media(self) -> str | None:
        return MEDIA_NAMES[self.media_name]

    @property
    def ident(self) -> str:
        return f"B{self.index:03d}-{self.model}-{self.media_name}-{self.pattern}"


@dataclass(frozen=True, slots=True)
class FunctionalObservation:
    """How one driver option changed the raster relative to the baseline, on 62 mm tape
    (section ``functional_observations``)."""

    index: int
    model: str
    media_name: str
    profile: str
    pattern: str
    observed_compression: int
    raster_relationship: str
    capture_sha256: str

    @property
    def ident(self) -> str:
        return f"F{self.index:03d}-{self.model}-{self.profile}-{self.pattern}"


@dataclass(frozen=True, slots=True)
class MultipageObservation:
    """The page sequence one driver emitted for a multi-page case (section
    ``multipage_observations``)."""

    index: int
    model: str
    case: str
    observed_sequence: str
    capture_sha256: str

    @property
    def ident(self) -> str:
        return f"M{self.index:03d}-{self.model}-{self.case}"


Observation = BaselineObservation | FunctionalObservation | MultipageObservation


@dataclass(frozen=True, slots=True)
class Dataset:
    schema_version: int
    review_required: bool
    note: str
    baseline: tuple[BaselineObservation, ...]
    functional: tuple[FunctionalObservation, ...]
    multipage: tuple[MultipageObservation, ...]

    @property
    def observations(self) -> tuple[Observation, ...]:
        return (*self.baseline, *self.functional, *self.multipage)


class DatasetError(ValueError):
    """The fixture does not have the reviewed structure."""


_COMMON_KEYS = frozenset({"capture_sha256", "evidence", "hardware_verified", "model"})
_BASELINE_KEYS = _COMMON_KEYS | {
    "active_height",
    "active_width",
    "first_active_bit",
    "head_pins",
    "input_png_sha256",
    "last_active_bit",
    "media",
    "observed_orientation",
    "pattern",
}
_FUNCTIONAL_KEYS = _COMMON_KEYS | {
    "media",
    "observed_compression",
    "pattern",
    "profile",
    "raster_relationship",
}
_MULTIPAGE_KEYS = _COMMON_KEYS | {"case", "observed_sequence"}
_TOP_KEYS = frozenset(
    {
        "baseline_observations",
        "functional_observations",
        "multipage_observations",
        "note",
        "review_required",
        "schema_version",
    }
)


def fixture_sha256(path: Path = FIXTURE) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path = FIXTURE) -> Dataset:
    """Parse and structurally validate the dataset.

    Raises:
        DatasetError: on any unexpected key, type or value.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != _TOP_KEYS:
        raise DatasetError(f"top-level keys {sorted(raw) if isinstance(raw, dict) else raw!r}")
    if raw["schema_version"] != SCHEMA_VERSION or type(raw["schema_version"]) is not int:
        raise DatasetError(f"schema_version {raw['schema_version']!r}")
    if type(raw["review_required"]) is not bool or type(raw["note"]) is not str:
        raise DatasetError("review_required must be a bool and note a string")
    return Dataset(
        schema_version=raw["schema_version"],
        review_required=raw["review_required"],
        note=raw["note"],
        baseline=tuple(
            _baseline(i, item) for i, item in enumerate(_section(raw, "baseline_observations"))
        ),
        functional=tuple(
            _functional(i, item) for i, item in enumerate(_section(raw, "functional_observations"))
        ),
        multipage=tuple(
            _multipage(i, item) for i, item in enumerate(_section(raw, "multipage_observations"))
        ),
    )


def _section(raw: dict[str, Any], name: str) -> list[dict[str, Any]]:
    items = raw[name]
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise DatasetError(f"{name} must be a list of objects")
    return items


def _common(item: dict[str, Any], keys: frozenset[str], where: str) -> str:
    if set(item) != keys:
        raise DatasetError(f"{where}: keys {sorted(item)}")
    if item["evidence"] != "B" or item["hardware_verified"] is not False:
        raise DatasetError(f"{where}: must be black-box evidence, not hardware verified")
    if item["model"] not in MODEL_NAMES:
        raise DatasetError(f"{where}: unknown model {item['model']!r}")
    _sha(item["capture_sha256"], where)
    return MODEL_NAMES[item["model"]]


def _sha(value: object, where: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise DatasetError(f"{where}: not a SHA-256 hex digest: {value!r}")
    return value


def _int(item: dict[str, Any], key: str, where: str) -> int:
    value = item[key]
    if type(value) is not int or value < 0:
        raise DatasetError(f"{where}: {key} must be a non-negative int, got {value!r}")
    return value


def _choice(value: object, allowed: frozenset[str], where: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise DatasetError(f"{where}: unexpected value {value!r}")
    return value


def _baseline(index: int, item: dict[str, Any]) -> BaselineObservation:
    where = f"baseline_observations[{index}]"
    model = _common(item, _BASELINE_KEYS, where)
    return BaselineObservation(
        index=index,
        model=model,
        media_name=_choice(item["media"], frozenset(MEDIA_NAMES), where),
        pattern=_choice(item["pattern"], _PATTERNS, where),
        head_pins=_int(item, "head_pins", where),
        first_active_bit=_int(item, "first_active_bit", where),
        last_active_bit=_int(item, "last_active_bit", where),
        active_width=_int(item, "active_width", where),
        active_height=_int(item, "active_height", where),
        observed_orientation=_choice(
            item["observed_orientation"], frozenset({"mirror-horizontal"}), where
        ),
        capture_sha256=item["capture_sha256"],
        input_png_sha256=_sha(item["input_png_sha256"], where),
    )


def _functional(index: int, item: dict[str, Any]) -> FunctionalObservation:
    where = f"functional_observations[{index}]"
    model = _common(item, _FUNCTIONAL_KEYS, where)
    compression = _int(item, "observed_compression", where)
    if compression not in (0, 2):
        raise DatasetError(f"{where}: compression mode {compression} is not documented")
    return FunctionalObservation(
        index=index,
        model=model,
        media_name=_choice(item["media"], frozenset({"62X1"}), where),
        profile=_choice(item["profile"], _PROFILES, where),
        pattern=_choice(item["pattern"], _PATTERNS, where),
        observed_compression=compression,
        raster_relationship=_choice(item["raster_relationship"], _RELATIONSHIPS, where),
        capture_sha256=item["capture_sha256"],
    )


def _multipage(index: int, item: dict[str, Any]) -> MultipageObservation:
    where = f"multipage_observations[{index}]"
    model = _common(item, _MULTIPAGE_KEYS, where)
    sequence = item["observed_sequence"]
    if not isinstance(sequence, str) or not _SEQUENCE.fullmatch(sequence):
        raise DatasetError(f"{where}: unexpected sequence {sequence!r}")
    return MultipageObservation(
        index=index,
        model=model,
        case=_choice(item["case"], _CASES, where),
        observed_sequence=sequence,
        capture_sha256=item["capture_sha256"],
    )


# ---------------------------------------------------------------------------------------------
# Geometry against the documentation
# ---------------------------------------------------------------------------------------------


class Placement(enum.StrEnum):
    """Which documented margin the observation puts at bit position 0 (assumption A1)."""

    RIGHT = "right"
    """Brother's "right" margin at bit 0, the "left" margin at the far end."""
    LEFT = "left"
    """Brother's "left" margin at bit 0."""
    SYMMETRIC = "symmetric"
    """Both margins are equal, so either reading matches."""
    NEITHER = "neither"
    """The print area does not match the documented layout in either direction."""


def documented_pins(observation: BaselineObservation) -> Pins | None:
    family = FAMILIES[observation.model]
    media = observation.media
    if media is None:
        return None
    return DOCUMENTED_PINS[family].get(media)


def placement(observation: BaselineObservation, pins: Pins) -> Placement:
    """Compare the observed active range with a documented pin layout."""
    left, printable, right = pins
    low = observation.first_active_bit
    high = observation.head_pins - 1 - observation.last_active_bit
    if observation.active_width != printable:
        return Placement.NEITHER
    if (low, high) == (right, left):
        return Placement.SYMMETRIC if left == right else Placement.RIGHT
    if (low, high) == (left, right):
        return Placement.LEFT
    return Placement.NEITHER


# ---------------------------------------------------------------------------------------------
# Review
# ---------------------------------------------------------------------------------------------


class Disposition(enum.StrEnum):
    APPLICABLE = "applicable"
    """Concerns implemented Prent behaviour, agrees with it, and a regression test checks it."""
    CONFLICTING = "conflicting"
    """Contradicts a documented value [M] or a recorded Prent decision; recorded, not resolved."""
    DEFERRED = "deferred"
    """Not contradicted, but concerns a model, media, identifier or feature Prent does not
    implement or document yet."""
    EXCLUDED = "excluded"
    """Never a basis for Prent behaviour: outside Prent's scope as a printer SDK."""


class Reason(enum.StrEnum):
    """Review reasons; the codes are explained in blackbox-reference.md §5."""

    A_GEOMETRY = "A-GEOMETRY"
    A_GEOMETRY_OEM = "A-GEOMETRY-OEM"
    A_RASTER_INVARIANT = "A-RASTER-INVARIANT"
    A_COMPRESSION = "A-COMPRESSION"
    A_QUALITY = "A-QUALITY"
    A_MULTIPAGE = "A-MULTIPAGE"
    C_PINS = "C-PINS"
    C_LENGTH = "C-LENGTH"
    C_PINS_XREF = "C-PINS-XREF"
    C_LENGTH_XREF = "C-LENGTH-XREF"
    D_NOT_IMPLEMENTED = "D-NOT-IMPLEMENTED"
    D_NO_IDENTIFIER = "D-NO-IDENTIFIER"
    D_UNDOCUMENTED = "D-UNDOCUMENTED"
    D_QUALITY = "D-QUALITY"
    D_MULTIPAGE = "D-MULTIPAGE"
    X_MIRROR = "X-MIRROR"
    X_COPY_EXPANSION = "X-COPY-EXPANSION"


_CONFLICT_REASONS = frozenset(
    {Reason.C_PINS, Reason.C_LENGTH, Reason.C_PINS_XREF, Reason.C_LENGTH_XREF}
)


@dataclass(frozen=True, slots=True)
class Review:
    disposition: Disposition
    reasons: tuple[Reason, ...]


def review(observation: Observation) -> Review:
    """The disposition of one observation, with every reason that applies."""
    if isinstance(observation, BaselineObservation):
        return _review_baseline(observation)
    if isinstance(observation, FunctionalObservation):
        return _review_functional(observation)
    return _review_multipage(observation)


def cross_reference_pins(observation: BaselineObservation) -> Pins | None:
    """For a page the model's reference does not list: the layout documented for that media by
    another family with the same head width, if one lists it."""
    media = observation.media
    if media is None:
        return None
    family = FAMILIES[observation.model]
    for other, pins in DOCUMENTED_PINS.items():
        if other != family and HEAD_PINS[other] == HEAD_PINS[family] and media in pins:
            return pins[media]
    return None


def discrepancies(observation: BaselineObservation) -> tuple[Reason, ...]:
    """How the observation differs from the documentation: from the model's own reference, or,
    for a page it does not list, from the other reference with the same head width (``-XREF``).

    Kept on record whatever the disposition (D29-OEM preserves documented values)."""
    media = observation.media
    if media is None:
        return ()
    family = FAMILIES[observation.model]
    documented = media in DOCUMENTED_MEDIA[family]
    pins = DOCUMENTED_PINS[family][media] if documented else cross_reference_pins(observation)
    if pins is None:
        return ()
    reasons: list[Reason] = []
    if placement(observation, pins) is Placement.NEITHER:
        reasons.append(Reason.C_PINS if documented else Reason.C_PINS_XREF)
    length = PRINTABLE_LENGTH.get(media)
    if length is not None and observation.active_height != length:
        reasons.append(Reason.C_LENGTH if documented else Reason.C_LENGTH_XREF)
    return tuple(reasons)


def _review_baseline(observation: BaselineObservation) -> Review:
    media = observation.media
    if media is None:
        # No compatibility identifier yet; nothing documents its pins (BR-Q02).
        return Review(Disposition.DEFERRED, (Reason.D_NO_IDENTIFIER,))
    family = FAMILIES[observation.model]
    if media not in DOCUMENTED_MEDIA[family]:
        # Media identification is undocumented for the model, whatever its geometry: a page a
        # driver offers is not a documented combination (D27-NOINFER, D7-Q05).
        return Review(Disposition.DEFERRED, (Reason.D_UNDOCUMENTED,))
    if discrepancies(observation):
        if implemented(observation.model, media) and media in OBSERVED_GEOMETRY[family]:
            # Consistent driver output takes precedence for raster geometry (D29-OEM).
            return Review(Disposition.APPLICABLE, (Reason.A_GEOMETRY_OEM,))
        return Review(Disposition.CONFLICTING, discrepancies(observation))
    if implemented(observation.model, media):
        return Review(Disposition.APPLICABLE, (Reason.A_GEOMETRY,))
    return Review(Disposition.DEFERRED, (Reason.D_NOT_IMPLEMENTED,))


def _review_functional(observation: FunctionalObservation) -> Review:
    profile = observation.profile
    if profile == "mirror":
        return Review(Disposition.EXCLUDED, (Reason.X_MIRROR,))
    # The profiles run on 62 mm tape: applicable where Prent implements 62 mm on the model and
    # can encode a job for it; compression where the model's reference documents it (#33);
    # quality priority where the reference defines the flag (#39).
    encodable = implemented(observation.model, "62") and observation.model not in ENCODER_REJECTS
    if profile == "quality":
        if encodable and observation.model in QUALITY_DOCUMENTED:
            return Review(Disposition.APPLICABLE, (Reason.A_QUALITY,))
        return Review(Disposition.DEFERRED, (Reason.D_QUALITY,))
    if profile == "compressed":
        if encodable and observation.model in COMPRESSION_DOCUMENTED:
            return Review(Disposition.APPLICABLE, (Reason.A_COMPRESSION,))
        return Review(Disposition.DEFERRED, (Reason.D_NOT_IMPLEMENTED,))
    if encodable:
        return Review(Disposition.APPLICABLE, (Reason.A_RASTER_INVARIANT,))
    return Review(Disposition.DEFERRED, (Reason.D_NOT_IMPLEMENTED,))


def copy_expansion(sequence: str) -> tuple[int, int] | None:
    """``(labels, copies)`` if *sequence* is D27-COPY's expansion of distinct labels: each
    label's copies consecutive, every label the same number of times, no label after another
    has begun (``AABBCC`` is 3 labels with 2 copies). ``None`` for any other order, such as a
    collated ``ABCABC``, which Prent does not reproduce (issue #37)."""
    runs: list[tuple[str, int]] = []
    for page in sequence:
        if runs and runs[-1][0] == page:
            runs[-1] = (page, runs[-1][1] + 1)
        else:
            runs.append((page, 1))
    labels = [label for label, _ in runs]
    counts = {count for _, count in runs}
    if not runs or len(set(labels)) != len(labels) or len(counts) != 1:
        return None
    return len(runs), counts.pop()


def _review_multipage(observation: MultipageObservation) -> Review:
    # The export records the page sequence only (V-4): what each case submits is inferred from
    # it (A4). Applicable where Prent encodes jobs for the model and the sequence is the
    # label-major expansion Prent produces (D27-COPY, issue #37).
    if observation.model in ENCODER_REJECTS:
        return Review(Disposition.DEFERRED, (Reason.D_MULTIPAGE,))
    if copy_expansion(observation.observed_sequence) is None:
        return Review(Disposition.EXCLUDED, (Reason.X_COPY_EXPANSION,))
    return Review(Disposition.APPLICABLE, (Reason.A_MULTIPAGE,))


def is_conflict(reason: Reason) -> bool:
    return reason in _CONFLICT_REASONS
