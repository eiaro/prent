//! Production binary transports and an in-memory transport for tests.

use std::{io, time::Duration};

use crate::{transport::TransportCapabilities, Connection, Error, Transport, TransportFactory};

#[cfg(target_os = "linux")]
mod device_file;
#[cfg(windows)]
mod rfcomm;
mod tcp;
#[cfg(any(target_os = "linux", target_os = "windows", target_os = "macos"))]
pub(crate) mod usb;

pub(crate) const USB_WRITE_LIMIT: usize = 64 * 1024;

/// Opens the native transport corresponding to the connection URI.
#[derive(Clone, Debug, Default)]
pub struct NativeTransportFactory {
    /// Explicit USB interface override for printers with several or vendor-specific interfaces.
    pub usb_interface: Option<u8>,
    /// On Linux, allow detaching the selected interface's kernel driver for the connection.
    pub detach_usb_kernel_driver: bool,
}

impl TransportFactory for NativeTransportFactory {
    fn open(
        &self,
        connection: &Connection,
        timeout: Duration,
    ) -> Result<Box<dyn Transport>, Error> {
        positive(timeout).map_err(Error::Transport)?;
        let transport: io::Result<Box<dyn Transport>> = match connection {
            #[cfg(windows)]
            Connection::Rfcomm(port) => rfcomm::open(*port, timeout),
            Connection::Tcp { host, port } => {
                tcp::TcpTransport::open(connection, host, port.get(), timeout)
                    .map(|transport| Box::new(transport) as Box<dyn Transport>)
            }
            #[cfg(any(target_os = "linux", target_os = "windows", target_os = "macos"))]
            Connection::Usb { .. } | Connection::UsbLocation { .. } => {
                usb::UsbTransport::open(connection, self, timeout)
                    .map(|transport| Box::new(transport) as Box<dyn Transport>)
            }
            #[cfg(target_os = "linux")]
            Connection::DeviceFile(path) => device_file::DeviceFile::open(connection, path)
                .map(|transport| Box::new(transport) as Box<dyn Transport>),
            _ => Err(io::Error::new(
                io::ErrorKind::Unsupported,
                "no native transport for this endpoint on this platform",
            )),
        };
        transport.map_err(Error::Transport)
    }
}

fn positive(timeout: Duration) -> io::Result<Duration> {
    if timeout.is_zero() {
        return Err(io::ErrorKind::TimedOut.into());
    }
    Ok(timeout)
}

#[derive(Debug, Default)]
pub struct MemoryTransport {
    reads: io::Cursor<Vec<u8>>,
    written: Vec<u8>,
}

impl MemoryTransport {
    pub fn with_response(response: Vec<u8>) -> Self {
        Self {
            reads: io::Cursor::new(response),
            written: Vec::new(),
        }
    }

    pub fn written(&self) -> &[u8] {
        &self.written
    }
}

impl Transport for MemoryTransport {
    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities { readable: true }
    }

    fn write(&mut self, bytes: &[u8], _: Duration) -> io::Result<usize> {
        self.written.extend_from_slice(bytes);
        Ok(bytes.len())
    }

    fn read(&mut self, buffer: &mut [u8], _: Duration) -> io::Result<usize> {
        io::Read::read(&mut self.reads, buffer)
    }
}
