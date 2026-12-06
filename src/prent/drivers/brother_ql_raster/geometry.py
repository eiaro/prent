"""Printable geometry of the implemented media, per Brother QL head family.

All values are documented dot counts at 300 dpi in both directions [M]. They are taken as
authoritative and never recomputed from millimetres (models-and-media.md §6.1, TC-MD-05).
600 dpi values are undocumented (BR-Q06) and out of scope.

Each head family has its own table, taken from its own reference (issue #29): a value is never
carried over from another family or reference. A table holds a media only when

- the family's reference lists the media and gives its geometry consistently, and
- the official Brother driver output [B] for the family's models reproduces that geometry
  (docs/protocols/brother/blackbox-reference.md §5, §13).

Media whose documented geometry is inconsistent, or contradicted by the driver output, are not
in the table. The family records them as unresolved with the finding that keeps them so
(:attr:`~prent.drivers.brother_ql_raster.models.HeadFamily.unresolved_media`), and the
catalogue rejects them as unknown (D4-CONF, D7-Q05).

Sources: ``BRO-QL-V6`` §3.2.2 p.7-9 (sizes and offsets) and §3.2.5 p.11-12 (pins);
``BRO-QL800-R101`` §2.3.2 p.17-20 and §2.3.5 p.23-24; ``BRO-QL1100-R100`` §2.3.2 p.17-20 and
§2.3.5 p.23-24 (models-and-media.md §6.2, §6.3).

**Raster placement.** The references name the margins "left" and "right", and Prent keeps those
names. Brother's "right" margin lies at the first data byte of a raster line under the
implementation rule ``H-RLM`` (D27-ORI), which reproduces the official drivers' raster output
for the 12 models of the black-box dataset
(:attr:`~prent.drivers.brother_ql_raster.models.BrotherModel.raster_orientation`). Which
physical end of the print head that is, is not recorded here (D27-BITPOS).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from prent.core.geometry import PrintableArea

__all__ = [
    "HEAD_720_GEOMETRY",
    "R100_1296_GEOMETRY",
    "V6_1296_GEOMETRY",
    "MediaGeometry",
    "PinLayout",
]


@dataclass(frozen=True, slots=True)
class PinLayout:
    """Head pins for one media: left margin, print area and right margin, as documented.

    "Left" and "right" are the references' names. In raster data, the "right" margin lies at
    the first data byte under ``H-RLM`` (D27-ORI); their physical side is not recorded
    (D27-BITPOS).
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
    - ``print_information_width_mm``: the media width byte of ``ESC i z`` where the reference
      gives one that differs from the nominal width, otherwise ``None`` (the media's nominal
      width is sent). Only 103 mm media differ: 104 (raster-protocol.md §2).

    The feed command value is a model parameter, not a media property
    (:attr:`~prent.drivers.brother_ql_raster.models.BrotherModel.die_cut_margin_dots`).
    """

    tape_width_dots: int
    width_offset_dots: int
    pins: PinLayout
    printable_area: PrintableArea
    label_length_dots: int | None = None
    length_offset_dots: int | None = None
    print_information_width_mm: int | None = None


def _continuous(
    tape_width: int,
    width_offset: int,
    pins: tuple[int, int, int],
    *,
    print_information_width_mm: int | None = None,
) -> MediaGeometry:
    left, printable, right = pins
    return MediaGeometry(
        tape_width_dots=tape_width,
        width_offset_dots=width_offset,
        pins=PinLayout(left, printable, right),
        printable_area=PrintableArea(width_dots=printable),
        print_information_width_mm=print_information_width_mm,
    )


def _label(
    size: tuple[int, int],
    width_offset: int,
    pins: tuple[int, int, int],
    printable_length: int,
    length_offset: int,
    *,
    print_information_width_mm: int | None = None,
) -> MediaGeometry:
    """A die-cut or round label: label width x length, offsets and pins, in dots."""
    tape_width, label_length = size
    left, printable, right = pins
    return MediaGeometry(
        tape_width_dots=tape_width,
        width_offset_dots=width_offset,
        pins=PinLayout(left, printable, right),
        printable_area=PrintableArea(width_dots=printable, length_dots=printable_length),
        label_length_dots=label_length,
        length_offset_dots=length_offset,
        print_information_width_mm=print_information_width_mm,
    )


HEAD_720_GEOMETRY: Mapping[str, MediaGeometry] = MappingProxyType(
    {
        # V6 §3.2.2 p.7-9 and §3.2.5 p.11 give the same values as QL800 §2.3.2 p.17-20 and
        # §2.3.5 p.23-24 for each of these 17 media; both are cited, neither is inherited.
        # Continuous tape: tape width, width offset, pins left / print / right. Width offset
        # is 18 dots, except 23 dots for 54 mm.
        "12": _continuous(142, 18, (585, 106, 29)),
        "29": _continuous(342, 18, (408, 306, 6)),
        "38": _continuous(449, 18, (295, 413, 12)),
        "50": _continuous(590, 18, (154, 554, 12)),
        "54": _continuous(636, 23, (130, 590, 0)),
        "62": _continuous(732, 18, (12, 696, 12)),
        # Die-cut and round labels: (label width, label length), width offset, pins, printable
        # length, length offset. Width offset 18 dots for rectangular labels; round labels
        # 24, 24 and 35 dots.
        "17x54": _label((201, 636), 18, (555, 165, 0), 566, 35),
        "17x87": _label((201, 1026), 18, (555, 165, 0), 956, 35),
        "23x23": _label((272, 272), 18, (442, 236, 42), 202, 35),
        "29x90": _label((342, 1061), 18, (408, 306, 6), 991, 35),
        "39x48": _label((461, 565), 18, (289, 425, 6), 495, 35),
        "52x29": _label((614, 341), 18, (142, 578, 0), 271, 35),
        "62x29": _label((732, 341), 18, (12, 696, 12), 271, 35),
        "62x100": _label((732, 1179), 18, (12, 696, 12), 1109, 35),
        "d12": _label((142, 142), 24, (513, 94, 113), 94, 24),
        "d24": _label((284, 284), 24, (442, 236, 42), 236, 24),
        "d58": _label((688, 688), 35, (51, 618, 51), 618, 35),
        # Not implemented on R101-720 (QL800 only lists them): 29x42 (BR-C24), 54x29 (BR-C22)
        # and 60x86 (BR-C23). See R101_720 in models.py.
    }
)
"""Geometry of the implemented media on the 720-pin families V6-720 and R101-720."""

V6_1296_GEOMETRY: Mapping[str, MediaGeometry] = MappingProxyType(
    {
        # V6 §3.2.2 p.7-9 (sizes and offsets) and §3.2.5 p.12 (1296-pin head).
        "12": _continuous(142, 18, (1116, 106, 74)),
        "29": _continuous(342, 18, (940, 306, 50)),
        "38": _continuous(449, 18, (827, 413, 56)),
        "50": _continuous(590, 18, (686, 554, 56)),
        "54": _continuous(636, 23, (662, 590, 44)),
        "62": _continuous(732, 18, (544, 696, 56)),
        "17x54": _label((201, 636), 18, (1087, 165, 44), 566, 35),
        "17x87": _label((201, 1026), 18, (1087, 165, 44), 956, 35),
        "23x23": _label((272, 272), 18, (976, 236, 84), 202, 35),
        "29x90": _label((342, 1061), 18, (940, 306, 50), 991, 35),
        "39x48": _label((461, 565), 18, (821, 425, 50), 495, 35),
        "52x29": _label((614, 341), 18, (674, 578, 44), 271, 35),
        "62x29": _label((732, 341), 18, (544, 696, 56), 271, 35),
        "62x100": _label((732, 1179), 18, (544, 696, 56), 1109, 35),
        "102x51": _label((1200, 596), 18, (76, 1164, 56), 526, 35),
        "102x152": _label((1200, 1804), 18, (76, 1164, 56), 1660, 72),
        "d12": _label((142, 142), 24, (1046, 94, 156), 94, 24),
        "d24": _label((284, 284), 24, (975, 236, 85), 236, 24),
        "d58": _label((688, 688), 35, (584, 618, 94), 618, 35),
        # Not implemented: 102 continuous (BR-C25).
    }
)
"""Geometry of the implemented media on the V6-1296 family (QL-1050, QL-1060N)."""

R100_1296_GEOMETRY: Mapping[str, MediaGeometry] = MappingProxyType(
    {
        # QL1100 §2.3.2 p.17-20 (sizes and offsets) and §2.3.5 p.23-24 (pins).
        "12": _continuous(142, 18, (1116, 106, 74)),
        "29": _continuous(342, 18, (940, 306, 50)),
        "38": _continuous(449, 18, (827, 413, 56)),
        "50": _continuous(590, 18, (686, 554, 56)),
        "54": _continuous(636, 23, (662, 590, 44)),
        # 103 mm: width offset 12 dots (QL1100 p.17-18). ESC i z and the status packet use
        # width 104 (QL1100 p.29 and the ESC i z example p.37; raster-protocol.md §2).
        "103": _continuous(1224, 12, (58, 1200, 38), print_information_width_mm=104),
        "17x54": _label((201, 636), 18, (1087, 165, 44), 566, 35),
        "17x87": _label((201, 1026), 18, (1087, 165, 44), 956, 35),
        "29x90": _label((342, 1061), 18, (940, 306, 50), 991, 35),
        "39x48": _label((461, 565), 18, (821, 425, 50), 495, 35),
        "52x29": _label((614, 341), 18, (674, 578, 44), 271, 35),
        # Length offset 36 dots as QL1100 documents it; 526 + 2 x 36 = 598, not the 596-dot
        # label (BR-C05). The printable geometry is consistent and reproduced by the drivers;
        # the offset affects no raster data.
        "102x51": _label((1200, 596), 18, (76, 1164, 56), 526, 36),
        "102x152": _label((1200, 1804), 18, (76, 1164, 56), 1660, 72),
        # Label 1941 dots as documented; 1822 + 2 x 59 = 1940 (BR-C20). Width offset 12 dots.
        "103x164": _label(
            (1224, 1941), 12, (58, 1200, 38), 1822, 59, print_information_width_mm=104
        ),
        "d12": _label((142, 142), 24, (1046, 94, 156), 94, 24),
        "d24": _label((284, 284), 24, (975, 236, 85), 236, 24),
        "d58": _label((688, 688), 35, (584, 618, 94), 618, 35),
        # Not implemented: 62, 62x29, 62x100 (BR-C02), 23x23 (BR-C04), 102 (BR-C25),
        # 29x42 (BR-C24) and 60x86 (BR-C23).
    }
)
"""Geometry of the implemented media on the R100-1296 family (QL-1100, QL-1110NWB)."""
