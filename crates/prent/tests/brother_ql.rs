use std::{
    io,
    num::{NonZeroU16, NonZeroU8},
    sync::{Arc, Mutex},
    time::Duration,
};

use prent::{
    drivers::brother_ql::BrotherQlRasterDriver,
    options::{ColorMode, Compression, Cutting, FeedMargins, PrintOption, PrintQuality},
    status::{PrinterCondition, PrinterState},
    transport::TransportCapabilities,
    *,
};

fn builder(model: &str, media: &str) -> PrinterBuilder {
    let mut registry = DriverRegistry::new();
    registry.register(Arc::new(BrotherQlRasterDriver)).unwrap();
    Printer::builder()
        .registry(Arc::new(registry))
        .model(model)
        .media(media)
}

fn black() -> Image {
    Image::from_rgb8(1, 1, vec![0, 0, 0]).unwrap()
}

fn command<'a>(payload: &'a [u8], prefix: &[u8], parameter_count: usize) -> &'a [u8] {
    let start = payload
        .windows(prefix.len())
        .position(|window| window == prefix)
        .unwrap()
        + prefix.len();
    &payload[start..start + parameter_count]
}

#[test]
fn documented_models_and_stock_catalogs_prepare_jobs_offline() {
    let driver = BrotherQlRasterDriver;
    let catalog = driver.models();
    assert_eq!(catalog.len(), 18);
    assert_eq!(
        catalog
            .iter()
            .map(|model| &model.id)
            .collect::<std::collections::BTreeSet<_>>()
            .len(),
        18
    );
    for model in catalog {
        let stock = driver.compatible_media(model);
        assert!(stock.iter().any(|item| item.spec == "38x90".into()));
        assert!(stock.iter().any(|item| item.spec == "d12".into()));
        assert!(stock.iter().all(|item| item.spec != "62X2".into()));
        let printer = builder(&model.id, "62").build().unwrap();
        assert_eq!(
            printer
                .prepare(&black(), &PrintOptions::default())
                .unwrap()
                .payload()
                .last(),
            Some(if model.id == "QL-600" { &0xff } else { &0x1a })
        );
    }
    assert!(matches!(
        builder("QL-1115NWB", "103").build(),
        Err(Error::UnsupportedMedia(_))
    ));
    assert!(builder("QL-1115NWB", "102x152").build().is_ok());
    assert!(matches!(
        builder("QL-700", "62red").build(),
        Err(Error::UnsupportedMedia(_))
    ));
    assert!(matches!(
        builder("QL-700", "62X2").build(),
        Err(Error::UnsupportedMedia(_))
    ));
    assert_eq!(
        builder("QL-700", "12Dia").build().unwrap().media().spec,
        "d12".into()
    );
}

#[test]
fn family_sequences_have_documented_modes_head_width_and_initialization() {
    let cases = [
        ("QL-700", 200, 90, None, false),
        ("QL-1050", 350, 162, Some(1), false),
        ("QL-600", 200, 90, Some(1), false),
        ("QL-800", 400, 90, Some(1), true),
        ("QL-1100", 350, 162, Some(1), true),
    ];
    for (model, nulls, width, mode, notifications) in cases {
        let printer = builder(model, "29").build().unwrap();
        let job = printer.prepare(&black(), &PrintOptions::default()).unwrap();
        let data = job.payload();
        assert!(data[..nulls].iter().all(|&b| b == 0));
        assert_eq!(&data[nulls..nulls + 2], b"\x1b@");
        assert_eq!(
            data.get(nulls + 2..nulls + 5) == Some(b"\x1bia"),
            mode.is_some()
        );
        assert_eq!(data.windows(4).any(|w| w == b"\x1bi!\x00"), notifications);
        assert_eq!(command(data, b"\x1biz", 4), &[0x86, 0x0a, 29, 0]);
        let row = command(data, &[b'g', 0, width], width as usize);
        let pin = if width == 90 { 311 } else { 355 };
        assert_eq!(row[pin / 8], 0x80 >> (pin % 8));
        assert_eq!(row.iter().map(|b| b.count_ones()).sum::<u32>(), 1);
    }
}

