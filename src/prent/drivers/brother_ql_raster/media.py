"""Physical media definitions of the implemented monochrome Brother QL media.

Only the physical stock is described here, in millimetres, with the core
:class:`~prent.core.media.Media` type. Raster geometry (dots, pins, offsets) depends on the
model's print head and is in :mod:`prent.drivers.brother_ql_raster.geometry`.

The millimetre values are the nominal sizes by which Brother's raster references name the
media ("62 mm" continuous tape, "62 mm x 29 mm" die-cut labels, "12 mm Dia" round labels):
``BRO-QL-V6`` §3.2.2 p.7-9, ``BRO-QL800-R101`` §2.3.2 p.17-20 and ``BRO-QL1100-R100``
§2.3.2 p.17-20 (models-and-media.md §3). The identifier-to-media name correspondence of the
first seven identifiers was approved by the maintainer in issue #19 (BR-Q02); that of the
other 14 is applied in issue #29 (models-and-media.md §9.2). The documented dot values are
not recomputed from these millimetres (TC-MD-05).

A media is defined here only when at least one implemented model has its geometry. ``102``,
``29x42``, ``54x29`` and ``60x86`` are documented, but their geometry is unresolved on every
model that lists them (BR-C22 to BR-C25). The two-colour roll ``62red`` is deferred (BR-Q04),
so every media here is black only.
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


def _label(identifier: str, width_mm: int, length_mm: int) -> Media:
    return Media(
        identifier=identifier,
        form=MediaForm.DIE_CUT,
        width_mm=width_mm,
        length_mm=length_mm,
        colors=(Color.BLACK,),
    )


def _round(identifier: str, diameter_mm: int) -> Media:
    return Media(
        identifier=identifier,
        form=MediaForm.ROUND,
        width_mm=diameter_mm,
        length_mm=diameter_mm,
        colors=(Color.BLACK,),
    )


MEDIA: tuple[Media, ...] = (
    _continuous("12", 12),
    _continuous("29", 29),
    _continuous("38", 38),
    _continuous("50", 50),
    _continuous("54", 54),
    _continuous("62", 62),
    _continuous("103", 103),
    _label("17x54", 17, 54),
    _label("17x87", 17, 87),
    _label("23x23", 23, 23),
    _label("29x90", 29, 90),
    _label("39x48", 39, 48),
    _label("52x29", 52, 29),
    _label("62x29", 62, 29),
    _label("62x100", 62, 100),
    _label("102x51", 102, 51),
    _label("102x152", 102, 152),
    _label("103x164", 103, 164),
    _round("d12", 12),
    _round("d24", 24),
    _round("d58", 58),
)
"""The implemented media, in inventory order (tusj-compatibility.md §3.5)."""
