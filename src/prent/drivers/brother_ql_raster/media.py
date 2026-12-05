"""Physical media definitions of the initial monochrome Brother QL media.

Only the physical stock is described here, in millimetres, with the core
:class:`~prent.core.media.Media` type. Raster geometry (dots, pins, offsets) depends on the
model's print head and is in :mod:`prent.drivers.brother_ql_raster.geometry`.

The millimetre values are the nominal sizes by which Brother's raster references name the
media ("62 mm" continuous tape, "62 mm x 29 mm" die-cut labels): ``BRO-QL-V6`` §3.2.2
p.7-9 and ``BRO-QL800-R101`` §2.3.2 p.17-20 (models-and-media.md §3). The identifier-to-media
name correspondence of these seven identifiers was approved by the maintainer in issue #19
(BR-Q02). The documented dot values are not recomputed from these millimetres (TC-MD-05).

The two-colour roll ``62red`` is deferred (BR-Q04), so every media here is black only.
"""

from __future__ import annotations

from prent.core.media import Color, Media, MediaForm

__all__ = ["MEDIA"]


def _continuous(identifier: str, width_mm: int) -> Media:
    return Media(
        identifier=identifier,
        form=MediaForm.CONTINUOUS,
        width_mm=width_mm,
        colors=(Color.BLACK,),
    )


MEDIA: tuple[Media, ...] = (
    _continuous("12", 12),
    _continuous("29", 29),
    _continuous("38", 38),
    _continuous("50", 50),
    _continuous("54", 54),
    _continuous("62", 62),
    Media(
        identifier="62x29",
        form=MediaForm.DIE_CUT,
        width_mm=62,
        length_mm=29,
        colors=(Color.BLACK,),
    ),
)
"""The implemented media, in inventory order (tusj-compatibility.md §3.5)."""
