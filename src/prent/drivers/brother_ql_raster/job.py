"""Brother QL raster job framing: one single-colour, single-page job on continuous, die-cut
or round media.

:func:`encode_prepared_image` turns a :class:`~prent.drivers.brother_ql_raster.PreparedImage`
into the complete bytes of a raster job. :func:`encode_raster_job` does the same for logical
rows that already have the prepared geometry; the diagnostic payloads use it, so diagnostics
and production share one encoder.

The job follows the documented per-model sequence (raster-protocol.md §1, §6, §9). Which
optional commands a job carries is decided by the model's
:class:`~prent.drivers.brother_ql_raster.models.RasterCommandSet` (issues #23 and #31):

=====================================  ==============================================
Part                                   Sent
=====================================  ==============================================
Invalidate                             ``invalidate_bytes`` x ``00`` (200, 350 or 400)
Initialise                             ``ESC @``, always
Command mode                           ``ESC i a 01`` where the reference defines it
Automatic status notification          ``ESC i ! 00`` where the reference defines it
Print information                      ``ESC i z``, always
Various mode (auto cut)                ``ESC i M``, always
Cut every *n*                          ``ESC i A n`` with auto cut, where defined
Expanded mode (cut at end)             ``ESC i K`` where defined
Margin                                 ``ESC i d``, always
Compression                            ``M 02`` when compressing; otherwise ``M 00``
                                       where the reference defines ``M``
Raster lines                           uncompressed: ``g 00 n`` + one full head line per
                                       row; compressed: ``g 00 n`` + the PackBits line,
                                       or ``Z`` for a blank line
Print with feeding                     ``1A``
=====================================  ==============================================

**Compression (issue #33, D4-CMP).** :class:`RasterJobSettings` ``compression`` is a
:class:`~prent.core.jobs.CompressionMode`, ``DISABLED`` by default, so a job that does not ask
for compression is byte-identical to before. ``PREFERRED`` compresses where the model's
``compression`` capability is ``SUPPORTED`` (QL-580N, QL-1050, QL-1060N, QL-810W, QL-820NWB,
QL-1100, QL-1110NWB; raster-protocol.md §4.3) and otherwise falls back to uncompressed
encoding; ``REQUIRED`` is rejected with :class:`UnsupportedCapabilityError` before any byte is
produced where support is unsupported or unknown (QL-570 and QL-650TD: BR-C13, serial only).
A compressed job sends ``M 02`` in place of ``M 00`` and encodes each full-head line on its own
(:func:`~prent.drivers.brother_ql_raster.compression.compress_raster_line`); an all-zero line
is sent as ``Z``, the references' blank line in TIFF mode. The line count in ``ESC i z`` and
the decoded raster are the same as uncompressed. TIFF on hardware is BR-HW11.

Uncompressed, where the reference defines ``M``, ``M 00`` is sent explicitly, because neither
``M`` nor ``ESC @`` documents the mode the printer is left in (P25-CMP). Uncompressed blank
lines are sent as full ``g`` lines, never ``Z``, which the newer references define only in TIFF
mode and the QL-800 not at all.

**Cutter commands follow the model (issue #31).** ``ESC i M`` is sent on every model. A model
whose reference does not define ``ESC i A`` (QL-550, QL-650TD) or ``ESC i K`` (QL-550) does
not receive it; the setting it would carry is checked instead:

- auto cut with ``cut_every`` 1 needs no ``ESC i A``: 1 is the command's documented default
  and the interval of plain auto cut [D]. Any other interval is rejected.
- ``cut_at_end`` needs no ``ESC i K`` when auto cut already cuts after every label, because a
  single-page job's only label is its last [D]. Otherwise it is rejected. ``cut_at_end=False``
  needs nothing on a model without the command.

A requested setting that cannot be encoded raises :class:`UnsupportedCapabilityError`; it is
never dropped. What the cutter physically does is BR-HW05.

**Fixed-length media (issue #35).** Die-cut and round labels are framed as the references'
die-cut page (raster-protocol.md §2, §9; models-and-media.md §6.3, §6.4):

- ``ESC i z`` carries media type ``0Bh``, the width and length in millimetres and the media
  type, width and length validity flags (``0Eh``, with ``80h`` when ``printer_recovery`` is
  set), as V6's 29 x 90 mm example does. Round labels are "round die-cut" media whose width and
  length are both the diameter, as the status packet reports them [D]. Where a family's
  reference gives the printer's own value instead of the nominal one, that value is sent: width
  104 for 103 mm media (QL1100), length 153 for ``102x152`` on V6-1296 (BR-C17) and 87 for
  ``60x86`` on R100-1296 (BR-C18) (P35-LEN, provisional).
- The raster line count is exactly the label's printable length (the catalogued geometry,
  D29-OEM where it applies): the prepared image's length, never padded to the continuous
  minimum (D27-NOPAD) and never with the length offsets added. Rows of any other length are
  rejected.
- ``ESC i d`` is the model's documented die-cut value, 0: the label's length offset is the
  physical blank (D4-FEED). ``margin_dots`` must be ``None`` or that value; any other value is
  rejected, never clamped or ignored (D27-NOFEED).
- The cutter and compression commands are those of continuous jobs.
- The four V6 models whose die-cut margin is unresolved (QL-550, QL-570, QL-580N, QL-700:
  BR-C07, to be resolved by BR-HW10) are rejected; the value is not guessed (D4-FEED, D4-CONF).

**Feed is non-destructive.** The continuous feed margin is only the ``ESC i d`` value: it never
adds, removes or changes a raster line, and the line count in ``ESC i z`` is the prepared
length. It defaults to the model's documented minimum, 35 dots (D4-FEED); a value outside the
model's documented range is rejected, never clamped. Whether the minimum length includes it is
still open (BR-Q07, BR-HW10). No raster padding beyond preparation's minimum length is added
(D27-NOPAD, D27-NOFEED).

**Orientation.** Without an explicit hypothesis the model's catalogued rule is used: ``H-RLM``
for every implemented model (D27-ORI). An explicit
:class:`~prent.drivers.brother_ql_raster.raster.RasterOrientation` still overrides it, for
the BR-HW01 diagnostics.

Limits of this release, each rejected before any byte is produced:

- **No die-cut job where the die-cut margin is unresolved.** QL-550, QL-570, QL-580N and
  QL-700 (BR-C07, BR-HW10). Continuous jobs on these models are encoded.
- **One page, one copy, 300 x 300 dpi, black only.** No two-colour output, high resolution
  or multi-page sequencing.
- **Compression only where documented.** ``REQUIRED`` compression on a model whose support is
  not ``SUPPORTED`` is rejected.
- **No printer recovery value is assumed.** The ``printer recovery`` flag of ``ESC i z`` is
  an explicit setting, because V6 calls it "always ON" but omits it in its own example
  (BR-C11).

Nothing here is verified on hardware, performs I/O or touches a transport.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from prent.core.exceptions import (
    ConfigurationError,
    ImageValidationError,
    InvalidPrintOptionsError,
    UnsupportedCapabilityError,
)
from prent.core.jobs import CompressionMode, resolve_compression
from prent.core.media import Color
from prent.core.support import Support
from prent.drivers.brother_ql_raster import commands
from prent.drivers.brother_ql_raster.catalog import ResolvedCombination
from prent.drivers.brother_ql_raster.compression import compress_raster_line
from prent.drivers.brother_ql_raster.evidence import Unresolved
from prent.drivers.brother_ql_raster.models import BrotherModel
from prent.drivers.brother_ql_raster.preparation import PreparedImage
from prent.drivers.brother_ql_raster.raster import (
    RasterOrientation,
    pack_raster_line,
    raster_rows,
)

__all__ = [
    "CUT_EACH_LABEL",
    "NO_CUT",
    "CutterSettings",
    "RasterJobSettings",
    "encode_prepared_image",
    "encode_raster_job",
]


@dataclass(frozen=True, slots=True, kw_only=True)
class CutterSettings:
    """The requested cutter behaviour (raster-protocol.md §6). Physical behaviour is BR-HW05.

    - ``auto_cut``: ``ESC i M`` bit 6.
    - ``cut_every``: ``ESC i A n``, 1 to 255; required with auto cut, not allowed without.
    - ``cut_at_end``: ``ESC i K`` bit 3.

    The encoder sends each command only where the model's reference defines it, and rejects a
    setting the model cannot carry (see the module documentation).

    Raises:
        InvalidPrintOptionsError: if a value is invalid or the combination is inconsistent.
    """

    auto_cut: bool
    cut_every: int | None = None
    cut_at_end: bool

    def __post_init__(self) -> None:
        for name in ("auto_cut", "cut_at_end"):
            if type(getattr(self, name)) is not bool:
                raise InvalidPrintOptionsError(f"{name} must be a bool")
        if self.auto_cut:
            if type(self.cut_every) is not int or not 1 <= self.cut_every <= 255:
                raise InvalidPrintOptionsError(
                    f"with auto cut, cut_every must be an int from 1 to 255, got {self.cut_every!r}"
                )
        elif self.cut_every is not None:
            raise InvalidPrintOptionsError("cut_every is only sent with auto cut on")


CUT_EACH_LABEL = CutterSettings(auto_cut=True, cut_every=1, cut_at_end=True)
"""Auto cut after every label, and cut at the end (raster-protocol.md §6, TC-PJ-02)."""

NO_CUT = CutterSettings(auto_cut=False, cut_at_end=False)
"""No auto cut and no cut at the end (TC-PJ-07)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class RasterJobSettings:
    """The explicit choices of one raster job.

    - ``orientation``: the raster orientation; ``None`` means the model's catalogued rule,
      ``H-RLM`` for every implemented model (D27-ORI). An explicit hypothesis is for
      diagnostics (BR-HW01).
    - ``cutter``: the cutter commands.
    - ``printer_recovery``: whether the ``printer recovery`` flag (``80h``) of ``ESC i z``
      is set. A provisional choice, not an established value (BR-C11).
    - ``margin_dots``: the feed margin ``ESC i d``; ``None`` means the model's documented value
      for the media: the continuous minimum (35 dots) or the die-cut value (0) (D4-FEED). On
      die-cut and round media only that value is accepted.
    - ``compression``: TIFF (PackBits) compression, disabled, preferred or required (D4-CMP);
      ``DISABLED`` by default, which keeps the uncompressed encoding.

    Raises:
        ConfigurationError: if ``orientation`` or ``cutter`` has the wrong type.
        InvalidPrintOptionsError: if ``printer_recovery``, ``margin_dots`` or ``compression``
            is invalid.
    """

    cutter: CutterSettings
    printer_recovery: bool
    orientation: RasterOrientation | None = None
    margin_dots: int | None = None
    compression: CompressionMode = CompressionMode.DISABLED

    def __post_init__(self) -> None:
        if self.orientation is not None and not isinstance(self.orientation, RasterOrientation):
            raise ConfigurationError(
                "orientation must be a RasterOrientation or None (the model's rule, D27-ORI), "
                f"got {self.orientation!r}"
            )
        if not isinstance(self.cutter, CutterSettings):
            raise ConfigurationError(f"cutter must be CutterSettings, got {self.cutter!r}")
        if type(self.printer_recovery) is not bool:
            raise InvalidPrintOptionsError(
                f"printer_recovery must be chosen explicitly as a bool (BR-C11), got "
                f"{self.printer_recovery!r}"
            )
        if self.margin_dots is not None and type(self.margin_dots) is not int:
            raise InvalidPrintOptionsError(
                f"margin_dots must be an int or None, got {self.margin_dots!r}"
            )
        if not isinstance(self.compression, CompressionMode):
            raise InvalidPrintOptionsError(
                f"compression must be a CompressionMode, got {self.compression!r}"
            )


