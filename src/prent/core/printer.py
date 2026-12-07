"""The ``Printer`` facade and driver, model and media enumeration.

The facade validates configuration and selects a driver without touching hardware. Only
:meth:`Printer.print`, :meth:`Printer.print_image`, :meth:`Printer.test_connection` and
:meth:`Printer.status` communicate with a printer, each through a connection the driver opens
for that call alone. :meth:`Printer.status_capabilities` states, without contacting the
printer, what status the configured connection can carry.

Execution follows architecture decision 20:

- Known failures before transmission raise :class:`~prent.core.exceptions.PrentError`
  subclasses with ``submission`` ``NOT_STARTED``.
- Once transmission may have begun, operational failures are returned as a
  :class:`~prent.core.jobs.PrintResult` (``FAILED`` or ``UNKNOWN``).
- Driver programming errors propagate as exceptions. They are never turned into results.
- A job is handed to the driver once. Prent never retransmits.
"""

from __future__ import annotations

from prent.core.capabilities import ModelCapabilities, ModelProfile, require_supported
from prent.core.config import PrinterConfig
from prent.core.driver import Driver, PreparedJob, PrintTarget
from prent.core.exceptions import (
    ConfigurationError,
    DriverContractError,
    IncompatibleMediaError,
    InvalidPrintOptionsError,
    InvalidPrintResultError,
    PreparedJobError,
    PrinterError,
    ProtocolError,
    TransportError,
)
from prent.core.geometry import PrintableArea
from prent.core.jobs import PrintOptions, PrintResult
from prent.core.media import Media
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.registry import DriverRegistry, default_registry
from prent.core.status import PrinterStatus, StatusCapabilities
from prent.core.support import Support

__all__ = ["Printer", "list_drivers", "list_media", "list_models"]

_NOT_STARTED = SubmissionState.NOT_STARTED


def _registry(registry: DriverRegistry | None) -> DriverRegistry:
    if registry is None:
        return default_registry()
    if not isinstance(registry, DriverRegistry):
        raise ConfigurationError(f"registry must be a DriverRegistry, got {registry!r}")
    return registry


def list_drivers(*, registry: DriverRegistry | None = None) -> tuple[str, ...]:
    """Identifiers of the available drivers, sorted. Imports no plugin."""
    return _registry(registry).identifiers()


def list_models(driver: str, *, registry: DriverRegistry | None = None) -> tuple[ModelProfile, ...]:
    """The models *driver* supports, in the driver's documented order (TC-ID-06).

    Raises:
        DriverNotFoundError, DriverLoadError, DuplicateDriverError: if the driver is not
            available.
        DriverContractError: if the driver lists something other than unique model profiles.
    """
    selected = _registry(registry).get(driver)
    models = tuple(selected.models())
    _require_unique(selected, models, ModelProfile, "models()")
    return models


def list_media(
    driver: str, model: str | None = None, *, registry: DriverRegistry | None = None
) -> tuple[Media, ...]:
    """The media *driver* knows, in the driver's documented order (TC-ID-06).

    With *model*, only the media that :meth:`Driver.resolve` accepts for that model, in the same
    order. Media that are known but incompatible with the model are left out; any other
    rejection is raised.

    Raises:
        DriverNotFoundError, DriverLoadError, DuplicateDriverError: if the driver is not
            available.
        UnknownModelError, UnsupportedModelError: if *model* cannot be used with the driver.
        DriverContractError: if the driver lists something other than unique media.
    """
    selected = _registry(registry).get(driver)
    media = tuple(selected.media())
    _require_unique(selected, media, Media, "media()")
    if model is None:
        return media
    usable: list[Media] = []
    for item in media:
        try:
            selected.resolve(model, item.identifier)
        except IncompatibleMediaError:
            continue
        usable.append(item)
    return tuple(usable)


def _require_unique(
    driver: Driver, items: tuple[object, ...], kind: type[ModelProfile] | type[Media], member: str
) -> None:
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, kind):
            raise DriverContractError(
                f"driver {driver.identifier!r} {member} returned {item!r}, not a {kind.__name__}",
                submission=_NOT_STARTED,
            )
        if item.identifier in seen:
            raise DriverContractError(
                f"driver {driver.identifier!r} {member} lists {item.identifier!r} more than once",
                submission=_NOT_STARTED,
            )
        seen.add(item.identifier)


