"""Brother QL model profiles: core capabilities plus Brother-specific protocol parameters.

The portable facts (resolution, print width, length limits, three-state capabilities) use the
core :class:`~prent.core.capabilities.ModelProfile`. Parameters that only the Brother QL raster
protocol needs (head family, raster line length, feed margins, per-model media documentation)
stay in this package and never enter :mod:`prent.core`.

Only the standard 300 x 300 dpi mode is in scope. Every value names its source: a reference ID
from ``docs/protocol-references.md`` with the section and PDF page index, as summarised in
``docs/protocols/brother/``. Nothing here has been verified on hardware.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass

from prent.core.capabilities import ModelCapabilities, ModelProfile
from prent.core.geometry import Resolution
from prent.core.support import Support
from prent.drivers.brother_ql_raster.evidence import Unresolved
from prent.drivers.brother_ql_raster.geometry import HEAD_720_GEOMETRY, MediaGeometry
from prent.drivers.brother_ql_raster.identifiers import BRO_QL800_R101, BRO_QL_V6

__all__ = [
    "MODELS",
    "QL_700",
    "QL_820NWB",
    "R101_720",
    "V6_720",
    "BrotherModel",
    "HeadFamily",
    "MediaDocumentation",
    "RasterCommandSet",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class HeadFamily:
    """Models that share one print head width and one geometry table in one reference.

    ``media_geometry`` holds only the media Prent implements for the family.
    """

    name: str
    reference: str
    head_pins: int
    raster_line_bytes: int
    """Data bytes of one uncompressed raster line (``g`` command)."""
    media_geometry: Mapping[str, MediaGeometry]


V6_720 = HeadFamily(
    name="V6-720",
    reference=BRO_QL_V6,
    head_pins=720,  # V6 §3.2.5 p.11
    raster_line_bytes=90,  # V6 §5 `g` p.24
    media_geometry=HEAD_720_GEOMETRY,
)

R101_720 = HeadFamily(
    name="R101-720",
    reference=BRO_QL800_R101,
    head_pins=720,  # QL800 §2.3.5 p.23
    raster_line_bytes=90,  # QL800 `g` p.34
    media_geometry=HEAD_720_GEOMETRY,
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
    - ``select_compression``: whether the reference defines ``M`` (select compression mode)
      for the model. Where it does, every job selects no compression explicitly (P25-CMP).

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
      :class:`~prent.drivers.brother_ql_raster.evidence.Unresolved` where the references
      conflict. The blank on die-cut labels is the label's length offset
      (:class:`~prent.drivers.brother_ql_raster.geometry.MediaGeometry`).
    - ``documented_media`` and ``excluded_media``: compatibility identifiers that the model's
      reference lists or explicitly excludes. Every other identifier is not documented.
    - ``commands``: the documented raster job framing (:class:`RasterCommandSet`).
    """

    profile: ModelProfile
    family: HeadFamily
    continuous_margin_min_dots: int
    continuous_margin_max_dots: int
    die_cut_margin_dots: int | Unresolved
    documented_media: frozenset[str]
    excluded_media: frozenset[str]
    commands: RasterCommandSet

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


# Media listed for the V6-720 family (V6 §3.2.2 p.7-9, §3.2.5 p.11; models-and-media.md §4).
_V6_720_MEDIA = frozenset(
    {
        "12", "29", "38", "50", "54", "62",
        "17x54", "17x87", "23x23", "29x90", "39x48", "52x29", "62x29", "62x100",
        "d12", "d24", "d58",
    }
)  # fmt: skip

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