def encode_prepared_image(prepared: PreparedImage, settings: RasterJobSettings) -> bytes:
    """Encode *prepared* as one complete single-page raster job.

    The prepared monochrome content is used as it is (:func:`raster_rows`): no thresholding,
    padding, resizing or rotation. *prepared* is not changed.

    Raises:
        ConfigurationError, InvalidPrintOptionsError, UnsupportedCapabilityError,
        ImageValidationError: as :func:`encode_raster_job`.
    """
    if not isinstance(prepared, PreparedImage):
        raise ConfigurationError(f"prepared must be a PreparedImage, got {type(prepared).__name__}")
    _check_job(prepared.combination, settings)
    return encode_raster_job(prepared.combination, raster_rows(prepared), settings)


def encode_raster_job(
    combination: ResolvedCombination, rows: Sequence[bytes], settings: RasterJobSettings
) -> bytes:
    """Encode logical *rows* as one complete single-page raster job for *combination*.

    Each row has one byte per printable column, 1 for black and 0 for white, in feed order;
    the rows must already have the prepared geometry (printable width; on continuous media a
    length between the model's minimum and maximum, on die-cut and round media exactly the
    label's printable length). Nothing is padded.

    Deterministic: identical inputs give identical bytes.

    Raises:
        ConfigurationError: if an argument has the wrong type, the geometry is inconsistent or
            no orientation is given for a model without a catalogued rule.
        UnsupportedCapabilityError: for die-cut or round media on a model whose die-cut
            margin is unresolved (BR-C07), non-black media (not encoded in this release), a
            cutter setting the model's commands cannot carry, or required compression on a
            model whose compression support is not established.
        InvalidPrintOptionsError: if the margin is outside the model's documented range, or
            is not the documented die-cut value on die-cut and round media.
        ImageValidationError: if the rows do not have the prepared geometry.
    """
    _check_job(combination, settings)
    compressed = _compressed(combination, settings)
    model = combination.model
    family = model.family
    layout = combination.geometry.pins
    capabilities = model.capabilities

    supplied: object = rows
    if isinstance(supplied, (bytes, bytearray, str)) or not isinstance(supplied, Sequence):
        raise ConfigurationError("rows must be a sequence of bytes, one per raster line")
    label_length = combination.printable_area.length_dots
    if label_length is not None:
        if len(rows) != label_length:
            raise ImageValidationError(
                f"{len(rows)} raster lines is not the printable length of media "
                f"{combination.media.identifier!r} on {model.identifier} ({label_length} "
                "dots); the encoder does not pad or crop: prepare the image first"
            )
    elif not capabilities.min_length_dots <= len(rows) <= capabilities.max_length_dots:
        raise ImageValidationError(
            f"{len(rows)} raster lines is outside the continuous length of {model.identifier} "
            f"({capabilities.min_length_dots} to {capabilities.max_length_dots} dots); the "
            "encoder does not pad: prepare the image first"
        )
    orientation = _orientation(combination, settings)
    lines = [
        _raster_line(
            pack_raster_line(row, layout=layout, family=family, orientation=orientation),
            compressed=compressed,
        )
        for row in rows
    ]
    return b"".join(
        (
            _initialisation(combination),
            _control_codes(combination, settings, len(rows), compressed=compressed),
            *lines,
            commands.print_with_feeding(),
        )
    )


