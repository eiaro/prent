"""Driver registry: explicit registration, entry-point discovery, duplicates and plugin failures.

AGENTS.md §7 requirements: stable identifiers, deterministic discovery, explicit registration,
duplicate detection, clear errors for unavailable drivers, contract compatibility, no automatic
installation. Uses fake drivers and fake entry points only; nothing is installed.
"""

import logging
import sys
import textwrap
import threading
from importlib import metadata
from pathlib import Path

import pytest
from fake_drivers import FakeDriver, FakeEntryPoint

import prent
from prent import (
    DRIVER_CONTRACT_VERSION,
    ENTRY_POINT_GROUP,
    ConfigurationError,
    DriverLoadError,
    DriverNotFoundError,
    DriverRegistry,
    DuplicateDriverError,
    IncompatibleDriverError,
)
from prent.core import registry as registry_module


def entry_point(
    name: str, factory: object = FakeDriver, value: str | None = None
) -> FakeEntryPoint:
    def loader() -> object:
        if isinstance(factory, BaseException):
            raise factory
        return factory

    return FakeEntryPoint(name, value or f"plugin_{name}:Driver", loader)


def named(identifier: str) -> object:
    return lambda: FakeDriver(identifier=identifier)


# ---------------------------------------------------------------------------
# Explicit registration
# ---------------------------------------------------------------------------


def test_new_registry_is_empty() -> None:
    assert DriverRegistry().identifiers() == ()


def test_explicit_registration() -> None:
    registry = DriverRegistry()
    driver = FakeDriver()
    registry.register(driver)
    assert registry.identifiers() == ("fake",)
    assert registry.get("fake") is driver


def test_explicit_duplicate_is_rejected() -> None:
    registry = DriverRegistry()
    registry.register(FakeDriver())
    with pytest.raises(DuplicateDriverError) as info:
        registry.register(FakeDriver())
    assert info.value.driver == "fake"
    assert info.value.sources == ("explicit registration", "explicit registration")


def test_explicit_registration_conflicting_with_entry_point_is_rejected() -> None:
    ep = entry_point("fake")
    registry = DriverRegistry([ep])
    with pytest.raises(DuplicateDriverError, match="entry point fake = plugin_fake:Driver"):
        registry.register(FakeDriver())
    assert ep.loads == [], "detecting the duplicate must not import the plugin"


@pytest.mark.parametrize(
    ("driver", "message"),
    [
        (object(), "missing: identifier, contract_version"),
        (FakeDriver(contract_version=2), "contract version 2"),
        (FakeDriver(contract_version=True), "contract version True"),
        (FakeDriver(identifier="Fake"), "invalid identifier"),
    ],
)
def test_explicit_registration_checks_contract(driver: object, message: str) -> None:
    registry = DriverRegistry()
    with pytest.raises(IncompatibleDriverError, match=message):
        registry.register(driver)  # type: ignore[arg-type]
    assert registry.identifiers() == ()


def test_driver_whose_properties_fail_is_incompatible() -> None:
    """A plugin property that fails is reported as incompatible, with the cause chained."""
    delegate = FakeDriver()

    class Failing:
        identifier = "failing"
        models, media, resolve = delegate.models, delegate.media, delegate.resolve
        prepare, submit = delegate.prepare, delegate.submit
        test_connection, query_status = delegate.test_connection, delegate.query_status

        @property
        def contract_version(self) -> int:
            raise RuntimeError("boom")

    with pytest.raises(IncompatibleDriverError, match="failed to report") as info:
        DriverRegistry().register(Failing())
    assert isinstance(info.value.__cause__, RuntimeError)


# ---------------------------------------------------------------------------
# Lookup and enumeration
# ---------------------------------------------------------------------------


def test_identifiers_are_sorted_and_merged() -> None:
    """Deterministic enumeration regardless of registration or metadata order."""
    registry = DriverRegistry([entry_point("zpl", named("zpl")), entry_point("alpha")])
    registry.register(FakeDriver(identifier="mid"))
    assert registry.identifiers() == ("alpha", "mid", "zpl")


