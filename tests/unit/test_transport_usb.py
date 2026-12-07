"""The USB transport with a controlled fake PyUSB (issue #17).

Optional-dependency handling, device selection (exact serials, ambiguity, unreadable serials),
interface and endpoint selection from descriptors, kernel-driver detaching and restoring,
claiming, cleanup, partial transfers, timeouts, disconnects, error classification and
submission state (decision 35, D11-CERT), and the one-way ``reading`` refinement
(decision 43). Fake devices, descriptors, a fake backend and a fake clock make every case
deterministic: nothing here enumerates or touches a real USB device, and no privilege is needed.

Requirements: TC-CN-02, TC-CN-05, TC-CN-07, TC-CN-08, TC-CN-09, TC-CN-11, TC-CN-12, TC-ST-08.
"""

from __future__ import annotations

import errno
import importlib
import json
import subprocess
import sys
from array import array
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest

from prent import (
    ConfigurationError,
    PrentError,
    SubmissionState,
    Support,
    TransportConnectionError,
    TransportContractError,
    TransportError,
    TransportTimeoutError,
    UnsupportedCapabilityError,
)
from prent.transports import (
    PollableTransport,
    ReadableTransport,
    Transmission,
    Transport,
    TransportCapabilities,
    TransportFactory,
    TransportTimeouts,
    UsbAddress,
    UsbTransport,
    parse_connection,
    require_readable,
    usb_transport_factory,
)
from prent.transports import usb as usb_module
from prent.transports.usb import MAX_TRANSFER_SIZE

NOT_STARTED = SubmissionState.NOT_STARTED
INTERRUPTED = SubmissionState.INTERRUPTED
COMPLETED = SubmissionState.COMPLETED
ADDRESS = UsbAddress("usb://0x1234:0xabcd")
SERIAL_ADDRESS = UsbAddress("usb://0x1234:0xabcd/SN-001")
OUT, IN = 0x02, 0x81
BULK, INTERRUPT = 0x02, 0x03


# --- Fake PyUSB -------------------------------------------------------------------------------


class FakeUSBError(OSError):
    """Mirrors ``usb.core.USBError(strerror, error_code=None, errno=None)``."""

    def __init__(self, strerror: str, error_code: int | None = None, code: int | None = None):
        OSError.__init__(self, code, strerror)
        self.backend_error_code = error_code


class FakeUSBTimeoutError(FakeUSBError):
    pass


class FakeNoBackendError(ValueError):
    pass


def usb_error(code: int | None, text: str = "failed") -> FakeUSBError:
    return FakeUSBError(text, None, code)


@dataclass
class Clock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class Endpoint:
    bEndpointAddress: int
    bmAttributes: int = BULK


@dataclass
class Setting:
    bInterfaceNumber: int = 0
    bAlternateSetting: int = 0
    bInterfaceClass: int = 7
    bInterfaceSubClass: int = 1
    bInterfaceProtocol: int = 2
    endpoints: list[Endpoint] = field(default_factory=lambda: [Endpoint(OUT), Endpoint(IN)])

    def __iter__(self) -> Iterator[Endpoint]:
        return iter(self.endpoints)


def unidirectional(number: int = 0, alternate: int = 0) -> Setting:
    return Setting(number, alternate, bInterfaceProtocol=1, endpoints=[Endpoint(OUT)])


@dataclass
class Configuration:
    settings: list[Setting]

    def __iter__(self) -> Iterator[Setting]:
        return iter(self.settings)


Step = object  # an int, "all", bytes, an array, a result to return, or an exception


@dataclass(eq=False)
class FakeDevice:
    """A PyUSB ``Device`` double. Every call is recorded in the shared log."""

    log: list[str]
    name: str = "dev"
    iSerialNumber: int = 0
    serial: str | BaseException | None = None
    configuration: Configuration | BaseException = field(
        default_factory=lambda: Configuration([Setting()])
    )
    kernel_driver: bool | BaseException = False
    detach_error: BaseException | None = None
    attach_error: BaseException | None = None
    altsetting_error: BaseException | None = None
    claim_error: BaseException | None = None
    release_error: BaseException | None = None
    dispose_error: BaseException | None = None
    writes: deque[Step] = field(default_factory=deque)
    reads: deque[Step] = field(default_factory=deque)
    clock: Clock | None = None
    advance: dict[str, float] = field(default_factory=dict)
    default_timeout: int = 1000

    def _call(self, entry: str, key: str) -> None:
        self.log.append(entry)
        if self.clock is not None and key in self.advance:
            self.clock.now += self.advance[key]

    def get_active_configuration(self) -> Configuration:
        self._call(f"{self.name} get_active_configuration", "configuration")
        if isinstance(self.configuration, BaseException):
            raise self.configuration
        return self.configuration

    def is_kernel_driver_active(self, interface: int) -> bool:
        self._call(f"{self.name} is_kernel_driver_active {interface}", "kernel")
        if isinstance(self.kernel_driver, BaseException):
            raise self.kernel_driver
        return self.kernel_driver

    def detach_kernel_driver(self, interface: int) -> None:
        self._call(f"{self.name} detach {interface}", "detach")
        if self.detach_error is not None:
            raise self.detach_error

    def attach_kernel_driver(self, interface: int) -> None:
        self._call(f"{self.name} attach {interface}", "attach")
        if self.attach_error is not None:
            raise self.attach_error

    def set_interface_altsetting(self, interface: int, alternate_setting: int) -> None:
        self._call(f"{self.name} set_altsetting {interface} {alternate_setting}", "altsetting")
        if self.altsetting_error is not None:
            raise self.altsetting_error

    def write(self, endpoint: int, data: bytes, timeout: int) -> Any:
        self._call(f"{self.name} write {endpoint:#04x} {len(data)} {timeout}", "write")
        step = self.writes.popleft() if self.writes else len(data)
        if isinstance(step, BaseException):
            raise step
        if step == "all":
            return len(data)
        return step

    def read(self, endpoint: int, size: int, timeout: int) -> Any:
        self._call(f"{self.name} read {endpoint:#04x} {size} {timeout}", "read")
        if not self.reads:
            raise FakeUSBTimeoutError("Operation timed out", -7, errno.ETIMEDOUT)
        step = self.reads.popleft()
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, bytes):
            return array("B", step)
        return step