def _check_job(combination: object, settings: object) -> None:
    """Reject what this release does not encode, before any pixel is read."""
    if not isinstance(combination, ResolvedCombination):
        raise ConfigurationError(
            f"combination must be a ResolvedCombination, got {type(combination).__name__}"
        )
    if not isinstance(settings, RasterJobSettings):
        raise ConfigurationError(
            f"settings must be RasterJobSettings, got {type(settings).__name__}"
        )
    model = combination.model
    media = combination.media
    if media.form.has_fixed_length and isinstance(model.die_cut_margin_dots, Unresolved):
        unresolved = model.die_cut_margin_dots
        raise UnsupportedCapabilityError(
            "die-cut raster encoding",
            Support.UNKNOWN,
            f"die-cut raster jobs ({media.identifier!r}) are not encoded for "
            f"{model.identifier}: its die-cut margin value is unresolved "
            f"({unresolved.finding}, to be verified by {unresolved.verification})",
        )
    if media.colors != (Color.BLACK,):
        raise UnsupportedCapabilityError(
            "two-colour raster encoding",
            Support.UNKNOWN,
            f"media {media.identifier!r} is not black-only; two-colour output is not encoded",
        )
    margin = _margin(combination, settings)
    if media.form.has_fixed_length:
        if margin != model.die_cut_margin_dots:
            raise InvalidPrintOptionsError(
                f"the feed margin on die-cut media {media.identifier!r} is "
                f"{model.die_cut_margin_dots} dots for {model.identifier}, got {margin}; the "
                "label's length offset is the blank (D4-FEED): leave margin_dots unset"
            )
    else:
        low, high = model.continuous_margin_min_dots, model.continuous_margin_max_dots
        if not low <= margin <= high:
            raise InvalidPrintOptionsError(
                f"continuous margin {margin} dots is outside the documented range of "
                f"{model.identifier} ({low} to {high} dots)"
            )
    _orientation(combination, settings)
    _check_cutter(model, settings.cutter)
    _compressed(combination, settings)


