"""Model capabilities.

Behaviour is decided from explicit per-model capabilities, never from manufacturer-wide
assumptions (AGENTS.md §9). Capabilities are added here only when a real driver needs them.
"""

from __future__ import annotations

from dataclasses import dataclass

from prent.core._validation import require_enum, require_identifier, require_int
from prent.core.exceptions import ConfigurationError, UnsupportedCapabilityError
from prent.core.geometry import Resolution
from prent.core.support import Support

__all__ = ["ModelCapabilities", "ModelProfile", "Support", "require_supported"]


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCapabilities:
    """What a printer model can do.

    Dimensions are in dots at ``resolution``. Length limits apply to continuous media along the
    feed; die-cut labels have the fixed length of the label.

    Three-state capabilities default to :attr:`Support.UNKNOWN`, so a capability that a driver
    does not state is never treated as supported.

    Raises:
        ConfigurationError: if a field has the wrong type, a dimension is not positive, or the
            minimum length exceeds the maximum length.
    """

    resolution: Resolution
    """Base resolution of the model."""

    max_print_width_dots: int
    """Widest raster the print head can print, across the head (for example, the pin count)."""

    min_length_dots: int
    """Shortest printable length on continuous media."""

    max_length_dots: int
    """Longest printable length on continuous media."""

    continuous_media: Support = Support.UNKNOWN
    die_cut_media: Support = Support.UNKNOWN
    automatic_cutting: Support = Support.UNKNOWN
    two_color: Support = Support.UNKNOWN
    compression: Support = Support.UNKNOWN
    quality_priority: Support = Support.UNKNOWN
    """Whether the printer can be asked to favour print quality over speed. Independent of
    resolution."""
    status_reporting: Support = Support.UNKNOWN
    """Whether the model can report its status (independent of whether a transport can)."""

    def __post_init__(self) -> None:
        if not isinstance(self.resolution, Resolution):
            raise ConfigurationError(f"resolution must be a Resolution, got {self.resolution!r}")
        require_int(
            self.max_print_width_dots,
            name="max_print_width_dots",
            minimum=1,
            error=ConfigurationError,
        )
        require_int(
            self.min_length_dots, name="min_length_dots", minimum=1, error=ConfigurationError
        )
        require_int(
            self.max_length_dots, name="max_length_dots", minimum=1, error=ConfigurationError
        )
        if self.min_length_dots > self.max_length_dots:
            raise ConfigurationError(
                f"min_length_dots ({self.min_length_dots}) must not exceed "
                f"max_length_dots ({self.max_length_dots})"
            )
        for name in _SUPPORT_FIELDS:
            require_enum(getattr(self, name), Support, name=name, error=ConfigurationError)


_SUPPORT_FIELDS = (
    "continuous_media",
    "die_cut_media",
    "automatic_cutting",
    "two_color",
    "compression",
    "quality_priority",
    "status_reporting",
)


@dataclass(frozen=True, slots=True)
class ModelProfile:
    """A printer model as offered by a driver: its identifier and capabilities.

    The identifier is kept exactly as given and compared case-sensitively (TC-ID-01).

    Raises:
        ConfigurationError: if the identifier is invalid or capabilities has the wrong type.
    """

    identifier: str
    capabilities: ModelCapabilities

    def __post_init__(self) -> None:
        require_identifier(self.identifier, name="model identifier", error=ConfigurationError)
        if not isinstance(self.capabilities, ModelCapabilities):
            raise ConfigurationError(
                f"capabilities must be ModelCapabilities, got {self.capabilities!r}"
            )


def require_supported(support: Support, *, capability: str) -> None:
    """Raise unless *support* is :attr:`Support.SUPPORTED`.

    Both :attr:`Support.UNSUPPORTED` and :attr:`Support.UNKNOWN` are rejected: unknown
    capabilities are never treated as supported.

    Raises:
        UnsupportedCapabilityError: with ``support`` set to the rejected state.
        ConfigurationError: if *support* is not a :class:`Support`.
    """
    require_enum(support, Support, name="support", error=ConfigurationError)
    if support is not Support.SUPPORTED:
        raise UnsupportedCapabilityError(capability, support)
