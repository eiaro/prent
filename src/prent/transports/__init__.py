"""Transports: protocol-independent byte pipes, connection parsing and job transmission.

This package depends only on :mod:`prent.core` and the standard library. It contains the
transport contract, connection-identifier parsing, the job-level :class:`Transmission` tracker
and, in :mod:`prent.transports.mock`, a scriptable mock transport for tests.

No concrete TCP, USB or device-file transport is implemented yet (ROADMAP M3). See
``docs/transport-development.md``.
"""

from prent.transports.base import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    DEFAULT_WRITE_TIMEOUT,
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
from prent.transports.transmission import Transmission

__all__ = [
    "DEFAULT_CONNECT_TIMEOUT",
    "DEFAULT_READ_TIMEOUT",
    "DEFAULT_TCP_PORT",
    "DEFAULT_WRITE_TIMEOUT",
    "ConnectionAddress",
    "ConnectionScheme",
    "DeviceFileAddress",
    "ReadableTransport",
    "TcpAddress",
    "Transmission",
    "Transport",
    "TransportCapabilities",
    "TransportFactory",
    "TransportTimeouts",
    "UsbAddress",
    "parse_connection",
    "require_readable",
]