def _compressed(combination: ResolvedCombination, settings: RasterJobSettings) -> bool:
    """Whether the job is compressed (D4-CMP); rejects required compression where the model's
    support is not established."""
    model = combination.model
    support = model.capabilities.compression
    if settings.compression is CompressionMode.REQUIRED and support is not Support.SUPPORTED:
        raise UnsupportedCapabilityError(
            "compression",
            support,
            f"TIFF compression is {support.value} for {model.identifier} "
            "(raster-protocol.md §4.3); request PREFERRED or DISABLED compression",
        )
    compress = resolve_compression(settings.compression, support)
    if compress and not model.commands.select_compression:
        raise ConfigurationError(
            f"{model.identifier} is catalogued with compression support but without M"
        )
    return compress


def _raster_line(line: bytes, *, compressed: bool) -> bytes:
    """One raster line command: ``g`` with the full line, or, compressed, ``Z`` for a blank
    line and ``g`` with the PackBits line otherwise (raster-protocol.md §3.1, §4.1)."""
    if not compressed:
        return commands.raster_graphics(line)
    if not any(line):
        return commands.zero_raster_graphics()
    return commands.raster_graphics(compress_raster_line(line))


def _check_cutter(model: BrotherModel, cutter: CutterSettings) -> None:
    """Reject a cutter setting that the model's documented commands cannot carry (§6)."""
    capability = model.capabilities.automatic_cutting
    if (cutter.auto_cut or cutter.cut_at_end) and capability is not Support.SUPPORTED:
        raise UnsupportedCapabilityError("automatic cutting", capability)
    each_label = cutter.auto_cut and cutter.cut_every == 1
    if cutter.auto_cut and not each_label and not model.commands.cut_every:
        raise UnsupportedCapabilityError(
            "cut every n labels",
            Support.UNSUPPORTED,
            f"ESC i A is not documented for {model.identifier}: auto cut can only cut after "
            f"every label (cut_every=1), got cut_every={cutter.cut_every}",
        )
    if cutter.cut_at_end and not each_label and not model.commands.expanded_mode:
        raise UnsupportedCapabilityError(
            "cut at end",
            Support.UNSUPPORTED,
            f"ESC i K is not documented for {model.identifier}: a cut at the end needs auto "
            "cut after every label (auto_cut=True, cut_every=1)",
        )


