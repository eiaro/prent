"""Prent: an extensible, vendor-independent Python SDK for thermal label printers.

This pre-release contains the protocol-independent core domain model only. No printer
drivers, transports or printing API are implemented yet; see ROADMAP.md.
"""

from prent.core.capabilities import ModelCapabilities, ModelProfile, require_supported
from prent.core.config import PrinterConfig
from prent.core.exceptions import (
    ConfigurationError,
    DriverNotFoundError,
    ImageValidationError,
    IncompatibleMediaError,
    InvalidPrintOptionsError,
    InvalidPrintResultError,
    PrentError,
    PrinterError,
    ProtocolError,
    TransportConnectionError,
    TransportError,
    TransportTimeoutError,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedCapabilityError,
    UnsupportedMediaError,
    UnsupportedModelError,
)
from prent.core.geometry import (
    MM_PER_INCH,
    PrintableArea,
    Resolution,
    Rounding,
    dots_to_mm,
    mm_to_dots,
)
from prent.core.jobs import (
    CompressionMode,
    CutMode,
    PrintOptions,
    PrintResult,
    Threshold,
    resolve_compression,
)
from prent.core.media import Color, Media, MediaForm, require_media_compatible
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.status import PrinterCondition
from prent.core.support import Support

__all__ = [
    "MM_PER_INCH",
    "Color",
    "CompressionMode",
    "ConfigurationError",
    "CutMode",
    "DriverNotFoundError",
    "ImageValidationError",
    "IncompatibleMediaError",
    "InvalidPrintOptionsError",
    "InvalidPrintResultError",
    "Media",
    "MediaForm",
    "ModelCapabilities",
    "ModelProfile",
    "PrentError",
    "PrintOptions",
    "PrintOutcome",
    "PrintResult",
    "PrintableArea",
    "PrinterCondition",
    "PrinterConfig",
    "PrinterError",
    "ProtocolError",
    "Resolution",
    "Rounding",
    "SubmissionState",
    "Support",
    "Threshold",
    "TransportConnectionError",
    "TransportError",
    "TransportTimeoutError",
    "UnknownMediaError",
    "UnknownModelError",
    "UnsupportedCapabilityError",
    "UnsupportedMediaError",
    "UnsupportedModelError",
    "__version__",
    "dots_to_mm",
    "mm_to_dots",
    "require_media_compatible",
    "require_supported",
    "resolve_compression",
]

__version__ = "0.1.0.dev0"