def test_unknown_driver_is_not_found_with_available_list() -> None:
    registry = DriverRegistry([entry_point("zpl", named("zpl"))])
    registry.register(FakeDriver())
    with pytest.raises(DriverNotFoundError) as info:
        registry.get("brother")
    assert info.value.driver == "brother"
    assert info.value.available == ("fake", "zpl")
    assert "available drivers: fake, zpl" in str(info.value)


def test_not_found_on_empty_registry_says_so() -> None:
    with pytest.raises(DriverNotFoundError, match="no drivers are available"):
        DriverRegistry().get("brother")


def test_not_found_is_distinct_from_load_failure() -> None:
    assert not issubclass(DriverLoadError, DriverNotFoundError)
    assert not issubclass(DriverNotFoundError, DriverLoadError)


@pytest.mark.parametrize("identifier", ["", "Fake", "fake driver", 3])
def test_lookup_validates_identifier(identifier: object) -> None:
    with pytest.raises(ConfigurationError):
        DriverRegistry().get(identifier)  # type: ignore[arg-type]


def test_identifiers_are_case_sensitive() -> None:
    registry = DriverRegistry()
    registry.register(FakeDriver())
    with pytest.raises(ConfigurationError):
        registry.get("FAKE")


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def test_entry_points_are_loaded_lazily_and_once() -> None:
    ep = entry_point("fake")
    registry = DriverRegistry([ep])
    assert registry.identifiers() == ("fake",)
    assert ep.loads == [], "enumeration must not import plugins"
    first = registry.get("fake")
    second = registry.get("fake")
    assert first is second
    assert ep.loads == ["fake"]


def test_only_the_requested_plugin_is_loaded() -> None:
    a, b = entry_point("alpha", named("alpha")), entry_point("beta", named("beta"))
    registry = DriverRegistry([a, b])
    registry.get("alpha")
    assert a.loads == ["alpha"]
    assert b.loads == []


def test_duplicate_entry_points_are_rejected_on_lookup() -> None:
    a = entry_point("fake", value="pkg_a:Driver")
    b = entry_point("fake", value="pkg_b:Driver")
    other = entry_point("other", named("other"))
    registry = DriverRegistry([b, a, other])
    assert registry.identifiers() == ("fake", "other")
    with pytest.raises(DuplicateDriverError) as info:
        registry.get("fake")
    # Sources are listed in a deterministic order, and neither plugin was imported.
    assert info.value.sources == (
        "entry point fake = pkg_a:Driver",
        "entry point fake = pkg_b:Driver",
    )
    assert a.loads == b.loads == []
    # Other drivers are unaffected.
    assert registry.get("other").identifier == "other"


def test_identical_entry_points_count_once() -> None:
    """The same distribution seen twice on the path is not a conflict."""
    registry = DriverRegistry([entry_point("fake"), entry_point("fake")])
    assert registry.get("fake").identifier == "fake"


def test_entry_point_with_invalid_name_is_ignored_with_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="prent.core.registry"):
        registry = DriverRegistry([entry_point("Bad-Name")])
    assert registry.identifiers() == ()
    # The warning is actionable: it names the entry point, the rule and the fix.
    assert "entry point Bad-Name = plugin_Bad-Name:Driver" in caplog.text
    assert "'prent.drivers'" in caplog.text
    assert "must start with a lowercase letter" in caplog.text
    assert "rename the entry point" in caplog.text


def test_import_failure_is_a_load_error_with_cause() -> None:
    """A broken plugin is distinguishable from a missing one, and the cause is chained."""
    failure = ModuleNotFoundError("No module named 'plugin_fake'")
    registry = DriverRegistry([entry_point("fake", failure)])
    with pytest.raises(DriverLoadError, match="could not be imported") as info:
        registry.get("fake")
    assert not isinstance(info.value, IncompatibleDriverError)
    assert info.value.driver == "fake"
    assert info.value.__cause__ is failure


def test_factory_failure_is_a_load_error_with_cause() -> None:
    failure = OSError("missing data file")

    def factory() -> object:
        raise failure

    with pytest.raises(DriverLoadError, match="failed to initialise") as info:
        DriverRegistry([entry_point("fake", factory)]).get("fake")
    assert info.value.__cause__ is failure


