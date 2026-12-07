"""Markers for values the manufacturer documentation does not establish."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Unresolved"]


@dataclass(frozen=True, slots=True)
class Unresolved:
    """A protocol value that the approved references do not establish.

    It stands where a number would otherwise be, so that code which needs the value has to
    handle its absence explicitly. Never substitute a guessed value (D4-CONF).

    ``finding`` names the open conflict or question in
    ``docs/archive/brother-ql/findings.md``; ``verification`` names the hardware verification
    that is expected to resolve it.
    """

    finding: str
    verification: str
