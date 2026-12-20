#[cfg(feature = "snmp")]
use super::SnmpOptions;
#[cfg(feature = "mdns")]
use mdns_sd::{ResolvedService, ScopedIp, ServiceDaemon, ServiceEvent};
#[cfg(feature = "snmp")]
use snmp2::{Oid, SyncSession, Value};
#[cfg(any(feature = "mdns", feature = "snmp"))]
use std::collections::BTreeMap;
#[cfg(feature = "mdns")]
use std::net::SocketAddrV6;
use std::{
    collections::BTreeSet,
    net::{IpAddr, Ipv4Addr, SocketAddr, TcpStream},
    num::NonZeroU16,
    sync::atomic::{AtomicUsize, Ordering},
    time::{Duration, Instant},
};

use super::{
    native::{scan_bounds, NativeDiscovery},
    tcp_endpoint, DeviceCandidate, DiscoveryEvidence as Evidence, NetworkScope,
};
use crate::{Connection, Error};

#[cfg(feature = "mdns")]
const RAW_SERVICE: &str = "_pdl-datastream._tcp.local.";
#[cfg(feature = "mdns")]
const SERVICES: [&str; 4] = [
    RAW_SERVICE,
    "_ipp._tcp.local.",
    "_ipps._tcp.local.",
    "_printer._tcp.local.",
];
const MAX_PROBES: u64 = 4096;
#[cfg(feature = "mdns")]
const MAX_SERVICES: usize = 256;

pub(super) fn targets(
    scope: Option<NetworkScope>,
    ports: &[NonZeroU16],
) -> Result<Vec<SocketAddr>, Error> {
    let Some(scope) = scope else {
        return Ok(Vec::new());
    };
    let IpAddr::V4(ip) = scope.address else {
        return Err(Error::InvalidConfiguration(
            "active scanning requires IPv4 CIDR",
        ));
    };
    if scope.prefix_length > 32 || ports.is_empty() {
        return Err(Error::InvalidConfiguration("IPv4 scan scope or ports"));
    }
    let (first, last) = scan_bounds(ip, scope.prefix_length);
    let ports: BTreeSet<_> = ports.iter().copied().collect();
    let count = u64::from(last) - u64::from(first) + 1;
    if count.saturating_mul(ports.len() as u64) > MAX_PROBES {
        return Err(Error::InvalidConfiguration(
            "TCP scope exceeds 4096 address/port pairs",
        ));
    }
    Ok((first..=last)
        .flat_map(|ip| {
            ports
                .iter()
                .map(move |port| SocketAddr::from((Ipv4Addr::from(ip), port.get())))
        })
        .filter(|addr| {
            !addr.ip().is_multicast()
                && !addr.ip().is_unspecified()
                && addr.ip() != IpAddr::V4(Ipv4Addr::BROADCAST)
        })
        .collect())
}

fn parallel<T: Send, U: Sync>(
    items: &[U],
    workers: usize,
    start: Instant,
    budget: Duration,
    f: impl Fn(&U, Duration) -> Option<T> + Sync,
) -> (Vec<T>, usize) {
    let next = AtomicUsize::new(0);
    let started = AtomicUsize::new(0);
    let found = std::thread::scope(|scope| {
        let mut handles = Vec::new();
        for _ in 0..workers.min(items.len()) {
            let worker = std::thread::Builder::new()
                .name("prent-discovery".into())
                .spawn_scoped(scope, || {
                    let mut found = Vec::new();
                    while let Some(item) = items.get(next.fetch_add(1, Ordering::Relaxed)) {
                        let remaining = budget.saturating_sub(start.elapsed());
                        if remaining.is_zero() {
                            break;
                        }
                        started.fetch_add(1, Ordering::Relaxed);
                        found.extend(f(item, remaining));
                    }
                    found
                });
            match worker {
                Ok(handle) => handles.push(handle),
                Err(_) => break,
            }
        }
        handles
            .into_iter()
            .flat_map(|handle| handle.join().expect("discovery worker panicked"))
            .collect()
    });
    (found, started.load(Ordering::Relaxed))
}