def test_failed_load_is_not_cached() -> None:
    attempts: list[int] = []

    def loader() -> object:
        attempts.append(1)
        if len(attempts) == 1:
            raise ImportError("transient")
        return FakeDriver

    registry = DriverRegistry([FakeEntryPoint("fake", "plugin_fake:Driver", loader)])
    with pytest.raises(DriverLoadError):
        registry.get("fake")
    assert registry.get("fake").identifier == "fake"


def test_programming_errors_in_the_registry_caller_are_not_wrapped() -> None:
    """KeyboardInterrupt and similar BaseExceptions are never wrapped as load errors."""
    registry = DriverRegistry([entry_point("fake", KeyboardInterrupt())])
    with pytest.raises(KeyboardInterrupt):
        registry.get("fake")


@pytest.mark.parametrize(
    ("factory", "message"),
    [
        (FakeDriver(), "zero-argument callable"),
        (lambda: object(), "does not implement"),
        (lambda: FakeDriver(contract_version=DRIVER_CONTRACT_VERSION + 1), "contract version"),
        (named("other"), "reports identifier 'other', not 'fake'"),
    ],
)
def test_incompatible_plugins(factory: object, message: str) -> None:
    with pytest.raises(IncompatibleDriverError, match=message) as info:
        DriverRegistry([entry_point("fake", factory)]).get("fake")
    assert isinstance(info.value, DriverLoadError)
    assert info.value.driver == "fake"


def test_concurrent_lookups_load_once() -> None:
    """TC-CN-10: the registry is safe to use from several threads."""
    ep = entry_point("fake")
    registry = DriverRegistry([ep])
    barrier = threading.Barrier(8)
    found: list[object] = []

    def worker() -> None:
        barrier.wait()
        found.append(registry.get("fake"))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert ep.loads == ["fake"]
    assert len({id(driver) for driver in found}) == 1


# ---------------------------------------------------------------------------
# Installed metadata
# ---------------------------------------------------------------------------


def test_entry_point_group_name() -> None:
    assert ENTRY_POINT_GROUP == "prent.drivers"


def test_real_entry_point_object_loads_a_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A standard importlib.metadata.EntryPoint is accepted and imported on demand."""
    module = tmp_path / "prent_test_plugin_module.py"
    module.write_text(
        textwrap.dedent(
            """
            from fake_drivers import FakeDriver

            class PluginDriver(FakeDriver):
                def __init__(self) -> None:
                    super().__init__(identifier="plugin")
            """
        ),
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "prent_test_plugin_module", raising=False)
    ep = metadata.EntryPoint(
        name="plugin", value="prent_test_plugin_module:PluginDriver", group=ENTRY_POINT_GROUP
    )
    registry = DriverRegistry([ep])
    assert "prent_test_plugin_module" not in sys.modules
    assert registry.get("plugin").identifier == "plugin"
    assert "prent_test_plugin_module" in sys.modules


def test_from_installed_reads_the_prent_drivers_group(monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[str] = []
    ep = entry_point("fake")

    def fake_entry_points(*, group: str) -> list[FakeEntryPoint]:
        requested.append(group)
        return [ep]

    monkeypatch.setattr(metadata, "entry_points", fake_entry_points)
    registry = DriverRegistry.from_installed()
    assert requested == ["prent.drivers"]
    assert registry.identifiers() == ("fake",)
    assert ep.loads == []


def test_default_registry_is_created_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry_module, "_default", None)
    monkeypatch.setattr(metadata, "entry_points", lambda *, group: [])
    first = prent.default_registry()
    assert prent.default_registry() is first
    assert first.identifiers() == ()


def test_prent_ships_exactly_the_brother_ql_raster_driver() -> None:
    """Issue #41: Prent's own entry points are exactly the built-in Brother QL raster driver."""
    own = [
        (ep.name, ep.value)
        for ep in metadata.entry_points(group=ENTRY_POINT_GROUP)
        if ep.module == "prent" or ep.module.startswith("prent.")
    ]
    assert own == [
        ("brother_ql_raster", "prent.drivers.brother_ql_raster:BrotherQLRasterDriver"),
    ]
    assert prent.DriverRegistry.from_installed().identifiers() == ("brother_ql_raster",)