#[test]
fn image_compositing_threshold_and_two_color_raster_pairs() {
    let image = Image::from_rgba8(3, 1, &[0, 0, 0, 0, 0, 0, 0, 255, 255, 0, 0, 255]).unwrap();
    let printer = builder("QL-800", "62red").build().unwrap();
    let job = printer.prepare(&image, &PrintOptions::default()).unwrap();
    assert_eq!(job.options().color, Some(ColorMode::TwoColor));
    assert_eq!(command(job.payload(), b"\x1biK", 1), &[9]);
    let black = command(job.payload(), b"w\x01\x5a", 90);
    let red = command(job.payload(), b"w\x02\x5a", 90);
    assert_eq!(black[88], 0x20);
    assert_eq!(red[88], 0x40);
    assert_eq!(black.iter().map(|b| b.count_ones()).sum::<u32>(), 1);
    assert_eq!(red.iter().map(|b| b.count_ones()).sum::<u32>(), 1);

    let printer = builder("QL-800", "62").build().unwrap();
    let gray = Image::from_rgb8(1, 1, vec![128; 3]).unwrap();
    let job = printer
        .prepare(
            &gray,
            &PrintOptions {
                threshold: Some(129),
                ..PrintOptions::default()
            },
        )
        .unwrap();
    assert_eq!(command(job.payload(), b"g\x00\x5a", 90)[88], 0x10);
}

#[test]
fn compression_quality_cut_intervals_margins_and_page_boundaries() {
    let printer = builder("QL-820NWB", "62").build().unwrap();
    let options = PrintOptions {
        copies: NonZeroU16::new(2),
        compression: Some(Compression::Enabled),
        cutting: Some(Cutting::EveryAndAfterJob(NonZeroU8::new(3).unwrap())),
        feed_margins: Some(FeedMargins {
            leading_um: 10_000,
            trailing_um: 10_000,
        }),
        quality: Some(PrintQuality::Quality),
        ..PrintOptions::default()
    };
    let white = Image::from_rgb8(1, 1, vec![255; 3]).unwrap();
    let job = printer.prepare_pages(&[black(), white], &options).unwrap();
    let mut start = 0;
    for (index, &end) in job.page_ends().iter().enumerate() {
        let page = &job.payload()[start..end];
        assert_eq!(page.last(), Some(if index == 3 { &0x1a } else { &0x0c }));
        let info = command(page, b"\x1biz", 10);
        assert_eq!(info[0], 0xc6);
        assert_eq!(info[8], u8::from(index != 0));
        assert_eq!(command(page, b"\x1biA", 1), &[3]);
        assert_eq!(command(page, b"\x1biK", 1), &[8]);
        assert_eq!(command(page, b"\x1bid", 2), &[118, 0]);
        let data = command(page, b"M\x02", 1);
        assert_eq!(data, if index % 2 == 0 { b"g" } else { b"Z" });
        start = end;
    }
    assert_eq!(job.page_ends().len(), 4);
}

#[test]
fn feed_axis_resolution_and_unsupported_options() {
    let printer = builder("QL-700", "29x90").build().unwrap();
    let resolution = printer.capabilities().resolutions[1];
    let options = PrintOptions {
        resolution: Some(resolution),
        ..PrintOptions::default()
    };
    let job = printer.prepare(&black(), &options).unwrap();
    assert_eq!(command(job.payload(), b"\x1biK", 1), &[0x48]);
    assert_eq!(
        &command(job.payload(), b"\x1biz", 10)[4..8],
        &1982_u32.to_le_bytes()
    );
    let large = Image::from_rgb8(307, 1, vec![0; 921]).unwrap();
    assert!(printer.prepare(&large, &options).is_err());
    assert!(matches!(
        printer.prepare(
            &black(),
            &PrintOptions {
                compression: Some(Compression::Enabled),
                ..options
            }
        ),
        Err(Error::UnsupportedOption(PrintOption::Compression))
    ));
    assert!(matches!(
        builder("QL-800", "62red")
            .build()
            .unwrap()
            .prepare(&black(), &options),
        Err(Error::UnsupportedOption(PrintOption::Resolution))
    ));
}

#[test]
fn fixed_stock_uses_print_dimensions_and_documented_feed_exception() {
    for (model, stock, width, length, feed) in [
        ("QL-500", "d12", 12, 12, 35),
        ("QL-700", "d12", 12, 12, 0),
        ("QL-1050", "102x152", 102, 152, 0),
        ("QL-600", "60x86", 60, 86, 0),
        ("QL-800", "60x86", 60, 86, 0),
        ("QL-1100", "60x86", 60, 86, 0),
        ("QL-1110NWB", "103x164", 104, 164, 0),
    ] {
        let printer = builder(model, stock).build().unwrap();
        let job = printer.prepare(&black(), &PrintOptions::default()).unwrap();
        assert_eq!(
            command(job.payload(), b"\x1biz", 4),
            &[0x8e, 0x0b, width, length]
        );
        assert_eq!(command(job.payload(), b"\x1bid", 2), &[feed, 0]);
    }
}

