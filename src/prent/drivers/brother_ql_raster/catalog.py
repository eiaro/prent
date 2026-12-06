"""Lookup and validation of Brother QL models, media and model/media combinations.

Every function here works on constant, immutable data: it never communicates with a printer,
needs no hardware and has no side effects.

Identifiers are compared exactly and case-sensitively (TC-ID-01, TC-ID-03). An identifier in
the compatibility inventory is *known*; it is never reported as unknown, even when this release
does not implement it (TC-ID-07).

Model/media combinations follow D7-Q05 (``prent.core.media.require_media_compatible``):

==============================================  ===============================================
Combination                                     Disposition
==============================================  ===============================================
documented for the model and implemented        ``SUPPORTED``: accepted
explicitly excluded by the model's reference    ``UNSUPPORTED``: rejected
not listed for the model, or not documented     ``UNKNOWN``: rejected
documented, but its geometry is unresolved      ``UNKNOWN``: rejected, naming the finding
documented, but the media is not implemented    ``UNKNOWN``: rejected
==============================================  ===============================================

``SUPPORTED`` means that the combination's documented geometry is available and that the
official driver's raster output [B] reproduces it (issue #29). It is not a claim that Prent can
print it: this release has no registered Brother driver or execution path, and nothing here is
hardware-verified.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from prent.core.exceptions import (
    ConfigurationError,
    IncompatibleMediaError,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedMediaError,
    UnsupportedModelError,
)
from prent.core.geometry import PrintableArea
from prent.core.media import Media
from prent.core.support import Support
from prent.drivers.brother_ql_raster.geometry import MediaGeometry
from prent.drivers.brother_ql_raster.identifiers import (
    MEDIA_IDENTIFIERS,
    MODEL_IDENTIFIERS,
    CompatibilityIdentifier,
    IdentifierStatus,
)
from prent.drivers.brother_ql_raster.media import MEDIA
from prent.drivers.brother_ql_raster.models import MODELS, BrotherModel, MediaDocumentation

__all__ = [
    "DRIVER_IDENTIFIER",
    "ResolvedCombination",
    "get_media",
    "get_model",
    "list_media",
    "list_models",
    "media_identifier",
    "media_support",
    "model_identifier",
    "resolve",
]

DRIVER_IDENTIFIER = "brother_ql_raster"
"""The identifier the Brother QL raster driver will be registered under (decision 31).