@dataclass
class FakeUtil:
    log: list[str]

    def get_string(self, device: FakeDevice, index: int) -> str | None:
        device.log.append(f"{device.name} get_string {index} {device.default_timeout}")
        if isinstance(device.serial, BaseException):
            raise device.serial
        return device.serial

    def claim_interface(self, device: FakeDevice, interface: int) -> None:
        device._call(f"{device.name} claim {interface}", "claim")
        if device.claim_error is not None:
            raise device.claim_error

    def release_interface(self, device: FakeDevice, interface: int) -> None:
        device.log.append(f"{device.name} release {interface}")
        if device.release_error is not None:
            raise device.release_error

    def dispose_resources(self, device: FakeDevice) -> None:
        device.log.append(f"{device.name} dispose")
        if device.dispose_error is not None:
            raise device.dispose_error


@dataclass
class FakeCore:
    log: list[str]
    devices: list[FakeDevice] = field(default_factory=list)
    find_error: BaseException | None = None
    USBError: type[BaseException] = FakeUSBError
    USBTimeoutError: type[BaseException] = FakeUSBTimeoutError
    NoBackendError: type[BaseException] = FakeNoBackendError

    def find(self, *, find_all: bool, idVendor: int, idProduct: int) -> Iterator[FakeDevice]:
        self.log.append(f"find {find_all} {idVendor:#06x} {idProduct:#06x}")
        if self.find_error is not None:
            raise self.find_error
        return iter(list(self.devices))


@dataclass
class FakePyUsb:
    log: list[str] = field(default_factory=list)
    clock: Clock = field(default_factory=Clock)
    core: FakeCore = field(init=False)
    util: FakeUtil = field(init=False)
    missing: bool = False

    def __post_init__(self) -> None:
        self.core = FakeCore(self.log)
        self.util = FakeUtil(self.log)

    def device(self, name: str = "dev", **kwargs: Any) -> FakeDevice:
        device = FakeDevice(self.log, name, clock=self.clock, **kwargs)
        self.core.devices.append(device)
        return device

    def import_module(self, name: str) -> Any:
        if self.missing:
            raise ModuleNotFoundError(f"No module named {name.split('.')[0]!r}", name="usb")
        return {"usb.core": self.core, "usb.util": self.util}[name]


@pytest.fixture
def pyusb(monkeypatch: pytest.MonkeyPatch) -> FakePyUsb:
    fake = FakePyUsb()
    monkeypatch.setattr(usb_module, "_import_module", fake.import_module)
    monkeypatch.setattr(usb_module, "_monotonic", fake.clock)
    return fake


def opened(pyusb: FakePyUsb, address: UsbAddress = ADDRESS, **kwargs: Any) -> UsbTransport:
    transport = UsbTransport(address, TransportTimeouts(**kwargs))
    transport.open()
    return transport


def calls(pyusb: FakePyUsb, prefix: str) -> list[str]:
    return [entry for entry in pyusb.log if prefix in entry]


# --- Optional dependency and construction -----------------------------------------------------


def test_missing_pyusb_is_a_configuration_error_at_construction(pyusb: FakePyUsb) -> None:
    pyusb.missing = True
    with pytest.raises(ConfigurationError, match=r"prent\[usb\]") as caught:
        UsbTransport(ADDRESS)
    assert caught.value.submission is NOT_STARTED
    assert isinstance(caught.value.__cause__, ImportError)
    with pytest.raises(ConfigurationError, match="PyUSB"):
        usb_transport_factory(ADDRESS, TransportTimeouts())


def test_construction_performs_no_io(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = UsbTransport(ADDRESS)
    assert pyusb.log == []
    assert transport.address is ADDRESS
    assert transport.timeouts == TransportTimeouts()
    assert not transport.is_open
    assert not transport.closed
    assert transport.capabilities == TransportCapabilities(
        reading=Support.UNKNOWN, timeouts=Support.UNSUPPORTED
    )
    assert "0x1234:0xabcd" in repr(transport)


def test_satisfies_the_transport_protocols(pyusb: FakePyUsb) -> None:
    transport = UsbTransport(ADDRESS)
    assert isinstance(transport, Transport)
    assert isinstance(transport, ReadableTransport)
    assert isinstance(transport, PollableTransport)
    factory: TransportFactory = usb_transport_factory
    assert isinstance(factory(ADDRESS, TransportTimeouts()), UsbTransport)


def test_factory_serves_only_usb_addresses(pyusb: FakePyUsb) -> None:
    timeouts = TransportTimeouts(connect=1)
    transport = usb_transport_factory(parse_connection("usb://0x1234:0xabcd/X"), timeouts)
    assert transport.timeouts is timeouts
    assert pyusb.log == []
    for identifier in ("tcp://192.0.2.1", "file:///dev/usb/lp0"):
        with pytest.raises(ConfigurationError, match="only usb://") as caught:
            usb_transport_factory(parse_connection(identifier), timeouts)
        assert caught.value.submission is NOT_STARTED
    with pytest.raises(TypeError, match="parsed connection address"):
        usb_transport_factory("usb://0x1234:0xabcd", timeouts)  # type: ignore[arg-type]


def test_constructor_rejects_wrong_types(pyusb: FakePyUsb) -> None:
    with pytest.raises(TypeError, match="UsbAddress"):
        UsbTransport("usb://0x1234:0xabcd")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="TransportTimeouts"):
        UsbTransport(ADDRESS, 5.0)  # type: ignore[arg-type]


# --- Backend and enumeration ------------------------------------------------------------------


def test_missing_native_backend_is_a_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.core.find_error = FakeNoBackendError("No backend available")
    transport = UsbTransport(ADDRESS)
    with pytest.raises(TransportConnectionError, match="no USB backend") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert isinstance(caught.value.__cause__, FakeNoBackendError)
    assert transport.closed
    assert transport.capabilities.reading is Support.UNKNOWN


def test_enumeration_failure_is_a_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.core.find_error = usb_error(errno.EIO)
    with pytest.raises(TransportConnectionError, match="listing USB devices") as caught:
        UsbTransport(ADDRESS).open()
    assert caught.value.submission is NOT_STARTED


def test_find_is_called_with_the_address_ids(pyusb: FakePyUsb) -> None:
    pyusb.device()
    opened(pyusb)
    assert pyusb.log[0] == "find True 0x1234 0xabcd"


def test_no_matching_device_is_a_connection_error(pyusb: FakePyUsb) -> None:
    transport = UsbTransport(ADDRESS)
    with pytest.raises(TransportConnectionError, match="no USB device with ID 1234:abcd") as e:
        transport.open()
    assert e.value.submission is NOT_STARTED
    assert transport.closed


