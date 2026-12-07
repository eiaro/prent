"""Check a Linux machine (Raspberry Pi) for the Brother QL hardware suite. Sends nothing.

Part of the hardware bundle (issue #25)::

    python check.py                 # checks, and the USB printers with their usb:// identifiers
    python check.py --save results  # also write the result as JSON to results/

Checks the Python version and architecture, the libusb backend of PyUSB, and for every Brother
device or USB Printer Class interface: the ``usb://`` identifier, read/write permission on its
``/dev/bus/usb`` node and the kernel driver bound to its printer interface. With
``PRENT_HW_CONNECTION`` set it checks that exactly that printer is present (``usb://``), or that
its port accepts a TCP connection (``tcp://``; connected and closed, nothing sent). It reports
whether CUPS is running but never stops, disables or reconfigures it or any other service. Only
USB descriptors are read; nothing is written to any device. Exit status 1 if a check failed.
"""

from __future__ import annotations

import argparse
import datetime
import importlib
import json
import os
import platform
import socket
import struct
import sys
from pathlib import Path
from typing import Any

BROTHER = 0x04F9
EDITOR_LITE = {0x2049: "QL-700"}  # mass-storage mode: switch Editor Lite off to print
PRINTER_CLASS = 7
TESTED_MACHINES = ("aarch64", "x86_64")


class Checks:
    def __init__(self) -> None:
        self.items: list[dict[str, str]] = []

    def add(self, status: str, name: str, detail: str) -> None:
        self.items.append({"status": status, "check": name, "detail": detail})
        print(f"[{status:4}] {name}: {detail}")

    @property
    def failed(self) -> bool:
        return any(item["status"] == "FAIL" for item in self.items)


def check_python(checks: Checks) -> None:
    version = platform.python_version()
    ok = sys.version_info >= (3, 11)
    checks.add("ok" if ok else "FAIL", "python", f"{version} ({sys.executable})")
    machine, bits = platform.machine(), struct.calcsize("P") * 8
    detail = f"{machine}, {bits}-bit Python, {platform.platform()}"
    if machine not in TESTED_MACHINES or bits != 64:
        detail += " (not a 64-bit aarch64/x86_64 system: Pillow may have no prebuilt wheel)"
        checks.add("warn", "architecture", detail)
    else:
        checks.add("ok", "architecture", detail)


def _kernel_driver(device: Any, configuration: int, interface: int) -> str | None:
    ports = ".".join(str(port) for port in (device.port_numbers or ()))
    link = Path(f"/sys/bus/usb/devices/{device.bus}-{ports}:{configuration}.{interface}/driver")
    return link.readlink().name if link.is_symlink() else None


def describe(device: Any, util: Any) -> dict[str, Any]:
    """The identifier, access and printer interfaces of *device*, from descriptors only."""
    node = f"/dev/bus/usb/{device.bus:03d}/{device.address:03d}"
    entry: dict[str, Any] = {
        "vendor_id": f"0x{device.idVendor:04x}",
        "product_id": f"0x{device.idProduct:04x}",
        "node": node,
        "read_write": os.access(node, os.R_OK | os.W_OK),
        "printer_interfaces": [],
    }
    try:
        for configuration in device:
            for interface in configuration:
                if interface.bInterfaceClass == PRINTER_CLASS:
                    number = interface.bInterfaceNumber
                    entry["printer_interfaces"].append(
                        {
                            "interface": number,
                            "alternate": interface.bAlternateSetting,
                            "protocol": interface.bInterfaceProtocol,
                            "kernel_driver": _kernel_driver(
                                device, configuration.bConfigurationValue, number
                            ),
                        }
                    )
    except Exception as exc:  # noqa: BLE001 - descriptors are optional in a listing
        entry["descriptor_error"] = f"{type(exc).__name__}: {exc}"
    try:
        entry["product"] = util.get_string(device, device.iProduct) if device.iProduct else None
        serial = util.get_string(device, device.iSerialNumber) if device.iSerialNumber else None
        entry["serial"] = serial
    except Exception as exc:  # noqa: BLE001 - no access is reported by read_write
        entry["string_error"] = f"{type(exc).__name__}: {exc}"
        serial = None
    base = f"usb://{entry['vendor_id']}:{entry['product_id']}"
    entry["connection"] = f"{base}/{serial}" if serial else base
    return entry


