"""Driver registry: explicit registration and ``prent.drivers`` entry-point discovery.

Drivers come from two sources:

- **Explicit registration** of a driver object with :meth:`DriverRegistry.register`, for tests
  and embedded applications.
- **Entry points** in the ``prent.drivers`` group of installed distributions. The entry-point
  name is the driver identifier; its object reference names a zero-argument callable (normally
  the driver class) that returns the driver. Plugins are imported only when their identifier is
  first requested.

Nothing else is searched: no filesystem scanning, no remote discovery, no installation.
Installed plugins are trusted local code, imported in this process.
"""

from __future__ import annotations

import inspect
import logging
import threading
from collections.abc import Iterable
from importlib import metadata
from typing import Any, Protocol, cast

from prent.core._validation import require_driver_identifier
from prent.core.driver import DRIVER_CONTRACT_VERSION, Driver
from prent.core.exceptions import (
    ConfigurationError,
    DriverLoadError,
    DriverNotFoundError,
    DuplicateDriverError,
    IncompatibleDriverError,
)

__all__ = [
    "ENTRY_POINT_GROUP",
    "DriverRegistry",
    "EntryPointLike",
    "default_registry",
    "installed_entry_points",
]

ENTRY_POINT_GROUP = "prent.drivers"
"""The entry-point group in which driver plugins register themselves."""

_logger = logging.getLogger(__name__)

_MISSING = object()

_DRIVER_MEMBERS = (
    "identifier",
    "contract_version",
    "models",
    "media",
    "resolve",
    "prepare",
    "submit",
    "test_connection",
    "query_status",
)


class EntryPointLike(Protocol):
    """The part of :class:`importlib.metadata.EntryPoint` that the registry uses."""

    @property
    def name(self) -> str: ...

    @property
    def value(self) -> str: ...

    def load(self) -> Any: ...


def installed_entry_points() -> tuple[EntryPointLike, ...]:
    """Return the ``prent.drivers`` entry points of the installed distributions.

    Reads distribution metadata only; no plugin is imported.
    """
    return tuple(metadata.entry_points(group=ENTRY_POINT_GROUP))


def _describe(entry_point: EntryPointLike) -> str:
    return f"entry point {entry_point.name} = {entry_point.value}"


def _check_driver(candidate: object, *, identifier: str | None, source: str) -> Driver:
    """Return *candidate* if it satisfies the driver contract, else raise.

    *identifier*, if given, is the identifier the driver must report.

    Raises:
        IncompatibleDriverError: if a member is missing, the contract version is not
            :data:`DRIVER_CONTRACT_VERSION`, or the identifier is invalid or different.
    """
    label = identifier or "<unregistered>"
    # Look members up statically, so that no plugin property runs during the structural check
    # (on Python 3.11, isinstance() against a runtime-checkable protocol would evaluate them).
    missing = [
        name
        for name in _DRIVER_MEMBERS
        if inspect.getattr_static(candidate, name, _MISSING) is _MISSING
    ]
    if missing:
        raise IncompatibleDriverError(
            label,
            f"{source} does not implement the Prent driver contract; missing: {', '.join(missing)}",
        )
    driver = cast("Driver", candidate)
    try:
        version: object = driver.contract_version
        reported: object = driver.identifier
    except Exception as exc:
        raise IncompatibleDriverError(
            label, f"{source} failed to report its identifier or contract version"
        ) from exc
    if isinstance(version, bool) or version != DRIVER_CONTRACT_VERSION:
        raise IncompatibleDriverError(
            label,
            f"{source} implements driver contract version {version!r}, but this version of "
            f"Prent requires version {DRIVER_CONTRACT_VERSION}",
        )
    try:
        reported_id = require_driver_identifier(reported, error=ConfigurationError)
    except ConfigurationError as exc:
        raise IncompatibleDriverError(label, f"{source} reports an invalid identifier") from exc
    if identifier is not None and reported_id != identifier:
        raise IncompatibleDriverError(
            identifier,
            f"{source} reports identifier {reported_id!r}, not {identifier!r}",
        )
    return driver


