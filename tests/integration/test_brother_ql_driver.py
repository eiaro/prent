"""End-to-end tests of the ``brother_ql_raster`` driver through the public ``Printer`` API (#41).

Every job here is prepared and printed with :class:`prent.Printer` and transmitted to a
:class:`~prent.transports.mock.MockTransport`; no test needs a printer or a network. A mock
factory with one scripted transport fails the test on any second connection, so every printing
test also checks that nothing is retried or reconnected (TC-CN-09).

The bytes of the encoder are not re-derived here: the black-box regression tests
(tests/protocol/test_brother_ql_blackbox.py) and the encoder unit tests already pin them. These
tests check that the driver hands the public options to that encoder unchanged
(:func:`expected_payload`) and that the options reach the documented commands of the job
(:func:`parse_job`).

Requirements: TC-ID-01 to TC-ID-08, TC-CN-01 to TC-CN-03, TC-CN-09, TC-CN-11, TC-MD-01,
TC-MD-03, TC-MD-04, TC-MD-06, TC-IM-01 to TC-IM-03, TC-IM-08, TC-IM-10, TC-IM-12, TC-PJ-01 to
TC-PJ-08, TC-ST-01, TC-ST-02, TC-ST-04, TC-ST-05, TC-ST-07, TC-ST-08, TC-PK-06.
"""

from __future__ import annotations

import socket
import sys
import threading
from collections.abc import Iterator

import pytest
from brother_ql_job_parser import Job, Page, parse_job
from PIL import Image, ImageDraw

from prent import (
    CompressionMode,
    ConfigurationError,
    CutMode,
    DriverNotFoundError,
    DriverRegistry,
    ImageValidationError,
    IncompatibleMediaError,
    InvalidPrintOptionsError,
    MediaForm,
    PreparedJob,
    PreparedJobError,
    Printer,
    PrintOptions,
    PrintOutcome,
    PrintPriority,
    PrintResult,
    SubmissionState,
    Support,
    Threshold,
    TransportConnectionError,
    TransportError,
    TransportTimeoutError,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedCapabilityError,
    UnsupportedModelError,
    list_drivers,
    list_media,
    list_models,
)
from prent.drivers.brother_ql_raster import (
    DRIVER_IDENTIFIER,
    MEDIA_IDENTIFIERS,
    MODEL_IDENTIFIERS,
    BrotherQLRasterDriver,
    encode_prepared_images,
    get_model,
    job_settings,
    media_support,
    prepare_image,
    resolve,
)
from prent.drivers.brother_ql_raster import list_models as catalogue_models
from prent.transports import (
    DeviceFileAddress,
    TcpAddress,
    TcpTransport,
    TransportTimeouts,
    UsbAddress,
    default_transport_factory,
    parse_connection,
)
from prent.transports import factory as factory_module
from prent.transports.mock import MockFailure, MockTransport, MockTransportFactory

DRIVER = "brother_ql_raster"
CONNECTION = "tcp://192.0.2.10:9100"
NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
TUSJ_THRESHOLD = Threshold.from_luminance(180)  # D-T180

MODELS = [model.identifier for model in catalogue_models()]
SUPPORTED = [
    (model, media.identifier)
    for model in MODELS
    for media in BrotherQLRasterDriver().media()
    if media_support(model, media.identifier) is Support.SUPPORTED
]


# -- Helpers ---------------------------------------------------------------------------------


def printer_with(
    model: str,
    media: str,
    *transports: MockTransport,
    connection: str = CONNECTION,
) -> tuple[Printer, MockTransportFactory]:
    """A printer whose driver uses scripted mock transports, in its own registry."""
    factory = MockTransportFactory(*transports)
    registry = DriverRegistry()
    registry.register(BrotherQLRasterDriver(factory))
    printer = Printer(
        driver=DRIVER, model=model, media=media, connection=connection, registry=registry
    )
    return printer, factory


