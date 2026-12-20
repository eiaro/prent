use std::{io, num::NonZeroU16, path::PathBuf, time::Duration};

use crate::Error;

#[derive(Clone, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum Connection {
    Tcp {
        host: String,
        port: NonZeroU16,
    },
    Usb {
        vendor_id: u16,
        product_id: u16,
        serial: Option<String>,
    },
    /// A session-local USB address for a device without an unambiguous serial number.
    UsbLocation {
        vendor_id: u16,
        product_id: u16,
        bus: String,
        address: u8,
    },
    DeviceFile(PathBuf),
    /// Paired Bluetooth Classic outgoing serial port on Windows.
    Rfcomm(NonZeroU16),
    /// An advertised service whose protocol is not implemented as a print transport.
    NetworkService {
        instance: String,
        service_type: String,
        hostname: String,
        port: NonZeroU16,
    },
}

impl Connection {
    /// Parses Prent connection identifiers without opening a connection.
    pub fn parse(uri: &str) -> Result<Self, Error> {
        let invalid = Error::InvalidConfiguration("connection URI");
        let (scheme, address) = uri.split_once("://").ok_or(invalid)?;
        let invalid = || Error::InvalidConfiguration("connection URI");
        match scheme {
            "rfcomm" => {
                let port = address.strip_prefix("COM").ok_or_else(invalid)?;
                if !port.bytes().all(|c| c.is_ascii_digit()) {
                    return Err(invalid());
                }
                Ok(Self::Rfcomm(port.parse().map_err(|_| invalid())?))
            }
            "tcp" => {
                let (host, port) = address.rsplit_once(':').ok_or_else(invalid)?;
                let host = if let Some(bracketed) = host.strip_prefix('[') {
                    let host = bracketed.strip_suffix(']').ok_or_else(invalid)?;
                    let ip = host.split_once('%').map_or(host, |(ip, zone)| {
                        if zone.parse::<u32>().is_ok() {
                            ip
                        } else {
                            host
                        }
                    });
                    ip.parse::<std::net::Ipv6Addr>().map_err(|_| invalid())?;
                    host
                } else {
                    if !host
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b".-_".contains(&c))
                    {
                        return Err(invalid());
                    }
                    host
                };
                if host.is_empty() {
                    return Err(invalid());
                }
                let port = port.parse().map_err(|_| invalid())?;
                Ok(Self::Tcp {
                    host: host.into(),
                    port,
                })
            }
            "usb" => {
                let (ids, serial) = match address.split_once('/') {
                    Some((ids, serial)) if !serial.is_empty() && !serial.contains('/') => {
                        (ids, Some(serial.to_owned()))
                    }
                    Some(_) => return Err(invalid()),
                    None => (address, None),
                };
                let (vendor, product) = ids.split_once(':').ok_or_else(invalid)?;
                let parse_id = |id: &str| {
                    let hex = id
                        .strip_prefix("0x")
                        .or_else(|| id.strip_prefix("0X"))
                        .ok_or_else(invalid)?;
                    if hex.is_empty()
                        || hex.len() > 4
                        || !hex.bytes().all(|c| c.is_ascii_hexdigit())
                    {
                        return Err(invalid());
                    }
                    u16::from_str_radix(hex, 16).map_err(|_| invalid())
                };
                let (vendor_id, product_id) = (parse_id(vendor)?, parse_id(product)?);
                if let Some(location) = serial.as_deref().and_then(|value| value.strip_prefix('@'))
                {
                    let (bus, address) = location.split_once(':').ok_or_else(invalid)?;
                    let (_, remainder) = bus.as_bytes().as_chunks::<2>();
                    if bus.is_empty()
                        || !remainder.is_empty()
                        || !bus.bytes().all(|c| c.is_ascii_hexdigit())
                    {
                        return Err(invalid());
                    }
                    let bus = (0..bus.len())
                        .step_by(2)
                        .map(|index| u8::from_str_radix(&bus[index..index + 2], 16))
                        .collect::<Result<Vec<_>, _>>()
                        .map_err(|_| invalid())?;
                    let bus = String::from_utf8(bus).map_err(|_| invalid())?;
                    Ok(Self::UsbLocation {
                        vendor_id,
                        product_id,
                        bus,
                        address: address.parse().map_err(|_| invalid())?,
                    })
                } else {
                    Ok(Self::Usb {
                        vendor_id,
                        product_id,
                        serial,
                    })
                }
            }
            "file" if address.starts_with('/') && address.len() > 1 && !address.contains('\0') => {
                Ok(Self::DeviceFile(address.into()))
            }
            _ => Err(invalid()),
        }
    }
    /// Returns the configured USB vendor and product IDs.
    pub fn usb_ids(&self) -> Option<(u16, u16)> {
        match self {
            Self::Usb {
                vendor_id,
                product_id,
                ..
            }
            | Self::UsbLocation {
                vendor_id,
                product_id,
                ..
            } => Some((*vendor_id, *product_id)),
            _ => None,
        }
    }

    /// A round-trippable URI for implemented transport endpoints.
    pub fn uri(&self) -> Option<String> {
        match self {
            Self::Tcp { host, port } if host.contains(':') => {
                Some(format!("tcp://[{host}]:{port}"))
            }
            Self::Tcp { host, port } => Some(format!("tcp://{host}:{port}")),
            Self::Usb {
                vendor_id,
                product_id,
                serial,
            } => {
                let mut uri = format!("usb://0x{vendor_id:04x}:0x{product_id:04x}");
                if let Some(serial) = serial {
                    if serial.is_empty() || serial.contains('/') || serial.starts_with('@') {
                        return None;
                    }
                    uri.push('/');
                    uri.push_str(serial);
                }
                Some(uri)
            }
            Self::UsbLocation {
                vendor_id,
                product_id,
                bus,
                address,
            } => {
                use std::fmt::Write;
                let mut uri = format!("usb://0x{vendor_id:04x}:0x{product_id:04x}/@");
                for byte in bus.bytes() {
                    write!(uri, "{byte:02x}").expect("writing to String cannot fail");
                }
                Some(format!("{uri}:{address}"))
            }
            Self::Rfcomm(port) => Some(format!("rfcomm://COM{port}")),
            Self::DeviceFile(path) => Some(format!("file://{}", path.to_str()?)),
            Self::NetworkService { .. } => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TransportCapabilities {
    pub readable: bool,
}

/// An open binary connection. Implementors release all resources on drop.
pub trait Transport {
    /// USB Printer Class GET_PORT_STATUS on the claimed interface.
    /// The default returns [io::ErrorKind::Unsupported] without performing I/O.
    fn usb_port_status(&mut self, _timeout: Duration) -> io::Result<u8> {
        Err(io::ErrorKind::Unsupported.into())
    }

    fn capabilities(&self) -> TransportCapabilities;
    /// The configured endpoint, when known to the caller.
    fn connection(&self) -> Option<&Connection> {
        None
    }
    /// A successful write returns the number of bytes accepted, which may be partial.
    fn write(&mut self, bytes: &[u8], timeout: Duration) -> io::Result<usize>;
    /// A successful read returns up to the supplied buffer length. Zero indicates EOF.
    fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize>;
}

/// Opens a new connection within the supplied timeout. No submission takes place here.
pub trait TransportFactory: Send + Sync {
    fn open(&self, connection: &Connection, timeout: Duration)
        -> Result<Box<dyn Transport>, Error>;
}

/// Maximum interval without accepted print data or printer progress.
pub const PRINT_PROGRESS_TIMEOUT: Duration = Duration::from_secs(30);

/// Writes the entire buffer with a per-call I/O timeout and a rolling progress
/// deadline. A failed write is returned immediately because it may have sent bytes.
pub fn write_all(
    transport: &mut dyn Transport,
    bytes: &[u8],
    timeout: Duration,
) -> Result<(), Error> {
    write_with_clock(transport, bytes, timeout, std::time::Instant::now)
}

fn write_with_clock(
    transport: &mut dyn Transport,
    mut bytes: &[u8],
    timeout: Duration,
    now: impl Fn() -> std::time::Instant,
) -> Result<(), Error> {
    let mut progress = now();
    while !bytes.is_empty() {
        let remaining = timeout.min(PRINT_PROGRESS_TIMEOUT.saturating_sub(now() - progress));
        if remaining.is_zero() {
            return Err(Error::Transport(io::ErrorKind::TimedOut.into()));
        }
        let written = transport
            .write(bytes, remaining)
            .map_err(Error::Transport)?;
        if written == 0 {
            return Err(Error::Transport(io::ErrorKind::WriteZero.into()));
        }
        bytes = bytes.get(written..).ok_or_else(|| {
            Error::Transport(io::Error::new(
                io::ErrorKind::InvalidData,
                "invalid transport write count",
            ))
        })?;
        progress = now();
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::{cell::Cell, time::Instant};

    use super::*;

    #[test]
    fn partial_writes_refresh_progress_without_extending_each_io_call() {
        struct Writer<'a>(&'a Cell<Instant>);

        impl Transport for Writer<'_> {
            fn capabilities(&self) -> TransportCapabilities {
                TransportCapabilities { readable: false }
            }
            fn write(&mut self, _: &[u8], timeout: Duration) -> io::Result<usize> {
                assert_eq!(timeout, Duration::from_secs(5));
                self.0.set(self.0.get() + Duration::from_secs(4));
                Ok(1)
            }
            fn read(&mut self, _: &mut [u8], _: Duration) -> io::Result<usize> {
                unreachable!("writer should never read")
            }
        }

        let start = Instant::now();
        let clock = Cell::new(start);
        write_with_clock(
            &mut Writer(&clock),
            &[0; 10],
            Duration::from_secs(5),
            || clock.get(),
        )
        .unwrap();
        assert_eq!(clock.get() - start, Duration::from_secs(40));
    }
}
