"""Connection identifiers: parsing and validation, without any I/O.

Prent accepts the connection identifiers Tusj stores today (``docs/archive/tusj-compatibility.md``
§3.4, TC-CN-01 to TC-CN-04, TC-CN-14):

=================================  ===========================================================
Form                               Meaning
=================================  ===========================================================
``tcp://HOST``                     Raw TCP to an IPv4 address or hostname, port 9100
``tcp://HOST:``                    The same (an empty port means the default, as in Tusj)
``tcp://HOST:PORT``                The same, on port 1 to 65535
``usb://0xVVVV:0xPPPP``            The one USB device with this vendor and product ID
``usb://0xVVVV:0xPPPP/SERIAL``     The USB device with this vendor ID, product ID and serial
``file:///dev/usb/lpN``            A Linux USB printer device file
=================================  ===========================================================

Parsing is pure: it performs no name resolution, USB enumeration, device access or network
communication, so a syntactically valid identifier may still name nothing reachable. The
original identifier is kept verbatim in every parsed address; nothing is normalised (no case
folding, no default port inserted, no path resolution).
"""

from __future__ import annotations

import enum
import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import ClassVar, TypeAlias

from prent.core._validation import require_identifier
from prent.core.exceptions import ConfigurationError

__all__ = [
    "DEFAULT_TCP_PORT",
    "ConnectionAddress",
    "ConnectionScheme",
    "DeviceFileAddress",
    "TcpAddress",
    "UsbAddress",
    "parse_connection",
]

DEFAULT_TCP_PORT = 9100
"""Port used for ``tcp://HOST`` without a port (TC-CN-14).

A compatibility default kept from Tusj (decision D4-9100), not a value from manufacturer
documentation. Give the port explicitly (``tcp://HOST:PORT``) to use another one.
"""

_FORMS = "tcp://HOST[:PORT], usb://0xVVVV:0xPPPP[/SERIAL] or file:///dev/usb/lpN"

# RFC 1123 host name: dot-separated labels of 1 to 63 ASCII letters, digits and hyphens, not
# starting or ending with a hyphen; at most 253 characters in total.
_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_HOSTNAME = re.compile(rf"{_LABEL}(?:\.{_LABEL})*")
_MAX_HOSTNAME = 253
_PORT = re.compile(r"[0-9]+")
_MAX_PORT = 65535
# Serial characters are Python's ``\w`` (Unicode word characters), ``.`` and ``-``, as in Tusj.
_USB = re.compile(r"usb://0x([0-9A-Fa-f]{4}):0x([0-9A-Fa-f]{4})(?:/([\w.-]+))?")
_DEVICE_FILE = re.compile(r"file://(/dev/usb/lp[0-9]+)")


class ConnectionScheme(enum.StrEnum):
    """The connection schemes Prent recognises."""

    TCP = "tcp"
    USB = "usb"
    FILE = "file"


def _invalid(identifier: str, reason: str) -> ConfigurationError:
    return ConfigurationError(f"invalid connection identifier {identifier!r}: {reason}")


def _require_scheme(identifier: object, scheme: ConnectionScheme) -> str:
    text = require_identifier(identifier, name="connection identifier", error=ConfigurationError)
    if not text.startswith(f"{scheme.value}://"):
        raise _invalid(text, f"expected a {scheme.value}:// identifier")
    return text


@dataclass(frozen=True, slots=True)
class TcpAddress:
    """A raw TCP connection: ``tcp://HOST`` or ``tcp://HOST:PORT`` (TC-CN-01, TC-CN-14).

    ``HOST`` is a dotted-decimal IPv4 address or an RFC 1123 host name of ASCII letters,
    digits, hyphens and dots. A name made only of digits and dots must be a valid IPv4 address.
    IPv6 addresses, user information, paths, queries and fragments are not accepted. ``PORT``
    is 1 to 65535 in ASCII digits. Without a port, or with an empty one (``tcp://HOST:``, which
    Tusj accepts with this meaning), the port is :data:`DEFAULT_TCP_PORT`. The identifier itself
    is never rewritten.

    IPv6 is not accepted yet. ``host`` is a plain string, so a future bracketed form
    (``tcp://[ADDRESS]:PORT``) can be added without changing this type.

    Construct with the identifier; ``host`` and ``port`` are derived from it. ``host`` is kept
    as written, including its case, and is never resolved here.

    Raises:
        ConfigurationError: if *identifier* is not a valid ``tcp://`` identifier.
    """

    scheme: ClassVar[ConnectionScheme] = ConnectionScheme.TCP

    identifier: str
    """The identifier exactly as given."""
    host: str = field(init=False)
    """The host name or IPv4 address, as written."""
    port: int = field(init=False)
    """The TCP port: the one given, or :data:`DEFAULT_TCP_PORT`."""

    def __post_init__(self) -> None:
        text = _require_scheme(self.identifier, ConnectionScheme.TCP)
        authority = text[len("tcp://") :]
        if any(ch in authority for ch in "/?#@[]"):
            raise _invalid(text, "expected tcp://HOST or tcp://HOST:PORT, with nothing after it")
        host, colon, port_text = authority.partition(":")
        if not host:
            raise _invalid(text, "the host is missing")
        object.__setattr__(self, "host", _validate_host(text, host))
        if not colon or not port_text:
            port = DEFAULT_TCP_PORT
        elif not _PORT.fullmatch(port_text) or not 1 <= int(port_text) <= _MAX_PORT:
            raise _invalid(text, f"the port must be a number from 1 to {_MAX_PORT}")
        else:
            port = int(port_text)
        object.__setattr__(self, "port", port)


