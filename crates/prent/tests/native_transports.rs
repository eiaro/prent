use std::{
    io::{Read, Write},
    net::{Shutdown, TcpListener},
    num::NonZeroU16,
    sync::Arc,
    thread,
    time::Duration,
};

use prent::{
    drivers::brother_ql::BrotherQlRasterDriver, status::PrinterState, transport::write_all,
    Connection, DriverRegistry, Error, Image, NativeTransportFactory, PrintOptions, PrintOutcome,
    Printer, TransportFactory,
};

#[cfg(feature = "native-discovery")]
use prent::{discovery::DiscoveryTransport, DiscoveryOptions, NativeDiscovery};

const WAIT: Duration = Duration::from_secs(3);

fn listener() -> TcpListener {
    TcpListener::bind(("127.0.0.1", 0)).unwrap()
}

fn registry() -> Arc<DriverRegistry> {
    let mut registry = DriverRegistry::new();
    registry.register(Arc::new(BrotherQlRasterDriver)).unwrap();
    Arc::new(registry)
}

fn printer(listener: &TcpListener) -> Printer {
    Printer::builder()
        .registry(registry())
        .model("QL-700")
        .media("62")
        .connection(&format!("tcp://{}", listener.local_addr().unwrap()))
        .timeout(WAIT)
        .build()
        .unwrap()
}

#[test]
fn tcp_moves_binary_data_and_reports_timeout_and_eof() {
    let listener = listener();
    let endpoint = Connection::parse(&format!(
        "tcp://localhost:{}",
        listener.local_addr().unwrap().port()
    ))
    .unwrap();
    let (ready, wait_ready) = std::sync::mpsc::channel();
    let (close, wait_close) = std::sync::mpsc::channel();
    let mut payload = vec![0x81; 128 * 1024];
    payload[3] = 0;
    let expected = payload.clone();
    let server = thread::spawn(move || {
        let (mut socket, _) = listener.accept().unwrap();
        socket.set_read_timeout(Some(WAIT)).unwrap();
        let mut actual = vec![0; expected.len()];
        socket.read_exact(&mut actual).unwrap();
        assert_eq!(actual, expected);
        ready.send(()).unwrap();
        wait_close.recv_timeout(WAIT).unwrap();
        socket.write_all(b"\0\xff\x1a").unwrap();
        socket.shutdown(Shutdown::Write).unwrap();
    });
    let mut stream = NativeTransportFactory::default()
        .open(&endpoint, WAIT)
        .unwrap();
    assert!(stream.capabilities().readable);
    let partial = stream.write(&payload, WAIT).unwrap();
    assert!((1..payload.len()).contains(&partial));
    write_all(stream.as_mut(), &payload[partial..], WAIT).unwrap();
    wait_ready.recv_timeout(WAIT).unwrap();
    let mut byte = [0];
    assert_eq!(
        stream
            .read(&mut byte, Duration::from_millis(30))
            .unwrap_err()
            .kind(),
        std::io::ErrorKind::TimedOut
    );
    close.send(()).unwrap();
    for expected in [0, 255, 26] {
        assert_eq!(stream.read(&mut byte, WAIT).unwrap(), 1);
        assert_eq!(byte[0], expected);
    }
    assert_eq!(stream.read(&mut byte, WAIT).unwrap(), 0);
    server.join().unwrap();
}

#[test]
fn brother_tcp_status_is_explicit_and_successful_submission_is_sent() {
    let listener = listener();
    let printer = printer(&listener);
    let image = Image::from_rgb8(1, 1, vec![0, 0, 0]).unwrap();
    let job = printer.prepare(&image, &PrintOptions::default()).unwrap();
    let expected = job.payload().to_vec();
    let server = thread::spawn(move || {
        let (mut socket, _) = listener.accept().unwrap();
        socket.set_read_timeout(Some(WAIT)).unwrap();
        let mut request = [0; 3];
        socket.read_exact(&mut request).unwrap();
        assert_eq!(&request, b"\x1biS");
        let mut packet = [0; 32];
        packet[..5].copy_from_slice(b"\x80\x20B45");
        packet[10] = 62;
        packet[11] = 0x0a;
        socket.write_all(&packet[..4]).unwrap();
        socket.write_all(&packet[4..]).unwrap();
        drop(socket);

        let (mut socket, _) = listener.accept().unwrap();
        socket.set_read_timeout(Some(WAIT)).unwrap();
        let mut actual = Vec::new();
        socket.read_to_end(&mut actual).unwrap();
        assert_eq!(actual, expected);
    });
    assert_eq!(printer.status().unwrap().state, PrinterState::Ready);
    assert_eq!(printer.submit(&job).unwrap().outcome, PrintOutcome::Sent);
    server.join().unwrap();
}

