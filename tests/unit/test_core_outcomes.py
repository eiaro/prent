"""Print outcomes, submission certainty and the exception hierarchy (TC-ST-01, TC-ST-02,
TC-ST-03, TC-ST-04, TC-ST-05, TC-ST-07, TC-ID-05; MG-04, MG-05, D4-PRT, D4-SENT)."""

import pytest

import prent
from prent import (
    ConfigurationError,
    DriverContractError,
    DriverLoadError,
    DriverNotFoundError,
    DuplicateDriverError,
    ImageValidationError,
    IncompatibleDriverError,
    IncompatibleMediaError,
    InvalidPrintOptionsError,
    InvalidPrintResultError,
    PrentError,
    PreparedJobError,
    PrinterCondition,
    PrinterError,
    PrintOutcome,
    PrintResult,
    ProtocolError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
    UnknownMediaError,
    UnknownModelError,
    UnsupportedCapabilityError,
    UnsupportedMediaError,
    UnsupportedModelError,
)

# ---------------------------------------------------------------------------
# Outcomes and submission state
# ---------------------------------------------------------------------------


def test_outcomes_are_sent_printed_failed_unknown() -> None:
    assert [o.value for o in PrintOutcome] == ["sent", "printed", "failed", "unknown"]


def test_only_not_started_is_certainly_not_received() -> None:
    """MG-04: failures before submission are distinguishable from ambiguous ones."""
    assert not SubmissionState.NOT_STARTED.may_have_reached_printer
    assert SubmissionState.INTERRUPTED.may_have_reached_printer
    assert SubmissionState.COMPLETED.may_have_reached_printer


def test_sent_result() -> None:
    """TC-ST-01, D4-SENT: transmission completed without printer confirmation."""
    result = PrintResult(PrintOutcome.SENT, SubmissionState.COMPLETED)
    assert result.error is None
    assert result.may_have_printed


def test_printed_result() -> None:
    """TC-ST-02: printed is only possible after complete transmission and without error."""
    PrintResult(PrintOutcome.PRINTED, SubmissionState.COMPLETED)
    for submission in (SubmissionState.NOT_STARTED, SubmissionState.INTERRUPTED):
        with pytest.raises(InvalidPrintResultError):
            PrintResult(PrintOutcome.PRINTED, submission)


@pytest.mark.parametrize("outcome", [PrintOutcome.SENT, PrintOutcome.PRINTED])
def test_successful_outcomes_reject_errors(outcome: PrintOutcome) -> None:
    error = TransportTimeoutError("status read timed out", submission=SubmissionState.COMPLETED)
    with pytest.raises(InvalidPrintResultError, match="must not carry an error"):
        PrintResult(outcome, SubmissionState.COMPLETED, error)


def test_sent_requires_completed_transmission() -> None:
    with pytest.raises(InvalidPrintResultError):
        PrintResult(PrintOutcome.SENT, SubmissionState.INTERRUPTED)


def test_unknown_after_interrupted_transmission() -> None:
    """TC-ST-04: a failure after transmission began is unknown, not unreachable."""
    error = TransportConnectionError("connection reset", submission=SubmissionState.INTERRUPTED)
    result = PrintResult(PrintOutcome.UNKNOWN, SubmissionState.INTERRUPTED, error)
    assert result.may_have_printed
    assert result.error is error


def test_unknown_is_impossible_when_nothing_was_sent() -> None:
    """MG-04: if nothing was transmitted, the outcome is known."""
    with pytest.raises(InvalidPrintResultError):
        PrintResult(PrintOutcome.UNKNOWN, SubmissionState.NOT_STARTED)


def test_failed_requires_error() -> None:
    with pytest.raises(InvalidPrintResultError, match="requires an error"):
        PrintResult(PrintOutcome.FAILED, SubmissionState.COMPLETED)


def test_failed_with_printer_error_may_have_partial_output() -> None:
    """TC-ST-03: a printer error carries machine-readable conditions and descriptions."""
    condition = PrinterCondition("no_media", "No media is loaded.")
    error = PrinterError(
        "printer reported an error",
        submission=SubmissionState.COMPLETED,
        conditions=[condition],
    )
    result = PrintResult(PrintOutcome.FAILED, SubmissionState.COMPLETED, error)
    assert result.may_have_printed
    assert error.conditions == (condition,)


def test_failed_before_submission_did_not_print() -> None:
    error = TransportConnectionError("refused", submission=SubmissionState.NOT_STARTED)
    result = PrintResult(PrintOutcome.FAILED, SubmissionState.NOT_STARTED, error)
    assert not result.may_have_printed


def test_error_submission_must_match_result() -> None:
    error = TransportTimeoutError("timed out", submission=SubmissionState.INTERRUPTED)
    with pytest.raises(InvalidPrintResultError, match="does not match"):
        PrintResult(PrintOutcome.FAILED, SubmissionState.COMPLETED, error)


@pytest.mark.parametrize(
    ("outcome", "submission", "error"),
    [
        ("sent", SubmissionState.COMPLETED, None),
        (PrintOutcome.SENT, "completed", None),
        (PrintOutcome.FAILED, SubmissionState.COMPLETED, ValueError("x")),
    ],
)
def test_print_result_rejects_wrong_types(
    outcome: object, submission: object, error: object
) -> None:
    with pytest.raises(InvalidPrintResultError):
        PrintResult(outcome, submission, error)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