def _orientation(
    combination: ResolvedCombination, settings: RasterJobSettings
) -> RasterOrientation:
    """The explicit orientation, or the model's catalogued rule (D27-ORI)."""
    if settings.orientation is not None:
        return settings.orientation
    rule = combination.model.raster_orientation
    if rule is None:
        raise ConfigurationError(
            f"no raster orientation rule is catalogued for {combination.model.identifier}; "
            "pass an explicit RasterOrientation (BR-HW01)"
        )
    return rule


def _margin(combination: ResolvedCombination, settings: RasterJobSettings) -> int:
    """The ``ESC i d`` value: the explicit margin, or the model's documented value for the
    media (D4-FEED). _check_job has rejected an unresolved die-cut value (BR-C07)."""
    if settings.margin_dots is not None:
        return settings.margin_dots
    model = combination.model
    if not combination.media.form.has_fixed_length:
        return model.continuous_margin_min_dots
    if isinstance(model.die_cut_margin_dots, Unresolved):
        raise ConfigurationError(
            f"the die-cut margin of {model.identifier} is unresolved "
            f"({model.die_cut_margin_dots.finding})"
        )
    return model.die_cut_margin_dots


def _initialisation(combination: ResolvedCombination) -> bytes:
    """Invalidate bytes and ``ESC @``, once per job (raster-protocol.md §1.1)."""
    count = combination.model.commands.invalidate_bytes
    return commands.invalidate(count) + commands.initialize()


