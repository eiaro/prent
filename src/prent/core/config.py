"""Printer configuration and identity."""

from __future__ import annotations

from dataclasses import dataclass

from prent.core._validation import require_driver_identifier, require_identifier
from prent.core.exceptions import ConfigurationError

__all__ = ["PrinterConfig"]


@dataclass(frozen=True, slots=True, kw_only=True)
class PrinterConfig:
    """Which printer to use: driver, model, media and connection identifier.

    Only the form of each value is validated here. Identifiers are kept exactly as given and
    compared case-sensitively (TC-ID-01, TC-ID-03). Whether the driver exists, knows the model
    and media, and supports their combination is decided by the driver. The connection string
    is stored verbatim (TC-CN-04); it is parsed by the transport layer.

    Raises:
        ConfigurationError: if a value is not a non-empty identifier string, or the driver
            identifier is not lowercase ``[a-z][a-z0-9_]*``.
    """

    driver: str
    model: str
    media: str
    connection: str

    def __post_init__(self) -> None:
        require_driver_identifier(self.driver, error=ConfigurationError)
        require_identifier(self.model, name="model identifier", error=ConfigurationError)
        require_identifier(self.media, name="media identifier", error=ConfigurationError)
        require_identifier(self.connection, name="connection identifier", error=ConfigurationError)