QL_700 = BrotherModel(
    profile=ModelProfile(
        identifier="QL-700",
        capabilities=ModelCapabilities(
            # 300 x 300 dpi standard mode (V6 §3.2.1 p.6). The 600 dpi feed mode is out of scope.
            resolution=Resolution(horizontal_dpi=300, vertical_dpi=300),
            # The head's pin count (V6 §3.2.5 p.11). Printable widths are per media and
            # narrower (geometry.py); the head width is not a printable width.
            max_print_width_dots=720,
            # Continuous length limits at 300 dpi along the feed (V6 §3.2.4 p.10).
            min_length_dots=150,
            max_length_dots=11811,
            continuous_media=Support.SUPPORTED,  # V6 §3.2.2 p.7-9
            die_cut_media=Support.SUPPORTED,  # V6 §3.2.2 p.7-9
            # Auto cut, cut every n and cut at end are listed for QL-700 (V6 p.5, p.20-21).
            # Cutter behaviour still needs BR-HW05.
            automatic_cutting=Support.SUPPORTED,
            # V6 defines no two-colour command, flag or status value for any model
            # (raster-protocol.md §5).
            two_color=Support.UNSUPPORTED,
            # TIFF compression is not available on QL-700 (V6 p.5, p.22-23).
            compression=Support.UNSUPPORTED,
            # 32-byte status packet over USB (V6 §4.1 p.13-14). Not over every transport.
            status_reporting=Support.SUPPORTED,
        ),
    ),
    family=V6_720,
    continuous_margin_min_dots=35,  # V6 §3.2.3 p.10
    continuous_margin_max_dots=1500,  # V6 §3.2.3 p.10
    # V6 p.10 (35 dots for 12 mm Dia on QL-500/550/560/570/580N/700) and V6 p.22 (35 dots on
    # QL-550/560/570/580N/700, no label named) disagree with the general value 0 (BR-C07).
    die_cut_margin_dots=Unresolved(finding="BR-C07", verification="BR-HW10"),
    documented_media=_V6_720_MEDIA,
    # 102 mm media are stated to be only for QL-1050/1060N (V6 §3.2.2 p.7 and p.9).
    excluded_media=frozenset({"102", "102x51", "102x152"}),
    commands=RasterCommandSet(
        # V6 §3.1 lists only ESC @ as initialisation; its USB flow charts (§6.1-6.4 p.26-29)
        # send 200 invalidate bytes first to clear a job left in an error state. The printer
        # ignores invalidate bytes (V6 `ESC @` p.19; raster-protocol.md §1.1).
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
)

QL_820NWB = BrotherModel(
    profile=ModelProfile(
        identifier="QL-820NWB",
        capabilities=ModelCapabilities(
            # 300 x 300 dpi standard mode (QL800 §2.3.1 p.17). The 600 dpi feed mode is out of
            # scope.
            resolution=Resolution(horizontal_dpi=300, vertical_dpi=300),
            # The head's pin count (QL800 §2.3.5 p.23); see QL_700.
            max_print_width_dots=720,
            # Continuous length limits at 300 dpi along the feed (QL800 §2.3.4 p.20-21).
            min_length_dots=150,
            max_length_dots=11811,
            continuous_media=Support.SUPPORTED,  # QL800 §2.3.2 p.17-20
            die_cut_media=Support.SUPPORTED,  # QL800 §2.3.2 p.17-20
            # QL800 puts no model restriction on the cut commands, and BRO-WEB-QL820NWB-SPEC
            # lists an automatic cutter. Cutter behaviour still needs BR-HW05.
            automatic_cutting=Support.SUPPORTED,
            # Two-colour commands are documented (QL800 p.34, p.36, p.39), but the media
            # geometry, the colour-plane mapping and black-only printing are not (BR-Q04,
            # BR-HW04). Two-colour output is deferred.
            two_color=Support.UNKNOWN,
            # TIFF compression is supported on QL-810W/820NWB (QL800 p.37).
            compression=Support.SUPPORTED,
            # 32-byte status packet over USB (QL800 p.26-27). The network flow has none.
            status_reporting=Support.SUPPORTED,
        ),
    ),
    family=R101_720,
    continuous_margin_min_dots=35,  # QL800 §2.3.3 p.20
    continuous_margin_max_dots=1500,  # QL800 §2.3.3 p.20
    die_cut_margin_dots=0,  # QL800 §2.3.3 p.20 (D4-FEED)
    documented_media=_R101_720_MEDIA,
    # QL800 excludes no media explicitly; 102 mm media are simply not listed (unknown).
    excluded_media=frozenset(),
    commands=RasterCommandSet(
        # 400 invalidate bytes are part of the initialisation (QL800 §2.1 p.9).
        invalidate_bytes=400,
        # ESC i a, ESC i !, ESC i A and ESC i K are defined for every QL-800-series model
        # (QL800 §3-4 p.25-39; raster-protocol.md §1.2). Raster mode is not the default on the
        # QL-800 series (QL800 p.33), so it must be selected.
        command_mode_switch=True,
        status_notification=True,
        cut_every=True,
        expanded_mode=True,
        # M is defined for QL-810W/820NWB, not QL-800 (QL800 p.33, "The QL-800 does not
        # support the compression mode").
        select_compression=True,
    ),
)

MODELS: tuple[BrotherModel, ...] = (QL_700, QL_820NWB)
"""The implemented models, in inventory order (tusj-compatibility.md §3.5)."""