class DriverRegistry:
    """Maps driver identifiers to drivers, loading entry-point plugins lazily.

    Enumeration is deterministic: :meth:`identifiers` is sorted. Every identifier must come
    from exactly one source; duplicates are reported, never resolved silently. Successfully
    loaded plugins are cached for the life of the registry; failed loads are not cached, so a
    later lookup reports the failure again.

    The registry is thread-safe. A registry made with no arguments is empty, which suits tests:
    use :meth:`from_installed` or :func:`default_registry` for the installed plugins.

    Args:
        entry_points: entry points to discover drivers from. Entry points with the same name
            and object reference are counted once. Names that are not valid driver identifiers
            are ignored with a logged warning, because no configuration could select them.
    """

    def __init__(self, entry_points: Iterable[EntryPointLike] = ()) -> None:
        self._lock = threading.RLock()
        self._explicit: dict[str, Driver] = {}
        self._loaded: dict[str, Driver] = {}
        self._entry_points: dict[str, tuple[EntryPointLike, ...]] = {}
        grouped: dict[str, dict[str, EntryPointLike]] = {}
        for entry_point in entry_points:
            name = entry_point.name
            try:
                require_driver_identifier(name, error=ConfigurationError)
            except ConfigurationError as exc:
                _logger.warning(
                    "ignoring %s in group %r: %s; no configuration can select it. The plugin "
                    "must rename the entry point to a valid driver identifier",
                    _describe(entry_point),
                    ENTRY_POINT_GROUP,
                    exc,
                )
                continue
            grouped.setdefault(name, {}).setdefault(entry_point.value, entry_point)
        for name, by_value in grouped.items():
            self._entry_points[name] = tuple(by_value[value] for value in sorted(by_value))

    @classmethod
    def from_installed(cls) -> DriverRegistry:
        """Create a registry from the installed ``prent.drivers`` entry points."""
        return cls(installed_entry_points())

    def register(self, driver: Driver) -> None:
        """Register a driver object explicitly.

        Raises:
            IncompatibleDriverError: if *driver* does not satisfy the driver contract.
            DuplicateDriverError: if its identifier is already registered or provided by an
                entry point.
        """
        checked = _check_driver(driver, identifier=None, source="explicitly registered driver")
        identifier = checked.identifier
        with self._lock:
            sources = self._sources(identifier)
            if sources:
                raise DuplicateDriverError(identifier, [*sources, "explicit registration"])
            self._explicit[identifier] = checked

    def identifiers(self) -> tuple[str, ...]:
        """All registered and discovered driver identifiers, sorted.

        Does not import plugins, so an identifier listed here may still fail to load.
        """
        with self._lock:
            return tuple(sorted(self._explicit.keys() | self._entry_points.keys()))

    def get(self, identifier: str) -> Driver:
        """Return the driver with *identifier*, loading its plugin if needed.

        Raises:
            ConfigurationError: if *identifier* is not a valid driver identifier.
            DriverNotFoundError: if no registration or entry point provides it.
            DuplicateDriverError: if several entry points provide it.
            DriverLoadError: if the plugin cannot be imported or its factory fails. The
                original exception is chained.
            IncompatibleDriverError: if the loaded object does not satisfy the contract.
        """
        require_driver_identifier(identifier, error=ConfigurationError)
        with self._lock:
            explicit = self._explicit.get(identifier)
            if explicit is not None:
                return explicit
            entry_points = self._entry_points.get(identifier)
            if entry_points is None:
                raise DriverNotFoundError(identifier, self.identifiers())
            if len(entry_points) > 1:
                raise DuplicateDriverError(identifier, [_describe(ep) for ep in entry_points])
            cached = self._loaded.get(identifier)
            if cached is not None:
                return cached
            driver = self._load(identifier, entry_points[0])
            self._loaded[identifier] = driver
            return driver

    def _sources(self, identifier: str) -> list[str]:
        sources = [_describe(ep) for ep in self._entry_points.get(identifier, ())]
        if identifier in self._explicit:
            sources.append("explicit registration")
        return sources

    @staticmethod
    def _load(identifier: str, entry_point: EntryPointLike) -> Driver:
        source = _describe(entry_point)
        # Plugin code may fail in any way. The failure is reported as a DriverLoadError, so
        # that a broken plugin is distinguishable from a missing one, and chained.
        try:
            factory = entry_point.load()
        except Exception as exc:
            raise DriverLoadError(
                identifier, f"driver {identifier!r} could not be imported from {source}"
            ) from exc
        if not callable(factory):
            raise IncompatibleDriverError(
                identifier,
                f"{source} must refer to a zero-argument callable that returns the driver",
            )
        try:
            candidate = factory()
        except Exception as exc:
            raise DriverLoadError(
                identifier, f"driver {identifier!r} from {source} failed to initialise"
            ) from exc
        return _check_driver(candidate, identifier=identifier, source=source)


_default: DriverRegistry | None = None
_default_lock = threading.Lock()


def default_registry() -> DriverRegistry:
    """The process-wide registry of installed drivers, created on first use.

    Explicit registration in this registry affects the whole process. Tests and embedded
    applications that need isolation should create their own :class:`DriverRegistry`.
    """
    global _default
    with _default_lock:
        if _default is None:
            _default = DriverRegistry.from_installed()
        return _default
