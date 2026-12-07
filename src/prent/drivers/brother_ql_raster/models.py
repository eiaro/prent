"""Brother QL model profiles: core capabilities plus Brother-specific protocol parameters.

The portable facts (resolution, print width, length limits, three-state capabilities) use the
core :class:`~prent.core.capabilities.ModelProfile`. Parameters that only the Brother QL raster
protocol needs (head family, raster line length, feed margins, per-model media documentation,
raster orientation) stay in this package and never enter :mod:`prent.core`.

The implemented models are the 12 whose official driver output is in the black-box reference
dataset (issue #29; docs/archive/brother-ql/blackbox-reference.md). Each profile is taken from
its own reference only: a value is never carried over from a model with a similar name or from
another family. Only the standard 300 x 300 dpi mode is in scope. Every value names its source:
a reference ID from ``docs/reference/protocol-references.md`` with the section and PDF page
index, as
summarised in ``docs/reference/brother-ql/``. Nothing here has been verified on hardware except
where a comment says so.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from prent.core.capabilities import ModelCapabilities, ModelProfile
from prent.core.geometry import Resolution
from prent.core.support import Support
from prent.drivers.brother_ql_raster.evidence import Unresolved
from prent.drivers.brother_ql_raster.geometry import (
    HEAD_720_GEOMETRY,
    R100_1296_GEOMETRY,
    R101_720_GEOMETRY,
    V6_1296_GEOMETRY,
    MediaGeometry,
)
from prent.drivers.brother_ql_raster.identifiers import (
    BRO_QL800_R101,
    BRO_QL1100_R100,
    BRO_QL_V6,
)
from prent.drivers.brother_ql_raster.raster import RasterOrientation, orientation_hypothesis

__all__ = [
    "MODELS",
    "QL_550",
    "QL_570",
    "QL_580N",
    "QL_650TD",
    "QL_700",
    "QL_800",
    "QL_810W",
    "QL_820NWB",
    "QL_1050",
    "QL_1060N",
    "QL_1100",
    "QL_1110NWB",
    "R100_1296",
    "R101_720",
    "V6_720",
    "V6_1296",
    "BrotherModel",
    "HeadFamily",
    "MediaDocumentation",
    "RasterCommandSet",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class HeadFamily:
    """Models that share one print head width and one geometry table in one reference.

    - ``media_geometry`` holds only the media Prent implements for the family.
    - ``observed_geometry`` maps the media whose raster geometry follows the official driver
      output [B] instead of conflicting documentation (D29-OEM) to the finding that records the
      documented value (``docs/archive/brother-ql/findings.md``). It is not evidence of a
      physical hardware limit.
    """

    name: str
    reference: str
    head_pins: int
    raster_line_bytes: int
    """Data bytes of one uncompressed raster line (``g`` command)."""
    media_geometry: Mapping[str, MediaGeometry]
    observed_geometry: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))


V6_720 = HeadFamily(
    name="V6-720",
    reference=BRO_QL_V6,
    head_pins=720,  # V6 §3.2.5 p.11
    raster_line_bytes=90,  # V6 §5 `g` p.24
    media_geometry=HEAD_720_GEOMETRY,
)

V6_1296 = HeadFamily(
    name="V6-1296",
    reference=BRO_QL_V6,
    head_pins=1296,  # V6 §3.2.5 p.12
    raster_line_bytes=162,  # V6 §5 `g` p.24
    media_geometry=V6_1296_GEOMETRY,
    observed_geometry=MappingProxyType({"102": "BR-C25"}),
)

R101_720 = HeadFamily(
    name="R101-720",
    reference=BRO_QL800_R101,
    head_pins=720,  # QL800 §2.3.5 p.23
    raster_line_bytes=90,  # QL800 `g` p.34
    media_geometry=R101_720_GEOMETRY,
    observed_geometry=MappingProxyType({"29x42": "BR-C24", "54x29": "BR-C22", "60x86": "BR-C23"}),
)

R100_1296 = HeadFamily(
    name="R100-1296",
    reference=BRO_QL1100_R100,
    head_pins=1296,  # QL1100 §2.3.5 p.23
    raster_line_bytes=162,  # QL1100 `g` p.35
    media_geometry=R100_1296_GEOMETRY,
    # BR-C02 and BR-C04 resolved by the QL-1100/1110NWB driver output (D29-OEM, superseding
    # D27-C02 for raster geometry).
    observed_geometry=MappingProxyType(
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
)


@dataclass(frozen=True, slots=True, kw_only=True)
class RasterCommandSet:
    """The raster job framing the model's reference documents for it (issue #23).

    Only what an uncompressed, single-colour, single-page job needs is recorded
    (raster-protocol.md §1.1, §1.2, §9):

    - ``invalidate_bytes``: the number of invalidate (``00``) bytes sent before ``ESC @``.
    - ``command_mode_switch``: whether the reference defines ``ESC i a`` for the model.
    - ``status_notification``: whether the reference defines ``ESC i !`` for the model.
    - ``cut_every``: whether the reference defines ``ESC i A`` for the model.
    - ``expanded_mode``: whether the reference defines ``ESC i K`` for the model.
    - ``select_compression``: whether the model's job data includes ``M`` (select compression
      mode) on the interfaces Prent implements. Where it does, every job selects its mode
      explicitly: ``M 00`` (P25-CMP), or ``M 02`` when compressed (issue #33).

    Commands every reference defines for every model (``ESC @``, ``ESC i z``, ``ESC i M``,
    ``ESC i d``, ``g`` and the print commands) are not listed. Nothing here is verified on
    hardware.
    """

    invalidate_bytes: int
    command_mode_switch: bool
    status_notification: bool
    cut_every: bool
    expanded_mode: bool
    select_compression: bool


class MediaDocumentation(enum.StrEnum):
    """What the model's reference says about a media identifier (models-and-media.md §3)."""

    DOCUMENTED = "documented"
    """The reference lists the media for the model."""

    EXCLUDED = "excluded"
    """The reference explicitly excludes the media for the model."""

    NOT_DOCUMENTED = "not_documented"
    """The reference does not list the media for the model, or no reference documents it."""


@dataclass(frozen=True, slots=True, kw_only=True)
class BrotherModel:
    """A Brother QL model implemented by this package.

    - ``continuous_margin_min_dots`` / ``continuous_margin_max_dots``: the documented range of
      the feed margin on continuous tape, added before and after the printed length (D4-FEED).
      Prent does not choose a value here.
    - ``die_cut_margin_dots``: the feed-margin command value on die-cut media, or
      :class:`~prent.drivers.brother_ql_raster.evidence.Unresolved` where it is not
      established. 0 on every implemented model (D4-FEED; D35-FEED for the four V6 models of
      BR-C07). The blank on die-cut labels is the label's length offset
      (:class:`~prent.drivers.brother_ql_raster.geometry.MediaGeometry`).
    - ``documented_media`` and ``excluded_media``: compatibility identifiers that the model's
      reference lists or explicitly excludes. Every other identifier is not documented.
    - ``commands``: the documented raster job framing (:class:`RasterCommandSet`).
    - ``raster_orientation``: the implementation rule for mapping logical columns to raster
      data (D27-ORI): ``H-RLM`` for every model whose official driver output was observed
      [B]; ``None`` where no rule is established. The encoder applies it unless
      :class:`~prent.drivers.brother_ql_raster.job.RasterJobSettings` names a hypothesis.
    """

    profile: ModelProfile
    family: HeadFamily
    continuous_margin_min_dots: int
    continuous_margin_max_dots: int
    die_cut_margin_dots: int | Unresolved
    documented_media: frozenset[str]
    excluded_media: frozenset[str]
    commands: RasterCommandSet
    raster_orientation: RasterOrientation | None = None

    @property
    def identifier(self) -> str:
        """The model identifier, exactly as in the compatibility inventory."""
        return self.profile.identifier

    @property
    def capabilities(self) -> ModelCapabilities:
        """The model's core capabilities."""
        return self.profile.capabilities

    def media_documentation(self, media: str) -> MediaDocumentation:
        """What the model's reference says about *media* (an identifier string)."""
        if media in self.excluded_media:
            return MediaDocumentation.EXCLUDED
        if media in self.documented_media:
            return MediaDocumentation.DOCUMENTED
        return MediaDocumentation.NOT_DOCUMENTED


# ---------------------------------------------------------------------------------------------
# Shared reference facts
# ---------------------------------------------------------------------------------------------

# D27-ORI: Brother's "right" margin at the first data byte, logical column 0 at the last-byte
# end of the print area, MSB first. It reproduces the raster output [B] of the official driver
# of every model below (blackbox-reference.md §7, §13). For QL-820NWB the column-0 end and bit
# order are also print-verified [H] (D25-ORI, 62 mm).
_H_RLM = orientation_hypothesis("H-RLM")

# 300 x 300 dpi standard mode in every reference (V6 §3.2.1 p.6; QL800 §2.3.1 p.17; QL1100
# §2.3.1 p.17). The 600 dpi feed mode is out of scope (BR-Q06).
_RESOLUTION = Resolution(horizontal_dpi=300, vertical_dpi=300)

# Continuous feed margin, 35 to 1500 dots in every reference (V6 §3.2.3 p.10; QL800 §2.3.3
# p.20; QL1100 §2.3.3 p.20; D4-FEED).
_MARGIN_MIN = 35
_MARGIN_MAX = 1500

# V6 p.10 (35 dots for 12 mm Dia on QL-500/550/560/570/580N/700) and V6 p.22 (35 dots on
# QL-550/560/570/580N/700, no label named) disagree with the general value 0 (BR-C07). The
# official drivers of QL-550, QL-570, QL-580N and QL-700 send ESC i d 0 on every fixed-length
# page captured (50 observations [B]); the maintainer resolved BR-C07 for implementation with
# that evidence (D35-FEED, superseding the D4-FEED exception clause). QL-500 and QL-560 are not
# catalogued.
_D35_FEED = 0

# Media listed for the V6-720 family (V6 §3.2.2 p.7-9, §3.2.5 p.11; models-and-media.md §4).
_V6_720_MEDIA = frozenset(
    {
        "12", "29", "38", "50", "54", "62",
        "17x54", "17x87", "23x23", "29x90", "39x48", "52x29", "62x29", "62x100",
        "d12", "d24", "d58",
    }
)  # fmt: skip

# 102 mm media are stated to be only for QL-1050/1060N (V6 §3.2.2 p.7 and p.9).
_V6_720_EXCLUDED = frozenset({"102", "102x51", "102x152"})

# Media listed for the V6-1296 family (V6 §3.2.2 p.7-9, §3.2.5 p.12; models-and-media.md §4).
_V6_1296_MEDIA = _V6_720_MEDIA | frozenset({"102", "102x51", "102x152"})

# Media listed for the R101-720 family (QL800 §2.3.2 p.17-20, §2.3.5 p.23-24;
# models-and-media.md §4).
_R101_720_MEDIA = frozenset(
    {
        "12", "29", "38", "50", "54", "62",
        "17x54", "17x87", "23x23", "29x42", "29x90", "39x48", "52x29", "54x29", "60x86",
        "62x29", "62x100",
        "d12", "d24", "d58",
    }
)  # fmt: skip

# Media listed for QL-1100 and QL-1110NWB (QL1100 §2.3.2 p.17-20, §2.3.5 p.23-24;
# models-and-media.md §4). The 103 mm exclusions apply to QL-1115NWB only.
_R100_1296_MEDIA = frozenset(
    {
        "12", "29", "38", "50", "54", "62", "102", "103",
        "17x54", "17x87", "23x23", "29x42", "29x90", "39x48", "52x29", "60x86",
        "62x29", "62x100", "102x51", "102x152", "103x164",
        "d12", "d24", "d58",
    }
)  # fmt: skip


def _profile(
    identifier: str,
    *,
    head_pins: int,
    min_length_dots: int,
    max_length_dots: int,
    two_color: Support,
    compression: Support,
) -> ModelProfile:
    """A model profile. The arguments are the facts that differ between models; every model
    here prints continuous and die-cut media, accepts the auto-cut command and the print-quality
    priority flag, and returns the 32-byte status packet over USB (models-and-media.md §2,
    raster-protocol.md §2, §6, status-and-transports.md §1)."""
    return ModelProfile(
        identifier=identifier,
        capabilities=ModelCapabilities(
            resolution=_RESOLUTION,
            # The head's pin count. Printable widths are per media and narrower
            # (geometry.py); the head width is not a printable width.
            max_print_width_dots=head_pins,
            # Continuous length limits at 300 dpi along the feed.
            min_length_dots=min_length_dots,
            max_length_dots=max_length_dots,
            continuous_media=Support.SUPPORTED,
            die_cut_media=Support.SUPPORTED,
            # Documented auto-cut command support stands in for the cutter until BR-HW05
            # (raster-protocol.md §6).
            automatic_cutting=Support.SUPPORTED,
            two_color=two_color,
            compression=compression,
            # ESC i z n1 bit 6 (40h), print-quality priority, is defined for every model of
            # the three catalogued references (V6 p.20; QL800 p.36; QL1100 p.37;
            # raster-protocol.md §2), and every catalogued driver set offers it [B] (issue #39).
            quality_priority=Support.SUPPORTED,
            # 32-byte status packet over USB. Not over every transport.
            status_reporting=Support.SUPPORTED,
        ),
    )


# ---------------------------------------------------------------------------------------------
# V6-720: BRO-QL-V6
# ---------------------------------------------------------------------------------------------
# V6 defines no two-colour command, flag or status value for any model (raster-protocol.md §5).
# Length limits: V6 §3.2.4 p.10. Commands: V6 p.5, p.19-24; raster-protocol.md §1.2, §4.3, §6.
# Invalidate bytes: V6 §3.1 lists only ESC @ as initialisation; its USB flow charts (§6.1-6.4
# p.26-29) send 200 invalidate bytes first to clear a job left in an error state (350 for
# QL-1050). The printer ignores invalidate bytes (V6 `ESC @` p.19; raster-protocol.md §1.1).

QL_550 = BrotherModel(
    profile=_profile(
        "QL-550",
        head_pins=720,
        min_length_dots=295,
        max_length_dots=11811,
        two_color=Support.UNSUPPORTED,
        # Not in the QL-550 job data and no TIFF value for it (V6 p.5, p.22-23).
        compression=Support.UNSUPPORTED,
    ),
    family=V6_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=_D35_FEED,
    documented_media=_V6_720_MEDIA,
    excluded_media=_V6_720_EXCLUDED,
    commands=RasterCommandSet(
        invalidate_bytes=200,
        # ESC i a is defined only for QL-580N/650TD/1050/1060N (V6 p.19).
        command_mode_switch=False,
        status_notification=False,
        # Auto cut only: no cut every n and no cut at end on QL-550 (V6 p.5, p.20-21). The
        # encoder sends neither command: auto cut after every label is encodable, any other
        # interval or a cut at end without auto cut is rejected (issue #31).
        cut_every=False,
        expanded_mode=False,
        select_compression=False,
    ),
    raster_orientation=_H_RLM,
)

QL_570 = BrotherModel(
    profile=_profile(
        "QL-570",
        head_pins=720,
        min_length_dots=150,
        max_length_dots=11811,
        two_color=Support.UNSUPPORTED,
        # The command heading lists QL-570, the TIFF value and the job data do not (BR-C13).
        compression=Support.UNKNOWN,
    ),
    family=V6_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=_D35_FEED,
    documented_media=_V6_720_MEDIA,
    excluded_media=_V6_720_EXCLUDED,
    commands=RasterCommandSet(
        invalidate_bytes=200,
        command_mode_switch=False,  # V6 p.19
        status_notification=False,
        cut_every=True,  # V6 p.5, p.20-21
        expanded_mode=True,
        # M is not in the QL-570 job data (V6 p.5); BR-C13 is not resolved by sending it.
        select_compression=False,
    ),
    raster_orientation=_H_RLM,
)

QL_580N = BrotherModel(
    profile=_profile(
        "QL-580N",
        head_pins=720,
        min_length_dots=150,
        max_length_dots=11811,
        two_color=Support.UNSUPPORTED,
        # TIFF compression is documented (V6 p.5, p.23). On serial and LAN it "should" be set
        # (BR-C13); USB is unaffected.
        compression=Support.SUPPORTED,
    ),
    family=V6_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=_D35_FEED,
    documented_media=_V6_720_MEDIA,
    excluded_media=_V6_720_EXCLUDED,
    commands=RasterCommandSet(
        invalidate_bytes=200,
        command_mode_switch=True,  # V6 p.19
        status_notification=False,
        cut_every=True,  # V6 p.5, p.20-21
        expanded_mode=True,
        select_compression=True,  # V6 p.5, p.22-23
    ),
    raster_orientation=_H_RLM,
)

QL_650TD = BrotherModel(
    profile=_profile(
        "QL-650TD",
        head_pins=720,
        min_length_dots=295,
        max_length_dots=11811,
        two_color=Support.UNSUPPORTED,
        # TIFF compression is documented only on the serial interface (V6 p.5, p.23), which
        # Prent does not implement; it is not represented as supported.
        compression=Support.UNKNOWN,
    ),
    family=V6_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    # Not named in either V6 exception (BR-C07): the general value 0 (V6 §3.2.3 p.10).
    die_cut_margin_dots=0,
    documented_media=_V6_720_MEDIA,
    excluded_media=_V6_720_EXCLUDED,
    commands=RasterCommandSet(
        invalidate_bytes=200,
        command_mode_switch=True,  # V6 p.19
        status_notification=False,
        # Auto cut and cut at end, but no cut every n (V6 p.5, p.20-21): auto cut is encoded
        # without ESC i A, after every label (issue #31). Cut at end is not available on early
        # firmware (raster-protocol.md §6).
        cut_every=False,
        expanded_mode=True,
        # M is documented for QL-650TD only with the serial interface (V6 p.5, p.23).
        select_compression=False,
    ),
    raster_orientation=_H_RLM,
)

QL_700 = BrotherModel(
    profile=_profile(
        "QL-700",
        head_pins=720,
        min_length_dots=150,
        max_length_dots=11811,
        two_color=Support.UNSUPPORTED,
        # TIFF compression is not available on QL-700 (V6 p.5, p.22-23).
        compression=Support.UNSUPPORTED,
    ),
    family=V6_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=_D35_FEED,
    documented_media=_V6_720_MEDIA,
    excluded_media=_V6_720_EXCLUDED,
    commands=RasterCommandSet(
        invalidate_bytes=200,
        # ESC i a is defined only for QL-580N/650TD/1050/1060N (V6 p.19).
        command_mode_switch=False,
        # ESC i ! is defined only in the QL800 and QL1100 references (raster-protocol.md §1.2).
        status_notification=False,
        # ESC i A and ESC i K are listed for QL-700 (V6 p.5, p.20-21).
        cut_every=True,
        expanded_mode=True,
        # M is not in the QL-700 job data and has no TIFF value for it (V6 p.5, p.22-23).
        select_compression=False,
    ),
    raster_orientation=_H_RLM,
)

# ---------------------------------------------------------------------------------------------
# V6-1296: BRO-QL-V6
# ---------------------------------------------------------------------------------------------

QL_1050 = BrotherModel(
    profile=_profile(
        "QL-1050",
        head_pins=1296,
        # V6 §3.2.4 p.10: 295 to 35433 dots.
        min_length_dots=295,
        max_length_dots=35433,
        two_color=Support.UNSUPPORTED,
        compression=Support.SUPPORTED,  # V6 p.5, p.23
    ),
    family=V6_1296,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    # Not named in either V6 exception (BR-C07): the general value 0 (V6 §3.2.3 p.10).
    die_cut_margin_dots=0,
    documented_media=_V6_1296_MEDIA,
    excluded_media=frozenset(),
    commands=RasterCommandSet(
        invalidate_bytes=350,  # V6 USB flow charts (raster-protocol.md §1.1)
        command_mode_switch=True,  # V6 p.19
        status_notification=False,
        cut_every=True,  # V6 p.5, p.20-21
        expanded_mode=True,
        select_compression=True,  # V6 p.5, p.22-23
    ),
    raster_orientation=_H_RLM,
)

QL_1060N = BrotherModel(
    profile=_profile(
        "QL-1060N",
        head_pins=1296,
        min_length_dots=295,
        max_length_dots=35433,
        two_color=Support.UNSUPPORTED,
        # Documented (V6 p.5, p.23). On serial and LAN it "should" be set (BR-C13).
        compression=Support.SUPPORTED,
    ),
    family=V6_1296,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=0,  # V6 §3.2.3 p.10; not named in BR-C07
    documented_media=_V6_1296_MEDIA,
    excluded_media=frozenset(),
    commands=RasterCommandSet(
        invalidate_bytes=200,  # V6 USB flow charts: 350 is stated for QL-1050 only
        command_mode_switch=True,  # V6 p.19
        status_notification=False,
        cut_every=True,  # V6 p.5, p.20-21
        expanded_mode=True,
        select_compression=True,  # V6 p.5, p.22-23
    ),
    raster_orientation=_H_RLM,
)

# ---------------------------------------------------------------------------------------------
# R101-720: BRO-QL800-R101
# ---------------------------------------------------------------------------------------------
# Length limits: QL800 §2.3.4 p.20-21. Commands: QL800 §2.1 p.9 (400 invalidate bytes) and
# §3-4 p.25-39: ESC i a, ESC i !, ESC i A and ESC i K are defined for every QL-800-series
# model, with no model restriction on the cut commands (raster-protocol.md §1.2, §6). Raster
# mode is not the default on the QL-800 series (QL800 p.33), so it must be selected.
# Two-colour commands are documented (QL800 p.34, p.36, p.39), but the media geometry, the
# colour-plane mapping and black-only printing are not (BR-Q04, BR-HW04): two-colour output is
# deferred.

QL_800 = BrotherModel(
    profile=_profile(
        "QL-800",
        head_pins=720,
        min_length_dots=150,
        max_length_dots=11811,
        two_color=Support.UNKNOWN,
        # "The QL-800 does not support the compression mode" (QL800 p.33, p.35, p.37).
        compression=Support.UNSUPPORTED,
    ),
    family=R101_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=0,  # QL800 §2.3.3 p.20 (D4-FEED)
    documented_media=_R101_720_MEDIA,
    # QL800 excludes no media explicitly; 102 mm media are simply not listed (unknown).
    excluded_media=frozenset(),
    commands=RasterCommandSet(
        invalidate_bytes=400,
        command_mode_switch=True,
        status_notification=True,
        cut_every=True,
        expanded_mode=True,
        # QL-800 has no compression and therefore no M (QL800 p.33).
        select_compression=False,
    ),
    raster_orientation=_H_RLM,
)

QL_810W = BrotherModel(
    profile=_profile(
        "QL-810W",
        head_pins=720,
        min_length_dots=150,
        max_length_dots=11811,
        two_color=Support.UNKNOWN,
        compression=Support.SUPPORTED,  # QL800 p.37
    ),
    family=R101_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=0,  # QL800 §2.3.3 p.20 (D4-FEED)
    documented_media=_R101_720_MEDIA,
    excluded_media=frozenset(),
    # M is defined for QL-810W/820NWB (QL800 p.33).
    commands=RasterCommandSet(
        invalidate_bytes=400,
        command_mode_switch=True,
        status_notification=True,
        cut_every=True,
        expanded_mode=True,
        select_compression=True,
    ),
    raster_orientation=_H_RLM,
)

QL_820NWB = BrotherModel(
    profile=_profile(
        "QL-820NWB",
        head_pins=720,
        min_length_dots=150,
        max_length_dots=11811,
        two_color=Support.UNKNOWN,
        compression=Support.SUPPORTED,  # QL800 p.37
    ),
    family=R101_720,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=0,  # QL800 §2.3.3 p.20 (D4-FEED)
    documented_media=_R101_720_MEDIA,
    excluded_media=frozenset(),
    commands=RasterCommandSet(
        invalidate_bytes=400,
        command_mode_switch=True,
        status_notification=True,
        cut_every=True,
        expanded_mode=True,
        # M is defined for QL-810W/820NWB, not QL-800 (QL800 p.33).
        select_compression=True,
    ),
    raster_orientation=_H_RLM,
)

# ---------------------------------------------------------------------------------------------
# R100-1296: BRO-QL1100-R100
# ---------------------------------------------------------------------------------------------
# Length limits: QL1100 §2.3.4 p.21 (301 to 35434 dots, off by one against their millimetres,
# BR-C20; the documented dots are used). Commands: QL1100 §2.1 p.9 (350 invalidate bytes) and
# §3-4 p.25-40, with no model restriction (raster-protocol.md §1.2, §6). QL1100 defines no
# two-colour command (raster-protocol.md §5). TIFF compression on every model (QL1100 p.38).
# QL-1115NWB is in the same reference but not in the black-box dataset: not implemented.

_R100_COMMANDS = RasterCommandSet(
    invalidate_bytes=350,
    command_mode_switch=True,
    status_notification=True,
    cut_every=True,
    expanded_mode=True,
    select_compression=True,
)

QL_1100 = BrotherModel(
    profile=_profile(
        "QL-1100",
        head_pins=1296,
        min_length_dots=301,
        max_length_dots=35434,
        two_color=Support.UNSUPPORTED,
        compression=Support.SUPPORTED,
    ),
    family=R100_1296,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=0,  # QL1100 §2.3.3 p.20 (D4-FEED)
    documented_media=_R100_1296_MEDIA,
    excluded_media=frozenset(),
    commands=_R100_COMMANDS,
    raster_orientation=_H_RLM,
)

QL_1110NWB = BrotherModel(
    profile=_profile(
        "QL-1110NWB",
        head_pins=1296,
        min_length_dots=301,
        max_length_dots=35434,
        two_color=Support.UNSUPPORTED,
        compression=Support.SUPPORTED,
    ),
    family=R100_1296,
    continuous_margin_min_dots=_MARGIN_MIN,
    continuous_margin_max_dots=_MARGIN_MAX,
    die_cut_margin_dots=0,  # QL1100 §2.3.3 p.20 (D4-FEED)
    documented_media=_R100_1296_MEDIA,
    excluded_media=frozenset(),
    commands=_R100_COMMANDS,
    raster_orientation=_H_RLM,
)

MODELS: tuple[BrotherModel, ...] = (
    QL_550,
    QL_570,
    QL_580N,
    QL_650TD,
    QL_700,
    QL_800,
    QL_810W,
    QL_820NWB,
    QL_1050,
    QL_1060N,
    QL_1100,
    QL_1110NWB,
)
"""The implemented models, in inventory order (tusj-compatibility.md §3.5)."""
