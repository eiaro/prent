use std::{
    io,
    sync::{Arc, Mutex},
    time::Duration,
};

use prent::{
    discovery::DeviceCandidate,
    drivers::dymo_rhino::DymoRhinoRasterDriver,
    options::{Cutting, PrintOption},
    status::{PrinterCondition, PrinterState},
    transport::TransportCapabilities,
    Connection, Driver, DriverRegistry, Error, Image, PrintOptions, PrintOutcome, Printer,
    Transport, TransportFactory,
};

const URI: &str = "usb://0x0922:0x0016";

fn printer(mock: &Mock) -> Printer {
    let mut registry = DriverRegistry::new();
    registry.register(Arc::new(DymoRhinoRasterDriver)).unwrap();
    Printer::builder()
        .registry(Arc::new(registry))
        .model("Rhino 6000")
        .media("9")
        .connection(URI)
        .transport_factory(Arc::new(mock.clone()))
        .build()
        .unwrap()
}

#[test]
fn catalog_and_usb_identity() {
    let d = DymoRhinoRasterDriver;
    let model = &d.models()[0];
    assert_eq!(
        model.capabilities.selectable_options,
        [PrintOption::Threshold]
    );
    assert_eq!(model.capabilities.resolutions[0].horizontal_dpi.get(), 180);
    assert!(model.capabilities.status);
    assert_eq!(d.compatible_media(model)[0].dimensions.width_um.get(), 9000);
    assert!(d.resolve_media(model, &"12".into()).is_err());
    for (uri, expected) in [
        (URI, Some("Rhino 6000")),
        ("usb://0x0922:0x0017", None),
        ("usb://0x0923:0x0016", None),
    ] {
        assert_eq!(
            d.identify(&DeviceCandidate {
                connection: Connection::parse(uri).unwrap(),
                evidence: vec![]
            }),
            expected
        );
    }
}

#[test]
fn asymmetric_columns_and_persistent_offsets() {
    let p = printer(&Mock::default());
    let mut rgb = vec![255; 5 * 50 * 3];
    for (x, y) in [(0, 0), (0, 3), (0, 19), (3, 0), (4, 4), (4, 49)] {
        let i = (y * 5 + x) * 3;
        rgb[i..i + 3].fill(0);
    }
    let image = Image::from_rgb8(5, 50, rgb).unwrap();
    let job = p.prepare(&image, &PrintOptions::default()).unwrap();
    let expected = b"\x1bB\x05\x1bD\x03\x16\x90\0\x80\
                     \x1bD\0\x16\x16\x1bD\x01\x16\x10\
                     \x1bB\x06\x1bD\x06\x16\x01\0\0\0\0\x20";
    assert_eq!(&job.payload()[44..job.payload().len() - 138], expected);
    assert!(matches!(
        p.prepare(
            &image,
            &PrintOptions {
                cutting: Some(Cutting::AfterJob),
                ..Default::default()
            }
        ),
        Err(Error::UnsupportedOption(PrintOption::Cutting))
    ));
    assert!(p
        .prepare(
            &Image::from_rgb8(1, 51, vec![0; 153]).unwrap(),
            &PrintOptions::default()
        )
        .is_err());
}

#[derive(Clone, Default)]
struct Mock {
    events: Arc<Mutex<Vec<Event>>>,
    failure: Option<(usize, Failure)>,
    feed: Arc<Mutex<Feed>>,
}

#[derive(Default)]
struct Feed {
    offset: usize,
    length: usize,
    lines: Vec<[u8; 16]>,
}

impl Feed {
    // Interpret each physical write separately, retaining only printer state.
    // A split command, missing payload or dangling setup must fail this test.
    fn consume(&mut self, mut data: &[u8]) -> usize {
        let before = self.lines.len();
        while !data.is_empty() {
            match data[0] {
                27 => {
                    match data[1] {
                        b'C' => assert_eq!(data[2], 0),
                        b'B' => self.offset = data[2] as usize,
                        b'D' => self.length = data[2] as usize,
                        _ => panic!("unexpected raster command"),
                    }
                    data = &data[3..];
                    assert!(!data.is_empty());
                }
                22 => {
                    let mut line = [0; 16];
                    line[self.offset..self.offset + self.length]
                        .copy_from_slice(&data[1..1 + self.length]);
                    self.lines.push(line);
                    data = &data[1 + self.length..];
                }
                _ => panic!("invalid column boundary"),
            }
        }
        self.lines.len() - before
    }
}

