"""Driver contract types: print target, job geometry, prepared job, status, protocol.

Requirements: TC-MD-01 (printable geometry per model and media), TC-MD-04 (length limits),
TC-IM-08 and TC-IM-10 (prepared job carries the exact output), TC-ST-10 (status type).
These tests cover the core contract only, not a real driver.
"""

from fractions import Fraction

import pytest
from fake_drivers import FX_100, FX_200, MEDIA, FakeDriver, FakeImage

from prent import (
    DRIVER_CONTRACT_VERSION,
    ConfigurationError,
    Driver,
    ImageValidationError,
    JobGeometry,
    Media,
    MediaForm,
    PreparedJob,
    PrintableArea,
    PrinterCondition,
    PrinterStatus,
    PrintOptions,
    PrintTarget,
    Threshold,
)

CONTINUOUS = MEDIA[0]
DIE_CUT = MEDIA[1]


def target(**changes: object) -> PrintTarget:
    values: dict[str, object] = {
        "driver": "fake",
        "model": FX_100,
        "media": CONTINUOUS,
        "printable_area": PrintableArea(696),
    }
    values.update(changes)
    return PrintTarget(**values)  # type: ignore[arg-type]


def job(geometry: JobGeometry, the_target: PrintTarget | None = None) -> PreparedJob:
    return PreparedJob(
        target=the_target or target(),
        options=PrintOptions(),
        geometry=geometry,
        image=FakeImage(geometry.width_dots, geometry.length_dots),
        payload=b"",
    )


# ---------------------------------------------------------------------------
# PrintTarget
# ---------------------------------------------------------------------------


def test_print_target_holds_geometry() -> None:
    """TC-MD-01: printable geometry is per model and media."""
    t = target()
    assert t.printable_area.width_dots == 696
    assert t.model.capabilities.resolution.horizontal_dpi == 300


def test_print_targets_compare_by_value() -> None:
    assert target() == target()
    assert hash(target()) == hash(target())
    assert target() != target(model=FX_200)
    assert target() != target(driver="other")
    assert target() != target(printable_area=PrintableArea(695))


@pytest.mark.parametrize(
    "changes",
    [
        {"driver": "Fake"},
        {"driver": ""},
        {"model": "FX-100"},
        {"media": "62"},
        {"printable_area": 696},
    ],
)
def test_print_target_rejects_wrong_types(changes: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        target(**changes)


def test_print_target_width_cannot_exceed_model() -> None:
    with pytest.raises(ConfigurationError, match="exceeds the print width"):
        target(printable_area=PrintableArea(721))
    target(printable_area=PrintableArea(720))


def test_print_target_length_follows_media_form() -> None:
    target(media=DIE_CUT, printable_area=PrintableArea(696, 271))
    with pytest.raises(ConfigurationError, match="needs a printable length"):
        target(media=DIE_CUT, printable_area=PrintableArea(696))
    with pytest.raises(ConfigurationError, match="must not have a printable length"):
        target(printable_area=PrintableArea(696, 271))
    round_media = Media(identifier="24r", form=MediaForm.ROUND, width_mm=24, length_mm=24)
    with pytest.raises(ConfigurationError):
        target(media=round_media, printable_area=PrintableArea(236))


# ---------------------------------------------------------------------------
# JobGeometry and PreparedJob
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("width", "length"), [(0, 1), (1, 0), (True, 1), (1, 1.5)])
def test_job_geometry_requires_positive_integers(width: object, length: object) -> None:
    with pytest.raises(ConfigurationError):
        JobGeometry(width, length)  # type: ignore[arg-type]


def test_prepared_job_preserves_target_options_geometry_and_image() -> None:
    """TC-IM-08: the job carries the exact prepared image and its effective geometry."""
    options = PrintOptions(copies=3, threshold=Threshold.from_luminance(180))
    image = FakeImage(696, 300)
    prepared = PreparedJob(
        target=target(),
        options=options,
        geometry=JobGeometry(696, 300),
        image=image,
        payload=b"x",
    )
    assert prepared.target == target()
    assert prepared.options is options
    assert prepared.geometry == JobGeometry(696, 300)
    assert prepared.image is image
    assert prepared.payload == b"x"


def test_prepared_jobs_compare_by_identity() -> None:
    a = job(JobGeometry(696, 300))
    b = job(JobGeometry(696, 300))
    assert a == a
    assert a != b


def test_prepared_job_is_frozen() -> None:
    prepared = job(JobGeometry(696, 300))
    with pytest.raises(AttributeError):
        prepared.options = PrintOptions()  # type: ignore[misc]


