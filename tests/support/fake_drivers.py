"""Fake drivers for hardware-independent tests.

These drivers implement Prent's driver contract with fictional models, media and dot values.
They encode no real printer protocol and say nothing about any real printer.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from prent import (
    DRIVER_CONTRACT_VERSION,
    CutMode,
    ImageValidationError,
    JobGeometry,
    Media,
    MediaForm,
    ModelCapabilities,
    ModelProfile,
    PreparedJob,
    PrintableArea,
    PrinterStatus,
    PrintOptions,
    PrintOutcome,
    PrintResult,
    PrintTarget,
    Resolution,
    SubmissionState,
    Support,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedModelError,
    require_media_compatible,
    require_supported,
    resolve_compression,
)

S, U, X = Support.SUPPORTED, Support.UNSUPPORTED, Support.UNKNOWN


@dataclass(frozen=True)
class FakeImage:
    """A stand-in for an image: a size in dots and mutable pixel content.

    The instance is frozen but ``pixels`` is a ``bytearray`` that can be changed in place, like
    the pixel data of a Pillow image. Tests use this to show shallow immutability.
    """

    width: int
    length: int
    pixels: bytearray = field(default_factory=bytearray)


FX_100 = ModelProfile(
    "FX-100",
    ModelCapabilities(
        resolution=Resolution(300, 300),
        max_print_width_dots=720,
        min_length_dots=150,
        max_length_dots=11811,
        continuous_media=S,
        die_cut_media=S,
        automatic_cutting=S,
        compression=S,
        status_reporting=S,
    ),
)
"""Fictional model with a cutter, compression and status reporting."""

FX_200 = ModelProfile(
    "FX-200",
    ModelCapabilities(
        resolution=Resolution(300, 600),
        max_print_width_dots=720,
        min_length_dots=300,
        max_length_dots=23622,
        continuous_media=S,
        die_cut_media=U,
        automatic_cutting=U,
        compression=X,
        status_reporting=X,
    ),
)
"""Fictional model without a cutter, with unknown compression and status reporting."""

MEDIA = (
    Media(identifier="62", form=MediaForm.CONTINUOUS, width_mm=62),
    Media(identifier="62x29", form=MediaForm.DIE_CUT, width_mm=62, length_mm=29),
    Media(identifier="102", form=MediaForm.CONTINUOUS, width_mm=102),
    Media(identifier="29", form=MediaForm.CONTINUOUS, width_mm=29),
)

AREAS = {
    "62": PrintableArea(696),
    "62x29": PrintableArea(696, 271),
    "102": PrintableArea(1164),
    "29": PrintableArea(306),
}

COMPATIBILITY = {
    ("FX-100", "62"): S,
    ("FX-100", "62x29"): S,
    ("FX-100", "102"): U,
    ("FX-100", "29"): X,
    ("FX-200", "62"): S,
    ("FX-200", "62x29"): U,
    ("FX-200", "102"): U,
    ("FX-200", "29"): S,
}

KNOWN_UNSUPPORTED_MODELS = frozenset({"FX-50"})

Submitter = Callable[[PreparedJob, str], PrintResult]


def sent(job: PreparedJob, connection: str) -> PrintResult:
    """Default submission behaviour: everything transmitted, no completion evidence."""
    return PrintResult(PrintOutcome.SENT, SubmissionState.COMPLETED)


@dataclass
class FakeDriver:
    """A configurable fake driver that records every call it receives.

    ``submitter`` decides what :meth:`submit` does, so tests can script transport and printer
    behaviour without hardware.
    """

    identifier: str = "fake"
    contract_version: int = DRIVER_CONTRACT_VERSION
    submitter: Submitter = sent
    status_result: object = field(default_factory=PrinterStatus)
    connection_error: Exception | None = None
    calls: list[str] = field(default_factory=list)
    transmitted: list[bytes] = field(default_factory=list)
    """The payload of every job passed to :meth:`submit`, as it would be written."""

    def models(self) -> Sequence[ModelProfile]:
        self.calls.append("models")
        return (FX_100, FX_200)

    def media(self) -> Sequence[Media]:
        self.calls.append("media")
        return MEDIA

    def resolve(self, model: str, media: str) -> PrintTarget:
        self.calls.append("resolve")
        profiles = {profile.identifier: profile for profile in (FX_100, FX_200)}
        if model in KNOWN_UNSUPPORTED_MODELS:
            raise UnsupportedModelError(model)
        if model not in profiles:
            raise UnknownModelError(model)
        by_id = {item.identifier: item for item in MEDIA}
        if media not in by_id:
            raise UnknownMediaError(media)
        require_media_compatible(model=model, media=media, support=COMPATIBILITY[model, media])
        return PrintTarget(self.identifier, profiles[model], by_id[media], AREAS[media])

    def prepare(self, target: PrintTarget, image: object, options: PrintOptions) -> PreparedJob:
        self.calls.append("prepare")
        capabilities = target.model.capabilities
        if options.cut is not CutMode.NONE:
            require_supported(capabilities.automatic_cutting, capability="automatic cutting")
        compress = resolve_compression(options.compression, capabilities.compression)
        if not isinstance(image, FakeImage):
            raise ImageValidationError(f"expected a FakeImage, got {type(image).__name__}")
        area = target.printable_area
        if image.width != area.width_dots:
            raise ImageValidationError(f"width must be {area.width_dots} dots")
        if area.length_dots is not None:
            if image.length != area.length_dots:
                raise ImageValidationError(f"length must be {area.length_dots} dots")
            length = image.length
        elif image.length > capabilities.max_length_dots:
            raise ImageValidationError("too long")
        else:
            # Pad to the minimum length, as a real driver might.
            length = max(image.length, capabilities.min_length_dots)
        # A new preview object with its own copy of the content, never the caller's image.
        prepared = FakeImage(image.width, length, bytearray(image.pixels))
        # The complete encoding, as immutable bytes. A fictional format, not a real protocol.
        payload = b"FAKE" + bytes([compress, options.copies]) + bytes(image.pixels)
        return PreparedJob(
            target=target,
            options=options,
            geometry=JobGeometry(prepared.width, prepared.length),
            image=prepared,
            payload=payload,
        )

    def submit(self, job: PreparedJob, connection: str) -> PrintResult:
        self.calls.append("submit")
        # Submission uses only the encoded payload: no preparation or encoding happens here.
        self.transmitted.append(job.payload)
        return self.submitter(job, connection)

    def test_connection(self, target: PrintTarget, connection: str) -> None:
        self.calls.append("test_connection")
        if self.connection_error is not None:
            raise self.connection_error

    def query_status(self, target: PrintTarget, connection: str) -> PrinterStatus:
        self.calls.append("query_status")
        return self.status_result  # type: ignore[return-value]  # tests may script bad values

    @property
    def hardware_calls(self) -> list[str]:
        """Calls that may communicate with a printer."""
        hardware = {"submit", "test_connection", "query_status"}
        return [call for call in self.calls if call in hardware]


@dataclass(frozen=True)
class FakeEntryPoint:
    """A stand-in for :class:`importlib.metadata.EntryPoint` that counts loads."""

    name: str
    value: str
    loader: Callable[[], object]
    loads: list[str] = field(default_factory=list, compare=False)

    def load(self) -> object:
        self.loads.append(self.name)
        return self.loader()