def _validate_host(identifier: str, host: str) -> str:
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        pass
    else:
        return host
    if host.replace(".", "").isdigit():
        raise _invalid(identifier, f"{host!r} is not a valid IPv4 address")
    if len(host) > _MAX_HOSTNAME or not _HOSTNAME.fullmatch(host):
        raise _invalid(identifier, f"{host!r} is not a valid IPv4 address or host name")
    return host


@dataclass(frozen=True, slots=True)
class UsbAddress:
    """A USB device: ``usb://0xVVVV:0xPPPP`` or ``usb://0xVVVV:0xPPPP/SERIAL`` (TC-CN-02).

    ``VVVV`` and ``PPPP`` are exactly four hexadecimal digits each, in either case, after a
    lowercase ``0x``. ``SERIAL`` is one or more word characters, dots or hyphens.

    Selection (TC-CN-05), applied by the USB transport, not here:

    - with a serial, only a device whose vendor ID, product ID and serial number all match
      (the serial compared exactly) is used;
    - without a serial, the device is used only if exactly one device matches the vendor and
      product ID. Several matches are an error, never an arbitrary choice.

    Raises:
        ConfigurationError: if *identifier* is not a valid ``usb://`` identifier.
    """

    scheme: ClassVar[ConnectionScheme] = ConnectionScheme.USB

    identifier: str
    """The identifier exactly as given."""
    vendor_id: int = field(init=False)
    """USB vendor ID, 0 to 0xFFFF."""
    product_id: int = field(init=False)
    """USB product ID, 0 to 0xFFFF."""
    serial: str | None = field(init=False)
    """The serial number as written, or ``None`` when none was given."""

    def __post_init__(self) -> None:
        text = _require_scheme(self.identifier, ConnectionScheme.USB)
        match = _USB.fullmatch(text)
        if match is None:
            raise _invalid(
                text,
                "expected usb://0xVVVV:0xPPPP or usb://0xVVVV:0xPPPP/SERIAL, with four "
                "hexadecimal digits after each 0x and a serial of letters, digits, '_', '.' "
                "and '-'",
            )
        vendor, product, serial = match.groups()
        object.__setattr__(self, "vendor_id", int(vendor, 16))
        object.__setattr__(self, "product_id", int(product, 16))
        object.__setattr__(self, "serial", serial)


@dataclass(frozen=True, slots=True)
class DeviceFileAddress:
    """A Linux USB printer device file: ``file:///dev/usb/lpN`` (TC-CN-03).

    ``N`` is one or more ASCII digits. No other path is accepted. The path is not checked for
    existence or access here.

    Raises:
        ConfigurationError: if *identifier* is not a valid ``file://`` identifier.
    """

    scheme: ClassVar[ConnectionScheme] = ConnectionScheme.FILE

    identifier: str
    """The identifier exactly as given."""
    path: PurePosixPath = field(init=False)
    """The device path, for example ``/dev/usb/lp0``."""

    def __post_init__(self) -> None:
        text = _require_scheme(self.identifier, ConnectionScheme.FILE)
        match = _DEVICE_FILE.fullmatch(text)
        if match is None:
            raise _invalid(text, "only file:///dev/usb/lpN device files are accepted")
        object.__setattr__(self, "path", PurePosixPath(match.group(1)))


ConnectionAddress: TypeAlias = TcpAddress | UsbAddress | DeviceFileAddress
"""A parsed connection identifier."""

_ADDRESS_TYPES: dict[str, type[TcpAddress | UsbAddress | DeviceFileAddress]] = {
    ConnectionScheme.TCP.value: TcpAddress,
    ConnectionScheme.USB.value: UsbAddress,
    ConnectionScheme.FILE.value: DeviceFileAddress,
}


def parse_connection(identifier: object) -> ConnectionAddress:
    """Parse a connection identifier into a typed address, without any I/O.

    The scheme is matched exactly and is lowercase. The returned address keeps *identifier*
    verbatim in its ``identifier`` field.

    Raises:
        ConfigurationError: if *identifier* is not a string, contains whitespace, has an
            unsupported scheme, or is malformed for its scheme. The error is raised before any
            communication, so its ``submission`` is ``NOT_STARTED``.
    """
    text = require_identifier(identifier, name="connection identifier", error=ConfigurationError)
    scheme, separator, _ = text.partition("://")
    address_type = _ADDRESS_TYPES.get(scheme) if separator else None
    if address_type is None:
        raise _invalid(text, f"expected {_FORMS}")
    return address_type(text)
