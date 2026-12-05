"""Printer facade: configuration, enumeration, preparation ownership and execution outcomes.

Architecture decisions 20 and 21. Requirement IDs are named per test. These tests use fake
drivers, so they establish the facade's contract only; end-to-end coverage needs the Brother
driver and the transports.
"""

import threading
from dataclasses import replace

import pytest
from fake_drivers import FX_100, MEDIA, FakeDriver, FakeImage

from prent import (
    CompressionMode,
    ConfigurationError,
    CutMode,
    DriverContractError,
    DriverNotFoundError,
    DriverRegistry,
    ImageValidationError,
    IncompatibleMediaError,
    InvalidPrintOptionsError,
    InvalidPrintResultError,
    ModelProfile,
    PrentError,
    PreparedJob,
    PreparedJobError,
    Printer,
    PrinterCondition,
    PrinterConfig,
    PrinterError,
    PrinterStatus,
    PrintOptions,
    PrintOutcome,
    PrintResult,
    ProtocolError,
    Resolution,
    SubmissionState,
    Support,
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

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
CONNECTION = "fake://printer"
IMAGE = FakeImage(696, 400)


def make_registry(*drivers: FakeDriver) -> DriverRegistry:
    registry = DriverRegistry()
    for driver in drivers or (FakeDriver(),):
        registry.register(driver)
    return registry


def make_printer(
    driver: FakeDriver | None = None, *, model: str = "FX-100", media: str = "62"
) -> Printer:
    driver = driver or FakeDriver()
    return Printer(
        driver=driver.identifier,
        model=model,
        media=media,
        connection=CONNECTION,
        registry=make_registry(driver),
    )


# ---------------------------------------------------------------------------
# Configuration and enumeration: no hardware access
# ---------------------------------------------------------------------------


def test_construction_resolves_target_without_hardware() -> None:
    """Constructing a printer validates configuration but never connects."""
    driver = FakeDriver()
    printer = make_printer(driver)
    assert driver.hardware_calls == []
    assert printer.config == PrinterConfig(
        driver="fake", model="FX-100", media="62", connection=CONNECTION
    )
    assert printer.model == FX_100
    assert printer.media == MEDIA[0]
    assert printer.capabilities.resolution.horizontal_dpi == 300
    assert printer.printable_area.width_dots == 696
    assert printer.target.driver == "fake"
    assert "fake://" not in repr(printer)


def test_from_config() -> None:
    config = PrinterConfig(driver="fake", model="FX-100", media="62x29", connection=CONNECTION)
    printer = Printer.from_config(config, registry=make_registry())
    assert printer.config == config
    assert printer.printable_area.length_dots == 271
    with pytest.raises(ConfigurationError):
        Printer.from_config("fake", registry=make_registry())  # type: ignore[arg-type]


def test_connection_is_kept_verbatim() -> None:
    """TC-CN-04: the connection identifier reaches the driver unchanged."""
    seen: list[str] = []

    def submitter(job: PreparedJob, connection: str) -> PrintResult:
        seen.append(connection)
        return PrintResult(PrintOutcome.SENT, COMPLETED)

    printer = make_printer(FakeDriver(submitter=submitter))
    printer.print_image(IMAGE)
    assert seen == [CONNECTION]


def test_invalid_config_form_is_rejected_before_driver_lookup() -> None:
    with pytest.raises(ConfigurationError):
        Printer(driver="Fake", model="FX-100", media="62", connection=CONNECTION)


def test_unknown_driver() -> None:
    with pytest.raises(DriverNotFoundError):
        Printer(
            driver="zebra",
            model="ZD421",
            media="50x30",
            connection=CONNECTION,
            registry=make_registry(),
        )


def test_invalid_registry_argument() -> None:
    with pytest.raises(ConfigurationError):
        Printer(driver="fake", model="FX-100", media="62", connection=CONNECTION, registry="x")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("model", "media", "error"),
    [
        ("FX-999", "62", UnknownModelError),
        ("fx-100", "62", UnknownModelError),
        ("FX-50", "62", UnsupportedModelError),
        ("FX-100", "63", UnknownMediaError),
    ],
)
def test_unknown_model_and_media_are_distinct(model: str, media: str, error: type) -> None:
    """TC-ID-01, TC-ID-03, TC-ID-05: exact identifiers; unknown model and media are distinct."""
    with pytest.raises(error):
        make_printer(model=model, media=media)


