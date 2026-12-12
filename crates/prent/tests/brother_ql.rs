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
            Some(&0x1a)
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
fn family_sequences_have_expected_modes_head_width_and_initialization() {
    let cases = [
        ("QL-700", 200, 90, Some(1), false),
        ("QL-1050", 350, 162, Some(1), false),
        ("QL-600", 400, 90, Some(1), false),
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
fn ql650td_repeats_auto_cut_for_independent_pages() {
    // The OEM 62X1 two-page capture repeats both controls. A 62X2 poster
    // is one logical page and omits ESC i M on the continuation strip.
    let printer = builder("QL-650TD", "62").build().unwrap();
    let image = Image::from_rgb8(696, 800, vec![255; 696 * 800 * 3]).unwrap();
    let job = printer
        .prepare_pages(
            &[image.clone(), image],
            &PrintOptions {
                cutting: Some(Cutting::AfterEachLabel),
                ..PrintOptions::default()
            },
        )
        .unwrap();
    assert_eq!(job.page_ends().len(), 2);
    let mut start = 0;
    for (index, &end) in job.page_ends().iter().enumerate() {
        let page = &job.payload()[start..end];
        let info = command(page, b"\x1biz", 18);
        assert_eq!(info[8], index as u8);
        assert_eq!(&info[10..], b"\x1biK\x08\x1biM\x40");
        assert_eq!(page.last(), Some(if index == 0 { &0x0c } else { &0x1a }));
        start = end;
    }
}

#[test]
fn monochrome_headers_preserve_explicit_no_cut_on_every_page() {
    for model in [
        "QL-700",
        "QL-600",
        "QL-710W",
        "QL-720NW",
        "QL-800",
        "QL-810W",
        "QL-820NWB",
    ] {
        let printer = builder(model, "62").build().unwrap();
        let options = PrintOptions {
            cutting: Some(Cutting::None),
            ..Default::default()
        };
        let job = printer
            .prepare_pages(&[black(), black()], &options)
            .unwrap();
        let mut start = 0;
        for &end in job.page_ends() {
            let page = &job.payload()[start..end];
            let control = b"\x1biM\x00\x1biK\x00\x1biM\x00\x1bid\x23\x00\x1biJ\x01M\x00";
            assert!(page.windows(control.len()).any(|w| w == control), "{model}");
            assert!(!page.windows(4).any(|w| w == b"\x1biM\x40"));
            start = end;
        }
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
            &[
                if stock == "d12" { 0x8e } else { 0x84 },
                0x0b,
                width,
                length
            ]
        );
        assert_eq!(command(job.payload(), b"\x1bid", 2), &[feed, 0]);
    }
}

// Independent documented input sizes with empirical wire offsets at 300 dpi.
// V6 PDF pp. 7-12, QL-600/800/1100 PDFs pp. 17-24. Zero length denotes a roll.
// Columns: id, width, length, 720-pin offset, 1296-pin offset (both wide families use 84 for 23x23).
const COMMON_STOCK: &[(&str, usize, usize, usize, usize)] = &[
    ("12", 106, 0, 29, 74),
    ("29", 306, 0, 6, 50),
    ("38", 413, 0, 12, 56),
    ("50", 554, 0, 12, 56),
    ("54", 590, 0, 0, 44),
    ("62", 696, 0, 12, 56),
    ("17x54", 165, 566, 0, 44),
    ("17x87", 165, 956, 0, 44),
    ("23x23", 236, 202, 42, 84),
    ("29x90", 306, 991, 6, 50),
    ("38x90", 413, 991, 12, 56),
    ("39x48", 425, 495, 6, 50),
    ("52x29", 578, 271, 0, 44),
    ("62x29", 696, 271, 12, 56),
    ("62x100", 696, 1109, 12, 56),
    ("d12", 94, 94, 113, 156),
    ("d24", 236, 236, 42, 85),
    ("d58", 618, 618, 51, 94),
];

type StockCase = (&'static str, usize, usize, usize);

fn manual_stock(family: &str, model: &str, head: usize) -> Vec<StockCase> {
    let mut table: Vec<_> = COMMON_STOCK
        .iter()
        .map(|&(id, w, h, narrow, wide)| {
            let pin = if head == 1296 { wide } else { narrow };
            (id, w, h, pin)
        })
        .collect();
    if head == 1296 {
        table.extend([
            ("102", 1164, 0, 56),
            ("102x51", 1164, 526, 56),
            ("102x152", 1164, 1660, 56),
        ]);
    }
    if matches!(family, "R102" | "R101" | "R100") {
        table.extend([
            ("29x42", 306, 425, if head == 720 { 6 } else { 50 }),
            ("60x86", 672, 954, if head == 720 { 24 } else { 68 }),
        ]);
    }
    if family == "R101" {
        table.extend([("54x29", 602, 271, 64), ("62red", 696, 0, 12)]);
    }
    if family == "R100" && model != "QL-1115NWB" {
        table.extend([("103", 1200, 0, 38), ("103x164", 1200, 1822, 38)]);
    }
    table
}

fn check_stock(
    model: &str,
    (stock, width, length, offset): StockCase,
    head: usize,
    roll_limit: usize,
    high_res: bool,
) {
    let driver = BrotherQlRasterDriver;
    let printer = builder(model, stock).build().unwrap();
    for scale in 1..=if high_res && stock != "62red" { 2 } else { 1 } {
        let resolution = Resolution {
            horizontal_dpi: NonZeroU16::new(300).unwrap(),
            vertical_dpi: NonZeroU16::new(300 * scale as u16).unwrap(),
        };
        let geometry = driver
            .media_geometry(model, &stock.into(), resolution)
            .unwrap();
        assert_eq!(usize::from(geometry.width_dots), width, "{model} {stock}");
        assert_eq!(
            geometry.length_dots,
            (length != 0).then_some((if stock == "29x42" { 426 } else { length } * scale) as u32),
            "{model} {stock}"
        );
        assert_eq!(
            usize::from(geometry.leading_unused_head_dots),
            offset,
            "{model} {stock}"
        );
        let options = PrintOptions {
            resolution: Some(resolution),
            ..Default::default()
        };
        // Exercise the two roll limits separately to keep allocations small.
        let check = |w: usize, h: usize| {
            let mut pixels = vec![255; w * h * 3];
            pixels[..3].fill(0);
            pixels[(w * h - 1) * 3..].fill(0);
            let image = Image::from_rgb8(w as u32, h as u32, pixels).unwrap();
            let job = printer.prepare(&image, &options).unwrap();
            let leading = match stock {
                "29x42" => scale,
                "d12"
                    if matches!(
                        model,
                        "QL-550"
                            | "QL-700"
                            | "QL-600"
                            | "QL-710W"
                            | "QL-720NW"
                            | "QL-800"
                            | "QL-810W"
                            | "QL-820NWB"
                    ) =>
                {
                    35 * scale
                }
                _ => 0,
            };
            let total = match stock {
                "29x42" => 427 * scale,
                "60x86" => h.max(944 * scale),
                "d12" => 94 * scale + leading,
                _ => h,
            };
            assert_eq!(
                command(job.payload(), b"\x1biz", 10)[4..8],
                (total as u32).to_le_bytes(),
                "{model} {stock}"
            );
            let bytes = head / 8;
            let color = stock == "62red";
            let header = if color {
                [b'w', 1, 90]
            } else {
                [b'g', 0, bytes as u8]
            };
            let stride = (bytes + 3) * if color { 2 } else { 1 };
            let rows = command(job.payload(), &header, stride * total - 3);
            for n in (0..leading).chain(leading + h..total) {
                assert!(rows[n * stride..n * stride + bytes].iter().all(|&b| b == 0));
            }
            let rows = &rows[leading * stride..];
            for (y, pin) in [(0, offset + width - 1), (h - 1, offset + width - w)] {
                let mut expected = vec![0; bytes];
                expected[pin / 8] = 0x80 >> (pin % 8);
                assert_eq!(
                    &rows[y * stride..y * stride + bytes],
                    expected,
                    "{model} {stock}"
                );
            }
        };
        let height = if length == 0 { roll_limit } else { length };
        if length == 0 {
            check(width, 400 * scale);
            check(1, height * scale);
        } else {
            check(width, height * scale);
        }
        if stock == "60x86" {
            check(width, 900 * scale);
        }
        // Narrower OEM inputs keep their original physical pin coordinates.
        match stock {
            "54x29" => check(596, 271 * scale),
            "102" => check(1146, 1000 * scale),
            "d12" if model == "QL-800" => check(94, 70 * scale),
            _ => {}
        }
        let limit = if stock == "29x42" {
            check(width, 426 * scale);
            426
        } else {
            height
        };
        for (w, h) in [(width + 1, 1), (1, limit * scale + 1)] {
            let oversized = Image::from_rgb8(w as u32, h as u32, vec![0; w * h * 3]).unwrap();
            assert!(
                matches!(
                    printer.prepare(&oversized, &options),
                    Err(Error::InvalidConfiguration(_))
                ),
                "{model} {stock}"
            );
        }
    }
}

#[test]
fn documented_printable_edges_survive_wire_order_and_feed() {
    for (family, models, head, roll_limit, high_res) in [
        (
            "V6",
            &["QL-500", "QL-550", "QL-560", "QL-650TD"][..],
            720,
            11811,
            false,
        ),
        ("V6", &["QL-570", "QL-580N", "QL-700"], 720, 11811, true),
        ("V6", &["QL-1050", "QL-1060N"], 1296, 35433, false),
        ("R102", &["QL-600", "QL-710W", "QL-720NW"], 720, 11811, true),
        (
            "R101",
            &["QL-800", "QL-810W", "QL-820NWB"],
            720,
            11811,
            true,
        ),
        (
            "R100",
            &["QL-1100", "QL-1110NWB", "QL-1115NWB"],
            1296,
            35434,
            false,
        ),
    ] {
        for &model in models {
            let table = manual_stock(family, model, head);
            let driver = BrotherQlRasterDriver;
            let profile = driver.models().iter().find(|p| p.id == model).unwrap();
            let catalog = driver.compatible_media(profile);
            assert_eq!(catalog.len(), table.len(), "{model}");
            for case @ (stock, width, _, offset) in table {
                assert!(
                    catalog.iter().any(|m| m.spec == stock.into()),
                    "{model} {stock}"
                );
                assert!(offset + width <= head);
                check_stock(model, case, head, roll_limit, high_res);
            }
        }
    }
}

#[test]
fn short_images_have_fixed_leading_rows_and_trailing_blanks() {
    // One mark on the first row and two on the last detect shifts and reversal.
    let mut pixels = vec![255; 2 * 3 * 3];
    pixels[..3].fill(0);
    pixels[12..].fill(0);
    let image = Image::from_rgb8(2, 3, pixels).unwrap();
    for (model, stock, leading, total, bytes) in [
        ("QL-550", "d12", 35, 129, 90),
        ("QL-700", "d12", 35, 129, 90),
        ("QL-600", "d12", 35, 129, 90),
        ("QL-800", "d12", 35, 129, 90),
        ("QL-1100", "d12", 0, 94, 162),
        ("QL-600", "29x42", 1, 427, 90),
        ("QL-800", "29x42", 1, 427, 90),
        ("QL-1100", "29x42", 1, 427, 162),
        ("QL-600", "60x86", 0, 944, 90),
        ("QL-800", "60x86", 0, 944, 90),
        ("QL-1100", "60x86", 0, 944, 162),
    ] {
        let printer = builder(model, stock).build().unwrap();
        for &resolution in &printer.capabilities().resolutions {
            let scale = usize::from(resolution.vertical_dpi.get() / 300);
            let options = PrintOptions {
                resolution: Some(resolution),
                ..Default::default()
            };
            let job = printer.prepare(&image, &options).unwrap();
            let rows = total * scale;
            assert_eq!(
                command(job.payload(), b"\x1biz", 10)[4..8],
                (rows as u32).to_le_bytes()
            );
            let raster = command(
                job.payload(),
                &[b'g', 0, bytes as u8],
                rows * (bytes + 3) - 3,
            );
            let marks: Vec<_> = raster
                .chunks(bytes + 3)
                .enumerate()
                .filter_map(|(y, row)| {
                    let count: u32 = row[..bytes].iter().map(|b| b.count_ones()).sum();
                    (count != 0).then_some((y, count))
                })
                .collect();
            assert_eq!(
                marks,
                [(leading * scale, 1), (leading * scale + 2, 2)],
                "{model} {stock}"
            );
        }
    }
}

#[test]
fn ql600_family_preserves_60x86_input_without_inserting_blank_rows() {
    for model in ["QL-600", "QL-710W", "QL-720NW"] {
        for (stock, rows) in [("60x86", 944_u32), ("60x86", 954)] {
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