def _control_codes(
    combination: ResolvedCombination,
    settings: RasterJobSettings,
    raster_lines: int,
    *,
    compressed: bool,
) -> bytes:
    """The control codes of the (only) page, in the references' order (§9)."""
    model = combination.model
    media = combination.media
    geometry = combination.geometry
    # The reference's media width byte where it differs from the nominal width (103 mm media
    # report and take 104, raster-protocol.md §2); otherwise the nominal width.
    information_width = geometry.print_information_width_mm
    width = media.width_mm if information_width is None else information_width
    if width.denominator != 1:
        raise ConfigurationError(
            f"media {media.identifier!r} has no whole-millimetre width for ESC i z"
        )
    flags = commands.PRINT_INFORMATION_MEDIA_TYPE | commands.PRINT_INFORMATION_MEDIA_WIDTH
    media_type = commands.MediaTypeCode.CONTINUOUS
    # Continuous tape: the type and width fields are valid; the length field is 0 and not
    # applicable, so its validity flag is not set [D] (raster-protocol.md §2).
    length = 0
    if media.form.has_fixed_length:
        # Die-cut and round labels: type 0Bh, width and length, all three flagged valid, as in
        # V6's 29 x 90 mm example (raster-protocol.md §2). Round labels give the diameter for
        # both [D]. The family's own length value where it differs (P35-LEN).
        information_length = geometry.print_information_length_mm
        nominal_length = media.length_mm
        if information_length is not None:
            length = information_length
        elif nominal_length is not None and nominal_length.denominator == 1:
            length = int(nominal_length)
        else:
            raise ConfigurationError(
                f"media {media.identifier!r} has no whole-millimetre length for ESC i z"
            )
        media_type = commands.MediaTypeCode.DIE_CUT
        flags |= commands.PRINT_INFORMATION_MEDIA_LENGTH
    if settings.printer_recovery:
        flags |= commands.PRINT_INFORMATION_PRINTER_RECOVERY
    parts = []
    if model.commands.command_mode_switch:
        parts.append(commands.switch_to_raster_mode())
    if model.commands.status_notification:
        # Left on, the documented default and the BR-Q17 proposal; set explicitly because the
        # setting outlives the job (raster-protocol.md §9).
        parts.append(commands.automatic_status_notification(enabled=True))
    parts.append(
        commands.print_information(
            media_type=media_type,
            width_mm=int(width),
            length_mm=length,
            raster_lines=raster_lines,
            first_page=True,
            flags=flags,
        )
    )
    cutter = settings.cutter
    parts.append(commands.various_mode(auto_cut=cutter.auto_cut))
    # ESC i A and ESC i K only where the reference defines them; _check_cutter has rejected
    # every setting that would need them elsewhere (raster-protocol.md §6).
    if model.commands.cut_every and cutter.auto_cut and cutter.cut_every is not None:
        parts.append(commands.cut_every(cutter.cut_every))
    if model.commands.expanded_mode:
        parts.append(commands.expanded_mode(cut_at_end=cutter.cut_at_end))
    parts.append(commands.margin(_margin(combination, settings)))
    if compressed:
        # _compressed has checked that the model's reference defines M (§4.3).
        parts.append(commands.select_tiff_compression())
    elif model.commands.select_compression:
        # M has no documented default and ESC @ is not documented to reset it, so a TIFF
        # mode left by another host could remain: select no compression (P25-CMP).
        parts.append(commands.select_no_compression())
    return b"".join(parts)
