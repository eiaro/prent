"""Core status types and effective status capabilities through the facade (issue #43).

Contract-level tests with fictional drivers; the Brother driver's own status behaviour is tested
in tests/unit/test_brother_ql_raster_status.py and tests/integration/test_brother_ql_status.py.
Requirements: TC-ST-03, TC-ST-08, TC-ST-10.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import fake_drivers
import pytest
from fake_drivers import FakeDriver

from prent import (
    ConfigurationError,
    DriverContractError,
    DriverRegistry,
    MediaForm,
    Printer,
    PrinterCondition,
    PrinterState,
    PrinterStatus,
    ReportedMedia,
    StatusCapabilities,
    SubmissionState,
    Support,
)
from prent.core.status import PrinterStatus as CorePrinterStatus

S, U, X = Support.SUPPORTED, Support.UNSUPPORTED, Support.UNKNOWN
COVER = PrinterCondition("cover_open", "The cover is open.")
COOLING = PrinterCondition("cooling", "The print head is cooling.")


def make_printer(driver: FakeDriver, *, model: str = "FX-100") -> Printer:
    registry = DriverRegistry()
    registry.register(driver)
    return Printer(
        driver="fake", model=model, media="62", connection="fake://printer", registry=registry
    )


@dataclass
class StatingDriver(FakeDriver):
    """A fake driver with the optional ``status_capabilities`` member."""

    stated: object = field(default_factory=StatusCapabilities)
    requests: list[tuple[str, str]] = field(default_factory=list)

    def status_capabilities(self, target: object, connection: str) -> object:
        self.requests.append((getattr(target, "driver", ""), connection))
        return self.stated


# -- PrinterStatus ---------------------------------------------------------------------------


def test_printer_status_keeps_its_earlier_construction() -> None:
    """Public API compatibility: errors stay the only positional field, with the old default."""
    assert PrinterStatus() == PrinterStatus(())
    status = PrinterStatus((COVER,))
    assert status.errors == (COVER,)
    assert status.has_errors
    assert status.state is PrinterState.UNKNOWN
    assert status.media is None
    assert status.notices == ()
    assert status.raw == b""
    assert CorePrinterStatus is PrinterStatus


def test_printer_status_carries_state_media_notices_and_raw_data() -> None:
    media = ReportedMedia(form=MediaForm.DIE_CUT, width_mm=62, length_mm=29)
    status = PrinterStatus(
        (), state=PrinterState.IDLE, media=media, notices=(COOLING,), raw=b"\x80\x20"
    )
    assert not status.has_errors
    assert (status.state, status.media, status.notices, status.raw) == (
        PrinterState.IDLE,
        media,
        (COOLING,),
        b"\x80\x20",
    )


def test_new_printer_status_fields_are_keyword_only() -> None:
    with pytest.raises(TypeError):
        PrinterStatus((), PrinterState.IDLE)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"errors": [COVER]},
        {"errors": ("cover_open",)},
        {"notices": (COOLING, "x")},
        {"state": "idle"},
        {"media": (62, 0)},
        {"raw": bytearray(b"\x80")},
        {"raw": "80"},
    ],
)
def test_printer_status_validation(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        PrinterStatus(**kwargs)  # type: ignore[arg-type]


def test_reported_media_allows_an_unrecognised_kind_and_zero_sizes() -> None:
    media = ReportedMedia(form=None, width_mm=62, length_mm=0)
    assert media.form is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"form": "continuous", "width_mm": 62, "length_mm": 0},
        {"form": None, "width_mm": -1, "length_mm": 0},
        {"form": None, "width_mm": 62, "length_mm": 1.5},
        {"form": None, "width_mm": True, "length_mm": 0},
    ],
)
def test_reported_media_validation(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        ReportedMedia(**kwargs)  # type: ignore[arg-type]


# -- StatusCapabilities ----------------------------------------------------------------------


def test_status_capabilities_default_to_unknown() -> None:
    """Unknown support is never presented as supported (AGENTS.md §9)."""
    capabilities = StatusCapabilities()
    assert (capabilities.query, capabilities.job_errors, capabilities.completion) == (X, X, X)
    assert capabilities.description == ""


@pytest.mark.parametrize(
    "kwargs",
    [{"query": "supported"}, {"job_errors": True}, {"completion": None}, {"description": 3}],
)
def test_status_capabilities_validation(kwargs: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        StatusCapabilities(**kwargs)  # type: ignore[arg-type]


# -- Printer.status_capabilities -------------------------------------------------------------


def test_effective_status_capabilities_come_from_the_driver() -> None:
    """TC-ST-08: the driver states them for the target and the connection, without I/O."""
    stated = StatusCapabilities(query=S, job_errors=S, completion=X, description="usb")
    driver = StatingDriver(stated=stated)
    assert make_printer(driver).status_capabilities() is stated
    assert driver.requests == [("fake", "fake://printer")]
    assert driver.hardware_calls == []


@pytest.mark.parametrize(("model", "expected"), [("FX-100", X), ("FX-200", X)])
def test_a_driver_without_the_member_states_nothing(model: str, expected: Support) -> None:
    """Driver contract version 1 is unchanged: the member is optional."""
    driver = FakeDriver()
    capabilities = make_printer(driver, model=model).status_capabilities()
    assert (capabilities.query, capabilities.job_errors, capabilities.completion) == (
        expected,
        expected,
        expected,
    )
    assert "does not state" in capabilities.description
    assert driver.hardware_calls == []


def test_a_model_without_status_reporting_is_unsupported_without_the_member(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = replace(
        fake_drivers.FX_100,
        capabilities=replace(fake_drivers.FX_100.capabilities, status_reporting=U),
    )
    monkeypatch.setattr(fake_drivers, "FX_100", model)
    capabilities = make_printer(FakeDriver()).status_capabilities()
    assert (capabilities.query, capabilities.job_errors, capabilities.completion) == (U, U, U)


def test_wrong_type_from_the_driver_is_a_contract_error() -> None:
    with pytest.raises(DriverContractError) as info:
        make_printer(StatingDriver(stated={"query": "supported"})).status_capabilities()
    assert info.value.submission is SubmissionState.NOT_STARTED


@pytest.mark.parametrize(
    "stated",
    [
        StatusCapabilities(query=S),
        StatusCapabilities(job_errors=S),
        StatusCapabilities(completion=S),
    ],
)
def test_support_beyond_the_model_is_a_contract_error(stated: StatusCapabilities) -> None:
    """FX-200's status_reporting is unknown: no effective status support can be claimed."""
    with pytest.raises(DriverContractError):
        make_printer(StatingDriver(stated=stated), model="FX-200").status_capabilities()


def test_unknown_or_unsupported_for_such_a_model_is_accepted() -> None:
    stated = StatusCapabilities(query=U, job_errors=X, completion=U)
    assert make_printer(StatingDriver(stated=stated), model="FX-200").status_capabilities() is (
        stated
    )
