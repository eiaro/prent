"""Printable geometry of the implemented media on a 720-pin Brother QL print head.

All values are documented dot counts at 300 dpi in both directions [M]. They are taken as
authoritative and never recomputed from millimetres (models-and-media.md §6.1, TC-MD-05).
600 dpi values are undocumented (BR-Q06) and out of scope.

Sources: ``BRO-QL-V6`` §3.2.2 p.7-9 (sizes and offsets) and §3.2.5 p.11 (pins);
``BRO-QL800-R101`` §2.3.2 p.17-20 (sizes and offsets) and §2.3.5 p.23-24 (pins). Both
references give identical values for these seven media (models-and-media.md §6.2, §6.3).

**Orientation is unresolved.** The references name the margins "left" and "right", and Prent
keeps those names. Which physical end of the head, and which end of a raster line, the left
margin is on is not established (BR-C03, BR-C12). It is decided only by the asymmetric
hardware test pattern of BR-HW01 (D4-ORI). Nothing in this module may be read as a byte or
bit order.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from prent.core.geometry import PrintableArea

__all__ = ["HEAD_720_GEOMETRY", "MediaGeometry", "PinLayout"]


@dataclass(frozen=True, slots=True)
class PinLayout:
    """Head pins for one media: left margin, print area and right margin, as documented.

    "Left" and "right" are the references' names; their physical side is unresolved (BR-C03).
    """

    left_margin_pins: int
    print_pins: int
    right_margin_pins: int

    @property
    def total_pins(self) -> int:
        """The sum of the three fields. It equals the head's pin count for consistent data."""
        return self.left_margin_pins + self.print_pins + self.right_margin_pins


@dataclass(frozen=True, slots=True, kw_only=True)
class MediaGeometry:
    """The documented raster geometry of one media on one head family, in dots.

    Width is across the head; length is along the feed.

    - ``tape_width_dots``: the media's width.
    - ``width_offset_dots``: blank media between each edge and the print area.
    - ``pins``: the head pins the print area and margins fall on.
    - ``printable_area``: the printable width, and for die-cut media the printable length.
    - ``label_length_dots`` and ``length_offset_dots``: for die-cut media, the label length and
      the blank label stock before and after the print area; ``None`` for continuous media.

    The feed command value is a model parameter, not a media property
    (:attr:`~prent.drivers.brother_ql_raster.models.BrotherModel.die_cut_margin_dots`).
    """

    tape_width_dots: int
    width_offset_dots: int
    pins: PinLayout
    printable_area: PrintableArea
    label_length_dots: int | None = None
    length_offset_dots: int | None = None


def _continuous(
    tape_width: int, width_offset: int, left: int, printable: int, right: int
) -> MediaGeometry:
    return MediaGeometry(
        tape_width_dots=tape_width,
        width_offset_dots=width_offset,
        pins=PinLayout(left, printable, right),
        printable_area=PrintableArea(width_dots=printable),
    )


HEAD_720_GEOMETRY: Mapping[str, MediaGeometry] = MappingProxyType(
    {
        # Continuous tape: tape width, width offset, pins left / print / right.
        # Width offset is 18 dots, except 23 dots for 54 mm (V6 p.7; QL800 p.17-18).
        "12": _continuous(142, 18, 585, 106, 29),
        "29": _continuous(342, 18, 408, 306, 6),
        "38": _continuous(449, 18, 295, 413, 12),
        "50": _continuous(590, 18, 154, 554, 12),
        "54": _continuous(636, 23, 130, 590, 0),
        "62": _continuous(732, 18, 12, 696, 12),
        # Die-cut 62 mm x 29 mm: label 732 x 341 dots, printable 696 x 271, width offset 18,
        # length offset 35 (V6 §3.2.2 p.7-9, §3.2.5 p.11; QL800 §2.3.2 p.17-20, §2.3.5
        # p.23-24; models-and-media.md §6.3).
        "62x29": MediaGeometry(
            tape_width_dots=732,
            width_offset_dots=18,
            pins=PinLayout(12, 696, 12),
            printable_area=PrintableArea(width_dots=696, length_dots=271),
            label_length_dots=341,
            length_offset_dots=35,
        ),
    }
)
"""Geometry of the implemented media on the 720-pin head families V6-720 and R101-720."""