@pytest.mark.parametrize(
    ("media", "support"), [("102", Support.UNSUPPORTED), ("29", Support.UNKNOWN)]
)
def test_incompatible_media_reports_why(media: str, support: Support) -> None:
    """TC-ID-08, TC-MD-06: known-but-incompatible media, with the reason."""
    with pytest.raises(IncompatibleMediaError) as info:
        make_printer(media=media)
    assert info.value.support is support
    assert info.value.submission is NOT_STARTED


def test_driver_resolving_the_wrong_combination_is_a_contract_error() -> None:
    class Wrong(FakeDriver):
        def resolve(self, model: str, media: str) -> object:  # type: ignore[override]
            return super().resolve("FX-100", "62x29")

    with pytest.raises(DriverContractError) as info:
        make_printer(Wrong())
    assert info.value.submission is NOT_STARTED


def test_list_drivers_is_sorted() -> None:
    registry = make_registry(FakeDriver(identifier="zpl"), FakeDriver(identifier="alpha"))
    assert list_drivers(registry=registry) == ("alpha", "zpl")


def test_list_models_keeps_driver_order_without_hardware() -> None:
    """TC-ID-06: deterministic model enumeration, no printer contact."""
    driver = FakeDriver()
    registry = make_registry(driver)
    first = list_models("fake", registry=registry)
    assert [m.identifier for m in first] == ["FX-100", "FX-200"]
    assert list_models("fake", registry=registry) == first
    assert driver.hardware_calls == []


def test_list_media_all_and_per_model() -> None:
    """TC-ID-06, TC-ID-07: deterministic media enumeration, filtered per model."""
    registry = make_registry()
    assert [m.identifier for m in list_media("fake", registry=registry)] == [
        "62",
        "62x29",
        "102",
        "29",
    ]
    assert [m.identifier for m in list_media("fake", "FX-100", registry=registry)] == [
        "62",
        "62x29",
    ]
    assert [m.identifier for m in list_media("fake", "FX-200", registry=registry)] == ["62", "29"]


def test_list_media_for_unknown_model_raises() -> None:
    with pytest.raises(UnknownModelError):
        list_media("fake", "FX-999", registry=make_registry())


@pytest.mark.parametrize("lister", [list_models, list_media])
def test_enumeration_rejects_duplicates_from_driver(lister: object) -> None:
    class Duplicating(FakeDriver):
        def models(self) -> tuple:  # type: ignore[type-arg]
            return (FX_100, FX_100)

        def media(self) -> tuple:  # type: ignore[type-arg]
            return (MEDIA[0], MEDIA[0])

    with pytest.raises(DriverContractError, match="more than once"):
        lister("fake", registry=make_registry(Duplicating()))  # type: ignore[operator]


def test_enumeration_rejects_wrong_types_from_driver() -> None:
    class Wrong(FakeDriver):
        def models(self) -> tuple:  # type: ignore[type-arg]
            return ("FX-100",)

    with pytest.raises(DriverContractError, match="not a ModelProfile"):
        list_models("fake", registry=make_registry(Wrong()))


# ---------------------------------------------------------------------------
# Preparation
# ---------------------------------------------------------------------------


def test_prepare_returns_job_bound_to_target_and_options() -> None:
    """TC-IM-08: preparation without printing returns the exact output and its geometry."""
    driver = FakeDriver()
    printer = make_printer(driver)
    options = PrintOptions(copies=2, cut=CutMode.EACH_LABEL)
    job = printer.prepare(FakeImage(696, 100), options)
    assert job.target == printer.target
    assert job.options is options
    # The fake driver pads to the model's minimum length; geometry reflects the output.
    assert job.image == FakeImage(696, 150)
    assert (job.geometry.width_dots, job.geometry.length_dots) == (696, 150)
    assert driver.hardware_calls == []


def test_prepare_uses_default_options() -> None:
    job = make_printer().prepare(IMAGE)
    assert job.options == PrintOptions()


def test_prepare_rejects_wrong_option_type() -> None:
    with pytest.raises(InvalidPrintOptionsError):
        make_printer().prepare(IMAGE, {"copies": 2})  # type: ignore[arg-type]


