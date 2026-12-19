use prent::{
    drivers::brother_ptouch::BrotherPtouchRasterDriver, options::Cutting,
    transport::TransportCapabilities, Connection, DriverRegistry, Error, Image, PrintOptions,
    PrintOutcome, Printer, PrinterBuilder, Transport, TransportFactory,
};
use std::{
    io::{self, Read},
    sync::{Arc, Mutex},
    time::Duration,
};

fn builder(model: &str, media: &str) -> PrinterBuilder {
    let mut registry = DriverRegistry::new();
    registry
        .register(Arc::new(BrotherPtouchRasterDriver))
        .unwrap();
    Printer::builder()
        .registry(Arc::new(registry))
        .model(model)
        .media(media)
}
fn frame(width: u32, height: u32) -> Image {
    let mut rgb = vec![255; (width * height * 3) as usize];
    rgb[..3].fill(0);
    rgb[((width * height - 1) * 3) as usize..].fill(0);
    Image::from_rgb8(width, height, rgb).unwrap()
}

// Decode independently of the encoder, including blank head space.
fn dots(job: &[u8], opcode: u8, bytes: usize) -> Vec<(usize, usize)> {
    let mut pos = job.windows(2).position(|s| s == [b'M', 2]).unwrap() + 2;
    let mut ink = Vec::new();
    let mut x = 0;
    while job[pos] != 0x1a {
        assert_eq!(job[pos], opcode);
        let end = pos + 3 + usize::from(u16::from_le_bytes([job[pos + 1], job[pos + 2]]));
        pos += 3;
        let mut column = vec![];
        while pos < end {
            let n = usize::from(job[pos]);
            pos += 1;
            match n {
                0..=127 => {
                    column.extend_from_slice(&job[pos..=pos + n]);
                    pos += 1 + n;
                }
                128 => panic!("reserved run"),
                _ => {
                    column.extend(std::iter::repeat_n(job[pos], 257 - n));
                    pos += 1;
                }
            }
        }
        assert_eq!(pos, end);
        assert_eq!(column.len(), bytes);
        for y in 0..bytes * 8 {
            if column[y / 8] & (128 >> (y % 8)) != 0 {
                ink.push((x, y));
            }
        }
        x += 1;
    }
    assert_eq!(job.len(), pos + 1);
    ink
}

#[test]
fn documented_lengths_and_head_boundaries() {
    for (model, media, min, max, height, start, op, bytes) in [
        ("PT-H500", "3.5", 3, 7058, 24, 52, b'g', 16),
        ("PT-P700", "24", 3, 7058, 128, 0, b'g', 16),
        ("PT-P710BT", "9", 3, 7058, 50, 39, b'G', 16),
        ("PT-P900", "36", 29, 14145, 454, 61, b'G', 70),
        ("PT-P910BT", "6", 29, 14145, 64, 256, b'G', 70),
    ] {
        let p = builder(model, media).build().unwrap();
        let prepare = |w, h| p.prepare(&frame(w, h), &PrintOptions::default());
        for (w, h) in [
            (min - 1, height),
            (max + 1, height),
            (min, height - 1),
            (min, height + 1),
        ] {
            assert!(prepare(w, h).is_err());
        }
        for w in [min, max] {
            let j = prepare(w, height).unwrap();
            assert_eq!(
                dots(j.payload(), op, bytes),
                [(0, start), (w as usize - 1, start + height as usize - 1)]
            );
            if bytes == 70 {
                assert_eq!(&j.payload()[..200], &[0; 200]);
                let z = j.payload().windows(3).position(|v| v == b"\x1biz").unwrap();
                assert_eq!(j.payload()[z + 11], 2);
            }
        }
    }
}

#[test]
fn finishing_is_model_specific() {
    assert!(builder("PT-P300BT", "12").build().is_err());
    let p = builder("PT-P300BT", "9").build().unwrap();
    let prepare = |o| p.prepare(&frame(160, 50), &o);
    let baseline = prepare(PrintOptions::default()).unwrap();
    assert_eq!(dots(baseline.payload(), b'G', 16), [(0, 39), (159, 88)]);
    for (trim, feed, offset) in [(false, true, 126), (true, false, 122)] {
        let j = prepare(PrintOptions {
            trim_marks: Some(trim),
            final_feed: Some(feed),
            ..Default::default()
        })
        .unwrap();
        let mut expected = baseline.payload().to_vec();
        assert_eq!(expected[offset], if trim { 8 } else { 64 });
        expected[offset] = 0;
        assert_eq!(j.payload(), expected);
    }
    assert!(prepare(PrintOptions {
        final_feed: Some(false),
        trim_marks: Some(false),
        ..Default::default()
    })
    .is_err());
    let auto = PrintOptions {
        cutting: Some(Cutting::AfterJob),
        ..Default::default()
    };
    assert!(prepare(auto.clone()).is_err());
    for (model, interval, half) in [
        ("PT-P710BT", false, false),
        ("PT-E500", false, false),
        ("PT-P750W", true, true),
        ("PT-E550W", true, true),
        ("PT-P900W", true, true),
        ("PT-P950NW", true, true),
    ] {
        let p = builder(model, "9").build().unwrap();
        let image = frame(160, if model.starts_with("PT-P9") { 106 } else { 50 });
        let job = p.prepare(&image, &auto).unwrap();
        assert!(job.payload().windows(4).any(|s| s == b"\x1biM\x40"));
        assert_eq!(
            job.payload().windows(4).any(|s| s == b"\x1biA\x01"),
            interval
        );
        let result = p.prepare(
            &image,
            &PrintOptions {
                half_cut: Some(true),
                ..auto.clone()
            },
        );
        assert_eq!(result.is_ok(), half);
        if let Ok(j) = result {
            assert!(j.payload().windows(4).any(|s| s == b"\x1biK\x0c"));
        }
    }
}