pub(super) fn discover(
    config: &NativeDiscovery,
    start: Instant,
    timeout: Duration,
    targets: &[SocketAddr],
) -> (Vec<DeviceCandidate>, Vec<String>) {
    let browse_budget = if config.snmp.is_some() {
        timeout - timeout / 3
    } else {
        timeout
    };
    let (mut devices, mut warnings, (mut open, attempted)) = std::thread::scope(|scope| {
        let scan = scope.spawn(|| {
            parallel(
                targets,
                config.concurrency,
                start,
                browse_budget,
                |target, budget| {
                    TcpStream::connect_timeout(target, budget.min(config.probe_timeout))
                        .ok()
                        .map(|_| *target)
                },
            )
        });
        #[cfg(feature = "mdns")]
        let (devices, warnings) = if config.mdns {
            let (services, warnings) = browse(start, browse_budget);
            (merge_services(services), warnings)
        } else {
            (vec![], vec![])
        };
        #[cfg(not(feature = "mdns"))]
        let (devices, warnings) = (vec![], vec![]);
        (
            devices,
            warnings,
            scan.join().expect("TCP discovery worker panicked"),
        )
    });
    open.sort_unstable();
    for socket in open {
        add_open_socket(&mut devices, socket);
    }
    if attempted != targets.len() {
        warnings.push(format!(
            "TCP discovery probed {attempted} of {} configured endpoints",
            targets.len()
        ));
    }
    #[cfg(feature = "snmp")]
    if let Some(snmp) = &config.snmp {
        // Query one printer service per address. A host with several raw endpoints can
        // be a print server, so its SNMP response is not assigned to a particular queue.
        let mut by_host = BTreeMap::<_, Vec<_>>::new();
        for (index, candidate) in devices.iter().enumerate() {
            if let Connection::Tcp { host, port } = &candidate.connection {
                by_host.entry(host).or_default().push((index, port.get()));
            }
        }
        let targets: Vec<_> = by_host
            .into_iter()
            .filter_map(|(host, matches)| {
                let [(index, _)] = matches.as_slice() else {
                    return None;
                };
                let socket = if host.contains(':') {
                    format!("[{host}]:{}", snmp.port)
                } else {
                    format!("{host}:{}", snmp.port)
                }
                .parse::<SocketAddr>()
                .ok()?;
                Some((*index, socket))
            })
            .collect();
        let (observations, _) = parallel(
            &targets,
            config.concurrency,
            start,
            timeout,
            |(index, socket), remaining| {
                query_snmp(*socket, snmp, remaining).map(|evidence| (*index, evidence))
            },
        );
        for (index, evidence) in observations {
            devices[index].evidence.extend(evidence);
        }
    }
    (devices, warnings)
}

/// Link advertisements only when a shared printer UUID is corroborated by
/// the same host and an overlapping address. A host or a model alone is not an identity.
#[cfg(feature = "mdns")]
fn merge_services(devices: Vec<DeviceCandidate>) -> Vec<DeviceCandidate> {
    let mut merged: Vec<DeviceCandidate> = Vec::new();
    for candidate in devices {
        let mut matching = merged
            .iter_mut()
            .filter(|entry| same_printer_service(entry, &candidate));
        let matched = matching.next();
        if matching.next().is_none() {
            if let Some(entry) = matched {
                if matches!(entry.connection, Connection::NetworkService { .. })
                    && matches!(candidate.connection, Connection::Tcp { .. })
                {
                    entry.connection = candidate.connection;
                }
                for item in candidate.evidence {
                    if !entry.evidence.contains(&item) {
                        entry.evidence.push(item);
                    }
                }
                continue;
            }
        }
        merged.push(candidate);
    }
    merged
}

#[cfg(feature = "mdns")]
fn service_uuid(device: &DeviceCandidate) -> Option<&str> {
    let mut values = device
        .evidence
        .iter()
        .filter_map(|evidence| match evidence {
            Evidence::DnsSd { txt, .. } => txt.iter().find_map(|(key, value)| {
                key.eq_ignore_ascii_case("UUID")
                    .then_some(value.as_str())
                    .filter(|value| !value.is_empty())
            }),
            _ => None,
        });
    let first = values.next()?;
    values
        .all(|value| first.eq_ignore_ascii_case(value))
        .then_some(first)
}