def test_prepare_is_deterministic() -> None:
    """TC-IM-06 (contract level): identical inputs give identical prepared output."""
    printer = make_printer()
    a, b = printer.prepare(IMAGE), printer.prepare(IMAGE)
    assert (a.image, a.geometry, a.payload) == (b.image, b.geometry, b.payload)


def test_double_preparation_is_rejected() -> None:
    """TC-IM-10: a prepared job cannot be prepared again."""
    driver = FakeDriver()
    printer = make_printer(driver)
    job = printer.prepare(IMAGE)
    with pytest.raises(PreparedJobError, match="already a prepared job"):
        printer.prepare(job)
    assert driver.calls.count("prepare") == 1


def test_unsupported_cut_is_rejected_before_submission() -> None:
    """TC-PJ-03, TC-ST-05: a cut on a model without a cutter is rejected, not ignored."""
    driver = FakeDriver()
    printer = make_printer(driver, model="FX-200")
    with pytest.raises(UnsupportedCapabilityError) as info:
        printer.print_image(IMAGE, PrintOptions(cut=CutMode.EACH_LABEL))
    assert info.value.support is Support.UNSUPPORTED
    assert info.value.submission is NOT_STARTED
    assert driver.hardware_calls == []


def test_required_compression_with_unknown_support_is_rejected_before_submission() -> None:
    """TC-PJ-08, TC-ST-05."""
    driver = FakeDriver()
    printer = make_printer(driver, model="FX-200")
    with pytest.raises(UnsupportedCapabilityError):
        printer.print_image(IMAGE, PrintOptions(compression=CompressionMode.REQUIRED))
    assert driver.hardware_calls == []


def test_image_validation_error_is_raised_before_submission() -> None:
    """TC-IM-03, TC-ST-05."""
    driver = FakeDriver()
    with pytest.raises(ImageValidationError):
        make_printer(driver).print_image(FakeImage(695, 400))
    assert driver.hardware_calls == []


@pytest.mark.parametrize("change", ["type", "target", "options"])
def test_driver_returning_a_foreign_job_is_a_contract_error(change: str) -> None:
    class Wrong(FakeDriver):
        def prepare(self, target, image, options):  # type: ignore[no-untyped-def]
            if change == "type":
                return object()
            if change == "options":
                return super().prepare(target, image, PrintOptions(copies=9))
            other = super().resolve("FX-100", "62x29")
            return super().prepare(other, FakeImage(696, 271), options)

    with pytest.raises(DriverContractError) as info:
        make_printer(Wrong()).prepare(IMAGE)
    assert info.value.submission is NOT_STARTED


# ---------------------------------------------------------------------------
# Prepared-job ownership
# ---------------------------------------------------------------------------


def test_prepared_job_can_be_printed_by_an_equal_printer() -> None:
    """Preview in one request, print in another: equal configuration is compatible."""
    driver = FakeDriver()
    registry = make_registry(driver)
    preview = Printer(
        driver="fake", model="FX-100", media="62", connection=CONNECTION, registry=registry
    )
    printing = Printer(
        driver="fake", model="FX-100", media="62", connection="fake://other", registry=registry
    )
    job = preview.prepare(IMAGE)
    assert printing.print(job).outcome is PrintOutcome.SENT
    assert driver.calls.count("prepare") == 1, "printing a prepared job must not prepare again"


@pytest.mark.parametrize(
    ("model", "media", "difference"),
    [("FX-200", "62", "model"), ("FX-100", "62x29", "media")],
)
def test_prepared_job_for_other_configuration_is_rejected(
    model: str, media: str, difference: str
) -> None:
    """A job is never silently submitted to a different model or media."""
    driver = FakeDriver()
    registry = make_registry(driver)
    source = Printer(
        driver="fake", model="FX-100", media="62", connection=CONNECTION, registry=registry
    )
    other = Printer(
        driver="fake", model=model, media=media, connection=CONNECTION, registry=registry
    )
    job = source.prepare(IMAGE)
    with pytest.raises(PreparedJobError, match=difference) as info:
        other.print(job)
    assert info.value.submission is NOT_STARTED
    assert driver.hardware_calls == []