# --- Device selection -------------------------------------------------------------------------


def test_single_device_without_serial_is_used_without_reading_serials(pyusb: FakePyUsb) -> None:
    pyusb.device(iSerialNumber=3, serial="ANY")
    transport = opened(pyusb)
    assert transport.is_open
    assert calls(pyusb, "get_string") == []


def test_several_devices_without_serial_are_rejected(pyusb: FakePyUsb) -> None:
    pyusb.device("a")
    pyusb.device("b")
    transport = UsbTransport(ADDRESS)
    with pytest.raises(ConfigurationError, match=r"2 USB devices.*add the serial") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert calls(pyusb, "claim") == []
    assert calls(pyusb, "get_active_configuration") == []
    assert calls(pyusb, "dispose") == ["a dispose", "b dispose"]
    assert transport.closed


def test_exact_serial_selects_one_of_several_devices(pyusb: FakePyUsb) -> None:
    pyusb.device("a", iSerialNumber=3, serial="SN-002")
    pyusb.device("b", iSerialNumber=3, serial="SN-001")
    pyusb.device("c", iSerialNumber=3, serial="sn-001")  # case differs: not a match
    transport = opened(pyusb, SERIAL_ADDRESS)
    assert calls(pyusb, "claim") == ["b claim 0"]
    # Unused devices are released at once; the selected one when the transport closes.
    assert calls(pyusb, "dispose") == ["a dispose", "c dispose"]
    transport.close()
    assert calls(pyusb, "dispose")[-1] == "b dispose"


def test_serial_is_read_with_the_connect_timeout_in_milliseconds(pyusb: FakePyUsb) -> None:
    pyusb.device(iSerialNumber=3, serial="SN-001")
    opened(pyusb, SERIAL_ADDRESS, connect=0.25)
    assert calls(pyusb, "get_string") == ["dev get_string 3 250"]


def test_serial_must_match_exactly(pyusb: FakePyUsb) -> None:
    for serial in ("SN-0011", "SN-00", " SN-001", "sn-001"):
        pyusb.core.devices.clear()
        pyusb.device(iSerialNumber=3, serial=serial)
        with pytest.raises(TransportConnectionError, match="other serial numbers") as caught:
            UsbTransport(SERIAL_ADDRESS).open()
        assert caught.value.submission is NOT_STARTED


def test_device_without_serial_descriptor_never_matches(pyusb: FakePyUsb) -> None:
    pyusb.device(iSerialNumber=0, serial="SN-001")
    with pytest.raises(TransportConnectionError, match="other serial numbers or none"):
        UsbTransport(SERIAL_ADDRESS).open()
    assert calls(pyusb, "get_string") == []


@pytest.mark.parametrize(
    "failure",
    [
        usb_error(errno.EACCES, "Access denied (insufficient permissions)"),
        ValueError("The device has no langid (permission issue, ...)"),
        NotImplementedError("Operation not supported or unimplemented on this platform"),
    ],
)
def test_unreadable_serial_is_never_a_match(pyusb: FakePyUsb, failure: BaseException) -> None:
    pyusb.device("a", iSerialNumber=3, serial=failure)
    transport = UsbTransport(SERIAL_ADDRESS)
    with pytest.raises(TransportConnectionError, match="could not be read") as caught:
        transport.open()
    error = caught.value
    assert error.submission is NOT_STARTED
    assert error.__cause__ is failure
    assert "does not change permissions" in str(error)
    assert calls(pyusb, "claim") == []
    assert calls(pyusb, "dispose") == ["a dispose"]


def test_readable_exact_match_is_used_beside_an_unreadable_serial(pyusb: FakePyUsb) -> None:
    pyusb.device("a", iSerialNumber=3, serial=usb_error(errno.EACCES))
    pyusb.device("b", iSerialNumber=3, serial="SN-001")
    opened(pyusb, SERIAL_ADDRESS)
    assert calls(pyusb, "claim") == ["b claim 0"]


def test_duplicate_serials_are_rejected(pyusb: FakePyUsb) -> None:
    pyusb.device("a", iSerialNumber=3, serial="SN-001")
    pyusb.device("b", iSerialNumber=3, serial="SN-001")
    with pytest.raises(ConfigurationError, match=r"2 USB devices.*SN-001") as caught:
        UsbTransport(SERIAL_ADDRESS).open()
    assert caught.value.submission is NOT_STARTED
    assert calls(pyusb, "claim") == []
    assert calls(pyusb, "dispose") == ["a dispose", "b dispose"]


def test_failure_to_release_an_unused_device_fails_open_and_releases_all(
    pyusb: FakePyUsb,
) -> None:
    pyusb.device("a", iSerialNumber=3, serial="X", dispose_error=usb_error(errno.EIO))
    pyusb.device("b", iSerialNumber=3, serial="SN-001")
    transport = UsbTransport(SERIAL_ADDRESS)
    with pytest.raises(TransportConnectionError, match="not selected") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert calls(pyusb, "dispose") == ["a dispose", "b dispose"]
    assert calls(pyusb, "claim") == []
    assert transport.closed


def test_selection_error_keeps_cleanup_failures_as_notes(pyusb: FakePyUsb) -> None:
    pyusb.device("a", dispose_error=usb_error(errno.EIO, "dispose broke"))
    pyusb.device("b")
    with pytest.raises(ConfigurationError) as caught:
        UsbTransport(ADDRESS).open()
    assert any("dispose broke" in note for note in caught.value.__notes__)


# --- Interface and endpoint selection ---------------------------------------------------------


def select(*settings: Setting) -> Any:
    return usb_module._select_interface(Configuration(list(settings)), "the device")


