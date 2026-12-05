"""Brother QL raster: model and media catalogue (issue #19) and image preparation (issue #21).

This package holds the factual model and media data and the image preparation that the future
``brother_ql_raster`` driver will use, kept apart from protocol encoding and execution, which
do not exist yet:

- :mod:`~prent.drivers.brother_ql_raster.identifiers`: the compatibility identifier inventory
  and its documentation status;
- :mod:`~prent.drivers.brother_ql_raster.media`: physical media definitions (millimetres);
- :mod:`~prent.drivers.brother_ql_raster.geometry`: documented printable geometry (dots);
- :mod:`~prent.drivers.brother_ql_raster.models`: model profiles and Brother-specific protocol
  parameters;
- :mod:`~prent.drivers.brother_ql_raster.catalog`: lookups and model/media validation;
- :mod:`~prent.drivers.brother_ql_raster.preparation`: geometry validation, minimum-length
  padding and monochrome conversion of a Pillow image (needs ``prent[image]``).

**This is not a driver.** Nothing here encodes raster data, decodes status, opens a transport
or prints, and no driver is registered under ``brother_ql_raster``. Values come from Brother's
raster command references as summarised in ``docs/protocols/brother/``; none has been verified
on hardware. Importing this package does not import Pillow.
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
from prent.drivers.brother_ql_raster.preparation import PreparedImage, prepare_image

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
    "PreparedImage",
    "ResolvedCombination",
    "Unresolved",
    "get_media",
    "get_model",
    "list_media",
    "list_models",
    "media_identifier",
    "media_support",
    "model_identifier",
    "prepare_image",
    "resolve",
]