#[cfg(feature = "mdns")]
fn same_printer_service(first: &DeviceCandidate, second: &DeviceCandidate) -> bool {
    if !service_uuid(first)
        .zip(service_uuid(second))
        .is_some_and(|(a, b)| a.eq_ignore_ascii_case(b))
    {
        return false;
    }
    first.evidence.iter().any(|item| {
        let Evidence::AdvertisedService {
            hostname,
            addresses,
            ..
        } = item
        else {
            return false;
        };
        second.evidence.iter().any(|item| {
            matches!(item,
            Evidence::AdvertisedService { hostname: other, addresses: other_addresses, .. }
            if hostname.eq_ignore_ascii_case(other) && addresses.iter().any(|a| {
                let mut a = *a;
                a.set_port(0);
                other_addresses.iter().any(|b| {
                    let mut b = *b;
                    b.set_port(0);
                    a == b
                })
            }))
        })
    })
}

fn add_open_socket(devices: &mut Vec<DeviceCandidate>, socket: SocketAddr) {
    let Some(connection) = tcp_endpoint(socket) else {
        return;
    };
    let mut candidates = devices.iter_mut().filter(|device| {
        device.connection == connection
            || (matches!(device.connection, Connection::Tcp { .. })
                && device.evidence.iter().any(|evidence| {
                    matches!(evidence,
                Evidence::AdvertisedService { addresses, raw: true, .. } if addresses.contains(&socket))
                }))
    });
    let matched = candidates.next();
    if candidates.next().is_some() {
        return; // No safe way to attribute this probe to one advertised instance.
    }
    if let Some(device) = matched {
        if !device.evidence.contains(&Evidence::OpenTcpPort) {
            device.evidence.push(Evidence::OpenTcpPort);
        }
    } else {
        devices.push(DeviceCandidate {
            connection,
            evidence: vec![Evidence::OpenTcpPort],
        });
    }
}

#[cfg(feature = "mdns")]
fn browse(start: Instant, budget: Duration) -> (Vec<DeviceCandidate>, Vec<String>) {
    let daemon = match ServiceDaemon::new() {
        Ok(daemon) => daemon,
        Err(error) => return (vec![], vec![format!("mDNS: {error}")]),
    };
    let mut warnings = Vec::new();
    let mut receivers = Vec::new();
    for service in SERVICES {
        match daemon.browse(service) {
            Ok(receiver) => receivers.push(receiver),
            Err(error) => warnings.push(format!("mDNS {service}: {error}")),
        }
    }
    let mut results = BTreeMap::<(String, String, u16), DeviceCandidate>::new();
    while !receivers.is_empty() {
        let remaining = budget.saturating_sub(start.elapsed());
        if remaining.is_zero() {
            break;
        }
        for receiver in &receivers {
            // A busy network must not extend the discovery deadline.
            for event in receiver.drain().take(64) {
                match event {
                    ServiceEvent::ServiceResolved(service) => {
                        let key = (service.fullname.clone(), service.host.clone(), service.port);
                        if results.len() < MAX_SERVICES || results.contains_key(&key) {
                            if let Some(candidate) = advertised(&service) {
                                results.insert(key, candidate);
                            }
                        }
                    }
                    ServiceEvent::ServiceRemoved(_, full_name) => {
                        results.retain(|(instance, _, _), _| *instance != full_name);
                    }
                    _ => {}
                }
            }
        }
        std::thread::sleep(remaining.min(Duration::from_millis(10)));
    }
    let _ = daemon.shutdown();
    (results.into_values().collect(), warnings)
}