def check_usb(checks: Checks, address: Any) -> list[dict[str, Any]]:
    try:
        core = importlib.import_module("usb.core")
        util = importlib.import_module("usb.util")
        backend = importlib.import_module("usb.backend.libusb1").get_backend()
    except ImportError as exc:
        checks.add("FAIL", "pyusb", f"not installed ({exc}); run setup.sh")
        return []
    if backend is None:
        checks.add("FAIL", "libusb", "no libusb 1.0 backend: sudo apt install libusb-1.0-0")
        return []
    checks.add("ok", "libusb", str(getattr(getattr(backend, "lib", None), "_name", "found")))
    listed = []
    for device in core.find(find_all=True, backend=backend):
        entry = describe(device, util)
        if device.idVendor != BROTHER and not entry["printer_interfaces"]:
            continue
        listed.append(entry)
        name = f"{entry['connection']} {entry.get('product') or ''}".strip()
        if device.idVendor == BROTHER and device.idProduct in EDITOR_LITE:
            model = EDITOR_LITE[device.idProduct]
            checks.add("warn", "device", f"{name}: {model} in Editor Lite mode; switch it off")
        if not entry["read_write"]:
            checks.add(
                "warn", "permission", f"{name}: no read/write access to {entry['node']} "
                "(add a udev rule for this device or run as root; see README.md)",
            )  # fmt: skip
        for interface in entry["printer_interfaces"]:
            driver = interface["kernel_driver"]
            note = f"interface {interface['interface']}, kernel driver {driver or 'none'}"
            if driver == "usblp":
                note += " (the USB transport detaches it during a job and reattaches it after)"
            checks.add("ok", "device", f"{name}: {note}")
    if not listed:
        checks.add("warn", "devices", "no Brother device or USB printer interface found")
    if address is not None and address.scheme.value == "usb":
        matches = [
            entry
            for entry in listed
            if int(entry["vendor_id"], 16) == address.vendor_id
            and int(entry["product_id"], 16) == address.product_id
            and (address.serial is None or entry.get("serial") == address.serial)
        ]
        if len(matches) != 1:
            checks.add(
                "FAIL", "printer", f"{address.identifier}: {len(matches)} matching devices "
                "(exactly one is needed; add /SERIAL if there are several)",
            )  # fmt: skip
        elif not matches[0]["read_write"]:
            checks.add("FAIL", "printer", f"{address.identifier}: present, no read/write access")
        else:
            checks.add("ok", "printer", f"{address.identifier}: present and accessible")
    return listed


def check_tcp(checks: Checks, address: Any) -> None:
    try:
        with socket.create_connection((address.host, address.port), timeout=3):
            pass
    except OSError as exc:
        checks.add("FAIL", "printer", f"{address.identifier}: no TCP connection ({exc})")
    else:
        checks.add("ok", "printer", f"{address.identifier}: port accepts connections")


def check_services(checks: Checks) -> None:
    names = set()
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            names.add(comm.read_text(encoding="utf-8").strip())
        except OSError:
            continue
    for service in ("cupsd", "ipp-usb"):
        if service in names:
            checks.add(
                "warn", "service", f"{service} is running. If it has a queue for this printer, "
                "pause that queue yourself during testing; this suite does not touch it",
            )  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--save", type=Path, help="also write the result as JSON here")
    args = parser.parse_args()
    checks = Checks()
    check_python(checks)
    address = None
    connection = os.environ.get("PRENT_HW_CONNECTION")
    if connection:
        try:
            from prent.transports import parse_connection

            address = parse_connection(connection)
        except Exception as exc:  # noqa: BLE001 - reported as a failed check
            checks.add("FAIL", "connection", f"{connection!r}: {exc}")
    else:
        checks.add("warn", "connection", "PRENT_HW_CONNECTION is not set")
    devices = check_usb(checks, address)
    if address is not None and address.scheme.value == "tcp":
        check_tcp(checks, address)
    if sys.platform == "linux":
        check_services(checks)
    if args.save:
        args.save.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now(datetime.UTC)
        path = args.save / f"check-{stamp:%Y%m%dT%H%M%SZ}.json"
        record = {"time": stamp.isoformat(), "checks": checks.items, "usb_devices": devices}
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(f"saved {path}")
    sys.exit(1 if checks.failed else 0)


if __name__ == "__main__":
    main()