#[test]
fn ql600_family_accepts_oem_die_cut_rasters_without_inserting_blank_rows() {
    for model in ["QL-600", "QL-710W", "QL-720NW"] {
        for (stock, rows) in [("29x42", 426_u32), ("60x86", 944), ("60x86", 954)] {
            let printer = builder(model, stock).build().unwrap();
            let image = Image::from_rgb8(1, rows, vec![0; rows as usize * 3]).unwrap();
            let job = printer.prepare(&image, &PrintOptions::default()).unwrap();
            let info = command(job.payload(), b"\x1biz", 10);
            assert_eq!(info[4..8], rows.to_le_bytes());
            let first_row = command(job.payload(), &[b'g', 0, 90], 90);
            assert_eq!(
                first_row.iter().map(|byte| byte.count_ones()).sum::<u32>(),
                1
            );
        }
    }
}

fn packet(code: &[u8; 2], kind: u8, width: u8, media: u8, error1: u8) -> Vec<u8> {
    let mut data = vec![0; 32];
    data[..3].copy_from_slice(&[0x80, 0x20, b'B']);
    data[3..5].copy_from_slice(code);
    data[8] = error1;
    data[10] = width;
    data[11] = media;
    data[18] = kind;
    data
}

type Writes = Arc<Mutex<Vec<Vec<u8>>>>;
struct Factory {
    packets: Vec<u8>,
    writes: Writes,
    interrupt: bool,
}
struct Link {
    cursor: io::Cursor<Vec<u8>>,
    writes: Writes,
    interrupt: bool,
}

impl TransportFactory for Factory {
    fn open(&self, _: &Connection, _: Duration) -> Result<Box<dyn Transport>, Error> {
        Ok(Box::new(Link {
            cursor: io::Cursor::new(self.packets.clone()),
            writes: self.writes.clone(),
            interrupt: self.interrupt,
        }))
    }
}

impl Transport for Link {
    fn capabilities(&self) -> TransportCapabilities {
        TransportCapabilities { readable: true }
    }
    fn read(&mut self, data: &mut [u8], _: Duration) -> io::Result<usize> {
        let limit = data.len().min(7);
        let read = io::Read::read(&mut self.cursor, &mut data[..limit])?;
        if read == 0 {
            return Err(io::ErrorKind::TimedOut.into());
        }
        Ok(read)
    }
    fn write(&mut self, data: &[u8], _: Duration) -> io::Result<usize> {
        self.writes.lock().unwrap().push(data.to_vec());
        if self.interrupt && data != b"\x1biS" {
            Err(io::ErrorKind::BrokenPipe.into())
        } else {
            Ok(data.len())
        }
    }
}

fn usb(model: &str, packets: Vec<u8>, interrupt: bool) -> (Printer, Writes) {
    let writes = Writes::default();
    let printer = builder(model, "62")
        .connection("usb://0x04f9:0x2042")
        .transport_factory(Arc::new(Factory {
            packets,
            interrupt,
            writes: writes.clone(),
        }))
        .build()
        .unwrap();
    (printer, writes)
}

#[test]
fn status_decoding_and_preflight_use_the_model_layout() {
    let (printer, writes) = usb("QL-800", packet(b"48", 0, 62, 0x4a, 4), false);
    let status = printer.status().unwrap();
    assert_eq!(status.state, PrinterState::Fault);
    assert_eq!(status.conditions, vec![PrinterCondition::CutterJam]);
    assert_eq!(
        status.loaded_media.unwrap().tracking,
        MediaTracking::Continuous
    );
    assert_eq!(&*writes.lock().unwrap(), &[b"\x1biS".to_vec()]);
    let (printer, writes) = usb("QL-700", packet(b"45", 0, 29, 0x0a, 0), false);
    assert!(matches!(
        printer.print_image(&black(), &PrintOptions::default()),
        Err(Error::Protocol(_))
    ));
    assert_eq!(&*writes.lock().unwrap(), &[b"\x1biS".to_vec()]);

    let (printer, _) = usb("QL-1100", packet(b"4C", 0, 62, 0x0a, 2), false);
    assert_eq!(
        printer.status().unwrap().conditions,
        vec![PrinterCondition::Unknown { field: 1, mask: 2 }]
    );
}