@pytest.mark.parametrize("field", ["target", "options", "geometry", "payload"])
def test_prepared_job_rejects_wrong_types(field: str) -> None:
    values: dict[str, object] = {
        "target": target(),
        "options": PrintOptions(),
        "geometry": JobGeometry(696, 300),
        "image": None,
        "payload": b"",
    }
    values[field] = "wrong"
    with pytest.raises(ConfigurationError):
        PreparedJob(**values)  # type: ignore[arg-type]


def test_prepared_job_width_cannot_exceed_printable_width() -> None:
    job(JobGeometry(696, 300))
    with pytest.raises(ImageValidationError, match="printable width"):
        job(JobGeometry(697, 300))


def test_prepared_job_continuous_length_within_model_limits() -> None:
    """TC-MD-04: prepared continuous jobs respect the model's minimum and maximum length."""
    job(JobGeometry(696, 150))
    job(JobGeometry(696, 11811))
    with pytest.raises(ImageValidationError, match="length range"):
        job(JobGeometry(696, 149))
    with pytest.raises(ImageValidationError, match="length range"):
        job(JobGeometry(696, 11812))


def test_prepared_job_die_cut_length_within_label() -> None:
    die_cut = target(media=DIE_CUT, printable_area=PrintableArea(696, 271))
    job(JobGeometry(696, 271), die_cut)
    # Shorter than the model's continuous minimum is fine on a fixed-length label.
    job(JobGeometry(696, 100), die_cut)
    with pytest.raises(ImageValidationError, match="label's printable length"):
        job(JobGeometry(696, 272), die_cut)


# ---------------------------------------------------------------------------
# PrinterStatus
# ---------------------------------------------------------------------------


def test_printer_status() -> None:
    """TC-ST-10: a status query result with stable condition codes."""
    assert not PrinterStatus().has_errors
    condition = PrinterCondition("no_media", "No media loaded")
    status = PrinterStatus((condition,))
    assert status.has_errors
    assert status.errors == (condition,)


@pytest.mark.parametrize("errors", [[], ("no_media",), None])
def test_printer_status_rejects_wrong_types(errors: object) -> None:
    with pytest.raises(ConfigurationError):
        PrinterStatus(errors)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Driver protocol
# ---------------------------------------------------------------------------


def test_contract_version_is_one() -> None:
    assert DRIVER_CONTRACT_VERSION == 1


def test_fake_driver_satisfies_protocol() -> None:
    assert isinstance(FakeDriver(), Driver)


def test_incomplete_object_does_not_satisfy_protocol() -> None:
    class Incomplete:
        identifier = "incomplete"
        contract_version = 1

    assert not isinstance(Incomplete(), Driver)


def test_threshold_fraction_survives_preparation() -> None:
    """Prepared jobs keep exact option values (D-Q05)."""
    options = PrintOptions(threshold=Threshold(Fraction(180, 255)))
    prepared = PreparedJob(
        target=target(),
        options=options,
        geometry=JobGeometry(696, 300),
        image=None,
        payload=b"",
    )
    assert prepared.options.threshold.value == Fraction(180, 255)


# ---------------------------------------------------------------------------
# Prepared-job integrity
# ---------------------------------------------------------------------------


class Bytes(bytes):
    """A bytes subclass, which could carry mutable state or override behaviour."""


@pytest.mark.parametrize(
    "payload", [bytearray(b"FAKE"), memoryview(b"FAKE"), Bytes(b"FAKE"), "FAKE", None]
)
def test_payload_must_be_exactly_bytes(payload: object) -> None:
    """The encoded job is immutable: only exact bytes are accepted as payload."""
    with pytest.raises(ConfigurationError, match="payload must be bytes"):
        PreparedJob(
            target=target(),
            options=PrintOptions(),
            geometry=JobGeometry(696, 300),
            image=None,
            payload=payload,  # type: ignore[arg-type]
        )


def test_prepared_job_immutability_is_shallow() -> None:
    """Fields cannot be reassigned and the payload cannot change, but a mutable preview image
    can be changed in place. That changes the preview only, never the encoded payload."""
    prepared = PreparedJob(
        target=target(),
        options=PrintOptions(),
        geometry=JobGeometry(696, 300),
        image=FakeImage(696, 300, bytearray(b"ab")),
        payload=b"FAKEab",
    )
    with pytest.raises(AttributeError):
        prepared.payload = b"other"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        prepared.image = None  # type: ignore[misc]
    assert isinstance(prepared.image, FakeImage)
    prepared.image.pixels[:] = b"zz"
    assert prepared.payload == b"FAKEab"
