//! Printer discovery and evidence-based driver identification.

use std::{
    net::{IpAddr, SocketAddr},
    num::NonZeroU16,
    sync::Arc,
    time::Duration,
};

#[cfg(feature = "native-discovery")]
mod native;
#[cfg(feature = "native-discovery")]
mod network;
#[cfg(feature = "native-discovery")]
pub use native::{DiscoveryReport, NativeDiscovery, SnmpOptions};

use crate::{Connection, DriverRegistry, Error, Printer, PrinterBuilder};

/// A socket address without a port is not a printer endpoint.
fn tcp_endpoint(address: SocketAddr) -> Option<Connection> {
    let port = NonZeroU16::new(address.port())?;
    let host = match address {
        SocketAddr::V6(address) if address.scope_id() != 0 => {
            format!("{}%{}", address.ip(), address.scope_id())
        }
        address => address.ip().to_string(),
    };
    Some(Connection::Tcp { host, port })
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum DiscoveryTransport {
    Usb,
    Tcp,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct NetworkScope {
    pub address: IpAddr,
    pub prefix_length: u8,
}

impl std::str::FromStr for NetworkScope {
    type Err = Error;

    fn from_str(cidr: &str) -> Result<Self, Self::Err> {
        let invalid = || Error::InvalidConfiguration("network CIDR");
        let (address, prefix) = cidr.split_once('/').ok_or_else(invalid)?;
        let address: IpAddr = address.parse().map_err(|_| invalid())?;
        let prefix_length = prefix.parse().map_err(|_| invalid())?;
        if prefix_length > if address.is_ipv4() { 32 } else { 128 } {
            return Err(invalid());
        }
        Ok(Self {
            address,
            prefix_length,
        })
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DiscoveryOptions {
    pub transport: Option<DiscoveryTransport>,
    /// Explicit scope for active TCP endpoint scans.
    pub network: Option<NetworkScope>,
    pub timeout: Duration,
}

impl Default for DiscoveryOptions {
    fn default() -> Self {
        Self {
            transport: None,
            network: None,
            timeout: Duration::from_secs(3),
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum DiscoveryEvidence {
    UsbDescriptor {
        manufacturer: Option<String>,
        product: Option<String>,
    },
    DnsSd {
        service_type: String,
        txt: Vec<(String, String)>,
    },
    OpenTcpPort,
    UsbInterfaces {
        bus: String,
        address: u8,
        serial: Option<String>,
        interfaces: Vec<UsbInterface>,
    },
    AdvertisedService {
        instance: String,
        hostname: String,
        addresses: Vec<SocketAddr>,
        raw: bool,
    },
    NetworkIdentity {
        manufacturer: Option<String>,
        model: Option<String>,
        serial: Option<String>,
        printer_name: Option<String>,
    },
    Snmp {
        object_id: Option<String>,
        description: Option<String>,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct UsbInterface {
    pub number: u8,
    pub class: u8,
    pub subclass: u8,
    pub protocol: u8,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DeviceCandidate {
    pub connection: Connection,
    pub evidence: Vec<DiscoveryEvidence>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct IdentifiedModel {
    pub driver_id: String,
    pub model_id: String,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DiscoveredPrinter {
    pub device: DeviceCandidate,
    /// Empty when evidence is insufficient or multiple drivers claim the device.
    pub identity: Option<IdentifiedModel>,
    pub manufacturer: Option<String>,
    /// Implemented transport endpoints; empty for unsupported advertised services.
    pub endpoints: Vec<Connection>,
}

impl DiscoveredPrinter {
    /// Supplies identity and the first usable connection. The caller supplies media.
    pub fn printer_builder(&self, registry: Arc<DriverRegistry>) -> Option<PrinterBuilder> {
        let identity = self.identity.as_ref()?;
        Some(
            Printer::builder()
                .registry(registry)
                .driver(&identity.driver_id)
                .model(&identity.model_id)
                .endpoint(self.endpoints.first()?.clone()),
        )
    }
    pub fn transport(&self) -> Option<DiscoveryTransport> {
        match self.device.connection {
            Connection::Usb { .. } | Connection::UsbLocation { .. } => {
                Some(DiscoveryTransport::Usb)
            }
            Connection::Tcp { .. } => Some(DiscoveryTransport::Tcp),
            _ => None,
        }
    }

    pub fn hostname(&self) -> Option<&str> {
        self.device
            .evidence
            .iter()
            .find_map(|entry| match entry {
                DiscoveryEvidence::AdvertisedService { hostname, .. } => Some(hostname.as_str()),
                _ => None,
            })
            .or_else(|| match &self.device.connection {
                Connection::Tcp { host, .. }
                    if !host.contains(':') && host.parse::<IpAddr>().is_err() =>
                {
                    Some(host.as_str())
                }
                _ => None,
            })
    }

    pub fn serial_number(&self) -> Option<&str> {
        if let Connection::Usb {
            serial: Some(serial),
            ..
        } = &self.device.connection
        {
            return Some(serial);
        }
        let mut serials = self.device.evidence.iter().filter_map(|entry| match entry {
            DiscoveryEvidence::UsbInterfaces { serial, .. }
            | DiscoveryEvidence::NetworkIdentity { serial, .. } => serial.as_deref(),
            _ => None,
        });
        let first = serials.next()?;
        serials.all(|serial| serial == first).then_some(first)
    }
}

/// Collects device evidence within the discovery timeout. Providers never submit jobs.
pub trait DiscoveryProvider {
    fn enumerate(&self, options: &DiscoveryOptions) -> Result<Vec<DeviceCandidate>, Error>;
}

pub fn discover(
    registry: &DriverRegistry,
    provider: &dyn DiscoveryProvider,
    options: &DiscoveryOptions,
) -> Result<Vec<DiscoveredPrinter>, Error> {
    validate(options)?;
    Ok(provider
        .enumerate(options)?
        .into_iter()
        .map(|device| identify(registry, device))
        .collect())
}

fn validate(options: &DiscoveryOptions) -> Result<(), Error> {
    if options.timeout.is_zero() {
        return Err(Error::InvalidConfiguration("discovery timeout"));
    }
    if options.network.is_some_and(|scope| {
        scope.prefix_length > if scope.address.is_ipv4() { 32 } else { 128 }
            || options.transport == Some(DiscoveryTransport::Usb)
    }) {
        return Err(Error::InvalidConfiguration("discovery network scope"));
    }
    Ok(())
}

fn identify(registry: &DriverRegistry, device: DeviceCandidate) -> DiscoveredPrinter {
    let mut matches = registry.drivers().filter_map(|driver| {
        let model = driver.identify(&device)?;
        let profile = driver.models().iter().find(|profile| profile.id == model)?;
        Some((
            IdentifiedModel {
                driver_id: driver.id().into(),
                model_id: model.into(),
            },
            profile.manufacturer.clone(),
        ))
    });
    let (identity, manufacturer) = if device
        .evidence
        .iter()
        .all(|item| *item == DiscoveryEvidence::OpenTcpPort)
    {
        (None, None)
    } else if let Some((identity, manufacturer)) =
        matches.next().filter(|_| matches.next().is_none())
    {
        (Some(identity), Some(manufacturer))
    } else {
        (None, None)
    };
    let manufacturer = manufacturer.or_else(|| {
        let mut names = device.evidence.iter().filter_map(|item| match item {
            DiscoveryEvidence::UsbDescriptor { manufacturer, .. }
            | DiscoveryEvidence::NetworkIdentity { manufacturer, .. } => manufacturer.as_ref(),
            _ => None,
        });
        let first = names.next()?;
        names
            .all(|name| first.eq_ignore_ascii_case(name))
            .then(|| first.clone())
    });
    let mut endpoints = match &device.connection {
        Connection::NetworkService { .. } => vec![],
        connection => vec![connection.clone()],
    };
    if matches!(device.connection, Connection::Tcp { .. }) {
        for item in &device.evidence {
            if let DiscoveryEvidence::AdvertisedService {
                addresses,
                raw: true,
                ..
            } = item
            {
                for connection in addresses.iter().copied().filter_map(tcp_endpoint) {
                    if !endpoints.contains(&connection) {
                        endpoints.push(connection);
                    }
                }
            }
        }
    }
    DiscoveredPrinter {
        device,
        identity,
        manufacturer,
        endpoints,
    }
}