def test_bidirectional_printer_interface_supports_reading(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = opened(pyusb)
    assert transport.capabilities == TransportCapabilities(
        reading=Support.SUPPORTED, timeouts=Support.UNSUPPORTED
    )
    assert calls(pyusb, "set_altsetting") == []  # one alternate setting: no request


def test_unidirectional_printer_interface_is_write_only(pyusb: FakePyUsb) -> None:
    pyusb.device(configuration=Configuration([unidirectional()]))
    transport = opened(pyusb)
    assert transport.capabilities.reading is Support.UNSUPPORTED
    with pytest.raises(RuntimeError, match="no bulk IN endpoint"):
        transport.read(64)
    with pytest.raises(UnsupportedCapabilityError):
        require_readable(transport)
    assert calls(pyusb, " read ") == []


def test_unidirectional_setting_ignores_in_endpoints() -> None:
    setting = Setting(bInterfaceProtocol=1, endpoints=[Endpoint(OUT), Endpoint(IN)])
    selection = select(setting)
    assert selection.in_endpoint is None
    assert selection.out_endpoint == OUT


def test_bidirectional_setting_is_preferred_and_selected_explicitly(pyusb: FakePyUsb) -> None:
    settings = [
        unidirectional(0, 0),
        Setting(0, 1, endpoints=[Endpoint(0x03), Endpoint(0x84)]),
        Setting(0, 2, bInterfaceProtocol=3),  # IEEE 1284.4: never selected
    ]
    pyusb.device(configuration=Configuration(settings))
    transport = opened(pyusb)
    assert transport.capabilities.reading is Support.SUPPORTED
    assert calls(pyusb, "set_altsetting") == ["dev set_altsetting 0 1"]
    # Claimed first, then the setting selected.
    assert pyusb.log.index("dev claim 0") < pyusb.log.index("dev set_altsetting 0 1")
    transport.write(b"x")
    assert calls(pyusb, "write") == ["dev write 0x03 1 10000"]


def test_lowest_alternate_setting_wins_among_equals_whatever_the_order() -> None:
    settings = [
        Setting(0, 2, endpoints=[Endpoint(0x05), Endpoint(0x86)]),
        Setting(0, 1, endpoints=[Endpoint(0x03), Endpoint(0x84)]),
    ]
    assert select(*settings).alternate == 1
    assert select(*reversed(settings)).alternate == 1
    assert select(*settings).alternates == 2


def test_non_bulk_endpoints_are_ignored() -> None:
    setting = Setting(
        endpoints=[Endpoint(0x83, INTERRUPT), Endpoint(OUT), Endpoint(IN), Endpoint(0x04, 0x01)]
    )
    selection = select(setting)
    assert (selection.out_endpoint, selection.in_endpoint) == (OUT, IN)


@pytest.mark.parametrize(
    "setting",
    [
        Setting(bInterfaceClass=0xFF),  # vendor-specific
        Setting(bInterfaceClass=0x08, bInterfaceSubClass=0x06),  # mass storage
        Setting(bInterfaceSubClass=0x02),
        Setting(bInterfaceProtocol=0x03),  # IEEE 1284.4
        Setting(bInterfaceProtocol=0xFF),  # vendor-specific protocol
        Setting(bInterfaceProtocol=0x04),  # not defined by Printer Class 1.1
    ],
)
def test_interfaces_other_than_raw_printer_class_are_never_selected(setting: Setting) -> None:
    with pytest.raises(ConfigurationError, match="no USB Printer Class interface"):
        select(setting)


def test_vendor_interface_beside_a_printer_interface_is_ignored() -> None:
    selection = select(Setting(0, bInterfaceClass=0xFF), Setting(1))
    assert selection.interface == 1


def test_several_printer_interfaces_are_rejected(pyusb: FakePyUsb) -> None:
    pyusb.device(configuration=Configuration([Setting(0), unidirectional(1)]))
    transport = UsbTransport(ADDRESS)
    with pytest.raises(ConfigurationError, match=r"2 printer interfaces \(0, 1\)") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert calls(pyusb, "claim") == []
    assert calls(pyusb, "is_kernel_driver_active") == []
    assert calls(pyusb, "dispose") == ["dev dispose"]


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        (Setting(endpoints=[Endpoint(OUT), Endpoint(0x03), Endpoint(IN)]), "2 bulk OUT"),
        (Setting(endpoints=[Endpoint(IN)]), "0 bulk OUT"),
        (Setting(endpoints=[Endpoint(OUT)]), "0 bulk IN"),
        (Setting(endpoints=[Endpoint(OUT), Endpoint(IN), Endpoint(0x82)]), "2 bulk IN"),
        (Setting(bInterfaceProtocol=1, endpoints=[]), "0 bulk OUT"),
    ],
)
def test_ambiguous_or_incompatible_endpoints_are_rejected(setting: Setting, message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        select(setting)
    # Even beside a usable setting: Prent rejects rather than guesses.
    with pytest.raises(ConfigurationError, match=message):
        select(unidirectional(0, 0), Setting(0, 1, endpoints=list(setting.endpoints)))


# --- Configuration, permissions, kernel drivers and claiming ----------------------------------


def test_access_denied_is_a_connection_error_with_guidance(pyusb: FakePyUsb) -> None:
    denied = usb_error(errno.EACCES, "Access denied (insufficient permissions)")
    pyusb.device(configuration=denied)
    transport = UsbTransport(ADDRESS)
    with pytest.raises(TransportConnectionError, match="does not change permissions") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert caught.value.__cause__ is denied
    assert calls(pyusb, "dispose") == ["dev dispose"]
    assert transport.closed


def test_unconfigured_device_is_not_configured_by_the_transport(pyusb: FakePyUsb) -> None:
    pyusb.device(configuration=FakeUSBError("Configuration not set"))
    with pytest.raises(TransportConnectionError, match="never changes it") as caught:
        UsbTransport(ADDRESS).open()
    assert caught.value.submission is NOT_STARTED
    assert not any("set_configuration" in entry for entry in pyusb.log)


def test_busy_interface_is_a_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.device(claim_error=usb_error(errno.EBUSY, "Resource busy"))
    transport = UsbTransport(ADDRESS)
    with pytest.raises(TransportConnectionError, match="in use by another") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    # Not claimed, so not released; the handle is disposed.
    assert calls(pyusb, "release") == []
    assert calls(pyusb, "dispose") == ["dev dispose"]
    assert transport.capabilities.reading is Support.UNKNOWN


def test_active_kernel_driver_is_detached_and_restored(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=True)
    transport = opened(pyusb)
    assert pyusb.log[1:] == [
        "dev get_active_configuration",
        "dev is_kernel_driver_active 0",
        "dev detach 0",
        "dev claim 0",
    ]
    transport.close()
    assert pyusb.log[-3:] == ["dev release 0", "dev attach 0", "dev dispose"]


def test_kernel_driver_not_active_is_neither_detached_nor_restored(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=False)
    opened(pyusb).close()
    assert calls(pyusb, "detach") == []
    assert calls(pyusb, "attach") == []
    assert pyusb.log[-2:] == ["dev release 0", "dev dispose"]


def test_platform_without_kernel_drivers_is_supported(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=NotImplementedError("not supported on this platform"))
    opened(pyusb).close()
    assert calls(pyusb, "detach") == []
    assert calls(pyusb, "attach") == []


def test_kernel_driver_check_failure_is_a_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=usb_error(errno.ENODEV, "No such device"))
    with pytest.raises(TransportConnectionError, match="checking for a kernel driver") as caught:
        UsbTransport(ADDRESS).open()
    assert caught.value.submission is NOT_STARTED