def test_prepared_job_for_other_driver_is_rejected() -> None:
    a, b = FakeDriver(identifier="alpha"), FakeDriver(identifier="beta")
    registry = make_registry(a, b)
    job = Printer(
        driver="alpha", model="FX-100", media="62", connection=CONNECTION, registry=registry
    ).prepare(IMAGE)
    beta = Printer(
        driver="beta", model="FX-100", media="62", connection=CONNECTION, registry=registry
    )
    with pytest.raises(PreparedJobError, match="driver"):
        beta.print(job)
    assert b.hardware_calls == []


def test_prepared_job_with_other_resolution_is_rejected() -> None:
    """A model profile whose resolution changed (for example a new driver version) differs."""
    printer = make_printer()
    job = printer.prepare(IMAGE)
    capabilities = replace(FX_100.capabilities, resolution=Resolution(300, 600))
    forged_target = replace(job.target, model=ModelProfile("FX-100", capabilities))
    forged = PreparedJob(
        target=forged_target,
        options=job.options,
        geometry=job.geometry,
        image=job.image,
        payload=job.payload,
    )
    with pytest.raises(PreparedJobError, match="model capabilities"):
        printer.print(forged)


def test_print_rejects_an_unprepared_image() -> None:
    driver = FakeDriver()
    with pytest.raises(PreparedJobError, match="print_image"):
        make_printer(driver).print(IMAGE)  # type: ignore[arg-type]
    assert driver.hardware_calls == []


# ---------------------------------------------------------------------------
# Prepared-job integrity
# ---------------------------------------------------------------------------


def test_changing_the_original_image_after_preparation_does_not_change_the_job() -> None:
    """The encoded payload is fixed at preparation; later changes to the input are ignored."""
    driver = FakeDriver()
    printer = make_printer(driver)
    original = FakeImage(696, 400, bytearray(b"black"))
    job = printer.prepare(original)
    encoded = job.payload
    original.pixels[:] = b"WHITE"
    printer.print(job)
    assert driver.transmitted == [encoded]
    assert b"black" in encoded
    assert isinstance(job.image, FakeImage)
    assert job.image.pixels == bytearray(b"black"), "the preview is independent of the input"


def test_changing_the_preview_image_does_not_change_the_job() -> None:
    """The preview is for display only: submission never reads it."""
    driver = FakeDriver()
    printer = make_printer(driver)
    job = printer.prepare(FakeImage(696, 400, bytearray(b"black")))
    encoded = job.payload
    assert isinstance(job.image, FakeImage)
    job.image.pixels[:] = b"WHITE"
    printer.print(job)
    assert driver.transmitted == [encoded]


def test_submission_transmits_the_prepared_payload_without_preparing_again() -> None:
    """TC-IM-10: print() hands over the payload object as prepared; no second preparation."""
    driver = FakeDriver()
    printer = make_printer(driver)
    job = printer.prepare(IMAGE)
    printer.print(job)
    printer.print(job)  # an explicit second print by the caller, not a retry
    assert driver.calls.count("prepare") == 1
    assert [payload is job.payload for payload in driver.transmitted] == [True, True]


def test_submission_uses_the_options_the_job_was_prepared_with() -> None:
    seen: list[PrintOptions] = []

    def submitter(job: PreparedJob, connection: str) -> PrintResult:
        seen.append(job.options)
        return PrintResult(PrintOutcome.SENT, COMPLETED)

    options = PrintOptions(copies=3)
    printer = make_printer(FakeDriver(submitter=submitter))
    printer.print(printer.prepare(IMAGE, options))
    assert seen == [options]
    assert seen[0] is options


def test_driver_returning_the_input_image_as_preview_is_a_contract_error() -> None:
    class Sharing(FakeDriver):
        def prepare(self, target, image, options):  # type: ignore[no-untyped-def]
            job = super().prepare(target, image, options)
            return replace(job, image=image)

    driver = Sharing()
    with pytest.raises(DriverContractError, match="new object") as info:
        make_printer(driver).prepare(FakeImage(696, 400))
    assert info.value.submission is NOT_STARTED
    assert driver.hardware_calls == []


def test_driver_with_a_mutable_payload_cannot_prepare_a_job() -> None:
    class Mutable(FakeDriver):
        def prepare(self, target, image, options):  # type: ignore[no-untyped-def]
            job = super().prepare(target, image, options)
            return replace(job, payload=bytearray(job.payload))  # type: ignore[arg-type]

    with pytest.raises(ConfigurationError, match="payload must be bytes"):
        make_printer(Mutable()).prepare(IMAGE)


