"""Three-state capability support.

Kept dependency-free so that the exception hierarchy can use it.
"""

from __future__ import annotations

import enum

__all__ = ["Support"]


class Support(enum.StrEnum):
    """Whether a printer model supports a capability (AGENTS.md §9).

    ``UNKNOWN`` means the capability has not been established from documentation or
    verification. It is never treated as supported.
    """

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"

    @property
    def is_supported(self) -> bool:
        """``True`` only for :attr:`SUPPORTED`. ``UNKNOWN`` is not supported."""
        return self is Support.SUPPORTED
