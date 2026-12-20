use std::{
    io,
    num::{NonZeroU16, NonZeroU32},
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc,
    },
    time::Duration,
};

use prent::{
    discovery::{DeviceCandidate, DiscoveryEvidence, DiscoveryProvider},
    drivers::brother_ql::BrotherQlRasterDriver,
    job::EncodedJob,
    options::{Cutting, PrintOption},
    status::PrinterState,
    transport::{write_all, TransportCapabilities},
    transports::MemoryTransport,
    *,
};

struct MockDriver {
    id: &'static str,
    models: Vec<ModelProfile>,
}

impl MockDriver {
    fn new(id: &'static str) -> Self {
        Self {
            id,
            models: ["Mock-1", "Mock-2"]
                .into_iter()
                .map(|id| ModelProfile {
                    id: id.into(),
                    manufacturer: "Test".into(),
                    capabilities: Capabilities {
                        selectable_options: vec![PrintOption::Copies],
                        status: true,
                        ..Capabilities::default()
                    },
                })
                .collect(),
        }
    }
}

fn dimensions(tracking: MediaTracking) -> CustomMedia {
    CustomMedia {
        width_um: NonZeroU32::new(50_000).unwrap(),
        length_um: NonZeroU32::new(30_000),
        tracking,
    }
}

impl Driver for MockDriver {
    fn id(&self) -> &str {
        self.id
    }

    fn models(&self) -> &[ModelProfile] {
        &self.models
    }

    fn compatible_media(&self, _: &ModelProfile) -> Vec<ResolvedMedia> {
        vec![ResolvedMedia {
            spec: "50x30".into(),
            dimensions: dimensions(MediaTracking::Gap),
        }]
    }

    fn resolve_media(
        &self,
        model: &ModelProfile,
        spec: &MediaSpec,
    ) -> Result<ResolvedMedia, Error> {
        match spec {
            MediaSpec::Catalog(id) => self
                .compatible_media(model)
                .into_iter()
                .find(|media| &media.spec == spec)
                .ok_or_else(|| Error::UnsupportedMedia(id.clone())),
            MediaSpec::Custom(dimensions) => Ok(ResolvedMedia {
                spec: spec.clone(),
                dimensions: dimensions.clone(),
            }),
        }
    }

    fn validate_options(
        &self,
        _: &ModelProfile,
        _: &ResolvedMedia,
        options: &PrintOptions,
    ) -> Result<(), Error> {
        if options.copies.is_some_and(|copies| copies.get() > 2) {
            return Err(Error::UnsupportedOption(PrintOption::Copies));
        }
        Ok(())
    }

    fn prepare(
        &self,
        _: &ModelProfile,
        _: &ResolvedMedia,
        image: &Image,
        options: &PrintOptions,
    ) -> Result<EncodedJob, Error> {
        let options = PrintOptions {
            copies: options.copies.or(NonZeroU16::new(1)),
            ..options.clone()
        };
        Ok(EncodedJob {
            payload: image.rgb8().to_vec(),
            page_ends: vec![image.rgb8().len()],
            options,
        })
    }

    fn submit(
        &self,
        transport: &mut dyn Transport,
        job: &PreparedJob,
        timeout: Duration,
    ) -> Result<PrintResult, Error> {
        write_all(transport, job.payload(), timeout)?;
        let mut ack = [0];
        if transport
            .read(&mut ack, timeout)
            .map_err(Error::Transport)?
            != 1
            || ack != [42]
        {
            return Err(Error::Protocol("missing mock acknowledgement".into()));
        }
        Ok(PrintResult::sent())
    }

    fn status(
        &self,
        transport: &mut dyn Transport,
        _: &ModelProfile,
        timeout: Duration,
    ) -> Result<PrinterStatus, Error> {
        let mut response = [0];
        let received = transport
            .read(&mut response, timeout)
            .map_err(Error::Transport)?;
        let state = if received == 1 && response == [42] {
            PrinterState::Ready
        } else {
            PrinterState::Unknown
        };
        Ok(PrinterStatus::new(state))
    }

    fn identify(&self, device: &DeviceCandidate) -> Option<&str> {
        match &device.connection {
            Connection::Usb {
                vendor_id: 1,
                product_id: 2,
                serial: Some(serial),
            } if serial == "test" => Some("Mock-1"),
            Connection::Tcp { .. } => Some("Mock-1"), // Core must reject port-only evidence.
            _ => None,
        }
    }
}

fn registry() -> Arc<DriverRegistry> {
    let mut registry = DriverRegistry::new();
    registry
        .register(Arc::new(MockDriver::new("mock")))
        .unwrap();
    Arc::new(registry)
}

fn builder(registry: Arc<DriverRegistry>) -> PrinterBuilder {
    Printer::builder()
        .registry(registry)
        .model("Mock-1")
        .media("50x30")
}

fn image() -> Image {
    Image::from_rgb8(1, 1, vec![0, 1, 2]).unwrap()
}