#[cfg(feature = "mdns")]
fn advertised(service: &ResolvedService) -> Option<DeviceCandidate> {
    let port = NonZeroU16::new(service.port)?;
    let raw = service.ty_domain.eq_ignore_ascii_case(RAW_SERVICE);
    let mut addresses: Vec<_> = service.addresses.iter().filter_map(|address| match address {
        ScopedIp::V4(ip) => Some(SocketAddr::new((*ip.addr()).into(), port.get())),
        ScopedIp::V6(ip) => Some(SocketAddr::V6(SocketAddrV6::new(
            *ip.addr(), port.get(), 0, if ip.addr().is_unicast_link_local() { ip.scope_id().index } else { 0 },
        ))),
        _ => None,
    }).filter(|address| !address.ip().is_unspecified() && !address.ip().is_multicast()
        && !matches!(address, SocketAddr::V6(ip) if ip.ip().is_unicast_link_local() && ip.scope_id() == 0))
        .collect();
    addresses.sort_unstable();
    addresses.dedup();
    let connection = if raw {
        tcp_endpoint(*addresses.first()?)?
    } else {
        Connection::NetworkService {
            instance: service.fullname.clone(),
            service_type: service.ty_domain.clone(),
            hostname: service.host.clone(),
            port,
        }
    };
    let string = |key: &str| {
        service
            .get_property_val_str(key)
            .map(str::trim)
            .filter(|value| !value.is_empty())
            .map(str::to_owned)
    };
    let mut txt: Vec<_> = service
        .txt_properties
        .iter()
        .map(|property| (property.key().to_owned(), property.val_str().to_owned()))
        .collect();
    txt.sort_unstable();
    Some(DeviceCandidate {
        connection,
        evidence: vec![
            Evidence::DnsSd {
                service_type: service.ty_domain.clone(),
                txt,
            },
            Evidence::AdvertisedService {
                instance: service.fullname.clone(),
                hostname: service.host.clone(),
                addresses,
                raw,
            },
            Evidence::NetworkIdentity {
                manufacturer: string("usb_MFG").or_else(|| string("manufacturer")),
                model: string("usb_MDL")
                    .or_else(|| string("printer-make-and-model"))
                    .or_else(|| string("model"))
                    .or_else(|| string("ty")),
                serial: string("usb_SN").or_else(|| string("serial")),
                printer_name: string("ty"),
            },
        ],
    })
}

#[cfg(feature = "snmp")]
fn query_snmp(
    address: SocketAddr,
    options: &SnmpOptions,
    budget: Duration,
) -> Option<Vec<Evidence>> {
    let start = Instant::now();
    let session = || {
        let timeout = budget.saturating_sub(start.elapsed()).min(options.timeout);
        if timeout.is_zero() {
            return None;
        }
        SyncSession::new_v2c(address, &options.community, Some(timeout), 1).ok()
    };
    let sys_descr = Oid::from(&[1, 3, 6, 1, 2, 1, 1, 1, 0]).ok()?;
    let sys_object = Oid::from(&[1, 3, 6, 1, 2, 1, 1, 2, 0]).ok()?;
    let mut connection = session()?;
    let system = connection.get_many(&[&sys_descr, &sys_object]).ok()?;
    let mut description = None;
    let mut object_id = None;
    for (oid, value) in system.varbinds.filter(|_| system.error_status == 0) {
        if oid == sys_descr {
            description = text(value);
        } else if oid == sys_object {
            if let Value::ObjectIdentifier(value) = value {
                object_id = Some(value.to_string());
            }
        }
    }

    // Printer-MIB columns use hrDeviceIndex. Discover one index, then query its serial and description.
    const NAME: &[u64] = &[1, 3, 6, 1, 2, 1, 43, 5, 1, 1, 16];
    let mut printer_name = None;
    let mut serial = None;
    let mut model = None;
    if let Some((index, name)) = (|| {
        let name = Oid::from(NAME).ok()?;
        let mut connection = session()?;
        let mut reply = connection.getnext(&name).ok()?;
        if reply.error_status != 0 {
            return None;
        }
        let (oid, value) = reply.varbinds.next()?;
        let fields: Vec<_> = oid.iter()?.collect();
        let [index] = fields.strip_prefix(NAME)? else {
            return None;
        };
        let index = *index;
        Some((index, text(value)))
    })() {
        printer_name = name;
        let serial_oid = Oid::from(&[1, 3, 6, 1, 2, 1, 43, 5, 1, 1, 17, index]).ok()?;
        let device_oid = Oid::from(&[1, 3, 6, 1, 2, 1, 25, 3, 2, 1, 3, index]).ok()?;
        if let Some(mut connection) = session() {
            if let Ok(reply) = connection.get_many(&[&serial_oid, &device_oid]) {
                for (oid, value) in reply.varbinds.filter(|_| reply.error_status == 0) {
                    if oid == serial_oid {
                        serial = text(value);
                    } else if oid == device_oid {
                        model = text(value);
                    }
                }
            }
        }
    }
    Some(vec![
        Evidence::Snmp {
            object_id,
            description,
        },
        Evidence::NetworkIdentity {
            manufacturer: None,
            model,
            serial,
            printer_name,
        },
    ])
}

