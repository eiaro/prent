"""Printer-reported conditions."""

from __future__ import annotations

from dataclasses import dataclass

from prent.core._validation import require_identifier
from prent.core.exceptions import ConfigurationError

__all__ = ["PrinterCondition", "PrinterStatus"]


@dataclass(frozen=True, slots=True)
class PrinterCondition:
    """A condition reported by a printer, such as an empty roll or an open cover.

    ``code`` is a stable, machine-readable identifier defined by the driver (for example
    ``"no_media"``). ``description`` is human-readable text suitable for showing to a user.
    The core does not define the set of codes: they are printer-specific.

    Raises:
        ConfigurationError: if the code is not a valid identifier or the description is empty.
    """

    code: str
    description: str

    def __post_init__(self) -> None:
        require_identifier(self.code, name="condition code", error=ConfigurationError)
        description: object = self.description
        if not isinstance(description, str) or not description.strip():
            raise ConfigurationError("condition description must be a non-empty string")


@dataclass(frozen=True, slots=True)
class PrinterStatus:
    """The result of a read-only status query (TC-ST-10).

    ``errors`` lists the error conditions the printer reported, in the order the driver
    decoded them; it is empty when the printer reported none. A status query never prints.

    Raises:
        ConfigurationError: if ``errors`` is not a tuple of :class:`PrinterCondition`.
    """

    errors: tuple[PrinterCondition, ...] = ()

    def __post_init__(self) -> None:
        errors: object = self.errors
        if not isinstance(errors, tuple) or not all(
            isinstance(item, PrinterCondition) for item in errors
        ):
            raise ConfigurationError("errors must be a tuple of PrinterCondition")

    @property
    def has_errors(self) -> bool:
        """``True`` if the printer reported at least one error condition."""
        return bool(self.errors)
