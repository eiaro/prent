"""The default transport factory: the built-in transport for each connection scheme.

:func:`default_transport_factory` is a :class:`~prent.transports.TransportFactory` that selects
the transport from the scheme of a parsed connection address and delegates to that transport's
own factory. It performs no I/O and knows no printer command language. Drivers use it as their
default factory; tests inject :class:`~prent.transports.mock.MockTransportFactory` instead.

==================  =====================================================================
Scheme              Factory
==================  =====================================================================
``tcp://``          :func:`~prent.transports.tcp_transport_factory`
``usb://``          :func:`~prent.transports.usb_transport_factory` (needs ``prent[usb]``)
``file://``         :func:`~prent.transports.device_file_transport_factory` (Linux only)
==================  =====================================================================
"""

from __future__ import annotations

from prent.transports.base import Transport, TransportTimeouts
from prent.transports.connection import (
    ConnectionAddress,
    DeviceFileAddress,
    TcpAddress,
    UsbAddress,
)
from prent.transports.device_file import device_file_transport_factory
from prent.transports.tcp import tcp_transport_factory
from prent.transports.usb import usb_transport_factory

__all__ = ["default_transport_factory"]


def default_transport_factory(address: ConnectionAddress, timeouts: TransportTimeouts) -> Transport:
    """Return a new, unopened built-in transport for *address*. No I/O.

    Raises:
        ConfigurationError: if the selected transport cannot serve the address here, for
            example ``usb://`` without PyUSB or ``file://`` outside Linux (``NOT_STARTED``).
        TypeError: if *address* is not a parsed connection address, or *timeouts* is not a
            :class:`~prent.transports.TransportTimeouts`.
    """
    if isinstance(address, TcpAddress):
        return tcp_transport_factory(address, timeouts)
    if isinstance(address, UsbAddress):
        return usb_transport_factory(address, timeouts)
    if isinstance(address, DeviceFileAddress):
        return device_file_transport_factory(address, timeouts)
    raise TypeError(f"address must be a parsed connection address, got {address!r}")
