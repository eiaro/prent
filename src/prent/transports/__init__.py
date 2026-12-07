"""Transports: protocol-independent byte pipes, connection parsing and job transmission.

This package depends only on :mod:`prent.core` and the standard library. It contains the
transport contract, connection-identifier parsing, the job-level :class:`Transmission` tracker,
the raw TCP transport (:mod:`prent.transports.tcp`), the Linux device-file transport
(:mod:`prent.transports.device_file`), the USB transport (:mod:`prent.transports.usb`, which
imports the optional PyUSB package only when a transport is constructed),
:func:`default_transport_factory`, which selects one of them from the connection scheme, and, in
:mod:`prent.transports.mock`, a scriptable mock transport for tests.

See ``docs/developer/transport-development.md``.
"""

from prent.transports.base import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    DEFAULT_WRITE_TIMEOUT,
    PollableTransport,
    ReadableTransport,
    Transport,
    TransportCapabilities,
    TransportFactory,
    TransportTimeouts,
    require_readable,
)
from prent.transports.connection import (
    DEFAULT_TCP_PORT,
    ConnectionAddress,
    ConnectionScheme,
    DeviceFileAddress,
    TcpAddress,
    UsbAddress,
    parse_connection,
)
from prent.transports.device_file import DeviceFileTransport, device_file_transport_factory
from prent.transports.factory import default_transport_factory
from prent.transports.tcp import TcpTransport, tcp_transport_factory
from prent.transports.transmission import Transmission
from prent.transports.usb import UsbTransport, usb_transport_factory

__all__ = [
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_READ_TIMEOUT",
    "DEFAULT_TCP_PORT",
    "DEFAULT_WRITE_TIMEOUT",
    "ConnectionAddress",
    "ConnectionScheme",
    "DeviceFileAddress",
    "DeviceFileTransport",
    "PollableTransport",
    "ReadableTransport",
    "TcpAddress",
    "TcpTransport",
    "Transmission",
    "Transport",
    "TransportCapabilities",
    "TransportFactory",
    "TransportTimeouts",
    "UsbAddress",
    "UsbTransport",
    "default_transport_factory",
    "device_file_transport_factory",
    "parse_connection",
    "require_readable",
    "tcp_transport_factory",
    "usb_transport_factory",
]
