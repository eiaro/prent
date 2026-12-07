"""Connection identifier parsing (TC-CN-01 to TC-CN-04, TC-CN-14).

The accepted and rejected forms follow docs/archive/tusj-compatibility.md §3.4, which records Tusj's
own validation at release/v0.4.0. Parsing is pure: these tests also check that it performs no
name resolution, network, USB or file access.
"""

import builtins
import os
import socket
from pathlib import PurePosixPath

import pytest

from prent import ConfigurationError, PrinterConfig, SubmissionState
from prent.transports import (
    DEFAULT_TCP_PORT,
    ConnectionScheme,
    DeviceFileAddress,
    TcpAddress,
    UsbAddress,
    parse_connection,
)

# --- TCP --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("identifier", "host", "port"),
    [
        ("tcp://10.0.0.5", "10.0.0.5", 9100),
        ("tcp://192.168.1.100:9100", "192.168.1.100", 9100),
        ("tcp://printer.local:9100", "printer.local", 9100),
        ("tcp://printer.example.local:9100", "printer.example.local", 9100),
        ("tcp://Printer-1.Example.LOCAL:515", "Printer-1.Example.LOCAL", 515),
        ("tcp://a", "a", 9100),
        ("tcp://host:1", "host", 1),
        ("tcp://host:65535", "host", 65535),
        ("tcp://host:09100", "host", 9100),
        ("tcp://10.0.0.5:", "10.0.0.5", 9100),
        ("tcp://printer.local:", "printer.local", 9100),
        ("tcp://0.0.0.0", "0.0.0.0", 9100),  # noqa: S104 - parsed only, never bound
        ("tcp://x1.2y", "x1.2y", 9100),
    ],
)
def test_tcp_identifiers_tusj_accepts_are_parsed(identifier: str, host: str, port: int) -> None:
    """TC-CN-01, TC-CN-04, TC-CN-14: tcp://HOST[:PORT], IPv4 or hostname, default port 9100."""
    address = parse_connection(identifier)
    assert isinstance(address, TcpAddress)
    assert address.scheme is ConnectionScheme.TCP
    assert (address.host, address.port) == (host, port)
    assert address.identifier == identifier


def test_default_tcp_port_is_9100() -> None:
    """TC-CN-14: the compatibility default is 9100 and is not written into the identifier."""
    assert DEFAULT_TCP_PORT == 9100
    address = parse_connection("tcp://printer")
    assert address.identifier == "tcp://printer"


def test_hostname_length_limits() -> None:
    """RFC 1123: labels up to 63 characters, names up to 253 characters."""
    label = "a" * 63
    assert parse_connection(f"tcp://{label}.example").host == f"{label}.example"  # type: ignore[union-attr]
    longest = ".".join(["a" * 63] * 3 + ["a" * 61])
    assert len(longest) == 253
    assert parse_connection(f"tcp://{longest}").host == longest  # type: ignore[union-attr]
    with pytest.raises(ConfigurationError):
        parse_connection(f"tcp://{'a' * 64}.example")
    with pytest.raises(ConfigurationError):
        parse_connection(f"tcp://{longest}a")


@pytest.mark.parametrize(
    "identifier",
    [
        "tcp://",
        "tcp://:9100",
        "tcp://300.1.1.1",
        "tcp://1.2.3",
        "tcp://123",
        "tcp://010.0.0.1",
        "tcp://10.0.0.5:99999",
        "tcp://10.0.0.5:0",
        "tcp://10.0.0.5:65536",
        "tcp://10.0.0.5:-1",
        "tcp://10.0.0.5:+80",
        "tcp://10.0.0.5:80a",
        "tcp://10.0.0.5:\u0669\u0661\u0660\u0660",  # Arabic-Indic digits
        "tcp://10.0.0.5:9100:1",
        "tcp://a/b",
        "tcp://host:9100/",
        "tcp://host/path",
        "tcp://[::1]:9100",
        "tcp://::1",
        "tcp://user@host",
        "tcp://host?x=1",
        "tcp://host#x",
        "tcp://-host",
        "tcp://host-",
        "tcp://host_name",
        "tcp://host..local",
        "tcp://host.",
        "tcp://.host",
        "tcp://h\u00f8st",
    ],
)
def test_malformed_tcp_identifiers_are_rejected(identifier: str) -> None:
    """TC-CN-01: invalid hosts and ports raise ConfigurationError before any communication."""
    with pytest.raises(ConfigurationError) as info:
        parse_connection(identifier)
    assert info.value.submission is SubmissionState.NOT_STARTED
    assert repr(identifier) in str(info.value)