def test_failed_detach_is_not_restored(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=True, detach_error=usb_error(errno.EACCES, "Access denied"))
    with pytest.raises(TransportConnectionError, match="detaching") as caught:
        UsbTransport(ADDRESS).open()
    assert caught.value.submission is NOT_STARTED
    assert calls(pyusb, "attach") == []
    assert calls(pyusb, "dispose") == ["dev dispose"]


def test_claim_failure_restores_a_driver_this_transport_detached(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=True, claim_error=usb_error(errno.EBUSY))
    with pytest.raises(TransportConnectionError):
        UsbTransport(ADDRESS).open()
    assert pyusb.log[-2:] == ["dev attach 0", "dev dispose"]
    assert calls(pyusb, "release") == []


def test_alternate_setting_failure_releases_everything(pyusb: FakePyUsb) -> None:
    settings = [unidirectional(0, 0), Setting(0, 1)]
    pyusb.device(
        configuration=Configuration(settings),
        kernel_driver=True,
        altsetting_error=usb_error(errno.EPIPE, "Pipe error"),
    )
    with pytest.raises(TransportConnectionError, match="alternate setting 1") as caught:
        UsbTransport(ADDRESS).open()
    assert caught.value.submission is NOT_STARTED
    assert pyusb.log[-3:] == ["dev release 0", "dev attach 0", "dev dispose"]


def test_open_failure_keeps_cleanup_failures_as_notes(pyusb: FakePyUsb) -> None:
    pyusb.device(
        kernel_driver=True,
        claim_error=usb_error(errno.EBUSY, "busy"),
        attach_error=usb_error(errno.ENODEV, "attach broke"),
        dispose_error=usb_error(errno.EIO, "dispose broke"),
    )
    with pytest.raises(TransportConnectionError, match="busy") as caught:
        UsbTransport(ADDRESS).open()
    notes = "\n".join(caught.value.__notes__)
    assert "attach broke" in notes
    assert "dispose broke" in notes


def test_unexpected_exception_during_open_releases_resources(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=True, altsetting_error=KeyboardInterrupt())
    pyusb.core.devices[0].configuration = Configuration([unidirectional(0, 0), Setting(0, 1)])
    transport = UsbTransport(ADDRESS)
    with pytest.raises(KeyboardInterrupt):
        transport.open()
    assert pyusb.log[-3:] == ["dev release 0", "dev attach 0", "dev dispose"]
    assert transport.closed
    assert transport.capabilities.reading is Support.UNKNOWN


def test_open_slower_than_connect_limit_times_out_and_releases(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=True, advance={"claim": 5.5})
    transport = UsbTransport(ADDRESS, TransportTimeouts(connect=5))
    with pytest.raises(TransportTimeoutError, match="connect timeout") as caught:
        transport.open()
    assert caught.value.submission is NOT_STARTED
    assert pyusb.log[-3:] == ["dev release 0", "dev attach 0", "dev dispose"]
    assert transport.capabilities.reading is Support.UNKNOWN


def test_never_resets_or_reconfigures(pyusb: FakePyUsb) -> None:
    pyusb.device(kernel_driver=True, writes=deque([usb_error(errno.EIO)]))
    transport = opened(pyusb)
    with pytest.raises(TransportError):
        transport.write(b"x")
    transport.close()
    for entry in pyusb.log:
        assert "reset" not in entry
        assert "set_configuration" not in entry


# --- Lifecycle and capability refinement (decision 43) ----------------------------------------