#[cfg(feature = "snmp")]
fn text(value: Value<'_>) -> Option<String> {
    let Value::OctetString(bytes) = value else {
        return None;
    };
    let text = String::from_utf8_lossy(bytes);
    let text = text.trim_matches(|c: char| c.is_ascii_whitespace() || c == '\0');
    (!text.is_empty()).then(|| text.to_owned())
}

#[cfg(test)]
mod tests {
    #[cfg(any(feature = "mdns", feature = "snmp"))]
    use std::sync::Arc;

    #[cfg(feature = "mdns")]
    use mdns_sd::ServiceInfo;

    use super::*;
    #[cfg(any(feature = "mdns", feature = "snmp"))]
    use crate::{drivers::brother_ql::BrotherQlRasterDriver, DriverRegistry};

    #[cfg(any(feature = "mdns", feature = "snmp"))]
    fn registry() -> Arc<DriverRegistry> {
        let mut registry = DriverRegistry::new();
        registry.register(Arc::new(BrotherQlRasterDriver)).unwrap();
        Arc::new(registry)
    }

    #[cfg(feature = "mdns")]
    fn service(kind: &str, port: u16, uuid: &str, addresses: &str) -> DeviceCandidate {
        let service = ServiceInfo::new(
            kind,
            "label-printer",
            "printer.local.",
            addresses,
            port,
            &[
                ("UUID", uuid),
                ("usb_MFG", "Brother"),
                ("usb_MDL", "QL-700"),
            ][..],
        )
        .unwrap();
        advertised(&service.as_resolved_service()).unwrap()
    }

    #[cfg(feature = "mdns")]
    #[test]
    fn advertised_services_link_only_with_strong_identity_and_keep_raw_addresses() {
        let ipp = service("_ipp._tcp.local.", 631, "first", "192.0.2.4");
        let raw = service(RAW_SERVICE, 9100, "first", "192.0.2.4,2001:db8::4");
        let different = service(RAW_SERVICE, 9200, "second", "192.0.2.4");
        let duplicate_uuid = service(RAW_SERVICE, 9300, "first", "192.0.2.5");
        let registry = registry();
        let service_only = super::super::identify(&registry, ipp.clone());
        assert!(service_only.endpoints.is_empty());
        assert!(service_only.printer_builder(registry.clone()).is_none());

        let alternate = service(RAW_SERVICE, 9101, "first", "192.0.2.4");
        let mut devices = merge_services(vec![ipp, raw, alternate, different, duplicate_uuid]);
        assert_eq!(devices.len(), 3);
        let address = "[2001:db8::4]:9100".parse().unwrap();
        add_open_socket(&mut devices, address);
        add_open_socket(&mut devices, address);
        assert_eq!(devices.len(), 3);
        let labeled = super::super::identify(&registry, devices.remove(0));
        assert_eq!(labeled.identity.as_ref().unwrap().model_id, "QL-700");
        assert_eq!(labeled.manufacturer.as_deref(), Some("Brother"));
        assert_eq!(labeled.hostname(), Some("printer.local."));
        assert_eq!(labeled.endpoints.len(), 3);
        assert!(labeled
            .printer_builder(registry)
            .unwrap()
            .media("62")
            .build()
            .is_ok());
        for endpoint in &labeled.endpoints {
            assert_eq!(
                Connection::parse(&endpoint.uri().unwrap()).unwrap(),
                *endpoint
            );
        }
    }