# ---------------------------------------------------------------------------
# Execution outcomes (decision 20)
# ---------------------------------------------------------------------------


def scripted(outcome: object) -> FakeDriver:
    """A driver whose submit() returns *outcome*, or raises it if it is an exception."""

    def submitter(job: PreparedJob, connection: str) -> PrintResult:
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome  # type: ignore[return-value]

    return FakeDriver(submitter=submitter)


def test_sent_without_completion_evidence() -> None:
    """TC-ST-01, D4-SENT."""
    driver = scripted(PrintResult(PrintOutcome.SENT, COMPLETED))
    result = make_printer(driver).print_image(IMAGE)
    assert result == PrintResult(PrintOutcome.SENT, COMPLETED)
    assert driver.calls.count("submit") == 1


def test_printed_with_status_capability() -> None:
    """TC-ST-02: printed is passed through when the model can report status."""
    result = make_printer(scripted(PrintResult(PrintOutcome.PRINTED, COMPLETED))).print_image(IMAGE)
    assert result.outcome is PrintOutcome.PRINTED


def test_printed_without_status_capability_is_a_contract_error() -> None:
    """TC-ST-02: no printed claim without a model that can give evidence."""
    driver = scripted(PrintResult(PrintOutcome.PRINTED, COMPLETED))
    with pytest.raises(DriverContractError) as info:
        make_printer(driver, model="FX-200").print_image(IMAGE)
    assert info.value.submission is COMPLETED


def test_connection_failure_before_submission_raises() -> None:
    """TC-ST-04, TC-ST-05: a connection failure before any byte is sent is raised."""
    error = TransportConnectionError("refused", submission=NOT_STARTED)
    driver = scripted(error)
    with pytest.raises(TransportConnectionError) as info:
        make_printer(driver).print_image(IMAGE)
    assert info.value is error
    assert driver.calls.count("submit") == 1


def test_driver_returned_not_started_failure_is_raised() -> None:
    """Decision 20: a known failure before submission is raised even if returned."""
    error = TransportConnectionError("refused", submission=NOT_STARTED)
    with pytest.raises(TransportConnectionError) as info:
        make_printer(scripted(PrintResult(PrintOutcome.FAILED, NOT_STARTED, error))).print_image(
            IMAGE
        )
    assert info.value is error


@pytest.mark.parametrize(
    "error",
    [
        TransportError("reset during first write", submission=INTERRUPTED),
        TransportTimeoutError("write timed out", submission=INTERRUPTED),
        ProtocolError("unexpected reply", submission=COMPLETED),
        TransportTimeoutError("no status reply", submission=COMPLETED),
    ],
)
def test_ambiguous_failure_after_submission_began_is_unknown(error: PrentError) -> None:
    """TC-ST-04, MG-06: an ambiguous failure is UNKNOWN, returned, and not retransmitted."""
    driver = scripted(error)
    result = make_printer(driver).print_image(IMAGE)
    assert result.outcome is PrintOutcome.UNKNOWN
    assert result.submission is error.submission
    assert result.error is error
    assert result.may_have_printed
    assert driver.calls.count("submit") == 1


@pytest.mark.parametrize("submission", [INTERRUPTED, COMPLETED])
def test_printer_error_after_submission_is_failed_with_conditions(
    submission: SubmissionState,
) -> None:
    """TC-ST-03: a printer-reported failure keeps its conditions; partial output is possible."""
    condition = PrinterCondition("no_media", "No media loaded")
    error = PrinterError("printer error", submission=submission, conditions=[condition])
    driver = scripted(error)
    result = make_printer(driver).print_image(IMAGE)
    assert result.outcome is PrintOutcome.FAILED
    assert result.submission is submission
    assert result.may_have_printed
    assert isinstance(result.error, PrinterError)
    assert result.error.conditions == (condition,)
    assert driver.calls.count("submit") == 1


def test_returned_results_pass_through_unchanged() -> None:
    """A confirmed partial failure returned by the driver is reported as is."""
    error = PrinterError("cutter jam", submission=INTERRUPTED)
    returned = PrintResult(PrintOutcome.FAILED, INTERRUPTED, error)
    assert make_printer(scripted(returned)).print_image(IMAGE) is returned


