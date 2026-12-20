use std::{
    net::Ipv4Addr,
    num::NonZeroU16,
    time::{Duration, Instant},
};

use crate::{DriverRegistry, Error};

use super::{
    identify, network, validate, DeviceCandidate, DiscoveredPrinter, DiscoveryOptions,
    DiscoveryTransport,
};

/// Optional read-only SNMPv2c identification for discovered raw TCP endpoints.
#[derive(Clone)]
pub struct SnmpOptions {
    pub community: Vec<u8>,
    pub port: NonZeroU16,
    pub timeout: Duration,
}

impl SnmpOptions {
    pub fn new(community: impl Into<Vec<u8>>) -> Self {
        Self {
            community: community.into(),
            port: NonZeroU16::new(161).unwrap(),
            timeout: Duration::from_millis(250),
        }
    }
}

/// Native discovery settings. Active TCP probing is only used with an explicit IPv4 scope.
pub struct NativeDiscovery {
    pub ports: Vec<NonZeroU16>,
    /// Browse local printer service advertisements. Defaults to whether the `mdns`
    /// feature is enabled, which Cargo feature unification can change. Set it
    /// explicitly when discovery behavior must be deterministic.
    pub mdns: bool,
    /// Worker limit (1–64) shared by TCP scans and SNMP identification.
    pub concurrency: usize,
    pub probe_timeout: Duration,
    /// Requires the `snmp` feature. Disabled by default.
    pub snmp: Option<SnmpOptions>,
}

impl Default for NativeDiscovery {
    fn default() -> Self {
        Self {
            ports: vec![NonZeroU16::new(9100).unwrap()],
            mdns: cfg!(feature = "mdns"),
            concurrency: 32,
            probe_timeout: Duration::from_millis(250),
            snmp: None,
        }
    }
}

pub struct DiscoveryReport {
    pub printers: Vec<DiscoveredPrinter>,
    /// Source failures that did not prevent the other sources from returning results.
    pub warnings: Vec<String>,
}

impl NativeDiscovery {
    /// Enumerates printers. A driver filter retains only devices identified by that driver.
    pub fn discover(
        &self,
        registry: &DriverRegistry,
        options: &DiscoveryOptions,
        driver: Option<&str>,
    ) -> Result<DiscoveryReport, Error> {
        validate(options)?;
        if let Some(id) = driver {
            if !registry.drivers().any(|registered| registered.id() == id) {
                return Err(Error::DriverNotFound(id.into()));
            }
        }

        let usb = options.transport != Some(DiscoveryTransport::Tcp);
        let tcp = options.transport != Some(DiscoveryTransport::Usb);
        if tcp && self.mdns && !cfg!(feature = "mdns") {
            return Err(Error::InvalidConfiguration(
                "mDNS requires the mdns feature",
            ));
        }
        if tcp && self.snmp.is_some() && !cfg!(feature = "snmp") {
            return Err(Error::InvalidConfiguration(
                "SNMP requires the snmp feature",
            ));
        }
        let targets = if tcp {
            network::targets(options.network, &self.ports)?
        } else {
            vec![]
        };
        if tcp
            && (!(1..=64).contains(&self.concurrency)
                || self.probe_timeout.is_zero()
                || self.snmp.as_ref().is_some_and(|snmp| {
                    snmp.community.is_empty()
                        || snmp.community.len() > 255
                        || snmp.timeout.is_zero()
                }))
        {
            return Err(Error::InvalidConfiguration("network discovery settings"));
        }
        let start = Instant::now();
        let (usb_devices, network) = std::thread::scope(|scope| {
            let network = tcp
                .then(|| scope.spawn(|| network::discover(self, start, options.timeout, &targets)));
            let usb_devices =
                usb.then(|| usb_candidates(options.timeout.saturating_sub(start.elapsed())));
            (
                usb_devices,
                network.map(|worker| worker.join().expect("network discovery worker panicked")),
            )
        });
        let (mut candidates, mut warnings) = network.unwrap_or_default();
        match usb_devices {
            Some(Ok(devices)) => candidates.extend(devices),
            Some(Err(error)) => warnings.push(format!("USB enumeration: {error}")),
            None => {}
        }
        let mut printers: Vec<_> = candidates
            .into_iter()
            .map(|device| identify(registry, device))
            .filter(is_printer)
            .collect();
        link_usb_and_network(&mut printers);
        if let Some(id) = driver {
            printers.retain(|printer| {
                printer
                    .identity
                    .as_ref()
                    .is_some_and(|model| model.driver_id == id)
            });
        }
        Ok(DiscoveryReport { printers, warnings })
    }
}

fn link_usb_and_network(printers: &mut Vec<DiscoveredPrinter>) {
    let same_identity = |a: &DiscoveredPrinter, b: &DiscoveredPrinter| {
        a.identity.is_some()
            && a.identity == b.identity
            && a.serial_number()
                .zip(b.serial_number())
                .is_some_and(|(a, b)| a == b)
    };
    let mut index = 0;
    while index < printers.len() {
        if printers[index].transport() != Some(DiscoveryTransport::Usb) {
            index += 1;
            continue;
        }

        let network = {
            let usb = &printers[index];
            if printers
                .iter()
                .filter(|other| {
                    other.transport() == Some(DiscoveryTransport::Usb) && same_identity(usb, other)
                })
                .count()
                != 1
            {
                index += 1;
                continue;
            }
            let mut network = printers.iter().enumerate().filter(|(_, other)| {
                other.transport() == Some(DiscoveryTransport::Tcp) && same_identity(usb, other)
            });
            network
                .next()
                .filter(|_| network.next().is_none())
                .map(|(index, _)| index)
        };
        if let Some(network) = network {
            let other = printers.remove(network);
            if network < index {
                index -= 1;
            }
            let usb = &mut printers[index];
            usb.endpoints.extend(other.endpoints);
            usb.device.evidence.extend(other.device.evidence);
        }
        index += 1;
    }
}