class Printer:
    """One configured printer: a driver, a model, a media and a connection identifier.

    Constructing a printer selects the driver (importing its plugin if needed) and validates
    the model and media with it, but never connects to the printer. Invalid configuration is
    rejected here, before any job is prepared.

    A printer holds no connection and no mutable state, so it can be shared between threads.
    Each hardware operation opens and closes its own connection through the driver.

    Raises:
        ConfigurationError: if a configuration value has an invalid form.
        DriverNotFoundError: if no driver provides the identifier.
        DriverLoadError: if the driver's plugin is installed but cannot be loaded.
        IncompatibleDriverError: if the driver does not implement this driver contract.
        DuplicateDriverError: if several plugins provide the identifier.
        UnknownModelError, UnsupportedModelError: if the driver cannot use the model.
        UnknownMediaError, IncompatibleMediaError: if the media cannot be used on the model.
        DriverContractError: if the driver resolves a different model or media.
    """

    __slots__ = ("_config", "_driver", "_target")

    def __init__(
        self,
        *,
        driver: str,
        model: str,
        media: str,
        connection: str,
        registry: DriverRegistry | None = None,
    ) -> None:
        config = PrinterConfig(driver=driver, model=model, media=media, connection=connection)
        selected = _registry(registry).get(config.driver)
        target: object = selected.resolve(config.model, config.media)
        if (
            not isinstance(target, PrintTarget)
            or target.driver != config.driver
            or target.model.identifier != config.model
            or target.media.identifier != config.media
        ):
            raise DriverContractError(
                f"driver {config.driver!r} resolved model {config.model!r} and media "
                f"{config.media!r} to {target!r}",
                submission=_NOT_STARTED,
            )
        self._config = config
        self._driver = selected
        self._target = target

    @classmethod
    def from_config(
        cls, config: PrinterConfig, *, registry: DriverRegistry | None = None
    ) -> Printer:
        """Create a printer from a :class:`PrinterConfig`. Raises as the constructor does."""
        if not isinstance(config, PrinterConfig):
            raise ConfigurationError(f"config must be a PrinterConfig, got {config!r}")
        return cls(
            driver=config.driver,
            model=config.model,
            media=config.media,
            connection=config.connection,
            registry=registry,
        )

    def __repr__(self) -> str:
        config = self._config
        return f"Printer(driver={config.driver!r}, model={config.model!r}, media={config.media!r})"

    # -- Configuration and geometry (no hardware access) ------------------------------------

    @property
    def config(self) -> PrinterConfig:
        """The validated configuration, with every identifier as given."""
        return self._config

    @property
    def target(self) -> PrintTarget:
        """The driver, model, media and printable area this printer prints to."""
        return self._target

    @property
    def model(self) -> ModelProfile:
        """The model profile, as the driver defines it."""
        return self._target.model

    @property
    def media(self) -> Media:
        """The media, as the driver defines it."""
        return self._target.media

    @property
    def capabilities(self) -> ModelCapabilities:
        """The model's capabilities, including its resolution."""
        return self._target.model.capabilities

    @property
    def printable_area(self) -> PrintableArea:
        """The printable raster area of this model and media, in dots (TC-MD-01)."""
        return self._target.printable_area

    # -- Preparation (no hardware access) ---------------------------------------------------

    def prepare(self, image: object, options: PrintOptions | None = None) -> PreparedJob:
        """Prepare and encode *image* for this printer without printing it.

        The returned job holds the exact image that will be printed, for previews (TC-IM-08),
        and can be printed with :meth:`print` without being transformed again (TC-IM-10).

        Args:
            image: the image to print, in a form the driver accepts. Not a prepared job.
            options: print options; :class:`PrintOptions` defaults if omitted.

        Raises:
            PreparedJobError: if *image* is already a prepared job.
            InvalidPrintOptionsError: if *options* is not a :class:`PrintOptions`, or the
                driver rejects it.
            UnsupportedCapabilityError: if the options need a capability the model lacks.
            ImageValidationError: if the image cannot be printed as supplied.
            DriverContractError: if the driver returns a job for different settings, or returns
                the caller's image object as the preview.
        """
        if isinstance(image, PreparedJob):
            raise PreparedJobError(
                "the image is already a prepared job; print it with Printer.print() instead of "
                "preparing it again"
            )
        if options is None:
            options = PrintOptions()
        elif not isinstance(options, PrintOptions):
            raise InvalidPrintOptionsError(
                f"options must be PrintOptions, got {type(options).__name__}"
            )
        job: object = self._driver.prepare(self._target, image, options)
        if not isinstance(job, PreparedJob) or job.target != self._target or job.options != options:
            raise DriverContractError(
                f"driver {self._config.driver!r} prepare() did not return a prepared job for "
                "this printer and these options",
                submission=_NOT_STARTED,
            )
        if job.image is image:
            # The preview must not share the caller's object: changing the original afterwards
            # would make the preview differ from the encoded payload.
            raise DriverContractError(
                f"driver {self._config.driver!r} prepare() returned the caller's image object as "
                "the preview; it must return a new object",
                submission=_NOT_STARTED,
            )
        return job

    # -- Hardware access --------------------------------------------------------------------

    def print(self, job: PreparedJob) -> PrintResult:
        """Submit a prepared job once and report its outcome.

        The job's own options apply; its image is not transformed again.

        Returns:
            The outcome once transmission may have begun. Operational failures from then on are
            returned, not raised: ``FAILED`` for a known failure such as a printer error, and
            ``UNKNOWN`` when the outcome cannot be determined. Check ``result.may_have_printed``
            before printing again: Prent never retries.

        Raises:
            PreparedJobError: if *job* is not a prepared job, or was prepared for a different
                driver, model, media, resolution or printable area.
            TransportError: with ``submission=NOT_STARTED`` if the printer could not be reached
                and nothing was sent.
            PrentError: other known failures before anything was sent (``NOT_STARTED``).
            DriverContractError: if the driver misbehaved. ``submission`` is at least
                ``INTERRUPTED``: the job may have printed.
            Exception: any other exception from the driver (for example ``TypeError``)
                propagates unchanged. It is a programming error and does **not** establish
                that nothing was printed: treat the outcome as unknown and do not retry
                automatically.
        """
        self._require_compatible(job)
        try:
            result = self._driver.submit(job, self._config.connection)
        except InvalidPrintResultError as exc:
            # A programming error in the driver while it was submitting. Its own submission
            # state (NOT_STARTED) cannot be trusted here: the job may have been sent.
            raise DriverContractError(
                f"driver {self._config.driver!r} built an invalid print result during submission",
                submission=SubmissionState.INTERRUPTED,
            ) from exc
        except (TransportError, ProtocolError, PrinterError) as exc:
            if not exc.submission.may_have_reached_printer:
                raise
            return _result_from_error(exc)
        return self._check_result(result)

    def print_image(self, image: object, options: PrintOptions | None = None) -> PrintResult:
        """Prepare *image* and print it: :meth:`prepare` followed by :meth:`print`."""
        return self.print(self.prepare(image, options))

    def test_connection(self) -> None:
        """Check that the printer can be reached, without printing (TC-CN-11).

        Raises:
            TransportError: if the printer cannot be reached.
            UnsupportedCapabilityError: if the connection cannot be tested.
        """
        self._driver.test_connection(self._target, self._config.connection)

    def status(self) -> PrinterStatus:
        """Read the printer's status, without printing (TC-ST-10).

        Raises:
            UnsupportedCapabilityError: if the model's ``status_reporting`` is not supported,
                or status cannot be read over this connection (TC-ST-08).
            TransportError, ProtocolError: if communication fails.
            DriverContractError: if the driver returns something other than a status.
        """
        require_supported(self.capabilities.status_reporting, capability="status reporting")
        status = self._driver.query_status(self._target, self._config.connection)
        if not isinstance(status, PrinterStatus):
            raise DriverContractError(
                f"driver {self._config.driver!r} query_status() returned {status!r}",
                submission=_NOT_STARTED,
            )
        return status

    def status_capabilities(self) -> StatusCapabilities:
        """The effective status support of this model, driver and connection (TC-ST-08).

        Unlike :attr:`capabilities` ``.status_reporting``, which describes the printer model,
        this says what Prent can do over this printer's connection: read a status
        (:meth:`status`), detect printer errors during a job (``FAILED``), and confirm
        completion (``PRINTED``). Does not contact the printer.

        A driver states its effective support through an optional ``status_capabilities(target,
        connection)`` member (driver contract version 1 is unchanged). For a driver without it,
        every value is ``UNKNOWN``, or ``UNSUPPORTED`` where the model does not support status
        reporting.

        Raises:
            ConfigurationError: if the driver rejects the connection identifier.
            DriverContractError: if the driver returns something other than
                :class:`StatusCapabilities`, or claims support the model does not have.
        """
        model_support = self.capabilities.status_reporting
        method = getattr(self._driver, "status_capabilities", None)
        if method is None:
            fallback = (
                Support.UNSUPPORTED if model_support is Support.UNSUPPORTED else (Support.UNKNOWN)
            )
            return StatusCapabilities(
                query=fallback,
                job_errors=fallback,
                completion=fallback,
                description=f"driver {self._config.driver!r} does not state its effective "
                "status support",
            )
        effective: object = method(self._target, self._config.connection)
        if not isinstance(effective, StatusCapabilities):
            raise DriverContractError(
                f"driver {self._config.driver!r} status_capabilities() returned {effective!r}",
                submission=_NOT_STARTED,
            )
        if model_support is not Support.SUPPORTED and Support.SUPPORTED in (
            effective.query,
            effective.job_errors,
            effective.completion,
        ):
            raise DriverContractError(
                f"driver {self._config.driver!r} claims status support for model "
                f"{self._config.model!r}, whose status_reporting is {model_support.value!r}",
                submission=_NOT_STARTED,
            )
        return effective

    # -- Internal ---------------------------------------------------------------------------

    def _require_compatible(self, job: object) -> None:
        if not isinstance(job, PreparedJob):
            raise PreparedJobError(
                f"print() takes a PreparedJob from Printer.prepare(), got {type(job).__name__}; "
                "use print_image() to prepare and print an image"
            )
        prepared, current = job.target, self._target
        if prepared == current:
            return
        differences = [
            name
            for name, a, b in (
                ("driver", prepared.driver, current.driver),
                ("model", prepared.model.identifier, current.model.identifier),
                ("model capabilities", prepared.model.capabilities, current.model.capabilities),
                ("media", prepared.media, current.media),
                ("printable area", prepared.printable_area, current.printable_area),
            )
            if a != b
        ]
        raise PreparedJobError(
            "the job was prepared for a different printer configuration "
            f"(differs in: {', '.join(differences)}); prepare it again for this printer"
        )

    def _check_result(self, result: object) -> PrintResult:
        driver = self._config.driver
        if not isinstance(result, PrintResult):
            raise DriverContractError(
                f"driver {driver!r} submit() returned {result!r}, not a PrintResult",
                submission=SubmissionState.INTERRUPTED,
            )
        if result.submission is _NOT_STARTED and result.error is not None:
            # Nothing was sent: a known failure before submission is raised (decision 20).
            raise result.error
        if (
            result.outcome is PrintOutcome.PRINTED
            and self.capabilities.status_reporting is not Support.SUPPORTED
        ):
            raise DriverContractError(
                f"driver {driver!r} reported 'printed' for model {self._config.model!r}, which "
                "does not support status reporting and so cannot give completion evidence",
                submission=result.submission,
            )
        return result


def _result_from_error(error: TransportError | ProtocolError | PrinterError) -> PrintResult:
    """Turn an operational failure after transmission may have begun into a result.

    A printer-reported error is a known failure (``FAILED``); partial output is possible. A
    transport or protocol failure leaves the physical outcome undetermined (``UNKNOWN``).
    """
    outcome = PrintOutcome.FAILED if isinstance(error, PrinterError) else PrintOutcome.UNKNOWN
    return PrintResult(outcome, error.submission, error)
