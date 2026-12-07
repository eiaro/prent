"""Prent: an extensible, vendor-independent Python SDK for thermal label printers.

This pre-release contains the protocol-independent core: the domain model, the driver
contract, the driver registry and the ``Printer`` facade. Transports (TCP, USB, Linux device
file and a mock) are in :mod:`prent.transports`. The built-in ``brother_ql_raster`` driver is
registered as a ``prent.drivers`` entry point and loaded only when it is first selected;
``import prent`` imports no driver. See ROADMAP.md.
"""

from prent.core.capabilities import ModelCapabilities, ModelProfile, require_supported
from prent.core.config import PrinterConfig
from prent.core.driver import (
    DRIVER_CONTRACT_VERSION,
    Driver,
    JobGeometry,
    PreparedJob,
    PrintTarget,
)
from prent.core.exceptions import (
    ConfigurationError,
    DriverContractError,
    DriverLoadError,
    DriverNotFoundError,
    DuplicateDriverError,
    ImageValidationError,
    IncompatibleDriverError,
    IncompatibleMediaError,
    InvalidPrintOptionsError,
    InvalidPrintResultError,
    PrentError,
    PreparedJobError,
    PrinterError,
    ProtocolError,
    TransportConnectionError,
    TransportContractError,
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
    PrintPriority,
    PrintResult,
    Threshold,
    resolve_compression,
)
from prent.core.media import Color, Media, MediaForm, require_media_compatible
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.printer import Printer, list_drivers, list_media, list_models
from prent.core.registry import ENTRY_POINT_GROUP, DriverRegistry, default_registry
from prent.core.status import (
    PrinterCondition,
    PrinterState,
    PrinterStatus,
    ReportedMedia,
    StatusCapabilities,
)
from prent.core.support import Support

__all__ = [
    "DRIVER_CONTRACT_VERSION",
    "ENTRY_POINT_GROUP",
    "MM_PER_INCH",
    "Color",
    "CompressionMode",
    "ConfigurationError",
    "CutMode",
    "Driver",
    "DriverContractError",
    "DriverLoadError",
    "DriverNotFoundError",
    "DriverRegistry",
    "DuplicateDriverError",
    "ImageValidationError",
    "IncompatibleDriverError",
    "IncompatibleMediaError",
    "InvalidPrintOptionsError",
    "InvalidPrintResultError",
    "JobGeometry",
    "Media",
    "MediaForm",
    "ModelCapabilities",
    "ModelProfile",
    "PrentError",
    "PreparedJob",
    "PreparedJobError",
    "PrintOptions",
    "PrintOutcome",
    "PrintPriority",
    "PrintResult",
    "PrintTarget",
    "PrintableArea",
    "Printer",
    "PrinterCondition",
    "PrinterConfig",
    "PrinterError",
    "PrinterState",
    "PrinterStatus",
    "ProtocolError",
    "ReportedMedia",
    "Resolution",
    "Rounding",
    "StatusCapabilities",
    "SubmissionState",
    "Support",
    "Threshold",
    "TransportConnectionError",
    "TransportContractError",
    "TransportError",
    "TransportTimeoutError",
    "UnknownMediaError",
    "UnknownModelError",
    "UnsupportedCapabilityError",
    "UnsupportedMediaError",
    "UnsupportedModelError",
    "__version__",
    "default_registry",
    "dots_to_mm",
    "list_drivers",
    "list_media",
    "list_models",
    "mm_to_dots",
    "require_media_compatible",
    "require_supported",
    "resolve_compression",
]

__version__ = "0.1.0.dev0"