def test_reading_is_refined_once_by_a_successful_open(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = UsbTransport(ADDRESS)
    before = transport.capabilities
    assert before.reading is Support.UNKNOWN
    with pytest.raises(UnsupportedCapabilityError):
        require_readable(transport)
    transport.open()
    after = transport.capabilities
    assert after is not before  # a new snapshot, not a mutation
    assert before.reading is Support.UNKNOWN
    assert after == TransportCapabilities(reading=Support.SUPPORTED, timeouts=Support.UNSUPPORTED)
    assert require_readable(transport) is transport
    transport.close()
    assert transport.capabilities is after  # kept after close


def test_failed_open_publishes_no_capabilities(pyusb: FakePyUsb) -> None:
    pyusb.device(claim_error=usb_error(errno.EBUSY))
    transport = UsbTransport(ADDRESS)
    before = transport.capabilities
    with pytest.raises(TransportConnectionError):
        transport.open()
    assert transport.capabilities is before
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    assert transport.capabilities is before


def test_timeouts_capability_never_changes(pyusb: FakePyUsb) -> None:
    pyusb.device(configuration=Configuration([unidirectional()]))
    transport = UsbTransport(ADDRESS)
    assert transport.capabilities.timeouts is Support.UNSUPPORTED
    transport.open()
    assert transport.capabilities.timeouts is Support.UNSUPPORTED
    transport.close()
    assert transport.capabilities.timeouts is Support.UNSUPPORTED


def test_single_use_lifecycle(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = UsbTransport(ADDRESS)
    with pytest.raises(RuntimeError, match="not opened"):
        transport.write(b"x")
    with pytest.raises(RuntimeError, match="not opened"):
        transport.read(1)
    transport.open()
    assert transport.is_open
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    transport.close()
    transport.close()  # idempotent
    assert transport.closed
    assert calls(pyusb, "dispose") == ["dev dispose"]
    with pytest.raises(RuntimeError, match="only once"):
        transport.open()
    with pytest.raises(RuntimeError, match="closed"):
        transport.write(b"x")
    assert len(calls(pyusb, "find")) == 1  # never reconnects


def test_close_before_open_does_nothing(pyusb: FakePyUsb) -> None:
    transport = UsbTransport(ADDRESS)
    transport.close()
    assert transport.closed
    assert pyusb.log == []


def test_context_manager_opens_and_closes(pyusb: FakePyUsb) -> None:
    pyusb.device()
    with UsbTransport(ADDRESS) as transport:
        assert transport.is_open
    assert transport.closed
    assert pyusb.log[-2:] == ["dev release 0", "dev dispose"]


def test_context_manager_keeps_the_original_error(pyusb: FakePyUsb) -> None:
    pyusb.device(release_error=usb_error(errno.ENODEV, "gone"))
    with pytest.raises(ValueError, match="original") as caught, UsbTransport(ADDRESS):
        raise ValueError("original")
    assert any("gone" in note for note in caught.value.__notes__)


def test_close_attempts_every_step_and_reports_the_first_failure(pyusb: FakePyUsb) -> None:
    pyusb.device(
        kernel_driver=True,
        release_error=usb_error(errno.ENODEV, "release broke"),
        attach_error=usb_error(errno.ENODEV, "attach broke"),
        dispose_error=usb_error(errno.EIO, "dispose broke"),
    )
    transport = opened(pyusb)
    with pytest.raises(TransportError, match="release broke") as caught:
        transport.close()
    error = caught.value
    assert type(error) is TransportError
    assert error.submission is NOT_STARTED  # nothing was written
    assert isinstance(error.__cause__, FakeUSBError)
    assert "attach broke" in "\n".join(error.__notes__)
    assert "dispose broke" in "\n".join(error.__notes__)
    assert pyusb.log[-3:] == ["dev release 0", "dev attach 0", "dev dispose"]
    transport.close()  # raised once only


def test_close_failure_after_a_write_is_interrupted(pyusb: FakePyUsb) -> None:
    pyusb.device(dispose_error=usb_error(errno.EIO))
    transport = opened(pyusb)
    transport.write(b"job")
    with pytest.raises(TransportError) as caught:
        transport.close()
    assert caught.value.submission is INTERRUPTED


# --- Writing ----------------------------------------------------------------------------------


def test_write_returns_the_transferred_count(pyusb: FakePyUsb) -> None:
    pyusb.device(writes=deque(["all", 2]))
    transport = opened(pyusb)
    assert transport.write(b"abcdef") == 6
    assert transport.write(memoryview(b"abcdef")[1:]) == 2  # a partial write
    assert calls(pyusb, "write") == ["dev write 0x02 6 10000", "dev write 0x02 5 10000"]


@pytest.mark.parametrize(
    ("seconds", "milliseconds"),
    [(10, 10000), (0.0001, 1), (1e-9, 1), (1.0005, 1001), (0.25, 250)],
)
def test_write_timeout_is_positive_whole_milliseconds(
    pyusb: FakePyUsb, seconds: float, milliseconds: int
) -> None:
    pyusb.device()
    opened(pyusb, write=seconds).write(b"x")
    assert calls(pyusb, "write") == [f"dev write 0x02 1 {milliseconds}"]


def test_large_writes_are_bounded_per_transfer(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = opened(pyusb)
    data = bytes(MAX_TRANSFER_SIZE * 2 + 5)
    assert transport.write(data) == MAX_TRANSFER_SIZE
    assert calls(pyusb, "write") == [f"dev write 0x02 {MAX_TRANSFER_SIZE} 10000"]


def test_write_rejects_bad_data(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = opened(pyusb)
    with pytest.raises(ValueError, match="empty"):
        transport.write(b"")
    with pytest.raises(TypeError, match="bytes or memoryview"):
        transport.write("text")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="one-dimensional"):
        transport.write(memoryview(b"abcd").cast("B", (2, 2)))
    with pytest.raises(TypeError, match="one-dimensional"):
        transport.write(memoryview(array("H", [1, 2])))
    assert calls(pyusb, "write") == []


@pytest.mark.parametrize("first", [True, False])
def test_write_timeout_is_interrupted_even_on_the_first_transfer(
    pyusb: FakePyUsb, first: bool
) -> None:
    timeout = FakeUSBTimeoutError("Operation timed out", -7, errno.ETIMEDOUT)
    steps: deque[Step] = deque([timeout] if first else ["all", timeout])
    pyusb.device(writes=steps)
    transport = opened(pyusb)
    if not first:
        transport.write(b"ab")
    with pytest.raises(TransportTimeoutError, match="timed out") as caught:
        transport.write(b"job")
    assert caught.value.submission is INTERRUPTED
    assert caught.value.__cause__ is timeout


def test_timeout_errno_without_timeout_class_is_a_timeout(
    pyusb: FakePyUsb, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(FakeCore, "USBTimeoutError")  # PyUSB before USBTimeoutError existed
    pyusb.device(writes=deque([usb_error(errno.ETIMEDOUT, "Operation timed out")]))
    with pytest.raises(TransportTimeoutError) as caught:
        opened(pyusb).write(b"x")
    assert caught.value.submission is INTERRUPTED


@pytest.mark.parametrize("code", [errno.ENODEV, errno.ENXIO, errno.ESHUTDOWN])
def test_disconnect_during_write_is_a_connection_error(pyusb: FakePyUsb, code: int) -> None:
    pyusb.device(writes=deque([usb_error(code, "No such device (it may have been disconnected)")]))
    with pytest.raises(TransportConnectionError, match="disconnected") as caught:
        opened(pyusb).write(b"x")
    assert caught.value.submission is INTERRUPTED


@pytest.mark.parametrize("code", [errno.EIO, errno.EPIPE, errno.EOVERFLOW, None])
def test_other_write_failures_are_interrupted_transport_errors(
    pyusb: FakePyUsb, code: int | None
) -> None:
    pyusb.device(writes=deque([usb_error(code, "Input/Output Error")]))
    with pytest.raises(TransportError) as caught:
        opened(pyusb).write(b"x")
    assert type(caught.value) is TransportError
    assert caught.value.submission is INTERRUPTED


def test_zero_byte_write_is_an_interrupted_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.device(writes=deque([0]))
    with pytest.raises(TransportConnectionError, match="accepted 0 of 3") as caught:
        opened(pyusb).write(b"abc")
    assert caught.value.submission is INTERRUPTED


@pytest.mark.parametrize("count", [-1, 4, True, 2.0, "3", None])
def test_impossible_write_count_is_a_contract_error(pyusb: FakePyUsb, count: object) -> None:
    pyusb.device(writes=deque([count]))
    with pytest.raises(TransportContractError) as caught:
        opened(pyusb).write(b"abc")
    assert caught.value.submission is INTERRUPTED


def test_unexpected_exception_in_a_transfer_makes_later_errors_interrupted(
    pyusb: FakePyUsb,
) -> None:
    pyusb.device(writes=deque([KeyboardInterrupt()]))
    transport = opened(pyusb)
    with pytest.raises(KeyboardInterrupt):
        transport.write(b"x")
    with pytest.raises(TransportTimeoutError) as caught:
        transport.read(8)
    assert caught.value.submission is INTERRUPTED


def test_failed_write_is_never_retried(pyusb: FakePyUsb) -> None:
    pyusb.device(writes=deque([usb_error(errno.EIO)]))
    transport = opened(pyusb)
    with pytest.raises(TransportError):
        transport.write(b"abc")
    assert len(calls(pyusb, "write")) == 1


# --- Reading ----------------------------------------------------------------------------------


def test_read_returns_bytes_from_the_in_endpoint(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([b"\x80\x20\x42"]))
    transport = opened(pyusb, read=2)
    data = transport.read(32)
    assert data == b"\x80\x20\x42"
    assert type(data) is bytes
    assert calls(pyusb, " read ") == ["dev read 0x81 32 2000"]


def test_read_size_is_bounded_per_transfer(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([b"x"]))
    opened(pyusb).read(10**9)
    assert calls(pyusb, " read ") == [f"dev read 0x81 {MAX_TRANSFER_SIZE} 5000"]


def test_zero_length_packets_are_skipped_within_one_deadline(pyusb: FakePyUsb) -> None:
    device = pyusb.device(reads=deque([b"", b"", b"status"]), advance={"read": 1.0})
    transport = opened(pyusb, read=5)
    assert transport.read(32) == b"status"
    assert calls(pyusb, " read ") == [
        "dev read 0x81 32 5000",
        "dev read 0x81 32 4000",
        "dev read 0x81 32 3000",
    ]
    assert device.reads == deque()


def test_only_zero_length_packets_until_the_deadline_time_out(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([b""] * 10), advance={"read": 2.0})
    transport = opened(pyusb, read=5)
    with pytest.raises(TransportTimeoutError, match="no byte within the read timeout") as caught:
        transport.read(32)
    assert caught.value.submission is NOT_STARTED
    assert len(calls(pyusb, " read ")) == 3


def test_read_timeout_keeps_the_connection_state(pyusb: FakePyUsb) -> None:
    pyusb.device()
    transport = opened(pyusb)
    with pytest.raises(TransportTimeoutError) as caught:
        transport.read(8)
    assert caught.value.submission is NOT_STARTED  # no bulk OUT transfer yet
    transport.write(b"job")
    with pytest.raises(TransportTimeoutError) as caught:
        transport.read(8)
    assert caught.value.submission is INTERRUPTED


def test_disconnect_during_read_is_a_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([usb_error(errno.ENODEV, "No such device")]))
    with pytest.raises(TransportConnectionError, match="disconnected while reading") as caught:
        opened(pyusb).read(8)
    assert caught.value.submission is NOT_STARTED


def test_other_read_failure_is_a_transport_error(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([usb_error(errno.EOVERFLOW, "Overflow")]))
    with pytest.raises(TransportError, match="Overflow") as caught:
        opened(pyusb).read(8)
    assert type(caught.value) is TransportError


@pytest.mark.parametrize("result", [array("B", bytes(9)), 3, None])
def test_impossible_read_result_is_a_contract_error(pyusb: FakePyUsb, result: object) -> None:
    pyusb.device(reads=deque([result]))
    with pytest.raises(TransportContractError) as caught:
        opened(pyusb).read(8)
    assert caught.value.submission is NOT_STARTED


@pytest.mark.parametrize("max_bytes", [0, -1, True, 1.5])
def test_read_rejects_bad_sizes(pyusb: FakePyUsb, max_bytes: Any) -> None:
    pyusb.device()
    with pytest.raises(ValueError, match="max_bytes"):
        opened(pyusb).read(max_bytes)


# --- Polling (decision 59, issue #47) ---------------------------------------------------------


def test_poll_returns_bytes_within_the_given_wait(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([b"\x80\x20\x42"]))
    transport = opened(pyusb, read=5)
    assert transport.poll(32, 0.01) == b"\x80\x20\x42"
    assert calls(pyusb, " read ") == ["dev read 0x81 32 10"]  # the poll's wait, not `read`


def test_poll_returns_nothing_when_the_transfer_times_out(pyusb: FakePyUsb) -> None:
    pyusb.device()  # every read times out
    transport = opened(pyusb)
    assert transport.poll(32, 0.02) == b""
    assert calls(pyusb, " read ") == ["dev read 0x81 32 20"]
    transport.write(b"job")
    assert transport.poll(32, 0.02) == b""  # silence is not an error, before or after writing


def test_poll_skips_zero_length_packets_within_its_wait(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([b"", b"", b"status"]), advance={"read": 0.004})
    transport = opened(pyusb)
    assert transport.poll(32, 0.01) == b"status"
    assert calls(pyusb, " read ") == [
        "dev read 0x81 32 10",
        "dev read 0x81 32 6",
        "dev read 0x81 32 2",
    ]


def test_poll_of_only_zero_length_packets_returns_nothing(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([b""] * 10), advance={"read": 0.006})
    transport = opened(pyusb)
    assert transport.poll(32, 0.01) == b""
    assert len(calls(pyusb, " read ")) == 2


def test_disconnect_during_poll_is_a_connection_error(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([usb_error(errno.ENODEV, "No such device")]))
    transport = opened(pyusb)
    transport.write(b"job")
    with pytest.raises(TransportConnectionError, match="disconnected while reading") as caught:
        transport.poll(32, 0.01)
    assert caught.value.submission is INTERRUPTED


def test_other_poll_failure_is_a_transport_error(pyusb: FakePyUsb) -> None:
    pyusb.device(reads=deque([usb_error(errno.EOVERFLOW, "Overflow")]))
    with pytest.raises(TransportError, match="Overflow") as caught:
        opened(pyusb).poll(8, 0.01)
    assert type(caught.value) is TransportError


@pytest.mark.parametrize(
    "timeout",
    [
        FakeUSBTimeoutError("Operation timed out", -7, errno.ETIMEDOUT),
        usb_error(errno.ETIMEDOUT, "Operation timed out"),  # a timeout errno, any class
        TimeoutError(errno.ETIMEDOUT, "timed out"),
    ],
    ids=["usb-timeout-error", "etimedout", "timeout-error"],
)
def test_only_an_ordinary_timeout_is_an_empty_poll(
    pyusb: FakePyUsb, timeout: BaseException
) -> None:
    pyusb.device(reads=deque([timeout]))
    assert opened(pyusb).poll(32, 0.01) == b""


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (usb_error(errno.ENODEV, "No such device"), TransportConnectionError),
        (usb_error(errno.ENXIO, "No such device or address"), TransportConnectionError),
        (usb_error(errno.ESHUTDOWN, "Endpoint shut down"), TransportConnectionError),
        (usb_error(errno.EPIPE, "Pipe error"), TransportError),  # endpoint stall
        (usb_error(errno.EIO, "Input/Output Error"), TransportError),
        (usb_error(errno.EOVERFLOW, "Overflow"), TransportError),
        (usb_error(None, "Unknown error"), TransportError),
        (array("B", bytes(33)), TransportContractError),  # more than requested
        (7, TransportContractError),  # not a byte sequence
        (None, TransportContractError),
    ],
    ids=[
        "enodev",
        "enxio",
        "eshutdown",
        "epipe-stall",
        "eio",
        "eoverflow",
        "no-errno",
        "too-long",
        "int",
        "none",
    ],
)
def test_poll_never_reports_a_failure_as_nothing_received(
    pyusb: FakePyUsb, failure: object, kind: type[TransportError]
) -> None:
    """Issue #47 review: disconnection, endpoint errors and impossible results raise; only an
    ordinary timeout is an empty poll. Each keeps the connection's submission state."""
    pyusb.device(reads=deque([failure]))
    transport = opened(pyusb)
    transport.write(b"job")
    with pytest.raises(TransportError) as caught:
        transport.poll(32, 0.01)
    assert type(caught.value) is kind
    assert caught.value.submission is INTERRUPTED
    if isinstance(failure, OSError):
        assert caught.value.__cause__ is failure


def test_read_timeout_still_raises_with_the_pyusb_cause(pyusb: FakePyUsb) -> None:
    """Polling shares the transfers with ``read``; ``read`` keeps its own timeout error."""
    pyusb.device()
    with pytest.raises(TransportTimeoutError, match="timed out") as caught:
        opened(pyusb).read(8)
    assert isinstance(caught.value.__cause__, FakeUSBTimeoutError)


@pytest.mark.parametrize(
    ("max_bytes", "timeout"),
    [(0, 0.01), (True, 0.01), (8, 0), (8, -1), (8, float("inf")), (8, float("nan")), (8, True)],
)
def test_poll_rejects_bad_arguments(pyusb: FakePyUsb, max_bytes: Any, timeout: Any) -> None:
    pyusb.device()
    with pytest.raises(ValueError, match=r"max_bytes|timeout"):
        opened(pyusb).poll(max_bytes, timeout)


def test_poll_needs_an_open_readable_interface(pyusb: FakePyUsb) -> None:
    pyusb.device(configuration=Configuration([unidirectional()]))
    transport = opened(pyusb)
    with pytest.raises(RuntimeError, match="no bulk IN endpoint"):
        transport.poll(8, 0.01)
    transport.close()
    with pytest.raises(RuntimeError, match="cannot poll"):
        transport.poll(8, 0.01)


# --- Job transmission -------------------------------------------------------------------------


def test_transmission_over_usb_continues_partial_writes(pyusb: FakePyUsb) -> None:
    pyusb.device(writes=deque([4, "all"]), reads=deque([b"\x80"]))
    with UsbTransport(ADDRESS) as transport:
        transmission = Transmission(transport, b"0123456789")
        transmission.send()
        assert transmission.state is COMPLETED
        assert transmission.read(32) == b"\x80"
    assert calls(pyusb, "write") == ["dev write 0x02 10 10000", "dev write 0x02 6 10000"]


def test_transmission_reports_an_ambiguous_usb_timeout(pyusb: FakePyUsb) -> None:
    pyusb.device(writes=deque([FakeUSBTimeoutError("Operation timed out", -7, errno.ETIMEDOUT)]))
    transport = opened(pyusb)
    transmission = Transmission(transport, b"job")
    with pytest.raises(TransportTimeoutError) as caught:
        transmission.send()
    assert caught.value.submission is INTERRUPTED
    assert transmission.state is INTERRUPTED
    with pytest.raises(RuntimeError):
        transmission.send()  # never resumed
    assert len(calls(pyusb, "write")) == 1


def test_errors_are_prent_errors_with_submission_state(pyusb: FakePyUsb) -> None:
    pyusb.device(writes=deque([usb_error(errno.EIO)]))
    with pytest.raises(PrentError) as caught:
        opened(pyusb).write(b"x")
    assert caught.value.submission is not COMPLETED


# --- Real PyUSB -------------------------------------------------------------------------------


def test_real_pyusb_provides_what_the_transport_uses() -> None:
    """Guards against API drift in PyUSB. Calls nothing that enumerates or opens a device."""
    core = pytest.importorskip("usb.core")
    util = importlib.import_module("usb.util")
    loaded = usb_module._load_pyusb()
    assert loaded.core is core
    assert loaded.util is util
    assert issubclass(core.USBError, OSError)
    assert issubclass(core.USBTimeoutError, core.USBError)
    assert issubclass(core.NoBackendError, ValueError)
    assert loaded.timeout_error is core.USBTimeoutError
    assert loaded.no_backend_error is core.NoBackendError
    for name in ("get_string", "claim_interface", "release_interface", "dispose_resources"):
        assert callable(getattr(util, name)), name
    for name in (
        "get_active_configuration",
        "is_kernel_driver_active",
        "detach_kernel_driver",
        "attach_kernel_driver",
        "set_interface_altsetting",
        "write",
        "read",
    ):
        assert callable(getattr(core.Device, name)), name
    error = core.USBError("Operation timed out", -7, errno.ETIMEDOUT)
    assert error.errno == errno.ETIMEDOUT
    # Index 0 means "no string"; PyUSB answers without touching the device.
    assert util.get_string(object(), 0) is None


def test_without_pyusb_prent_imports_and_usb_construction_fails_cleanly() -> None:
    """A clean installation without the ``usb`` extra, simulated by blocking the import."""
    code = (
        "import json, sys; sys.modules['usb'] = None\n"
        "import prent, prent.transports\n"
        "from prent.transports import UsbTransport, UsbAddress\n"
        "try:\n"
        "    UsbTransport(UsbAddress('usb://0x1234:0xabcd'))\n"
        "except prent.ConfigurationError as exc:\n"
        "    hint = 'prent[usb]' in str(exc)\n"
        "    print(json.dumps([type(exc).__name__, exc.submission.name, hint]))\n"
    )
    result = subprocess.run(  # noqa: S603 - fixed interpreter and argument list
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
    )
    assert json.loads(result.stdout) == ["ConfigurationError", "NOT_STARTED", True]
