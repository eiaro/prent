"""The Brother QL compatibility identifier inventory and its documentation status.

The 19 model and 28 media identifier *names* are the compatibility targets inventoried for
Tusj (``docs/tusj-compatibility.md`` §3.5, decision D-IDS). They are kept exactly, in their
inventory order. A name in this inventory is a *known* identifier, whether or not Prent
implements it: a known identifier is never reported as unknown (TC-ID-05, TC-ID-07).

Which manufacturer reference lists each identifier is taken from
``docs/protocols/brother/models-and-media.md`` §2 (models) and §3 (media). Being listed by a
reference is not support: whether a model can use a media is decided per model
(:mod:`prent.drivers.brother_ql_raster.catalog`).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

__all__ = [
    "BRO_QL600_R102",
    "BRO_QL800_R101",
    "BRO_QL1100_R100",
    "BRO_QL_V6",
    "MEDIA_IDENTIFIERS",
    "MODEL_IDENTIFIERS",
    "CompatibilityIdentifier",
    "IdentifierStatus",
]

# Reference IDs from docs/protocol-references.md (Brother QL, primary references).
BRO_QL_V6 = "BRO-QL-V6"
BRO_QL600_R102 = "BRO-QL600-R102"
BRO_QL800_R101 = "BRO-QL800-R101"
BRO_QL1100_R100 = "BRO-QL1100-R100"


class IdentifierStatus(enum.StrEnum):
    """How far Prent has established a known identifier."""

    IMPLEMENTED = "implemented"
    """A model profile or media definition exists in this release."""

    DOCUMENTED = "documented"
    """A manufacturer reference specifies it, but this release does not implement it."""

    UNDOCUMENTED = "undocumented"
    """A compatibility name with no established manufacturer specification. No alias is
    assumed (D4-1100NWB, BR-Q02, BR-Q04)."""


@dataclass(frozen=True, slots=True)
class CompatibilityIdentifier:
    """One identifier of the compatibility inventory.

    ``references`` are the reference IDs that list the identifier (empty when undocumented).
    ``finding`` names the open finding that keeps an undocumented identifier unresolved.
    """

    identifier: str
    status: IdentifierStatus
    references: tuple[str, ...]
    finding: str | None = None


_IMPL = IdentifierStatus.IMPLEMENTED
_DOC = IdentifierStatus.DOCUMENTED
_UNDOC = IdentifierStatus.UNDOCUMENTED

_V6 = (BRO_QL_V6,)
_R102 = (BRO_QL600_R102,)
_R101 = (BRO_QL800_R101,)
_R100 = (BRO_QL1100_R100,)
_ALL = (BRO_QL_V6, BRO_QL600_R102, BRO_QL800_R101, BRO_QL1100_R100)
_V6_R100 = (BRO_QL_V6, BRO_QL1100_R100)
_NEWER = (BRO_QL600_R102, BRO_QL800_R101, BRO_QL1100_R100)


def _entry(
    identifier: str,
    status: IdentifierStatus,
    references: tuple[str, ...] = (),
    finding: str | None = None,
) -> CompatibilityIdentifier:
    return CompatibilityIdentifier(identifier, status, references, finding)


MODEL_IDENTIFIERS: tuple[CompatibilityIdentifier, ...] = (
    # models-and-media.md §2: the reference whose cover, USB product-ID table and status
    # model-code table name the model.
    _entry("QL-500", _DOC, _V6),
    _entry("QL-550", _IMPL, _V6),
    _entry("QL-560", _DOC, _V6),
    _entry("QL-570", _IMPL, _V6),
    _entry("QL-580N", _IMPL, _V6),
    _entry("QL-600", _DOC, _R102),
    _entry("QL-650TD", _IMPL, _V6),
    _entry("QL-700", _IMPL, _V6),
    _entry("QL-710W", _DOC, _R102),
    _entry("QL-720NW", _DOC, _R102),
    _entry("QL-800", _IMPL, _R101),
    _entry("QL-810W", _IMPL, _R101),
    _entry("QL-820NWB", _IMPL, _R101),
    _entry("QL-1050", _IMPL, _V6),
    _entry("QL-1060N", _IMPL, _V6),
    _entry("QL-1100", _IMPL, _R100),
    # No reference, USB product ID or status model code names it (BR-Q01, D4-1100NWB).
    _entry("QL-1100NWB", _UNDOC, finding="BR-Q01"),
    _entry("QL-1110NWB", _IMPL, _R100),
    _entry("QL-1115NWB", _DOC, _R100),
)
"""The 19 model identifiers, in inventory order (tusj-compatibility.md §3.5)."""

MEDIA_IDENTIFIERS: tuple[CompatibilityIdentifier, ...] = (
    # models-and-media.md §3: the references whose page-size tables list the media that the
    # identifier's name corresponds to (name correspondence approved for seven identifiers in
    # issue #19 and applied to 14 more in issue #29, models-and-media.md §9.2).
    _entry("12", _IMPL, _ALL),
    # No 18 mm tape in any reference (BR-Q02).
    _entry("18", _UNDOC, finding="BR-Q02"),
    _entry("29", _IMPL, _ALL),
    _entry("38", _IMPL, _ALL),
    _entry("50", _IMPL, _ALL),
    _entry("54", _IMPL, _ALL),
    _entry("62", _IMPL, _ALL),
    # Two-colour media: no geometry, status code or plane mapping documented (BR-Q04).
    _entry("62red", _UNDOC, finding="BR-Q04"),
    # Documented, but the geometry is unresolved on every model that lists it (BR-C25).
    _entry("102", _DOC, _V6_R100),
    _entry("103", _IMPL, _R100),
    _entry("17x54", _IMPL, _ALL),
    _entry("17x87", _IMPL, _ALL),
    _entry("23x23", _IMPL, _ALL),
    _entry("29x42", _DOC, _NEWER),
    _entry("29x90", _IMPL, _ALL),
    # The references list 38 mm x 90 mm, not 39 x 90; no alias is assumed (BR-Q02).
    _entry("39x90", _UNDOC, finding="BR-Q02"),
    _entry("39x48", _IMPL, _ALL),
    _entry("52x29", _IMPL, _ALL),
    _entry("54x29", _DOC, _R101),
    _entry("60x86", _DOC, _NEWER),
    _entry("62x29", _IMPL, _ALL),
    _entry("62x100", _IMPL, _ALL),
    _entry("102x51", _IMPL, _V6_R100),
    _entry("102x152", _IMPL, _V6_R100),
    _entry("103x164", _IMPL, _R100),
    _entry("d12", _IMPL, _ALL),
    _entry("d24", _IMPL, _ALL),
    _entry("d58", _IMPL, _ALL),
)
"""The 28 media identifiers, in inventory order (tusj-compatibility.md §3.5)."""