#[test]
fn interrupted_tcp_submission_is_ambiguous_and_is_never_replayed() {
    let listener = listener();
    let printer = printer(&listener);
    let (finished, wait_finished) = std::sync::mpsc::channel();
    let server = thread::spawn(move || {
        let (mut socket, _) = listener.accept().unwrap();
        socket.set_read_timeout(Some(WAIT)).unwrap();
        let mut prefix = [0; 10];
        socket.read_exact(&mut prefix).unwrap();
        drop(socket);
        wait_finished.recv_timeout(WAIT).unwrap();
        listener.set_nonblocking(true).unwrap();
        assert_eq!(
            listener.accept().unwrap_err().kind(),
            std::io::ErrorKind::WouldBlock
        );
    });
    let image = Image::from_rgb8(1, 1, vec![0, 0, 0]).unwrap();
    let options = PrintOptions {
        copies: NonZeroU16::new(1200),
        ..PrintOptions::default()
    };
    let result = printer.print_image(&image, &options).unwrap();
    assert_eq!(result.outcome, PrintOutcome::Unknown);
    assert!(matches!(result.detail, Some(Error::AmbiguousSubmission(_))));
    finished.send(()).unwrap();
    server.join().unwrap();
}

#[cfg(feature = "native-discovery")]
#[test]
fn discovery_settings_match_compiled_features() {
    let defaults = NativeDiscovery::default();
    assert_eq!(defaults.mdns, cfg!(feature = "mdns"));
    assert!(defaults.snmp.is_none());
    let options = DiscoveryOptions {
        transport: Some(DiscoveryTransport::Tcp),
        ..DiscoveryOptions::default()
    };
    if !cfg!(feature = "mdns") {
        let discovery = NativeDiscovery {
            mdns: true,
            ..NativeDiscovery::default()
        };
        assert!(matches!(
            discovery.discover(&registry(), &options, None),
            Err(Error::InvalidConfiguration(_))
        ));
    }
    if !cfg!(feature = "snmp") {
        let discovery = NativeDiscovery {
            snmp: Some(prent::discovery::SnmpOptions::new(b"test")),
            ..defaults
        };
        assert!(matches!(
            discovery.discover(&registry(), &options, None),
            Err(Error::InvalidConfiguration(_))
        ));
    }
}

#[cfg(feature = "native-discovery")]
#[test]
fn tcp_probe_alone_supplies_only_endpoint_evidence() {
    check_tcp_probe(None);
}

#[cfg(feature = "snmp")]
#[test]
fn tcp_discovery_keeps_ports_unidentified_when_snmp_does_not_respond() {
    let silent = std::net::UdpSocket::bind(("127.0.0.1", 0)).unwrap();
    let mut snmp = prent::discovery::SnmpOptions::new(b"test");
    snmp.port = NonZeroU16::new(silent.local_addr().unwrap().port()).unwrap();
    snmp.timeout = Duration::from_millis(30);
    check_tcp_probe(Some(snmp));
}

#[cfg(feature = "native-discovery")]
fn check_tcp_probe(snmp: Option<prent::discovery::SnmpOptions>) {
    let listener = listener();
    let port = NonZeroU16::new(listener.local_addr().unwrap().port()).unwrap();
    let discovery = NativeDiscovery {
        mdns: false,
        ports: vec![port, port],
        snmp,
        ..NativeDiscovery::default()
    };
    let options = DiscoveryOptions {
        transport: Some(DiscoveryTransport::Tcp),
        network: Some("127.0.0.1/32".parse().unwrap()),
        timeout: Duration::from_secs(1),
    };
    let started = std::time::Instant::now();
    let report = discovery.discover(&registry(), &options, None).unwrap();
    assert!(started.elapsed() < WAIT);
    assert_eq!(report.printers.len(), 1);
    assert!(report.printers[0].identity.is_none());
    assert!(matches!(
        report.printers[0].device.evidence.as_slice(),
        [prent::discovery::DiscoveryEvidence::OpenTcpPort]
    ));
    assert_eq!(
        report.printers[0].device.connection.uri(),
        Some(format!("tcp://{}", listener.local_addr().unwrap()))
    );
    let (mut probe, _) = listener.accept().unwrap();
    probe.set_read_timeout(Some(WAIT)).unwrap();
    assert_eq!(probe.read(&mut [0]).unwrap(), 0);
}

#[cfg(target_os = "linux")]
#[test]
fn linux_device_file_rejects_regular_files_and_reports_write_only_capability() {
    let factory = NativeTransportFactory::default();
    let file = Connection::DeviceFile(std::env::current_exe().unwrap());
    assert!(
        matches!(factory.open(&file, WAIT), Err(Error::Transport(error))
        if error.kind() == std::io::ErrorKind::InvalidInput)
    );
    let dev = Connection::parse("file:///dev/null").unwrap();
    let mut connection = factory.open(&dev, WAIT).unwrap();
    assert!(!connection.capabilities().readable);
    assert_eq!(connection.write(b"\0\x1a", WAIT).unwrap(), 2);
    assert_eq!(
        connection.read(&mut [0], WAIT).unwrap_err().kind(),
        std::io::ErrorKind::Unsupported
    );
}

#[test]
fn usb_location_uri_round_trips_without_altering_serial_uris() {
    let location = Connection::UsbLocation {
        vendor_id: 0x04f9,
        product_id: 0x2042,
        bus: "controller #2".into(),
        address: 7,
    };
    assert_eq!(
        Connection::parse(&location.uri().unwrap()).unwrap(),
        location
    );
    let serial = "usb://0x04f9:0x2042/000A6G808554";
    assert_eq!(
        Connection::parse(serial).unwrap().uri().as_deref(),
        Some(serial)
    );
}
