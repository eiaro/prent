"""Brother QL raster: model and media catalogue (issue #19).

This package holds the factual model and media data that the future ``brother_ql_raster``
driver will use, kept apart from protocol encoding and execution, which do not exist yet:

- :mod:`~prent.drivers.brother_ql_raster.identifiers`: the compatibility identifier inventory
  and its documentation status;
- :mod:`~prent.drivers.brother_ql_raster.media`: physical media definitions (millimetres);
- :mod:`~prent.drivers.brother_ql_raster.geometry`: documented printable geometry (dots);
- :mod:`~prent.drivers.brother_ql_raster.models`: model profiles and Brother-specific protocol
  parameters;
- :mod:`~prent.drivers.brother_ql_raster.catalog`: lookups and model/media validation.

**This is not a driver.** Nothing here prepares images, encodes raster data, decodes status,
opens a transport or prints, and no driver is registered under ``brother_ql_raster``. Values
come from Brother's raster command references as summarised in ``docs/protocols/brother/``;
none has been verified on hardware.
"""

from __future__ import annotations

from prent.drivers.brother_ql_raster.catalog import (
    DRIVER_IDENTIFIER,
    ResolvedCombination,
    get_media,
    get_model,
    list_media,
    list_models,
    media_identifier,
    media_support,
    model_identifier,
    resolve,
)
from prent.drivers.brother_ql_raster.evidence import Unresolved
from prent.drivers.brother_ql_raster.geometry import MediaGeometry, PinLayout
from prent.drivers.brother_ql_raster.identifiers import (
    MEDIA_IDENTIFIERS,
    MODEL_IDENTIFIERS,
    CompatibilityIdentifier,
    IdentifierStatus,
)
from prent.drivers.brother_ql_raster.models import BrotherModel, HeadFamily, MediaDocumentation

__all__ = [
    "DRIVER_IDENTIFIER",
    "MEDIA_IDENTIFIERS",
    "MODEL_IDENTIFIERS",
    "BrotherModel",
    "CompatibilityIdentifier",
    "HeadFamily",
    "IdentifierStatus",
    "MediaDocumentation",
    "MediaGeometry",
    "PinLayout",
    "ResolvedCombination",
    "Unresolved",
    "get_media",
    "get_model",
    "list_media",
    "list_models",
    "media_identifier",
    "media_support",
    "model_identifier",
    "resolve",
]