#[derive(Clone, Copy)]
enum Failure {
    Port(u8),
    Reply(&'static [u8]),
    Short,
    Io(io::ErrorKind),
}

#[derive(Debug, PartialEq)]
enum Event {
    Port,
    Write(Vec<u8>),
    Read,
}

impl Mock {
    fn record(&self, event: Event) -> io::Result<Option<Failure>> {
        let mut events = self.events.lock().unwrap();
        events.push(event);
        match self.failure.filter(|(at, _)| *at == events.len()) {
            Some((_, Failure::Io(kind))) => Err(kind.into()),
            Some((_, f)) => Ok(Some(f)),
            None => Ok(None),
        }
    }
}

impl TransportFactory for Mock {
    fn open(&self, _: &Connection, _: Duration) -> Result<Box<dyn Transport>, Error> {
        Ok(Box::new(self.clone()))
    }
}

impl Transport for Mock {
    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities { readable: true }
    }

    fn usb_port_status(&mut self, _: Duration) -> io::Result<u8> {
        Ok(match self.record(Event::Port)? {
            Some(Failure::Port(b)) => b,
            _ => 0x18,
        })
    }

    fn write(&mut self, data: &[u8], timeout: Duration) -> io::Result<usize> {
        assert!(data.len() <= 1024);
        if data != [0; 16] && data != b"\x1bA" {
            let count = self.feed.lock().unwrap().consume(data);
            // Simulate 16 ms of mechanical work per column, including blanks.
            if Duration::from_millis(16 * count as u64) > timeout {
                return Err(io::ErrorKind::TimedOut.into());
            }
            assert!((1..=160).contains(&count));
        }
        Ok(match self.record(Event::Write(data.to_vec()))? {
            Some(Failure::Short) => data.len() - 1,
            _ => data.len(),
        })
    }

    fn read(&mut self, data: &mut [u8], _: Duration) -> io::Result<usize> {
        let reply = match self.record(Event::Read)? {
            Some(Failure::Reply(bytes)) => bytes,
            _ => &[0x40],
        };
        data[..reply.len()].copy_from_slice(reply);
        Ok(reply.len())
    }
}

fn check_writes(image: &Image) -> Vec<u8> {
    use Event::*;
    let mock = Mock::default();
    let p = printer(&mock);
    let job = p.prepare(image, &PrintOptions::default()).unwrap();
    assert_eq!(p.submit(&job).unwrap().outcome, PrintOutcome::Sent);
    let bytes = job.payload();
    let events = mock.events.lock().unwrap();
    assert!(
        matches!(&events[..5], [Port, Write(pre), Write(q), Read, Port]
            if pre == &[0; 16] && q == b"\x1bA")
    );
    let tail = events.len() - 5;
    let mut trailer = b"\x1bD\0".to_vec();
    trailer.extend([22; 75]);
    trailer.extend(b"\x1bD\0");
    trailer.extend([22; 55]);
    assert!(
        matches!(&events[tail..], [Write(q), Read, Port, Write(data), Port]
            if q == b"\x1bA" && data == &trailer)
    );
    let mut wire = Vec::new();
    for (index, event) in events.iter().enumerate() {
        if let Write(data) = event {
            wire.extend_from_slice(data)
        } else {
            assert!(!(5..tail).contains(&index), "extra poll between chunks")
        }
    }
    assert!(wire == bytes, "physical writes differ from prepared job");
    let feed = mock.feed.lock().unwrap();
    let (width, height) = image.dimensions_px();
    assert_eq!(feed.lines.len(), width as usize + 150);
    for (x, line) in feed.lines.iter().enumerate() {
        let mut expected = [0; 16];
        if (20..20 + width as usize).contains(&x) {
            for y in 0..height as usize {
                if image.rgb8()[3 * (y * width as usize + x - 20)] == 0 {
                    expected[(44 + y) / 8] |= 1 << ((44 + y) % 8);
                }
            }
        }
        assert!(*line == expected, "unexpected head dots at column {x}");
    }
    bytes.to_vec()
}

#[test]
fn opaque_query_bytes_and_large_writes() {
    let mut rgb = vec![255; 3 * 20];
    for y in [4, 5, 7, 8, 12, 18] {
        rgb[y * 3..y * 3 + 3].fill(0)
    }
    let data = check_writes(&Image::from_rgb8(1, 20, rgb).unwrap());
    assert_eq!(&data[51..53], b"\x1bA");
    assert!(check_writes(&Image::from_rgb8(10000, 50, vec![0; 1500000]).unwrap()).len() > 65536);
}