    #[test]
    fn scans_only_explicit_bounded_cidr_targets() {
        let port = NonZeroU16::new(9100).unwrap();
        assert!(targets(None, &[port]).unwrap().is_empty());
        let scope = Some("192.0.2.6/30".parse().unwrap());
        let expected = [
            "192.0.2.5:9100".parse().unwrap(),
            "192.0.2.6:9100".parse().unwrap(),
        ];
        assert_eq!(targets(scope, &[port, port]).unwrap(), expected);
        assert_eq!(
            targets(Some("192.0.2.4/31".parse().unwrap()), &[port])
                .unwrap()
                .len(),
            2
        );
        assert!(targets(Some("10.0.0.0/8".parse().unwrap()), &[port]).is_err());
        assert!(targets(Some("2001:db8::/64".parse().unwrap()), &[port]).is_err());
        assert!("10.0.0.1/33".parse::<NetworkScope>().is_err());
    }

    #[cfg(feature = "snmp")]
    #[test]
    fn snmp_reads_system_and_printer_mib_and_supplies_model_identity() {
        use std::net::UdpSocket;

        let udp = UdpSocket::bind(("127.0.0.1", 0)).unwrap();
        let address = udp.local_addr().unwrap();
        udp.set_read_timeout(Some(Duration::from_secs(2))).unwrap();
        // Synthetic SNMPv2c system, Printer-MIB index, and indexed printer replies.
        let replies = [
b"\x30\x47\x02\x01\x01\x04\x04\x74\x65\x73\x74\xa2\x3c\x02\x01\x01\x02\x01\x00\x02\x01\x00\x30\x31\x30\x1a\x06\x08\x2b\x06\x01\x02\x01\x01\x01\x00\x04\x0e\x42\x72\x6f\x74\x68\x65\x72\x20\x51\x4c\x2d\x37\x30\x30\x30\x13\x06\x08\x2b\x06\x01\x02\x01\x01\x02\x00\x06\x07\x2b\x06\x01\x04\x01\x93\x03".as_slice(),
b"\x30\x34\x02\x01\x01\x04\x04\x74\x65\x73\x74\xa2\x29\x02\x01\x01\x02\x01\x00\x02\x01\x00\x30\x1e\x30\x1c\x06\x0b\x2b\x06\x01\x02\x01\x2b\x05\x01\x01\x10\x07\x04\x0d\x4c\x61\x62\x65\x6c\x20\x70\x72\x69\x6e\x74\x65\x72".as_slice(),
b"\x30\x51\x02\x01\x01\x04\x04\x74\x65\x73\x74\xa2\x46\x02\x01\x01\x02\x01\x00\x02\x01\x00\x30\x3b\x30\x1a\x06\x0b\x2b\x06\x01\x02\x01\x2b\x05\x01\x01\x11\x07\x04\x0b\x54\x45\x53\x54\x2d\x53\x45\x52\x49\x41\x4c\x30\x1d\x06\x0b\x2b\x06\x01\x02\x01\x19\x03\x02\x01\x03\x07\x04\x0e\x42\x72\x6f\x74\x68\x65\x72\x20\x51\x4c\x2d\x37\x30\x30".as_slice()
        ];
        let server = std::thread::spawn(move || {
            let mut buffer = [0; 512];
            for (index, reply) in replies.into_iter().enumerate() {
                let (length, source) = udp.recv_from(&mut buffer).unwrap();
                let request = snmp2::Pdu::from_bytes(&buffer[..length]).unwrap();
                assert_eq!(request.community, b"test");
                assert_eq!(
                    request.message_type,
                    if index == 1 {
                        snmp2::MessageType::GetNextRequest
                    } else {
                        snmp2::MessageType::GetRequest
                    }
                );
                udp.send_to(reply, source).unwrap();
            }
        });
        let evidence =
            query_snmp(address, &SnmpOptions::new(b"test"), Duration::from_secs(2)).unwrap();
        server.join().unwrap();
        let printer = super::super::identify(
            &registry(),
            DeviceCandidate {
                connection: tcp_endpoint("127.0.0.1:9100".parse().unwrap()).unwrap(),
                evidence,
            },
        );
        assert_eq!(printer.serial_number(), Some("TEST-SERIAL"));
        assert_eq!(printer.identity.unwrap().model_id, "QL-700");
    }
}
