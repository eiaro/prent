"""Brother QL raster: the ``brother_ql_raster`` driver (#41) and its parts (#19 to #39).

:class:`BrotherQLRasterDriver` is the production driver, registered under the
``prent.drivers`` entry point ``brother_ql_raster`` and used through :class:`prent.Printer`. It
composes the parts below and adds no protocol logic of its own:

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
- :mod:`~prent.drivers.brother_ql_raster.status`: status packet decoding, printer conditions
  and print-job evidence (issue #43);
- :mod:`~prent.drivers.brother_ql_raster.driver`: the driver: option mapping, preparation,
  encoding, transmission (issue #41) and status communication over USB (issue #43); the only
  module that uses ``prent.transports``;
- :mod:`~prent.drivers.brother_ql_raster.diagnostics`: asymmetric test patterns and
  identified diagnostic payloads for BR-HW01 (not re-exported here).

Status is read over USB only. Printer errors are reported (before a job: raised, nothing sent;
after it: ``failed``), but no model's completion evidence is verified on hardware yet, so a job
is ``sent``, never ``printed`` (D4-PRT, BR-HW06). Values come from Brother's raster references
as summarised in ``docs/reference/brother-ql/``, checked against the official drivers' raster
output [B] where the black-box dataset covers them; only the 62 mm QL-820NWB orientation labels
have been printed on hardware (D25-ORI). Importing this package does not import Pillow or PyUSB.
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
from prent.drivers.brother_ql_raster.driver import (
    DEFAULT_COMPLETION_TIMEOUT,
    PRINTER_RECOVERY,
    BrotherQLRasterDriver,
    job_settings,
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
from prent.drivers.brother_ql_raster.status import (
    COMPLETION_VERIFIED_MODELS,
    JobEvidence,
    PacketReader,
    StatusPacket,
    StatusType,
    decode_status_packet,
    error_conditions,
    printer_status,
)

__all__ = [
    "COMPLETION_VERIFIED_MODELS",
    "CUT_EACH_LABEL",
    "DEFAULT_COMPLETION_TIMEOUT",
    "DRIVER_IDENTIFIER",
    "MEDIA_IDENTIFIERS",
    "MODEL_IDENTIFIERS",
    "NO_CUT",
    "ORIENTATION_HYPOTHESES",
    "PRINTER_RECOVERY",
    "BitOrder",
    "BrotherModel",
    "BrotherQLRasterDriver",
    "CompatibilityIdentifier",
    "CutterSettings",
    "HeadFamily",
    "IdentifierStatus",
    "JobEvidence",
    "LineEnd",
    "MarginSide",
    "MediaDocumentation",
    "MediaGeometry",
    "PacketReader",
    "PinLayout",
    "PreparedImage",
    "RasterCommandSet",
    "RasterJobSettings",
    "RasterOrientation",
    "ResolvedCombination",
    "StatusPacket",
    "StatusType",
    "Unresolved",
    "decode_status_packet",
    "encode_prepared_image",
    "encode_prepared_images",
    "encode_raster_job",
    "encode_raster_labels",
    "error_conditions",
    "get_media",
    "get_model",
    "job_settings",
    "list_media",
    "list_models",
    "media_identifier",
    "media_support",
    "model_identifier",
    "orientation_hypothesis",
    "prepare_image",
    "printer_status",
    "resolve",
]