# --- USB --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("identifier", "vendor", "product", "serial"),
    [
        ("usb://0x04f9:0x209d", 0x04F9, 0x209D, None),
        ("usb://0x04f9:0x209d/000F1Z401370", 0x04F9, 0x209D, "000F1Z401370"),
        ("usb://0x04F9:0x2042", 0x04F9, 0x2042, None),
        ("usb://0x0000:0xffff/a", 0x0000, 0xFFFF, "a"),
        ("usb://0x04f9:0x2042/ser_1.2-3", 0x04F9, 0x2042, "ser_1.2-3"),
        ("usb://0x04f9:0x2042/S\u00e9rie", 0x04F9, 0x2042, "S\u00e9rie"),
    ],
)
def test_usb_identifiers_are_parsed(
    identifier: str, vendor: int, product: int, serial: str | None
) -> None:
    """TC-CN-02, TC-CN-04: usb://0xVVVV:0xPPPP[/SERIAL], serial matching Tusj's [\\w.-]+."""
    address = parse_connection(identifier)
    assert isinstance(address, UsbAddress)
    assert address.scheme is ConnectionScheme.USB
    assert (address.vendor_id, address.product_id, address.serial) == (vendor, product, serial)
    assert address.identifier == identifier


def test_usb_serial_is_kept_exactly() -> None:
    """TC-CN-05: the serial is the selection key, so it is kept as written (case included)."""
    lower = parse_connection("usb://0x04f9:0x209d/abc")
    upper = parse_connection("usb://0x04f9:0x209d/ABC")
    assert isinstance(lower, UsbAddress)
    assert isinstance(upper, UsbAddress)
    assert lower.serial == "abc"
    assert upper.serial == "ABC"
    assert lower != upper


@pytest.mark.parametrize(
    "identifier",
    [
        "usb://04f9:209d",
        "usb://0X04f9:0x209d",
        "usb://0x4f9:0x209d",
        "usb://0x004f9:0x209d",
        "usb://0x04f9:0x209g",
        "usb://0x04f9",
        "usb://0x04f9:0x209d/",
        "usb://0x04f9:0x209d/a/b",
        "usb://0x04f9:0x209d/ser:ial",
        "usb://0x04f9:0x209d:1",
        "usb://",
    ],
)
def test_malformed_usb_identifiers_are_rejected(identifier: str) -> None:
    """TC-CN-02: Tusj rejects USB IDs without 0x; Prent rejects every malformed form."""
    with pytest.raises(ConfigurationError):
        parse_connection(identifier)


# --- Device files -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("identifier", "path"),
    [("file:///dev/usb/lp0", "/dev/usb/lp0"), ("file:///dev/usb/lp12", "/dev/usb/lp12")],
)
def test_device_file_identifiers_are_parsed(identifier: str, path: str) -> None:
    """TC-CN-03, TC-CN-04: only file:///dev/usb/lpN."""
    address = parse_connection(identifier)
    assert isinstance(address, DeviceFileAddress)
    assert address.scheme is ConnectionScheme.FILE
    assert address.path == PurePosixPath(path)
    assert address.identifier == identifier


@pytest.mark.parametrize(
    "identifier",
    [
        "file:///etc/passwd",
        "file:///dev/usb/lp",
        "file:///dev/usb/lpX",
        "file:///dev/usb/lp0/",
        "file:///dev/usb/../usb/lp0",
        "file://dev/usb/lp0",
        "file:///dev/lp0",
        "file:///dev/usb/lp\u0663",
        "file://localhost/dev/usb/lp0",
    ],
)
def test_other_files_are_rejected(identifier: str) -> None:
    """TC-CN-03: Tusj rejects any other file:// path."""
    with pytest.raises(ConfigurationError):
        parse_connection(identifier)


# --- General ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "identifier",
    [
        "",
        "10.0.0.5",
        "http://10.0.0.5",
        "TCP://10.0.0.5",
        "Usb://0x04f9:0x209d",
        "serial:///dev/ttyS0",
        "tcp:/10.0.0.5",
        " tcp://10.0.0.5",
        "tcp://10.0.0.5 ",
        "tcp://10.0.0.5\n",
        "tcp://10.0.\u00a00.5",
    ],
)
def test_unsupported_schemes_and_forms_are_rejected(identifier: str) -> None:
    """Only tcp://, usb:// and file:// are recognised, in lowercase, without whitespace."""
    with pytest.raises(ConfigurationError):
        parse_connection(identifier)