fn is_printer(printer: &DiscoveredPrinter) -> bool {
    use super::DiscoveryEvidence;
    printer.device.connection.usb_ids().is_none()
        || printer.identity.is_some()
        || printer.device.evidence.iter().any(|evidence| {
            matches!(
                evidence,
                DiscoveryEvidence::UsbInterfaces { interfaces, .. }
                    if interfaces.iter().any(|interface| interface.class == 7)
            )
        })
}

#[cfg(any(target_os = "linux", target_os = "windows", target_os = "macos"))]
fn usb_candidates(timeout: Duration) -> std::io::Result<Vec<DeviceCandidate>> {
    use super::{DiscoveryEvidence, UsbInterface};
    use crate::Connection;

    let devices = crate::transports::usb::enumerate(timeout)?;
    Ok(devices
        .iter()
        .map(|device| {
            let vendor_id = device.vendor_id();
            let product_id = device.product_id();
            let serial = device
                .serial_number()
                .filter(|serial| !serial.is_empty())
                .map(str::to_owned);
            let bus = device.bus_id().to_owned();
            let address = device.device_address();
            let interfaces = device
                .interfaces()
                .map(|interface| UsbInterface {
                    number: interface.interface_number(),
                    class: interface.class(),
                    subclass: interface.subclass(),
                    protocol: interface.protocol(),
                })
                .collect();
            let by_serial = Connection::Usb {
                vendor_id,
                product_id,
                serial: serial.clone(),
            };
            let connection = if serial.is_some()
                && by_serial.uri().is_some()
                && devices
                    .iter()
                    .filter(|other| {
                        other.vendor_id() == vendor_id
                            && other.product_id() == product_id
                            && other.serial_number() == serial.as_deref()
                    })
                    .count()
                    == 1
            {
                by_serial
            } else {
                Connection::UsbLocation {
                    vendor_id,
                    product_id,
                    bus: bus.clone(),
                    address,
                }
            };
            DeviceCandidate {
                connection,
                evidence: vec![
                    DiscoveryEvidence::UsbDescriptor {
                        manufacturer: device.manufacturer_string().map(str::to_owned),
                        product: device.product_string().map(str::to_owned),
                    },
                    DiscoveryEvidence::UsbInterfaces {
                        bus,
                        address,
                        serial,
                        interfaces,
                    },
                ],
            }
        })
        .collect())
}

#[cfg(not(any(target_os = "linux", target_os = "windows", target_os = "macos")))]
fn usb_candidates(_: Duration) -> std::io::Result<Vec<DeviceCandidate>> {
    Err(std::io::Error::new(
        std::io::ErrorKind::Unsupported,
        "USB discovery is unsupported on this platform",
    ))
}

pub(super) fn scan_bounds(address: Ipv4Addr, prefix: u8) -> (u32, u32) {
    let mask = u32::MAX.checked_shl(u32::from(32 - prefix)).unwrap_or(0);
    let network = u32::from(address) & mask;
    let end = network | !mask;
    if prefix <= 30 {
        (network + 1, end - 1)
    } else {
        (network, end)
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;

    use super::super::DiscoveryEvidence;
    use super::*;
    use crate::drivers::brother_ql::BrotherQlRasterDriver;
    use crate::Connection;

    #[test]
    fn links_only_unique_usb_and_network_serial_matches() {
        let mut registry = DriverRegistry::new();
        registry.register(Arc::new(BrotherQlRasterDriver)).unwrap();
        let usb = |address| {
            identify(
                &registry,
                DeviceCandidate {
                    connection: Connection::UsbLocation {
                        vendor_id: 0x04f9,
                        product_id: 0x2042,
                        bus: "1".into(),
                        address,
                    },
                    evidence: vec![DiscoveryEvidence::UsbInterfaces {
                        bus: "1".into(),
                        address,
                        serial: Some("SERIAL".into()),
                        interfaces: vec![],
                    }],
                },
            )
        };
        let tcp = || {
            identify(
                &registry,
                DeviceCandidate {
                    connection: Connection::parse("tcp://192.0.2.4:9100").unwrap(),
                    evidence: vec![DiscoveryEvidence::NetworkIdentity {
                        manufacturer: Some("Brother".into()),
                        model: Some("QL-700".into()),
                        serial: Some("SERIAL".into()),
                        printer_name: None,
                    }],
                },
            )
        };
        let mut one = vec![tcp(), usb(1)];
        link_usb_and_network(&mut one);
        assert_eq!(one.len(), 1);
        assert_eq!(one[0].transport(), Some(DiscoveryTransport::Usb));
        assert_eq!(one[0].endpoints.len(), 2);

        let mut ambiguous = vec![usb(1), usb(2), tcp()];
        link_usb_and_network(&mut ambiguous);
        assert_eq!(ambiguous.len(), 3);
    }
}