ALL_ERRORS = [
    ConfigurationError,
    DriverNotFoundError,
    DriverLoadError,
    IncompatibleDriverError,
    DuplicateDriverError,
    UnsupportedModelError,
    UnknownModelError,
    UnsupportedMediaError,
    UnknownMediaError,
    IncompatibleMediaError,
    UnsupportedCapabilityError,
    InvalidPrintOptionsError,
    ImageValidationError,
    InvalidPrintResultError,
    PreparedJobError,
    DriverContractError,
    TransportError,
    TransportConnectionError,
    TransportTimeoutError,
    TransportContractError,
    ProtocolError,
    PrinterError,
]


def test_invalid_print_result_error_is_also_value_error() -> None:
    """Invalid result construction is a programming error: PrentError and ValueError."""
    assert issubclass(InvalidPrintResultError, PrentError)
    assert issubclass(InvalidPrintResultError, ValueError)
    assert not issubclass(InvalidPrintResultError, ConfigurationError)
    with pytest.raises(ValueError, match="requires an error"):
        PrintResult(PrintOutcome.FAILED, SubmissionState.COMPLETED)


@pytest.mark.parametrize("error_type", ALL_ERRORS)
def test_every_error_derives_from_prent_error(error_type: type[Exception]) -> None:
    """TC-ST-07: a single base class."""
    assert issubclass(error_type, PrentError)


def test_every_public_exception_is_listed() -> None:
    exported = {
        obj
        for name in prent.__all__
        if isinstance(obj := getattr(prent, name), type) and issubclass(obj, BaseException)
    }
    assert exported == {PrentError, *ALL_ERRORS}


def test_transport_connection_error_does_not_shadow_builtin() -> None:
    assert not issubclass(TransportConnectionError, ConnectionError)
    assert "ConnectionError" not in prent.__all__


@pytest.mark.parametrize(
    "error",
    [
        ConfigurationError("bad"),
        DriverNotFoundError("zebra"),
        DriverLoadError("zebra", "broken"),
        IncompatibleDriverError("zebra", "wrong contract"),
        DuplicateDriverError("zebra", ["a", "b"]),
        PreparedJobError("bad"),
        UnknownModelError("QL-9000"),
        UnknownMediaError("63"),
        IncompatibleMediaError("102", "QL-700", Support.UNSUPPORTED),
        UnsupportedCapabilityError("compression", Support.UNKNOWN),
        InvalidPrintOptionsError("bad"),
        ImageValidationError("bad"),
    ],
)
def test_pre_submission_errors_report_not_started(error: PrentError) -> None:
    """TC-ST-05: validation errors are raised before any byte is sent."""
    assert error.submission is SubmissionState.NOT_STARTED


@pytest.mark.parametrize(
    "error_type", [TransportError, TransportContractError, ProtocolError, PrinterError]
)
def test_submission_aware_errors_require_explicit_state(error_type: type[TransportError]) -> None:
    """TC-ST-04: transport, protocol and printer errors state how far submission got."""
    with pytest.raises(TypeError):
        error_type("x")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        error_type("x", submission="completed")  # type: ignore[arg-type]
    error = error_type("x", submission=SubmissionState.INTERRUPTED)
    assert error.submission is SubmissionState.INTERRUPTED


def test_printer_and_transport_errors_are_distinguishable() -> None:
    """TC-ST-04: printer errors are distinguishable from transport errors."""
    assert not issubclass(PrinterError, TransportError)
    assert not issubclass(TransportError, PrinterError)


def test_unknown_identifier_errors_are_distinct() -> None:
    """TC-ID-05: unknown model and unknown media are distinct, catchable errors."""
    model_error = UnknownModelError("QL-9000")
    media_error = UnknownMediaError("63")
    assert model_error.model == "QL-9000"
    assert media_error.media == "63"
    assert not isinstance(model_error, UnsupportedMediaError)
    assert not isinstance(media_error, UnsupportedModelError)
    assert not isinstance(media_error, IncompatibleMediaError)


def test_driver_not_found_carries_identifier() -> None:
    assert DriverNotFoundError("zebra").driver == "zebra"


@pytest.mark.parametrize("support", [Support.SUPPORTED, "unknown"])
def test_support_based_errors_reject_supported_state(support: object) -> None:
    with pytest.raises(ValueError, match="UNSUPPORTED or UNKNOWN"):
        UnsupportedCapabilityError("compression", support)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="UNSUPPORTED or UNKNOWN"):
        IncompatibleMediaError("62", "QL-700", support)  # type: ignore[arg-type]


def _connect() -> None:
    try:
        raise OSError("connection refused")
    except OSError as exc:
        raise TransportConnectionError(
            "could not connect", submission=SubmissionState.NOT_STARTED
        ) from exc


def test_exception_chaining_is_preserved() -> None:
    """TC-ST-07: underlying exceptions are chained."""
    with pytest.raises(TransportConnectionError) as info:
        _connect()
    assert isinstance(info.value.__cause__, OSError)


@pytest.mark.parametrize(
    ("code", "description"),
    [("", "x"), ("no media", "x"), ("no_media", ""), ("no_media", "  "), (1, "x"), ("a", None)],
)
def test_printer_condition_validation(code: object, description: object) -> None:
    with pytest.raises(ConfigurationError):
        PrinterCondition(code, description)  # type: ignore[arg-type]