#[test]
fn resolves_unique_and_explicit_drivers_and_rejects_duplicates() {
    let mut registry =
        Arc::into_inner(registry()).unwrap_or_else(|| panic!("registry must be unique"));
    assert_eq!(registry.resolve(None, "Mock-1").unwrap().0.id(), "mock");
    assert!(
        matches!(registry.register(Arc::new(MockDriver::new("mock"))), Err(Error::DuplicateDriver(id)) if id == "mock")
    );
    assert_eq!(registry.supported_models().count(), 2);
    registry
        .register(Arc::new(MockDriver::new("other")))
        .unwrap();
    assert!(matches!(
        registry.resolve(None, "Mock-1"),
        Err(Error::AmbiguousModel(_))
    ));
    assert_eq!(
        registry.resolve(Some("other"), "Mock-1").unwrap().0.id(),
        "other"
    );
    assert!(matches!(
        registry.resolve(Some("missing"), "Mock-1"),
        Err(Error::DriverNotFound(_))
    ));
    assert!(matches!(
        registry.resolve(None, "missing"),
        Err(Error::UnsupportedModel(_))
    ));
}

#[test]
fn resolves_media_and_validates_explicit_options_offline() {
    let registry = registry();
    let printer = builder(registry.clone()).build().unwrap();
    assert_eq!(printer.compatible_media(), vec![printer.media().clone()]);
    assert_eq!(printer.media().dimensions.tracking, MediaTracking::Gap);
    let custom = dimensions(MediaTracking::BlackMark);
    let printer = builder(registry).media(custom.clone()).build().unwrap();
    let job = printer.prepare(&image(), &PrintOptions::default()).unwrap();
    assert_eq!(job.media(), &MediaSpec::Custom(custom));
    assert_eq!(job.options().copies, NonZeroU16::new(1));
    assert_eq!(
        job.payload(),
        printer
            .prepare(&image(), &PrintOptions::default())
            .unwrap()
            .payload()
    );
    assert!(matches!(
        printer.submit(&job),
        Err(Error::TransportUnavailable)
    ));
    let cutting = PrintOptions {
        cutting: Some(Cutting::None),
        ..PrintOptions::default()
    };
    assert!(matches!(
        printer.prepare(&image(), &cutting),
        Err(Error::UnsupportedOption(PrintOption::Cutting))
    ));
    let copies = PrintOptions {
        copies: NonZeroU16::new(3),
        ..PrintOptions::default()
    };
    assert!(matches!(
        printer.prepare(&image(), &copies),
        Err(Error::UnsupportedOption(PrintOption::Copies))
    ));
}

#[derive(Default)]
struct Factory {
    opens: AtomicUsize,
    writes: Arc<AtomicUsize>,
    open_error: bool,
    interrupt: bool,
}

struct TestTransport {
    memory: MemoryTransport,
    writes: Arc<AtomicUsize>,
    interrupt: bool,
}

impl Transport for TestTransport {
    fn capabilities(&self) -> TransportCapabilities {
        self.memory.capabilities()
    }