@pytest.mark.parametrize("identifier", [None, b"tcp://host", 5, ["tcp://host"]])
def test_non_string_identifiers_are_rejected(identifier: object) -> None:
    with pytest.raises(ConfigurationError):
        parse_connection(identifier)


@pytest.mark.parametrize(
    ("address_type", "identifier"),
    [
        (TcpAddress, "usb://0x04f9:0x209d"),
        (UsbAddress, "tcp://10.0.0.5"),
        (DeviceFileAddress, "tcp://10.0.0.5"),
    ],
)
def test_address_types_accept_only_their_own_scheme(
    address_type: type[TcpAddress | UsbAddress | DeviceFileAddress], identifier: str
) -> None:
    with pytest.raises(ConfigurationError):
        address_type(identifier)


def test_addresses_are_derived_from_the_identifier_only() -> None:
    """The parsed fields cannot be given separately, so they always match the identifier."""
    assert TcpAddress("tcp://h:1") == parse_connection("tcp://h:1")
    with pytest.raises(TypeError):
        TcpAddress("tcp://h", host="other")  # type: ignore[call-arg]


def test_addresses_are_immutable_and_hashable() -> None:
    address = parse_connection("tcp://10.0.0.5")
    assert isinstance(address, TcpAddress)
    with pytest.raises(AttributeError):
        address.port = 1  # type: ignore[misc]
    assert hash(address) == hash(parse_connection("tcp://10.0.0.5"))


def test_addresses_compare_by_identifier_not_by_endpoint() -> None:
    """TC-CN-04: identifiers are verbatim; equivalent spellings are not merged."""
    implicit, explicit = parse_connection("tcp://h"), parse_connection("tcp://h:9100")
    assert isinstance(implicit, TcpAddress)
    assert isinstance(explicit, TcpAddress)
    assert (implicit.host, implicit.port) == (explicit.host, explicit.port)
    assert implicit != explicit


def test_printer_config_connection_is_kept_intact() -> None:
    """TC-CN-04: parsing never changes the configured string."""
    connection = "usb://0x04F9:0x209d/000F1Z401370"
    config = PrinterConfig(driver="fake", model="FX-100", media="62", connection=connection)
    address = parse_connection(config.connection)
    assert config.connection == connection
    assert address.identifier is config.connection


def test_parsing_performs_no_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """Parsing does no name resolution, network, USB or file access."""

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("parsing must not perform I/O")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "gethostbyname", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(os, "open", forbidden)
    monkeypatch.setattr(os, "stat", forbidden)
    for identifier in (
        "tcp://printer.example.local:9100",
        "tcp://10.0.0.5",
        "usb://0x04f9:0x209d/000F1Z401370",
        "file:///dev/usb/lp0",
    ):
        parse_connection(identifier)


def test_empty_port_means_the_default_port_and_is_kept_verbatim() -> None:
    """TC-CN-04, TC-CN-14 (maintainer decision D11-PORT): Tusj accepts tcp://HOST: as port
    9100. Prent preserves that meaning without rewriting the identifier."""
    address = parse_connection("tcp://printer.local:")
    assert isinstance(address, TcpAddress)
    assert (address.host, address.port) == ("printer.local", DEFAULT_TCP_PORT)
    assert address.identifier == "tcp://printer.local:"
    assert address != parse_connection("tcp://printer.local")
    config = PrinterConfig(driver="fake", model="FX-100", media="62", connection="tcp://h:")
    assert config.connection == "tcp://h:"


@pytest.mark.parametrize(
    "identifier",
    [
        "tcp://10.0.0.5:\u0669\u0661\u0660\u0660",
        "tcp://10.0.0.5:\uff19\uff11\uff10\uff10",
        "file:///dev/usb/lp\u0663",
        f"tcp://{'a' * 64}",
        f"tcp://printer.{'b' * 64}.local:9100",
    ],
)
def test_approved_exceptions_to_tc_cn_04_are_rejected(identifier: str) -> None:
    """TC-CN-04 approved exceptions (D11-STRICT): Tusj's lenient checks accept these; Prent
    rejects them as malformed. Non-ASCII digits and over-long host name labels."""
    with pytest.raises(ConfigurationError):
        parse_connection(identifier)


@pytest.mark.parametrize("identifier", ["tcp://[::1]", "tcp://[2001:db8::1]:9100", "tcp://::1"])
def test_ipv6_is_not_accepted_yet(identifier: str) -> None:
    """IPv6 is out of scope for this issue; it is rejected explicitly, not misparsed."""
    with pytest.raises(ConfigurationError):
        parse_connection(identifier)