#[derive(Clone)]
struct Fragments {
    input: io::Cursor<Vec<u8>>,
    output: Arc<Mutex<Vec<u8>>>,
}
impl TransportFactory for Fragments {
    fn open(&self, _: &Connection, _: Duration) -> Result<Box<dyn Transport>, Error> {
        Ok(Box::new(self.clone()))
    }
}
impl Transport for Fragments {
    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities { readable: true }
    }
    fn read(&mut self, b: &mut [u8], timeout: Duration) -> io::Result<usize> {
        assert!(!timeout.is_zero());
        let n = b.len().min(3);
        self.input.read(&mut b[..n])
    }
    fn write(&mut self, b: &[u8], _: Duration) -> io::Result<usize> {
        let n = b.len().min(7);
        self.output.lock().unwrap().extend(&b[..n]);
        Ok(n)
    }
}
fn packet(event: u8, phase: u8) -> [u8; 32] {
    let mut data = [0; 32];
    data[..6].copy_from_slice(&[128, 32, 66, 48, 114, 48]);
    data[10] = 9;
    data[11] = 1;
    data[18] = event;
    data[19] = phase;
    data
}
fn session(input: Vec<u8>) -> (Printer, Arc<Mutex<Vec<u8>>>) {
    let output = Arc::new(Mutex::new(vec![]));
    let factory = Fragments {
        input: io::Cursor::new(input),
        output: output.clone(),
    };
    let p = builder("PT-P300BT", "9")
        .connection("rfcomm://COM6")
        .transport_factory(Arc::new(factory))
        .build()
        .unwrap();
    (p, output)
}
#[test]
fn fragmented_session_requires_completion_and_never_replays() {
    let reply = packet(0, 0);
    let completed = packet(1, 1);
    let ready = packet(6, 0);
    for (tail, outcome) in [
        (vec![completed, ready], PrintOutcome::Printed),
        (vec![packet(2, 1)], PrintOutcome::Failed),
        (vec![ready], PrintOutcome::Unknown),
        (vec![], PrintOutcome::Unknown),
    ] {
        let mut input = [reply, reply, packet(6, 1)].concat();
        for record in tail {
            input.extend(record);
        }
        let (p, output) = session(input);
        let j = p.prepare(&frame(160, 50), &Default::default()).unwrap();
        let result = p.submit(&j).unwrap();
        assert_eq!(result.outcome, outcome);
        if outcome == PrintOutcome::Unknown {
            assert!(matches!(result.detail, Some(Error::AmbiguousSubmission(_))));
        }
        let mut expected = b"\x1biS\x1biS".to_vec();
        expected.extend(j.payload());
        if outcome == PrintOutcome::Printed {
            expected.extend(b"\x1bia\xff");
        }
        assert_eq!(*output.lock().unwrap(), expected);
    }
}

#[test]
fn mismatched_or_faulted_printer_stops_before_job() {
    for (index, value) in [
        (0, 0),
        (4, 0x66),
        (8, 1),
        (9, 16),
        (10, 12),
        (11, 3),
        (19, 1),
    ] {
        let mut reply = packet(0, 0);
        reply[index] = value;
        let (p, output) = session(reply.to_vec());
        assert!(matches!(
            p.print_image(&frame(160, 50), &Default::default()),
            Err(Error::Protocol(_))
        ));
        assert_eq!(*output.lock().unwrap(), b"\x1biS");
    }
    assert_eq!(
        Connection::parse("rfcomm://COM6").unwrap().uri().unwrap(),
        "rfcomm://COM6"
    );
    for uri in ["rfcomm://COM0", "rfcomm://COM6/other", "rfcomm://6"] {
        assert!(Connection::parse(uri).is_err());
    }
}