#[test]
fn paced_blank_and_mixed_runs_preserve_head_state() {
    // This fits the byte budget but takes 8 s at the simulated feed rate.
    let mut unchunked = b"\x1bD\0".to_vec();
    unchunked.extend([22; 500]);
    assert_eq!(
        Mock::default()
            .write(&unchunked, Duration::from_secs(5))
            .unwrap_err()
            .kind(),
        io::ErrorKind::TimedOut
    );
    let blank = Image::from_rgb8(10000, 1, vec![255; 30000]).unwrap();
    check_writes(&blank);
    let mut rgb = vec![255; 3 * 2048 * 50];
    for x in 0..2048 {
        if x % 400 < 170 {
            let y = if x < 1200 { 4 } else { 49 };
            let i = 3 * (y * 2048 + x);
            rgb[i..i + 3].fill(0);
        }
    }
    check_writes(&Image::from_rgb8(2048, 50, rgb).unwrap());
}

#[test]
fn interrupted_middle_chunk_stops_before_any_more_io() {
    let image = Image::from_rgb8(1000, 1, vec![255; 3000]).unwrap();
    for failure in [
        Failure::Short,
        Failure::Io(io::ErrorKind::Interrupted),
        Failure::Io(io::ErrorKind::TimedOut),
    ] {
        let mock = Mock {
            failure: Some((7, failure)),
            ..Default::default()
        };
        let result = printer(&mock)
            .print_image(&image, &PrintOptions::default())
            .unwrap();
        assert_eq!(result.outcome, PrintOutcome::Unknown);
        assert!(matches!(result.detail, Some(Error::AmbiguousSubmission(_))));
        let events = mock.events.lock().unwrap();
        assert_eq!(events.len(), 7);
        assert!(matches!(&events[6], Event::Write(data) if data == &[22; 160]));
    }
}

#[test]
fn unsupported_port_status_prevents_bulk_io() {
    for diagnostic in [true, false] {
        let mock = Mock {
            failure: Some((1, Failure::Io(io::ErrorKind::Unsupported))),
            ..Default::default()
        };
        let p = printer(&mock);
        if diagnostic {
            assert!(matches!(p.status(), Err(Error::StatusUnavailable)));
        } else {
            assert!(matches!(
                p.print_image(
                    &Image::from_rgb8(1, 1, vec![0; 3]).unwrap(),
                    &PrintOptions::default()
                ),
                Err(Error::StatusUnavailable)
            ));
        }
        assert_eq!(mock.events.lock().unwrap().len(), 1);
    }
}

#[test]
fn stops_at_first_error_without_replay() {
    use Failure::*;
    for (at, failure) in [
        (1, Port(0x30)),
        (1, Port(0xab)),
        (2, Short),
        (4, Io(io::ErrorKind::TimedOut)),
        (4, Reply(&[0x41])),
        (5, Port(0x30)),
        (6, Short),
        (6, Io(io::ErrorKind::Interrupted)),
        (8, Reply(&[0x40, 0])),
        (9, Port(0xff)),
        (11, Port(0x30)),
    ] {
        let mock = Mock {
            failure: Some((at, failure)),
            ..Default::default()
        };
        let result = printer(&mock).print_image(
            &Image::from_rgb8(1, 1, vec![0; 3]).unwrap(),
            &PrintOptions::default(),
        );
        if at == 1 {
            assert!(matches!(result, Err(Error::Protocol(_))))
        } else {
            let result = result.unwrap();
            assert_eq!(result.outcome, PrintOutcome::Unknown);
            assert!(matches!(result.detail, Some(Error::AmbiguousSubmission(_))));
        }
        assert_eq!(mock.events.lock().unwrap().len(), at);
    }
}

#[test]
fn diagnostic_status_keeps_ambiguous_and_unknown_values() {
    let status = |at, failure| {
        printer(&Mock {
            failure: Some((at, failure)),
            ..Default::default()
        })
        .status()
        .unwrap()
    };
    let ready = status(1, Failure::Port(0x18));
    assert_eq!(ready.state, PrinterState::Ready);
    assert!(ready.loaded_media.is_none());
    let media = status(1, Failure::Port(0x30));
    assert_eq!(media.conditions, [PrinterCondition::MediaNotReady]);
    assert!(media.loaded_media.is_none());
    for (s, raw) in [
        (status(1, Failure::Port(0xaf)), "af"),
        (status(3, Failure::Reply(&[0x44])), "44"),
    ] {
        assert_eq!(s.state, PrinterState::Unknown);
        assert!(s.message.unwrap().contains(raw));
    }
}

#[test]
#[ignore = "requires private capture 19 and source.rgb from the handoff"]
fn gdi_reference() {
    let root = std::path::PathBuf::from(std::env::var_os("RHINO_GDI_DIR").unwrap());
    let rgb = std::fs::read(root.join("source.rgb")).unwrap();
    let image = Image::from_rgb8(480, 50, rgb).unwrap();
    let wire = std::fs::read(root.join("19-corrected-wire.bin")).unwrap();
    let data = check_writes(&image);
    assert_eq!(data.len(), 5465);
    assert!(data == wire, "capture 19 differs");
}
