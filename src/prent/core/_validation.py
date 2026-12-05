"""Private validation helpers shared by the core domain types."""

from __future__ import annotations

import enum
import math
import re
from fractions import Fraction
from typing import TypeVar

from prent.core.exceptions import PrentError

_E = TypeVar("_E", bound=enum.Enum)


def require_int(
    value: object, *, name: str, minimum: int, error: type[PrentError], maximum: int | None = None
) -> int:
    """Return *value* if it is an ``int`` (not ``bool``) within the bounds, else raise *error*."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise error(f"{name} must be an integer, got {type(value).__name__}")
    if value < minimum:
        raise error(f"{name} must be at least {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise error(f"{name} must be at most {maximum}, got {value}")
    return value


def require_enum(value: object, enum_type: type[_E], *, name: str, error: type[PrentError]) -> _E:
    """Return *value* if it is a member of *enum_type*, else raise *error*."""
    if not isinstance(value, enum_type):
        raise error(f"{name} must be a {enum_type.__name__}, got {value!r}")
    return value


def require_identifier(value: object, *, name: str, error: type[PrentError]) -> str:
    """Validate an identifier string: non-empty, no surrounding or embedded control whitespace.

    Identifiers are compared exactly and case-sensitively, so they are never normalised.
    """
    if not isinstance(value, str):
        raise error(f"{name} must be a string, got {type(value).__name__}")
    if not value:
        raise error(f"{name} must not be empty")
    if value != value.strip() or any(ch.isspace() for ch in value):
        raise error(f"{name} must not contain whitespace, got {value!r}")
    if not value.isprintable():
        raise error(f"{name} must contain only printable characters, got {value!r}")
    return value


_DRIVER_ID = re.compile(r"[a-z][a-z0-9_]*")


def require_driver_identifier(value: object, *, error: type[PrentError]) -> str:
    """Validate a driver identifier: lowercase ASCII letter, then letters, digits or ``_``."""
    text = require_identifier(value, name="driver identifier", error=error)
    if not _DRIVER_ID.fullmatch(text):
        raise error(
            "driver identifier must start with a lowercase letter and contain only lowercase "
            f"letters, digits and underscores, got {text!r}"
        )
    return text


def to_fraction(value: object, *, name: str, error: type[PrentError]) -> Fraction:
    """Convert an ``int``, ``float`` or ``Fraction`` to an exact ``Fraction``.

    A ``float`` is interpreted by its shortest decimal representation (``repr``), so ``25.4``
    becomes exactly ``127/5`` rather than the nearest binary value. ``bool``, NaN and infinities
    are rejected.
    """
    if isinstance(value, bool):
        raise error(f"{name} must be a number, got bool")
    if isinstance(value, Fraction):
        return value
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise error(f"{name} must be finite, got {value!r}")
        return Fraction(repr(value))
    raise error(f"{name} must be an int, float or Fraction, got {type(value).__name__}")
