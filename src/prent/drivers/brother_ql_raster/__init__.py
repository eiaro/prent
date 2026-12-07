"""Brother QL raster: catalogue (#19, #29), image preparation (#21), raster encoding (#23-#37).

This package holds the factual model and media data, the image preparation and the raster job
encoding that the future ``brother_ql_raster`` driver will use, kept apart from execution,
which does not exist yet:

- :mod:`~prent.drivers.brother_ql_raster.identifiers`: the compatibility identifier inventory
  and its documentation status;
- :mod:`~prent.drivers.brother_ql_raster.media`: physical media definitions (millimetres);
- :mod:`~prent.drivers.brother_ql_raster.geometry`: documented printable geometry (dots);
- :mod:`~prent.drivers.brother_ql_raster.models`: model profiles of the 12 models in the
  black-box reference dataset and Brother-specific protocol parameters, including the
  documented job framing and the raster orientation rule (D27-ORI);
- :mod:`~prent.drivers.brother_ql_raster.catalog`: lookups and model/media validation;
- :mod:`~prent.drivers.brother_ql_raster.preparation`: geometry validation, minimum-length
  padding and monochrome conversion of a Pillow image (needs ``prent[image]``);
- :mod:`~prent.drivers.brother_ql_raster.commands`: raster commands as byte primitives;
- :mod:`~prent.drivers.brother_ql_raster.raster`: full-head raster lines under an explicit
  orientation; ``H-RLM`` is the rule for the catalogued models (D27-ORI);
- :mod:`~prent.drivers.brother_ql_raster.compression`: PackBits compression of raster lines
  (issue #33);
- :mod:`~prent.drivers.brother_ql_raster.job`: model-specific framing of single-page and
  multi-page jobs with copies (issue #37) on continuous, die-cut and round media, uncompressed
  or compressed where documented, for all 12 catalogued models;
- :mod:`~prent.drivers.brother_ql_raster.diagnostics`: asymmetric test patterns and
  identified diagnostic payloads for BR-HW01 (not re-exported here).

**This is not a driver.** Nothing here decodes status, opens a transport or prints, no
``PreparedJob`` is built and no driver is
registered under ``brother_ql_raster``. Values come from Brother's raster references as
summarised in ``docs/protocols/brother/``, checked against the official drivers' raster output
[B] where the black-box dataset covers them; only the 62 mm QL-820NWB orientation labels have
been printed on hardware (D25-ORI). Importing this package does not import Pillow.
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
from prent.drivers.brother_ql_raster.job import (
    CUT_EACH_LABEL,
    NO_CUT,
    CutterSettings,
    RasterJobSettings,
    encode_prepared_image,
    encode_prepared_images,
    encode_raster_job,
    encode_raster_labels,
)
from prent.drivers.brother_ql_raster.models import (
    BrotherModel,
    HeadFamily,
    MediaDocumentation,
    RasterCommandSet,
)
from prent.drivers.brother_ql_raster.preparation import PreparedImage, prepare_image
from prent.drivers.brother_ql_raster.raster import (
    ORIENTATION_HYPOTHESES,
    BitOrder,
    LineEnd,
    MarginSide,
    RasterOrientation,
    orientation_hypothesis,
)

__all__ = [
    "CUT_EACH_LABEL",
    "DRIVER_IDENTIFIER",
    "MEDIA_IDENTIFIERS",
    "MODEL_IDENTIFIERS",
    "NO_CUT",
    "ORIENTATION_HYPOTHESES",
    "BitOrder",
    "BrotherModel",
    "CompatibilityIdentifier",
    "CutterSettings",
    "HeadFamily",
    "IdentifierStatus",
    "LineEnd",
    "MarginSide",
    "MediaDocumentation",
    "MediaGeometry",
    "PinLayout",
    "PreparedImage",
    "RasterCommandSet",
    "RasterJobSettings",
    "RasterOrientation",
    "ResolvedCombination",
    "Unresolved",
    "encode_prepared_image",
    "encode_prepared_images",
    "encode_raster_job",
    "encode_raster_labels",
    "get_media",
    "get_model",
    "list_media",
    "list_models",
    "media_identifier",
    "media_support",
    "model_identifier",
    "orientation_hypothesis",
    "prepare_image",
    "resolve",
]