#[test]
fn status_reports_powered_off_and_flagless_errors() {
    for (event, flags, state, condition) in [
        (4, 0, PrinterState::Offline, PrinterCondition::PoweredOff),
        (4, 0x20, PrinterState::Offline, PrinterCondition::PoweredOff),
        (
            2,
            0,
            PrinterState::Fault,
            PrinterCondition::UnspecifiedPrinterError,
        ),
        (2, 4, PrinterState::Fault, PrinterCondition::CutterJam),
    ] {
        let (printer, _) = usb("QL-800", packet(b"48", event, 62, 0x4a, flags), false);
        let status = printer.status().unwrap();
        assert_eq!(status.state, state);
        assert_eq!(status.conditions, [condition]);
    }
}

#[test]
fn status_reports_no_media_from_all_zero_media_fields() {
    for (model, code) in [("QL-700", b"45"), ("QL-800", b"48")] {
        for flags in [0, 1] {
            let (printer, _) = usb(model, packet(code, 0, 0, 0, flags), false);
            let status = printer.status().unwrap();
            assert_eq!(status.state, PrinterState::Fault);
            assert_eq!(status.loaded_media, None);
            assert_eq!(status.conditions, [PrinterCondition::NoMedia]);
        }
    }
}

#[test]
fn submission_waits_between_pages_and_never_replays_after_failure() {
    let ready = packet(b"45", 0, 62, 0x0a, 0);
    let completion = [packet(b"45", 1, 62, 0x0a, 0), packet(b"45", 6, 62, 0x0a, 0)].concat();
    let packets = [ready.clone(), completion.clone(), completion].concat();
    let (printer, writes) = usb("QL-700", packets, false);
    let job = printer
        .prepare_pages(&[black(), black()], &PrintOptions::default())
        .unwrap();
    assert_eq!(printer.submit(&job).unwrap().outcome, PrintOutcome::Printed);
    let writes = writes.lock().unwrap();
    assert_eq!(writes.len(), 3);
    assert_eq!(writes[0], b"\x1biS");
    assert_eq!(
        [writes[1].as_slice(), writes[2].as_slice()].concat(),
        job.payload()
    );

    let (printer, writes) = usb("QL-700", ready.clone(), true);
    let result = printer
        .print_image(&black(), &PrintOptions::default())
        .unwrap();
    assert_eq!(result.outcome, PrintOutcome::Unknown);
    assert!(matches!(result.detail, Some(Error::AmbiguousSubmission(_))));
    assert_eq!(writes.lock().unwrap().len(), 2);

    let (printer, writes) = usb(
        "QL-700",
        [ready, packet(b"45", 2, 62, 0x0a, 4)].concat(),
        false,
    );
    let job = printer
        .prepare_pages(&[black(), black()], &PrintOptions::default())
        .unwrap();
    assert_eq!(printer.submit(&job).unwrap().outcome, PrintOutcome::Failed);
    assert_eq!(writes.lock().unwrap().len(), 2);
}

#[test]
fn delayed_cutter_fault_is_reported_and_tcp_only_confirms_sending() {
    let packets = [
        packet(b"45", 0, 62, 0x0a, 0),
        packet(b"45", 1, 62, 0x0a, 0),
        packet(b"45", 6, 62, 0x0a, 0),
        packet(b"45", 2, 62, 0x0a, 4),
    ]
    .concat();
    let (printer, _) = usb("QL-700", packets, false);
    let result = printer
        .print_image(&black(), &PrintOptions::default())
        .unwrap();
    assert_eq!(result.outcome, PrintOutcome::Failed);

    let writes = Writes::default();
    let printer = builder("QL-820NWB", "62")
        .connection("tcp://printer:9100")
        .transport_factory(Arc::new(Factory {
            packets: Vec::new(),
            writes: writes.clone(),
            interrupt: false,
        }))
        .build()
        .unwrap();
    let job = printer.prepare(&black(), &PrintOptions::default()).unwrap();
    assert_eq!(printer.submit(&job).unwrap().outcome, PrintOutcome::Sent);
    assert_eq!(&*writes.lock().unwrap(), &[job.payload().to_vec()]);
}

#[test]
fn manual_completion_sequence_works_across_all_raster_families() {
    for (model, code, media) in [
        ("QL-550", b"0O", 0x0a),
        ("QL-600", b"4G", 0x4a),
        ("QL-800", b"48", 0x4a),
        ("QL-1100", b"4C", 0x0a),
    ] {
        let packets = [0, 1, 6]
            .map(|kind| packet(code, kind, 62, media, 0))
            .concat();
        let (printer, _) = usb(model, packets, false);
        assert_eq!(
            printer
                .print_image(&black(), &PrintOptions::default())
                .unwrap()
                .outcome,
            PrintOutcome::Printed,
            "{model}"
        );
    }
}