def label(printer: Printer, length: int | None = None, *, mark: int = 0) -> Image.Image:
    """An RGB label of the printable width: an asymmetric block, a grey edge and *mark*."""
    area = printer.printable_area
    width = area.width_dots
    if length is None:
        length = area.length_dots if area.length_dots is not None else 120
    image = Image.new("RGB", (width, length), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, max(width // 3, 1), max(length // 4, 1)), fill="black")
    draw.line((0, length - 1, width - 1, length - 1), fill=(179, 179, 179))  # black at 180/255
    draw.point((min(mark + 5, width - 1), length // 2), fill="black")
    return image


def expected_payload(printer: Printer, images: list[Image.Image], options: PrintOptions) -> bytes:
    """The encoder's bytes for these images and options: the driver must send exactly these."""
    combination = resolve(printer.model.identifier, printer.media.identifier)
    prepared = [prepare_image(image, combination, threshold=options.threshold) for image in images]
    return encode_prepared_images(prepared, job_settings(options), copies=options.copies)


def parsed(printer: Printer, payload: bytes) -> Job:
    line_bytes = get_model(printer.model.identifier).family.raster_line_bytes
    return parse_job(payload, line_bytes)


def commands(page: Page, prefix: bytes) -> list[bytes]:
    return [command for command in page.commands if command.startswith(prefix)]


def various_mode(page: Page) -> int:
    return page.command(b"\x1biM")[3]


def margin(page: Page) -> int:
    return int.from_bytes(page.command(b"\x1bid")[3:5], "little")


# -- Driver selection and registration -------------------------------------------------------


def test_the_driver_is_selected_from_the_installed_registry() -> None:
    """The built-in driver is found through the prent.drivers entry point, by identifier."""
    assert DRIVER in list_drivers()
    printer = Printer(driver=DRIVER, model="QL-820NWB", media="62", connection=CONNECTION)
    assert printer.target.driver == DRIVER == DRIVER_IDENTIFIER
    assert [profile.identifier for profile in list_models(DRIVER)] == MODELS


def test_unknown_driver_is_rejected() -> None:
    with pytest.raises(DriverNotFoundError):
        Printer(driver="brother_ql", model="QL-700", media="62", connection=CONNECTION)


def test_registry_constructs_the_driver_without_arguments() -> None:
    driver = BrotherQLRasterDriver()
    assert driver.identifier == DRIVER
    assert repr(driver) == "BrotherQLRasterDriver()"


@pytest.mark.parametrize(
    "kwargs",
    [{"transport_factory": "tcp"}, {"timeouts": 5.0}],
)
def test_driver_construction_validates_its_arguments(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        BrotherQLRasterDriver(**kwargs)  # type: ignore[arg-type]


# -- Models, media and combinations -----------------------------------------------------------


def test_twelve_models_and_233_combinations_are_offered() -> None:
    """TC-ID-06: every catalogued model, and exactly the supported combinations per model."""
    assert len(MODELS) == 12
    offered = [(model, media.identifier) for model in MODELS for media in list_media(DRIVER, model)]
    assert offered == SUPPORTED
    assert len(offered) == 233


@pytest.mark.parametrize(("model", "media"), SUPPORTED)
def test_every_supported_combination_prints_end_to_end(model: str, media: str) -> None:
    """Every one of the 233 combinations resolves, prepares, encodes and is sent: the target
    is the catalogue's and the transport receives exactly the encoder's job, once."""
    transport = MockTransport()
    printer, factory = printer_with(model, media, transport)
    combination = resolve(model, media)
    assert printer.model == combination.model.profile
    assert printer.media == combination.media
    assert printer.printable_area == combination.printable_area
    options = PrintOptions(cut=CutMode.EACH_LABEL, threshold=TUSJ_THRESHOLD)
    image = label(printer)
    job = printer.prepare(image, options)
    assert job.payload == expected_payload(printer, [image], options)
    result = printer.print(job)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == job.payload
    assert transport.calls[0] == "open"
    assert transport.calls[-1] == "close"
    assert "read" not in transport.calls
    assert [request.address.identifier for request in factory.requests] == [CONNECTION]


def test_every_other_inventory_identifier_is_rejected_explicitly() -> None:
    """TC-ID-05, TC-ID-07, TC-ID-08, TC-MD-06: known models that are not implemented, and known
    media that a model cannot use, are rejected with distinct errors; nothing is accepted
    only because its name is known."""
    implemented = set(MODELS)
    for entry in MODEL_IDENTIFIERS:
        if entry.identifier in implemented:
            continue
        with pytest.raises(UnsupportedModelError) as caught:
            Printer(driver=DRIVER, model=entry.identifier, media="62", connection=CONNECTION)
        assert not isinstance(caught.value, UnknownModelError)
    supported = set(SUPPORTED)
    rejected = 0
    for model in MODELS:
        for entry in MEDIA_IDENTIFIERS:
            if (model, entry.identifier) in supported:
                continue
            with pytest.raises(IncompatibleMediaError) as error:
                Printer(driver=DRIVER, model=model, media=entry.identifier, connection=CONNECTION)
            assert error.value.support is media_support(model, entry.identifier)
            rejected += 1
    assert rejected == 12 * len(MEDIA_IDENTIFIERS) - 233


@pytest.mark.parametrize(
    ("model", "media", "error"),
    [
        ("QL-9000", "62", UnknownModelError),  # Tusj test_printers.py:61
        ("ql-700", "62", UnknownModelError),  # TC-ID-01: case-sensitive
        ("QL-1100NWB", "62", UnsupportedModelError),  # D4-1100NWB: no alias
        ("QL-700", "63", UnknownMediaError),  # Tusj test_printers.py:60
        ("QL-700", "102", IncompatibleMediaError),  # excluded by V6 (D19-102)
        ("QL-820NWB", "62red", IncompatibleMediaError),  # two-colour: undocumented geometry
    ],
)
def test_invalid_configuration_is_rejected_at_construction(
    model: str, media: str, error: type[Exception]
) -> None:
    """TC-ID-05, TC-MD-06, TC-ST-05: before any job exists."""
    with pytest.raises(error):
        printer_with(model, media)


def test_media_known_but_excluded_is_unsupported_and_unknown_pairs_are_unknown() -> None:
    """TC-ID-08: the reason for an incompatible media is stated."""
    with pytest.raises(IncompatibleMediaError) as excluded:
        printer_with("QL-700", "102")
    assert excluded.value.support is Support.UNSUPPORTED
    with pytest.raises(IncompatibleMediaError) as unknown:
        printer_with("QL-820NWB", "102")
    assert unknown.value.support is Support.UNKNOWN


# -- Capability reporting ---------------------------------------------------------------------


@pytest.mark.parametrize("model", MODELS)
def test_capabilities_are_the_catalogued_model_capabilities(model: str) -> None:
    """TC-MD-03, TC-MD-04: resolution and length limits per model; nothing invented."""
    printer, _ = printer_with(model, "62")
    capabilities = printer.capabilities
    assert capabilities == get_model(model).capabilities
    assert capabilities.resolution.horizontal_dpi == capabilities.resolution.vertical_dpi == 300
    assert capabilities.two_color is not Support.SUPPORTED  # two-colour is not encoded


@pytest.mark.parametrize(
    ("connection", "support"),
    [(CONNECTION, Support.UNKNOWN), ("file:///dev/usb/lp0", Support.UNSUPPORTED)],
)
def test_status_is_not_available_over_tcp_or_a_device_file(
    connection: str, support: Support
) -> None:
    """TC-ST-08: no status channel is documented over TCP (BR-HW08) and the device file is
    write-only (D4-DEV). The rejection is explicit and happens before any connection is made.
    Status over USB: tests/integration/test_brother_ql_status.py (issue #43)."""
    printer, factory = printer_with("QL-700", "62", connection=connection)
    with pytest.raises(UnsupportedCapabilityError) as caught:
        printer.status()
    assert caught.value.support is support
    assert caught.value.submission is NOT_STARTED
    assert factory.requests == []


@pytest.mark.parametrize(
    ("connection", "address_type"),
    [
        ("tcp://192.0.2.10", TcpAddress),
        ("tcp://printer.example:", TcpAddress),
        ("usb://0x04f9:0x209d/000F1Z401370", UsbAddress),
        ("file:///dev/usb/lp0", DeviceFileAddress),
    ],
)
def test_connection_identifiers_reach_the_transport_verbatim(
    connection: str, address_type: type[object]
) -> None:
    """TC-CN-01 to TC-CN-04: Tusj's connection forms, parsed by the driver, kept verbatim."""
    transport = MockTransport()
    printer, factory = printer_with("QL-700", "62", transport, connection=connection)
    assert printer.print_image(label(printer)).outcome is PrintOutcome.SENT
    (request,) = factory.requests
    assert isinstance(request.address, address_type)
    assert request.address.identifier == connection
    assert request.timeouts == TransportTimeouts()


def test_connection_test_opens_and_closes_without_sending() -> None:
    """TC-CN-11."""
    transport = MockTransport()
    printer, _ = printer_with("QL-820NWB", "62", transport)
    printer.test_connection()
    assert transport.calls == ["open", "close"]
    assert transport.written == b""


def test_connection_test_reports_an_unreachable_printer() -> None:
    transport = MockTransport(open_failure=MockFailure(error=TransportConnectionError))
    printer, _ = printer_with("QL-820NWB", "62", transport)
    with pytest.raises(TransportConnectionError) as caught:
        printer.test_connection()
    assert caught.value.submission is NOT_STARTED


# -- Option mapping ---------------------------------------------------------------------------


def test_default_options_map_to_the_documented_job() -> None:
    """Defaults: one copy, no cut, compression preferred, speed priority, the documented 35-dot
    margin and the provisional printer-recovery flag (P23-REC)."""
    settings = job_settings(PrintOptions())
    assert settings.cutter.auto_cut is False
    assert settings.cutter.cut_at_end is False
    assert settings.compression is CompressionMode.PREFERRED
    assert settings.priority is PrintPriority.SPEED
    assert settings.margin_dots is None
    assert settings.orientation is None  # the catalogued H-RLM rule (D27-ORI)
    assert settings.printer_recovery is True
    printer, _ = printer_with("QL-820NWB", "62", MockTransport())
    (page,) = parsed(printer, printer.prepare(label(printer)).payload).pages
    assert margin(page) == 35
    assert various_mode(page) & 0x40 == 0
    assert page.print_information[3] == 0x86  # media type, width, printer recovery


def test_job_settings_rejects_other_objects() -> None:
    with pytest.raises(InvalidPrintOptionsError):
        job_settings("copies=2")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("options", "auto_cut", "cut_every", "cut_at_end"),
    [
        (PrintOptions(), False, None, False),
        (PrintOptions(cut=CutMode.EACH_LABEL), True, 1, True),
        (PrintOptions(cut=CutMode.INTERVAL, cut_interval=3), True, 3, True),
        (PrintOptions(cut=CutMode.INTERVAL, cut_interval=255), True, 255, True),
        (PrintOptions(cut=CutMode.END_OF_JOB), False, None, True),
    ],
)
def test_cut_modes_reach_the_cutter_commands(
    options: PrintOptions, auto_cut: bool, cut_every: int | None, cut_at_end: bool
) -> None:
    """TC-PJ-02, TC-PJ-07: ESC i M bit 6, ESC i A n and ESC i K bit 3 on every page."""
    options = PrintOptions(
        copies=2,
        cut=options.cut,
        cut_interval=options.cut_interval,
        compression=CompressionMode.DISABLED,
    )
    printer, _ = printer_with("QL-820NWB", "62", MockTransport())
    job = parsed(printer, printer.prepare(label(printer), options).payload)
    assert len(job.pages) == 2
    for page in job.pages:
        assert bool(various_mode(page) & 0x40) is auto_cut
        assert [command[3] for command in commands(page, b"\x1biA")] == (
            [cut_every] if auto_cut else []
        )
        assert bool(page.command(b"\x1biK")[3] & 0x08) is cut_at_end


def test_cut_interval_beyond_the_command_range_is_rejected() -> None:
    printer, _factory = printer_with("QL-820NWB", "62", MockTransport())
    with pytest.raises(InvalidPrintOptionsError):
        printer.prepare(label(printer), PrintOptions(cut=CutMode.INTERVAL, cut_interval=256))


@pytest.mark.parametrize(
    ("model", "options"),
    [
        ("QL-550", PrintOptions(cut=CutMode.INTERVAL, cut_interval=2)),  # no ESC i A
        ("QL-650TD", PrintOptions(cut=CutMode.INTERVAL, cut_interval=2)),  # no ESC i A
        ("QL-550", PrintOptions(cut=CutMode.END_OF_JOB)),  # no ESC i K
    ],
)
def test_cutter_settings_a_model_cannot_carry_are_rejected(
    model: str, options: PrintOptions
) -> None:
    """TC-PJ-03: rejected before anything is sent, never dropped."""
    transport = MockTransport()
    printer, factory = printer_with(model, "62", transport)
    with pytest.raises(UnsupportedCapabilityError):
        printer.print_image(label(printer), options)
    assert factory.requests == []


@pytest.mark.parametrize("model", ["QL-550", "QL-650TD"])
def test_interval_one_and_each_label_need_no_extra_command(model: str) -> None:
    """Interval 1 is plain auto cut, which every model encodes."""
    printer, _ = printer_with(model, "62", MockTransport(), MockTransport())
    each = printer.prepare(label(printer), PrintOptions(cut=CutMode.EACH_LABEL))
    one = printer.prepare(label(printer), PrintOptions(cut=CutMode.INTERVAL, cut_interval=1))
    assert each.payload == one.payload


@pytest.mark.parametrize(("feed", "expected"), [(None, 35), (35, 35), (100, 100), (1500, 1500)])
def test_feed_margin_on_continuous_tape(feed: int | None, expected: int) -> None:
    """TC-MD-02 (requested value): ESC i d on every page; the raster is unchanged."""
    printer, _ = printer_with("QL-700", "62", MockTransport())
    image = label(printer)
    job = printer.prepare(image, PrintOptions(feed_margin_dots=feed, copies=2))
    pages = parsed(printer, job.payload).pages
    assert [margin(page) for page in pages] == [expected, expected]
    default = parsed(printer, printer.prepare(image, PrintOptions(copies=2)).payload).pages
    assert [page.lines for page in pages] == [page.lines for page in default]


@pytest.mark.parametrize(("media", "feed"), [("62", 34), ("62", 1501), ("62x29", 35), ("d24", 1)])
def test_feed_margin_outside_the_documented_values_is_rejected(media: str, feed: int) -> None:
    """D4-FEED: never clamped. On die-cut and round labels only the documented 0 is accepted."""
    printer, factory = printer_with("QL-820NWB", media, MockTransport())
    with pytest.raises(InvalidPrintOptionsError):
        printer.print_image(label(printer), PrintOptions(feed_margin_dots=feed))
    assert factory.requests == []


@pytest.mark.parametrize("media", ["62x29", "d24"])
def test_feed_margin_zero_is_accepted_on_fixed_length_media(media: str) -> None:
    printer, _ = printer_with("QL-820NWB", media, MockTransport())
    job = printer.prepare(label(printer), PrintOptions(feed_margin_dots=0))
    assert job.payload == printer.prepare(label(printer)).payload
    assert margin(parsed(printer, job.payload).pages[0]) == 0


@pytest.mark.parametrize("model", MODELS)
def test_compression_default_and_explicit(model: str) -> None:
    """TC-PJ-04, TC-PJ-08 (D4-CMP): the default PREFERRED compresses exactly where the model's
    support is established; DISABLED never does; REQUIRED is rejected before submission
    elsewhere."""
    supported = get_model(model).capabilities.compression is Support.SUPPORTED
    printer, factory = printer_with(model, "62", MockTransport())
    image = label(printer)

    def modes(options: PrintOptions) -> list[bytes]:
        return commands(parsed(printer, printer.prepare(image, options).payload).pages[0], b"M")

    tiff = [b"M\x02"] if supported else []
    assert modes(PrintOptions()) == tiff
    assert modes(PrintOptions(compression=CompressionMode.PREFERRED)) == tiff
    disabled = modes(PrintOptions(compression=CompressionMode.DISABLED))
    assert disabled == ([b"M\x00"] if get_model(model).commands.select_compression else [])
    if supported:
        assert modes(PrintOptions(compression=CompressionMode.REQUIRED)) == tiff
    else:
        with pytest.raises(UnsupportedCapabilityError):
            printer.print_image(image, PrintOptions(compression=CompressionMode.REQUIRED))
        assert factory.requests == []


@pytest.mark.parametrize("model", MODELS)
def test_quality_priority_sets_bit_6_on_every_page(model: str) -> None:
    """Issue #39 through the public option: ESC i z n1 bit 6 on every page, nothing else."""
    printer, _ = printer_with(model, "62", MockTransport())
    image = label(printer)
    speed = parsed(printer, printer.prepare(image, PrintOptions(copies=3)).payload)
    quality_job = printer.prepare(image, PrintOptions(copies=3, priority=PrintPriority.QUALITY))
    quality = parsed(printer, quality_job.payload)
    assert [p.print_information[3] & 0x40 for p in speed.pages] == [0, 0, 0]
    assert [p.print_information[3] for p in quality.pages] == [
        p.print_information[3] | 0x40 for p in speed.pages
    ]
    assert [p.lines for p in quality.pages] == [p.lines for p in speed.pages]


def test_threshold_option_reaches_preparation() -> None:
    """TC-IM-12: Tusj's tau = 180/255 makes luminance 179 black; the default 1/2 does not."""
    printer, _ = printer_with("QL-700", "62", MockTransport())
    image = Image.new("L", (printer.printable_area.width_dots, 200), 179)
    tusj = printer.prepare(image, PrintOptions(threshold=TUSJ_THRESHOLD)).image
    default = printer.prepare(image).image
    assert isinstance(tusj, Image.Image)
    assert isinstance(default, Image.Image)
    assert tusj.getextrema() == (0, 0)
    assert default.getextrema() == (255, 255)


# -- Copies, multi-page jobs and previews -----------------------------------------------------


@pytest.mark.parametrize("copies", [1, 2, 5])
def test_copies_are_consecutive_pages_of_one_submission(copies: int) -> None:
    """TC-PJ-01, TC-PJ-02: one job, one transmission, n9 0 then 1, 0C between pages, 1A at
    the end, a cut after every label."""
    transport = MockTransport()
    printer, factory = printer_with("QL-820NWB", "62x29", transport)
    options = PrintOptions(copies=copies, cut=CutMode.EACH_LABEL)
    result = printer.print_image(label(printer), options)
    assert result.outcome is PrintOutcome.SENT
    job = parsed(printer, transport.written)
    assert len(job.pages) == copies
    assert [page.page_flag for page in job.pages] == [0] + [1] * (copies - 1)
    assert [page.terminator for page in job.pages] == [0x0C] * (copies - 1) + [0x1A]
    assert len({page.lines for page in job.pages}) == 1
    assert len(factory.requests) == 1


def test_several_labels_print_in_label_order_with_their_copies() -> None:
    """A job of labels A, B, C with two copies is A A B B C C (D27-COPY)."""
    transport = MockTransport()
    printer, _ = printer_with("QL-700", "62", transport)
    images = [label(printer, 200 + 10 * mark, mark=mark) for mark in range(3)]
    options = PrintOptions(copies=2, cut=CutMode.EACH_LABEL, compression=CompressionMode.DISABLED)
    job = printer.prepare(images, options)
    assert job.payload == expected_payload(printer, images, options)
    assert printer.print(job).outcome is PrintOutcome.SENT
    pages = parsed(printer, transport.written).pages
    singles = [parsed(printer, printer.prepare(image).payload).pages[0] for image in images]
    assert [page.lines for page in pages] == [single.lines for single in singles for _ in "AB"]
    assert [page.line_count for page in pages] == [200, 200, 210, 210, 220, 220]
    assert job.geometry.length_dots == 220
    assert isinstance(job.image, tuple)
    assert len(job.image) == 3


def test_previews_are_the_prepared_labels() -> None:
    """TC-IM-08, TC-IM-10: the preview is a new mode "1" image of the prepared label, padded to
    the model's minimum length, and printing the job does not prepare it again."""
    transport = MockTransport()
    printer, _ = printer_with("QL-1100", "62", transport)
    image = label(printer, 100)
    job = printer.prepare(image, PrintOptions(threshold=TUSJ_THRESHOLD))
    assert isinstance(job.image, Image.Image)
    assert job.image is not image
    assert job.image.mode == "1"
    assert job.image.size == (printer.printable_area.width_dots, 301)
    assert (job.geometry.width_dots, job.geometry.length_dots) == job.image.size
    image.paste((0, 0, 0), (0, 0, image.width, image.height))  # changing the input afterwards
    printer.print(job)
    assert transport.written == job.payload
    with pytest.raises(PreparedJobError):
        printer.prepare(job)


# -- Invalid jobs ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("media", "size", "error"),
    [
        ("62", (695, 200), ImageValidationError),  # TC-IM-03: wrong width
        ("62", (696, 120_000), ImageValidationError),  # longer than the maximum
        ("62x29", (696, 200), ImageValidationError),  # not the die-cut length
    ],
)
def test_invalid_images_are_rejected_before_any_connection(
    media: str, size: tuple[int, int], error: type[Exception]
) -> None:
    """TC-IM-03, TC-ST-05: nothing is connected, nothing is sent."""
    transport = MockTransport()
    printer, factory = printer_with("QL-820NWB", media, transport)
    with pytest.raises(error):
        printer.print_image(Image.new("RGB", size, "white"))
    assert factory.requests == []
    assert transport.calls == []


@pytest.mark.parametrize("image", [[], (), "label.png", b"\x00", object()])
def test_non_images_are_rejected(image: object) -> None:
    printer, factory = printer_with("QL-700", "62", MockTransport())
    with pytest.raises(ImageValidationError):
        printer.prepare(image)
    assert factory.requests == []


def test_one_invalid_label_rejects_the_whole_job() -> None:
    printer, factory = printer_with("QL-700", "62", MockTransport())
    good = label(printer)
    with pytest.raises(ImageValidationError) as caught:
        printer.print_image([good, Image.new("RGB", (100, 100)), good])
    assert "label 1 of 3" in "".join(caught.value.__notes__)
    assert factory.requests == []


def test_a_job_prepared_for_another_printer_is_refused() -> None:
    first, _ = printer_with("QL-700", "62")
    second, factory = printer_with("QL-700", "29", MockTransport())
    with pytest.raises(PreparedJobError):
        second.print(first.prepare(label(first)))
    assert factory.requests == []


def test_the_driver_refuses_a_job_from_another_driver() -> None:
    printer, _ = printer_with("QL-700", "62")
    job = printer.prepare(label(printer))
    foreign = PreparedJob(
        target=type(job.target)(
            "other_driver", job.target.model, job.target.media, job.target.printable_area
        ),
        options=job.options,
        geometry=job.geometry,
        image=job.image,
        payload=job.payload,
    )
    with pytest.raises(PreparedJobError):
        BrotherQLRasterDriver(MockTransportFactory()).submit(foreign, CONNECTION)


@pytest.mark.parametrize("connection", ["http://192.0.2.10", "tcp://192.0.2.10/x", "lp0"])
def test_an_invalid_connection_is_rejected_before_any_transport(connection: str) -> None:
    """Decision 40: the driver parses the connection, before anything is sent."""
    printer, factory = printer_with("QL-700", "62", MockTransport(), connection=connection)
    with pytest.raises(ConfigurationError) as caught:
        printer.print_image(label(printer))
    assert caught.value.submission is NOT_STARTED
    assert factory.requests == []


def test_a_target_from_another_driver_is_rejected() -> None:
    printer, _ = printer_with("QL-700", "62")
    other = type(printer.target)(
        "other_driver", printer.model, printer.media, printer.printable_area
    )
    with pytest.raises(ConfigurationError):
        BrotherQLRasterDriver().prepare(other, label(printer), PrintOptions())


# -- Transport failures and delivery uncertainty ----------------------------------------------


def print_with(*transport_script: MockTransport) -> tuple[PrintResult, MockTransport, bytes]:
    printer, factory = printer_with("QL-820NWB", "62", *transport_script)
    job = printer.prepare(label(printer), PrintOptions(copies=3, cut=CutMode.EACH_LABEL))
    result = printer.print(job)
    assert len(factory.requests) == 1  # never reconnected
    return result, transport_script[0], job.payload


@pytest.mark.parametrize("error", [TransportConnectionError, TransportTimeoutError])
def test_connection_failure_raises_and_nothing_is_sent(error: type[TransportError]) -> None:
    """TC-ST-04: a failure before any byte is raised, NOT_STARTED: the job did not print."""
    transport = MockTransport(open_failure=MockFailure(error=error))
    printer, factory = printer_with("QL-820NWB", "62", transport)
    with pytest.raises(error) as caught:
        printer.print_image(label(printer))
    assert caught.value.submission is NOT_STARTED
    assert transport.received == b""
    assert len(factory.requests) == 1


def test_confirmed_failure_of_the_first_write_raises_not_started() -> None:
    transport = MockTransport(writes=[MockFailure(error=TransportConnectionError)])
    printer, _ = printer_with("QL-820NWB", "62", transport)
    with pytest.raises(TransportConnectionError) as caught:
        printer.print_image(label(printer))
    assert caught.value.submission is NOT_STARTED
    assert transport.received == b""
    assert transport.calls.count("write") == 1


@pytest.mark.parametrize("delivered", [0, 100, None])
def test_ambiguous_first_write_is_unknown_and_not_retried(delivered: int | None) -> None:
    """TC-ST-04, R-05: none, some or all may have arrived; the outcome is unknown."""
    result, transport, _ = print_with(
        MockTransport(
            writes=[MockFailure(error=TransportTimeoutError, ambiguous=True, delivered=delivered)]
        )
    )
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is INTERRUPTED
    assert isinstance(result.error, TransportTimeoutError)
    assert result.may_have_printed
    assert transport.calls.count("write") == 1


def test_failure_after_a_partial_write_is_unknown() -> None:
    result, transport, payload = print_with(
        MockTransport(writes=[500, MockFailure(error=TransportConnectionError)])
    )
    assert result == PrintResult(PrintOutcome.UNKNOWN, INTERRUPTED, result.error)
    assert transport.written == payload[:500]
    assert transport.calls.count("write") == 2


def test_failure_closing_after_everything_was_sent_is_unknown_completed() -> None:
    """Everything was transmitted, but the connection did not close cleanly."""
    result, transport, payload = print_with(
        MockTransport(close_failure=MockFailure(error=TransportConnectionError))
    )
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is COMPLETED
    assert transport.written == payload


def test_partial_writes_are_continued_not_retransmitted() -> None:
    result, transport, payload = print_with(MockTransport(writes=[1, 7, 300, 2]))
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert transport.written == payload
    assert b"".join(transport.offered[:1]) == payload  # the first offer is the whole job


@pytest.mark.parametrize("reading", [Support.SUPPORTED, Support.UNSUPPORTED, Support.UNKNOWN])
def test_a_sent_job_is_never_reported_printed(reading: Support) -> None:
    """TC-ST-01, TC-ST-02, D4-SENT, D4-PRT: over TCP no status is read, even where the transport
    could."""
    result, transport, _ = print_with(MockTransport(reading=reading, reads=[b"\x80" * 32]))
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert "read" not in transport.calls
    assert transport.unused_reads == 1


# -- Transports ------------------------------------------------------------------------------


def test_default_factory_dispatches_on_the_scheme(monkeypatch: pytest.MonkeyPatch) -> None:
    """The built-in transport for each scheme; no I/O."""
    chosen: list[str] = []
    for name in ("tcp", "usb", "device_file"):
        attribute = f"{name}_transport_factory"
        monkeypatch.setattr(
            factory_module, attribute, lambda address, timeouts, name=name: chosen.append(name)
        )
    timeouts = TransportTimeouts()
    for connection in ("tcp://192.0.2.1", "usb://0x04f9:0x2042", "file:///dev/usb/lp0"):
        default_transport_factory(parse_connection(connection), timeouts)
    assert chosen == ["tcp", "usb", "device_file"]
    with pytest.raises(TypeError):
        default_transport_factory("tcp://192.0.2.1", timeouts)  # type: ignore[arg-type]


def test_default_factory_builds_a_tcp_transport_without_connecting() -> None:
    transport = default_transport_factory(parse_connection("tcp://192.0.2.1"), TransportTimeouts())
    assert isinstance(transport, TcpTransport)
    assert not transport.is_open


@pytest.mark.skipif(sys.platform.startswith("linux"), reason="the device file is Linux only")
def test_device_file_outside_linux_is_rejected_before_anything_is_sent() -> None:
    """The real factory, as the registered driver uses it."""
    printer = Printer(driver=DRIVER, model="QL-700", media="62", connection="file:///dev/usb/lp0")
    with pytest.raises(ConfigurationError) as caught:
        printer.print_image(label(printer))
    assert caught.value.submission is NOT_STARTED


@pytest.fixture
def listener() -> Iterator[socket.socket]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.settimeout(30)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    yield server
    server.close()


def test_registered_driver_prints_over_a_loopback_tcp_connection(listener: socket.socket) -> None:
    """The installed driver with its default transport factory, end to end over a real socket
    on 127.0.0.1 (TC-CN-06 by local server). Received bytes are not evidence of printing."""
    received = bytearray()

    def serve() -> None:
        connection, _ = listener.accept()
        with connection:
            while chunk := connection.recv(65536):
                received.extend(chunk)

    thread = threading.Thread(target=serve)
    thread.start()
    printer = Printer(
        driver=DRIVER,
        model="QL-820NWB",
        media="62",
        connection=f"tcp://127.0.0.1:{listener.getsockname()[1]}",
    )
    job = printer.prepare(label(printer), PrintOptions(copies=2, cut=CutMode.EACH_LABEL))
    result = printer.print(job)
    thread.join(timeout=30)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert bytes(received) == job.payload


def test_die_cut_and_round_media_are_fixed_length_pages() -> None:
    """TC-PJ-06: die-cut and round labels print as fixed-length pages of their label length."""
    for media, form in (("62x29", MediaForm.DIE_CUT), ("d24", MediaForm.ROUND)):
        printer, _ = printer_with("QL-820NWB", media, MockTransport())
        assert printer.media.form is form
        length = printer.printable_area.length_dots
        page = parsed(printer, printer.prepare(label(printer)).payload).pages[0]
        assert page.line_count == length
        assert page.print_information[4] == 0x0B  # die-cut media type


def test_one_driver_serves_several_printers_from_several_threads() -> None:
    """TC-CN-10: the driver keeps no per-job or per-connection state."""
    transports = [MockTransport(writes=[64] * 10_000) for _ in range(8)]
    factory = MockTransportFactory(*transports)
    registry = DriverRegistry()
    registry.register(BrotherQLRasterDriver(factory))
    printers = [
        Printer(driver=DRIVER, model=model, media=media, connection=CONNECTION, registry=registry)
        for model, media in [("QL-700", "62"), ("QL-1100", "102x51")] * 4
    ]
    jobs = [printer.prepare(label(printer), PrintOptions(copies=2)) for printer in printers]
    results: list[PrintResult | None] = [None] * len(jobs)

    def run(index: int) -> None:
        results[index] = printers[index].print(jobs[index])

    threads = [threading.Thread(target=run, args=(index,)) for index in range(len(jobs))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert results == [PrintResult(PrintOutcome.SENT, COMPLETED)] * len(jobs)
    assert sorted(t.written for t in transports) == sorted(job.payload for job in jobs)