No driver is registered yet.
"""

_MODEL_INVENTORY: Mapping[str, CompatibilityIdentifier] = MappingProxyType(
    {entry.identifier: entry for entry in MODEL_IDENTIFIERS}
)
_MEDIA_INVENTORY: Mapping[str, CompatibilityIdentifier] = MappingProxyType(
    {entry.identifier: entry for entry in MEDIA_IDENTIFIERS}
)
_MODELS: Mapping[str, BrotherModel] = MappingProxyType({item.identifier: item for item in MODELS})
_MEDIA: Mapping[str, Media] = MappingProxyType({item.identifier: item for item in MEDIA})


@dataclass(frozen=True, slots=True)
class ResolvedCombination:
    """An accepted model and media combination with its documented geometry."""

    model: BrotherModel
    media: Media
    geometry: MediaGeometry

    @property
    def printable_area(self) -> PrintableArea:
        """The printable raster area of the media on the model, in dots."""
        return self.geometry.printable_area


def list_models() -> tuple[BrotherModel, ...]:
    """The implemented models, in inventory order (TC-ID-06)."""
    return MODELS


def list_media() -> tuple[Media, ...]:
    """The implemented media, in inventory order (TC-ID-06)."""
    return MEDIA


def model_identifier(identifier: str) -> CompatibilityIdentifier:
    """Return the inventory entry of a known model identifier.

    Raises:
        UnknownModelError: if *identifier* is not in the compatibility inventory (TC-ID-05).
        ConfigurationError: if *identifier* is not a string.
    """
    entry = _MODEL_INVENTORY.get(_require_str(identifier, "model identifier"))
    if entry is None:
        raise UnknownModelError(identifier)
    return entry


def media_identifier(identifier: str) -> CompatibilityIdentifier:
    """Return the inventory entry of a known media identifier.

    Raises:
        UnknownMediaError: if *identifier* is not in the compatibility inventory (TC-ID-05).
        ConfigurationError: if *identifier* is not a string.
    """
    entry = _MEDIA_INVENTORY.get(_require_str(identifier, "media identifier"))
    if entry is None:
        raise UnknownMediaError(identifier)
    return entry


def get_model(identifier: str) -> BrotherModel:
    """Return an implemented model.

    Raises:
        UnknownModelError: if the identifier is not known at all (TC-ID-05).
        UnsupportedModelError: if it is known but not implemented in this release.
        ConfigurationError: if *identifier* is not a string.
    """
    entry = model_identifier(identifier)
    model = _MODELS.get(identifier)
    if model is not None:
        return model
    if entry.status is IdentifierStatus.UNDOCUMENTED:
        message = (
            f"printer model {identifier!r} is a known compatibility identifier, but no "
            f"manufacturer reference documents it ({entry.finding}); no alias is assumed"
        )
    else:
        message = (
            f"printer model {identifier!r} is documented in {', '.join(entry.references)}, "
            "but is not implemented in this release of Prent; implemented models: "
            f"{', '.join(_MODELS)}"
        )
    raise UnsupportedModelError(identifier, message)


def get_media(identifier: str) -> Media:
    """Return the physical definition of an implemented media.

    Raises:
        UnknownMediaError: if the identifier is not known at all (TC-ID-05).
        UnsupportedMediaError: if it is known but not implemented in this release.
        ConfigurationError: if *identifier* is not a string.
    """
    entry = media_identifier(identifier)
    definition = _MEDIA.get(identifier)
    if definition is not None:
        return definition
    if entry.status is IdentifierStatus.UNDOCUMENTED:
        message = (
            f"media {identifier!r} is a known compatibility identifier, but no manufacturer "
            f"reference documents its specification ({entry.finding}); no alias is assumed"
        )
    else:
        message = (
            f"media {identifier!r} is documented in {', '.join(entry.references)}, but is not "
            f"implemented in this release of Prent; implemented media: {', '.join(_MEDIA)}"
        )
    raise UnsupportedMediaError(identifier, message)


def media_support(model: str, media: str) -> Support:
    """Return the D7-Q05 disposition of an implemented model with a known media.

    Raises:
        UnknownModelError, UnsupportedModelError: as :func:`get_model`.
        UnknownMediaError: if the media identifier is not known at all.
        ConfigurationError: if an identifier is not a string.
    """
    support, _ = _disposition(get_model(model), media_identifier(media))
    return support


def resolve(model: str, media: str) -> ResolvedCombination:
    """Validate a model and media combination and return its documented geometry.

    The model is checked first, then the media identifier, then the combination (TC-MD-06).

    Raises:
        UnknownModelError, UnsupportedModelError: as :func:`get_model`.
        UnknownMediaError: if the media identifier is not known at all (TC-ID-05).
        IncompatibleMediaError: if the combination is ``UNSUPPORTED`` or ``UNKNOWN``, with
            ``support`` set (TC-ID-08) and a note giving the documented reason.
        ConfigurationError: if an identifier is not a string.
    """
    brother_model = get_model(model)
    entry = media_identifier(media)
    support, reason = _disposition(brother_model, entry)
    if support is not Support.SUPPORTED:
        error = IncompatibleMediaError(media, model, support)
        error.add_note(reason)
        raise error
    return ResolvedCombination(
        model=brother_model,
        media=_MEDIA[media],
        geometry=brother_model.family.media_geometry[media],
    )


def _disposition(model: BrotherModel, entry: CompatibilityIdentifier) -> tuple[Support, str]:
    media = entry.identifier
    reference = model.family.reference
    documentation = model.media_documentation(media)
    if documentation is MediaDocumentation.EXCLUDED:
        return (
            Support.UNSUPPORTED,
            f"{reference} explicitly excludes media {media!r} for {model.identifier}",
        )
    if documentation is MediaDocumentation.NOT_DOCUMENTED:
        if entry.status is IdentifierStatus.UNDOCUMENTED:
            return (
                Support.UNKNOWN,
                f"no manufacturer reference documents media {media!r} ({entry.finding}); "
                "unknown combinations are rejected (D7-Q05)",
            )
        return (
            Support.UNKNOWN,
            f"{reference} does not list media {media!r} for {model.identifier}; unknown "
            "combinations are rejected (D7-Q05)",
        )
    finding = model.family.unresolved_media.get(media)
    if finding is not None:
        return (
            Support.UNKNOWN,
            f"{reference} lists media {media!r} for {model.identifier}, but its geometry is "
            f"unresolved ({finding}); unknown combinations are rejected (D4-CONF, D7-Q05)",
        )
    if media not in _MEDIA or media not in model.family.media_geometry:
        return (
            Support.UNKNOWN,
            f"{reference} lists media {media!r} for {model.identifier}, but this release of "
            "Prent does not implement that media",
        )
    return Support.SUPPORTED, ""


def _require_str(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise ConfigurationError(f"{name} must be a string, got {type(value).__name__}")
    return value