    fn write(&mut self, bytes: &[u8], timeout: Duration) -> io::Result<usize> {
        assert!(!timeout.is_zero());
        let count = self.writes.fetch_add(1, Ordering::Relaxed);
        if self.interrupt && count > 0 {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        let offset = self.memory.written().len();
        assert_eq!(bytes, &[0, 1, 2][offset..]);
        self.memory.write(&bytes[..1], timeout)
    }

    fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize> {
        self.memory.read(buffer, timeout)
    }
}

impl TransportFactory for Factory {
    fn open(&self, _: &Connection, timeout: Duration) -> Result<Box<dyn Transport>, Error> {
        assert!(!timeout.is_zero());
        self.opens.fetch_add(1, Ordering::Relaxed);
        if self.open_error {
            return Err(Error::Transport(io::ErrorKind::ConnectionRefused.into()));
        }
        Ok(Box::new(TestTransport {
            memory: MemoryTransport::with_response(vec![42]),
            writes: self.writes.clone(),
            interrupt: self.interrupt,
        }))
    }
}

#[test]
fn checks_job_compatibility_before_opening_and_submits_over_partial_writes() {
    let registry = registry();
    let job = builder(registry.clone())
        .build()
        .unwrap()
        .prepare(&image(), &PrintOptions::default())
        .unwrap();
    assert_eq!(
        (job.driver_id(), job.model_id(), job.payload()),
        ("mock", "Mock-1", &[0, 1, 2][..])
    );
    let factory = Arc::new(Factory::default());
    for incompatible in [
        builder(Arc::new({
            let mut other = DriverRegistry::new();
            other.register(Arc::new(MockDriver::new("mock"))).unwrap();
            other
        })),
        builder(registry.clone()).model("Mock-2"),
        builder(registry.clone()).media(dimensions(MediaTracking::Continuous)),
    ] {
        let printer = incompatible
            .connection("usb://0x0001:0x0002")
            .transport_factory(factory.clone())
            .build()
            .unwrap();
        assert!(matches!(printer.submit(&job), Err(Error::IncompatibleJob)));
    }
    assert_eq!(factory.opens.load(Ordering::Relaxed), 0);
    let printer = builder(registry)
        .connection("usb://0x0001:0x0002/test")
        .transport_factory(factory.clone())
        .build()
        .unwrap();
    assert_eq!(printer.submit(&job).unwrap().outcome, PrintOutcome::Sent);
    assert_eq!(factory.opens.load(Ordering::Relaxed), 1);
    assert_eq!(factory.writes.load(Ordering::Relaxed), 3);
    assert_eq!(printer.status().unwrap().state, PrinterState::Ready);
    assert_eq!(
        printer
            .print_image(&image(), &PrintOptions::default())
            .unwrap()
            .outcome,
        PrintOutcome::Sent
    );
}

#[test]
fn propagates_connection_failure_and_does_not_resubmit_after_interruption() {
    for open_error in [true, false] {
        let factory = Arc::new(Factory {
            open_error,
            interrupt: true,
            ..Factory::default()
        });
        let printer = builder(registry())
            .connection("tcp://printer:9100")
            .transport_factory(factory.clone())
            .build()
            .unwrap();
        let result = printer.print_image(&image(), &PrintOptions::default());
        if open_error {
            assert!(
                matches!(result, Err(Error::Transport(error)) if error.kind() == io::ErrorKind::ConnectionRefused)
            );
            assert_eq!(factory.writes.load(Ordering::Relaxed), 0);
        } else {
            let result = result.unwrap();
            assert_eq!(result.outcome, PrintOutcome::Unknown);
            assert!(
                matches!(result.detail, Some(Error::AmbiguousSubmission(error))
                if matches!(*error, Error::Transport(ref cause) if cause.kind() == io::ErrorKind::BrokenPipe))
            );
            assert_eq!(factory.writes.load(Ordering::Relaxed), 2);
        }
        assert_eq!(factory.opens.load(Ordering::Relaxed), 1);
    }
}

struct Provider(Vec<DeviceCandidate>);

impl DiscoveryProvider for Provider {
    fn enumerate(&self, _: &DiscoveryOptions) -> Result<Vec<DeviceCandidate>, Error> {
        Ok(self.0.clone())
    }
}

#[test]
fn discovery_uses_identity_evidence_and_preserves_unidentified_endpoints() {
    let registry = registry();
    let provider = Provider(vec![
        DeviceCandidate {
            connection: Connection::parse("tcp://[::1]:9100").unwrap(),
            evidence: vec![DiscoveryEvidence::OpenTcpPort],
        },
        DeviceCandidate {
            connection: Connection::parse("usb://0x0001:0x0002/test").unwrap(),
            evidence: vec![DiscoveryEvidence::UsbDescriptor {
                manufacturer: None,
                product: None,
            }],
        },
    ]);
    let results = discover(&registry, &provider, &DiscoveryOptions::default()).unwrap();
    assert_eq!(results[0].device, provider.0[0]);
    assert!(results[0].printer_builder(registry.clone()).is_none());
    let printer = results[1]
        .printer_builder(registry)
        .unwrap()
        .media("50x30")
        .build()
        .unwrap();
    assert_eq!(printer.model().id, "Mock-1");
}

#[test]
fn injected_raw_service_addresses_without_a_port_are_not_endpoints() {
    let connection = Connection::parse("tcp://192.0.2.4:9100").unwrap();
    let provider = Provider(vec![DeviceCandidate {
        connection: connection.clone(),
        evidence: vec![DiscoveryEvidence::AdvertisedService {
            instance: "printer".into(),
            hostname: "printer.local.".into(),
            addresses: vec![
                "192.0.2.5:0".parse().unwrap(),
                "192.0.2.6:9100".parse().unwrap(),
            ],
            raw: true,
        }],
    }]);
    let results = discover(&registry(), &provider, &DiscoveryOptions::default()).unwrap();
    assert_eq!(
        results[0].endpoints,
        [
            connection,
            Connection::parse("tcp://192.0.2.6:9100").unwrap()
        ]
    );
}

#[test]
fn brother_scope_matches_operational_models() {
    let brother = BrotherQlRasterDriver;
    let families: Vec<_> = BrotherQlRasterDriver::documented_families().collect();
    let models: std::collections::BTreeSet<_> = families
        .iter()
        .flat_map(|(_, models)| models.iter())
        .collect();
    assert_eq!(brother.id(), "brother_ql_raster");
    assert_eq!(families.len(), 4);
    assert_eq!(models.len(), 18);
    assert_eq!(
        families
            .iter()
            .map(|(_, models)| models.len())
            .sum::<usize>(),
        18
    );
    assert_eq!(brother.models().len(), models.len());
}