def test_unknown_result_returned_by_driver_passes_through() -> None:
    returned = PrintResult(PrintOutcome.UNKNOWN, INTERRUPTED)
    assert make_printer(scripted(returned)).print_image(IMAGE) is returned


def test_invalid_print_result_during_submission_is_not_a_pre_submission_error() -> None:
    """Decision 19/20: InvalidPrintResultError from submit() is a driver bug after submission
    may have begun. It is raised as DriverContractError with submission INTERRUPTED, chained,
    never as an error whose NOT_STARTED state would claim nothing was sent."""
    original = InvalidPrintResultError("outcome 'failed' requires an error")
    driver = scripted(original)
    with pytest.raises(DriverContractError) as info:
        make_printer(driver).print_image(IMAGE)
    assert info.value.submission is INTERRUPTED
    assert info.value.submission.may_have_reached_printer
    assert info.value.__cause__ is original
    assert not isinstance(info.value, InvalidPrintResultError)
    assert driver.calls.count("submit") == 1


@pytest.mark.parametrize("error", [TypeError("bug"), KeyError("bug"), AttributeError("bug")])
def test_programming_errors_propagate_unchanged(error: Exception) -> None:
    """Decision 20: programming errors are never disguised as operational failures. They do not
    establish that nothing printed: here the driver was already asked to submit the job."""
    driver = scripted(error)
    with pytest.raises(type(error)) as info:
        make_printer(driver).print_image(IMAGE)
    assert info.value is error
    assert driver.calls.count("submit") == 1


def test_non_result_from_submit_is_a_contract_error() -> None:
    with pytest.raises(DriverContractError) as info:
        make_printer(scripted("sent")).print_image(IMAGE)
    assert info.value.submission is INTERRUPTED


def test_print_submits_exactly_once_for_multiple_copies() -> None:
    """TC-PJ-01 (contract level): copies are one submission, handed to the driver once."""
    driver = FakeDriver()
    make_printer(driver).print_image(IMAGE, PrintOptions(copies=5))
    assert driver.calls.count("submit") == 1


# ---------------------------------------------------------------------------
# Connection test and status
# ---------------------------------------------------------------------------


def test_connection_test_success_and_failure() -> None:
    """TC-CN-11 (contract level)."""
    driver = FakeDriver()
    make_printer(driver).test_connection()
    assert driver.hardware_calls == ["test_connection"]

    error = TransportConnectionError("unreachable", submission=NOT_STARTED)
    with pytest.raises(TransportConnectionError) as info:
        make_printer(FakeDriver(connection_error=error)).test_connection()
    assert info.value is error


def test_status_query() -> None:
    """TC-ST-10 (contract level): read-only status query."""
    condition = PrinterCondition("cover_open", "Cover is open")
    driver = FakeDriver(status_result=PrinterStatus((condition,)))
    status = make_printer(driver).status()
    assert status.errors == (condition,)
    assert driver.hardware_calls == ["query_status"]


def test_status_requires_supported_capability() -> None:
    """TC-ST-08: unknown status support is rejected before contacting the printer."""
    driver = FakeDriver()
    with pytest.raises(UnsupportedCapabilityError) as info:
        make_printer(driver, model="FX-200").status()
    assert info.value.support is Support.UNKNOWN
    assert driver.hardware_calls == []


def test_status_with_wrong_return_type_is_a_contract_error() -> None:
    with pytest.raises(DriverContractError):
        make_printer(FakeDriver(status_result="ok")).status()


# ---------------------------------------------------------------------------
# Threads
# ---------------------------------------------------------------------------


def test_printers_for_different_configurations_can_be_used_concurrently() -> None:
    """TC-CN-10 (contract level): printers hold no shared mutable state."""
    registry = make_registry()
    results: list[PrintOutcome] = []
    lock = threading.Lock()

    def worker(media: str, image: FakeImage) -> None:
        printer = Printer(
            driver="fake", model="FX-100", media=media, connection=CONNECTION, registry=registry
        )
        outcome = printer.print_image(image).outcome
        with lock:
            results.append(outcome)

    threads = [
        threading.Thread(target=worker, args=("62", IMAGE)),
        threading.Thread(target=worker, args=("62x29", FakeImage(696, 271))),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [PrintOutcome.SENT, PrintOutcome.SENT]
