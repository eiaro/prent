"""Rust-backed thermal label printing and discovery."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal, overload

from prent._native import (
    AmbiguousSubmissionError,
    Capabilities,
    ColorMode,
    Compression,
    ConfigurationError,
    CustomMedia,
    CutMode,
    DiscoveredPrinter,
    DiscoveryOptions,
    DiscoveryReport,
    DriverNotFoundError,
    FeedMargins,
    ImageValidationError,
    LoadedMedia,
    MediaSpec,
    MediaTracking,
    ModelProfile,
    PrentError,
    PreparedJob,
    PreparedJobError,
    PrinterCondition,
    PrinterState,
    PrinterStatus,
    PrintOption,
    PrintOptions,
    PrintOutcome,
    PrintPriority,
    PrintResult,
    ProtocolError,
    Resolution,
    ResolvedMedia,
    StatusUnavailableError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
    UnsupportedMediaError,
    UnsupportedModelError,
    __version__,
    _Printer,
    discover_report,
    media_catalog,
    model,
    models,
    resolve_media,
)
from prent._native import list_drivers as _list_drivers

__all__ = [
    "AmbiguousSubmissionError",
    "Capabilities",
    "ColorMode",
    "Compression",
    "ConfigurationError",
    "CustomMedia",
    "CutMode",
    "DiscoveredPrinter",
    "DiscoveryOptions",
    "DiscoveryReport",
    "DriverNotFoundError",
    "FeedMargins",
    "ImageValidationError",
    "LoadedMedia",
    "MediaSpec",
    "MediaTracking",
    "ModelProfile",
    "PrentError",
    "PreparedJob",
    "PreparedJobError",
    "PrintOption",
    "PrintOptions",
    "PrintOutcome",
    "PrintPriority",
    "PrintResult",
    "Printer",
    "PrinterCondition",
    "PrinterState",
    "PrinterStatus",
    "ProtocolError",
    "Resolution",
    "ResolvedMedia",
    "StatusUnavailableError",
    "TransportError",
    "TransportTimeoutError",
    "UnsupportedCapabilityError",
    "UnsupportedMediaError",
    "UnsupportedModelError",
    "__version__",
    "discover",
    "discover_report",
    "list_drivers",
    "list_media",
    "list_models",
    "media",
    "model",
    "models",
]

if TYPE_CHECKING:
    from os import PathLike

    from PIL.Image import Image

    ImageSource = str | PathLike[str] | bytes | Image
    MediaInput = str | MediaSpec | CustomMedia


def _pixels(source: ImageSource) -> tuple[int, int, bool, bytes]:
    from io import BytesIO
    from os import PathLike

    try:
        from PIL import Image
    except ImportError as exc:
        raise ConfigurationError("Image input requires Pillow. Install prent[image].") from exc

    def convert(image: Image.Image) -> tuple[int, int, bool, bytes]:
        alpha = "A" in image.getbands() or "a" in image.getbands() or "transparency" in image.info
        converted = image.convert("RGBA" if alpha else "RGB")
        return converted.width, converted.height, alpha, converted.tobytes()

    try:
        if isinstance(source, Image.Image):
            return convert(source)
        if isinstance(source, (str, PathLike, bytes)):
            with Image.open(BytesIO(source) if isinstance(source, bytes) else source) as image:
                return convert(image)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ImageValidationError(str(exc)) from exc
    raise ImageValidationError("Expected an image path, encoded bytes, or a Pillow Image")


class Printer:
    """A configured native printer. Construction and preparation work offline."""

    def __init__(
        self,
        *,
        model: str,
        media: MediaInput,
        driver: str | None = None,
        connection: str | None = None,
        timeout: float = 5.0,
        connect_timeout: float | None = None,
        usb_interface: int | None = None,
        detach_usb_kernel_driver: bool = False,
    ) -> None:
        self._inner = _Printer(
            model=model,
            media=media,
            driver=driver,
            connection=connection,
            timeout=timeout,
            connect_timeout=connect_timeout,
            usb_interface=usb_interface,
            detach_usb_kernel_driver=detach_usb_kernel_driver,
        )

    @classmethod
    def from_discovered(
        cls,
        device: DiscoveredPrinter,
        *,
        media: MediaInput,
        timeout: float = 5.0,
        connect_timeout: float | None = None,
        usb_interface: int | None = None,
        detach_usb_kernel_driver: bool = False,
    ) -> Printer:
        instance = cls.__new__(cls)
        instance._inner = _Printer.from_discovered(
            device, media, timeout, connect_timeout, usb_interface, detach_usb_kernel_driver
        )
        return instance

    @property
    def model(self) -> ModelProfile:
        return self._inner.model

    @property
    def media(self) -> ResolvedMedia:
        return self._inner.media

    @property
    def capabilities(self) -> Capabilities:
        return self._inner.capabilities

    def prepare(self, image: ImageSource, options: PrintOptions | None = None) -> PreparedJob:
        """Encode one image without opening a connection."""
        return self.prepare_pages((image,), options)

    def prepare_pages(
        self, images: Iterable[ImageSource], options: PrintOptions | None = None
    ) -> PreparedJob:
        """Encode pages in input order without opening a connection."""
        return self._inner.prepare_pages([_pixels(image) for image in images], options)

    def print(
        self, image: ImageSource | PreparedJob, options: PrintOptions | None = None
    ) -> PrintResult:
        """Prepare and submit an image, or submit an already prepared job."""
        if isinstance(image, PreparedJob):
            if options is not None:
                raise ConfigurationError("Options are already fixed for a prepared job")
            return self.submit(image)
        return self.submit(self.prepare(image, options))

    def submit(self, job: PreparedJob) -> PrintResult:
        return self._inner.submit(job)

    def print_image(self, image: ImageSource, options: PrintOptions | None = None) -> PrintResult:
        return self.print(image, options)

    def print_pages(
        self, images: Iterable[ImageSource], options: PrintOptions | None = None
    ) -> PrintResult:
        return self.submit(self.prepare_pages(images, options))

    def status(self) -> PrinterStatus:
        return self._inner.status()


@overload
def media(
    model: str, identifier: None = None, *, driver: str | None = None
) -> list[ResolvedMedia]: ...
@overload
def media(model: str, identifier: MediaInput, *, driver: str | None = None) -> ResolvedMedia: ...


def media(
    model: str, identifier: MediaInput | None = None, *, driver: str | None = None
) -> list[ResolvedMedia] | ResolvedMedia:
    """List compatible media or resolve a single stock."""
    if identifier is None:
        return media_catalog(model, driver=driver)
    return resolve_media(model, identifier, driver=driver)


def discover(
    *,
    transport: Literal["usb", "tcp"] | None = None,
    network: str | None = None,
    timeout: float = 3.0,
    driver: str | None = None,
    ports: list[int] | None = None,
    mdns: bool = True,
    concurrency: int = 32,
    probe_timeout: float = 0.25,
    snmp_community: str | None = None,
    snmp_timeout: float = 0.25,
    snmp_port: int = 161,
) -> list[DiscoveredPrinter]:
    """Discover devices. Use discover_report for warnings from individual sources."""
    options = DiscoveryOptions(
        transport=transport,
        network=network,
        timeout=timeout,
        driver=driver,
        ports=ports,
        mdns=mdns,
        concurrency=concurrency,
        probe_timeout=probe_timeout,
        snmp_community=snmp_community,
        snmp_timeout=snmp_timeout,
        snmp_port=snmp_port,
    )
    return discover_report(options).printers


def list_drivers() -> tuple[str, ...]:
    return tuple(_list_drivers())


def list_models(driver: str) -> tuple[ModelProfile, ...]:
    return tuple(models(driver))


def list_media(driver: str, model: str) -> tuple[ResolvedMedia, ...]:
    return tuple(media_catalog(model, driver=driver))
