use std::num::{NonZeroU16, NonZeroU32};

use crate::{
    options::{ColorMode, Compression, Cutting, PrintOption, PrintQuality},
    Capabilities, CustomMedia, Error, MediaSpec, MediaTracking, ModelProfile, PrintOptions,
    Resolution, ResolvedMedia,
};

mod raster;
pub(super) mod status;
pub(super) use raster::encode;

pub(super) const DPI_300: Resolution = Resolution {
    horizontal_dpi: NonZeroU16::new(300).unwrap(),
    vertical_dpi: NonZeroU16::new(300).unwrap(),
};
pub(super) const DPI_600: Resolution = Resolution {
    horizontal_dpi: DPI_300.horizontal_dpi,
    vertical_dpi: NonZeroU16::new(600).unwrap(),
};

#[derive(Clone, Copy, Eq, PartialEq)]
pub(super) enum Cutter {
    Manual,
    Automatic,
    End,
    Interval,
}

pub(super) struct Profile {
    pub id: &'static str,
    pub pid: u16,
    pub status_code: [u8; 2],
    pub head_bytes: u8,
    pub min_rows: u16,
    pub max_rows: u16,
    pub cutter: Cutter,
    pub compression: bool,
    pub high_resolution: bool,
    pub two_color: bool,
    pub network: bool,
}

impl Profile {
    pub fn model(&self) -> ModelProfile {
        let mut options = vec![
            PrintOption::Copies,
            PrintOption::Resolution,
            PrintOption::FeedMargins,
            PrintOption::Color,
            PrintOption::Threshold,
            PrintOption::Quality,
        ];
        if self.cutter != Cutter::Manual {
            options.push(PrintOption::Cutting);
        }
        if self.compression {
            options.push(PrintOption::Compression);
        }
        ModelProfile {
            id: self.id.into(),
            manufacturer: "Brother".into(),
            capabilities: Capabilities {
                resolutions: if self.high_resolution {
                    vec![DPI_300, DPI_600]
                } else {
                    vec![DPI_300]
                },
                selectable_options: options,
                status: true,
            },
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Stock {
    pub id: &'static str,
    pub width: u8,
    pub length: u8,
    pub wire_width: u8,
    /// Length reported by the media sensor. Print information uses the nominal length.
    pub status_length: u8,
    /// Minimum fixed-stock raster length. Zero for continuous stock.
    pub min_rows: u16,
    pub columns: u16,
    pub rows: u16,
    /// Place blank padding before the input, as in the corresponding OEM layouts.
    pub pad_before: bool,
    /// Leading unused pins in byte order.
    pub offset: u16,
    pub round: bool,
    pub two_color: bool,
}

impl Stock {
    pub const fn new(
        id: &'static str,
        width: u8,
        length: u8,
        columns: u16,
        rows: u16,
        offset: u16,
    ) -> Self {
        Self {
            id,
            width,
            length,
            wire_width: width,
            status_length: length,
            min_rows: rows,
            pad_before: false,
            columns,
            rows,
            offset,
            round: false,
            two_color: false,
        }
    }

    // The manuals allow 425 rows. The OEM page accepts 426 and transmits
    // 427, bottom-aligned (one blank before 426, two before 425).
    pub const fn label_29x42(offset: u16) -> Self {
        Self {
            min_rows: 427,
            pad_before: true,
            ..Self::new("29x42", 29, 42, 306, 426, offset)
        }
    }

    // A 900-row image starts at row 44 in all three OEM families.
    // The queues clip the first ten rows at 954. Keep the full manual
    // limit and grow the raster beyond 944 rather than lose input.
    pub const fn label_60x86(offset: u16, status_length: u8) -> Self {
        Self {
            status_length,
            min_rows: 944,
            pad_before: true,
            ..Self::new("60x86", 60, 86, 672, 954, offset)
        }
    }

    pub const fn round(mut self) -> Self {
        self.round = true;
        self
    }

    pub fn media_type(self) -> u8 {
        if self.length == 0 {
            0x0a
        } else {
            0x0b
        }
    }

    pub fn resolved(self) -> ResolvedMedia {
        ResolvedMedia {
            spec: MediaSpec::Catalog(self.id.into()),
            dimensions: CustomMedia {
                width_um: NonZeroU32::new(u32::from(self.width) * 1000).unwrap(),
                length_um: NonZeroU32::new(u32::from(self.length) * 1000),
                tracking: if self.length == 0 {
                    MediaTracking::Continuous
                } else {
                    MediaTracking::Gap
                },
            },
        }
    }
}

// Shared values agree across the 720-pin manuals, including 38 × 90 stock.
pub(super) const NARROW: [Stock; 18] = [
    Stock::new("12", 12, 0, 106, 0, 29),
    Stock::new("29", 29, 0, 306, 0, 6),
    Stock::new("38", 38, 0, 413, 0, 12),
    Stock::new("50", 50, 0, 554, 0, 12),
    Stock::new("54", 54, 0, 590, 0, 0),
    Stock::new("62", 62, 0, 696, 0, 12),
    Stock::new("17x54", 17, 54, 165, 566, 0),
    Stock::new("17x87", 17, 87, 165, 956, 0),
    Stock::new("23x23", 23, 23, 236, 202, 42),
    Stock::new("29x90", 29, 90, 306, 991, 6),
    Stock::new("38x90", 38, 90, 413, 991, 12),
    Stock::new("39x48", 39, 48, 425, 495, 6),
    Stock::new("52x29", 52, 29, 578, 271, 0),
    Stock::new("62x29", 62, 29, 696, 271, 12),
    Stock::new("62x100", 62, 100, 696, 1109, 12),
    Stock::new("d12", 12, 12, 94, 94, 113).round(),
    Stock::new("d24", 24, 24, 236, 236, 42).round(),
    Stock::new("d58", 58, 58, 618, 618, 51).round(),
];

// QL-1100's 62 mm tables exceed or fall short of 1296 pins. Its captures
// agree with V6 (56 + 696 + 544), including pin 84 rather than 85 on 23x23.
pub(super) const WIDE: [Stock; 18] = {
    let mut table = NARROW;
    let offsets = [
        74, 50, 56, 56, 44, 56, 44, 44, 84, 50, 56, 50, 44, 56, 56, 156, 85, 94,
    ];
    let mut i = 0;
    while i < table.len() {
        table[i].offset = offsets[i];
        i += 1;
    }
    table
};
pub(super) const WIDE_EXTRA: [Stock; 3] = [
    Stock::new("102", 102, 0, 1164, 0, 56),
    Stock::new("102x51", 102, 51, 1164, 526, 56),
    Stock::new("102x152", 102, 152, 1164, 1660, 56),
];

// These OEMs send the 35-dot round-label offset as blank raster rows
// with zero commanded feed, independently of the 94-dot printable area.
pub(super) fn pad_small_round(stocks: &mut [Stock]) {
    if let Some(stock) = stocks.iter_mut().find(|stock| stock.id == "d12") {
        stock.min_rows = 129;
        stock.pad_before = true;
    }
}

pub(super) trait Family: Sync {
    fn reference(&self) -> &'static str;
    fn profiles(&self) -> &'static [Profile];
    fn stocks(&self, profile: &Profile) -> Vec<Stock>;
    fn initialize(&self, profile: &Profile, out: &mut Vec<u8>);
    fn header(&self, profile: &Profile, page: &Page, out: &mut Vec<u8>);
    fn status_layout(&self, profile: &Profile) -> status::Layout;
}

pub(super) struct Page {
    pub stock: Stock,
    pub rows: u32,
    pub later: bool,
    pub quality: bool,
    pub margin: u16,
    pub compressed: bool,
    pub high_resolution: bool,
    pub two_color: bool,
    pub cut_interval: Option<u8>,
    pub cut_at_end: bool,
}

impl Page {
    pub fn info(&self, profile: &Profile, out: &mut Vec<u8>) {
        // All captured queues validate width on die-cuts except d12. Nominal
        // length can differ from the sensor value. USB preflight checks both.
        let validity = match self.stock.id {
            _ if self.stock.length == 0 => 0x86,
            "d12" => 0x8e,
            _ if matches!(profile.id, "QL-500" | "QL-560") => 0x8e,
            _ => 0x84,
        };
        let quality = if self.quality { 0x40 } else { 0 };
        out.extend([
            0x1b,
            b'i',
            b'z',
            validity | quality,
            self.stock.media_type(),
            self.stock.wire_width,
            self.stock.length,
        ]);
        out.extend(self.rows.to_le_bytes());
        out.extend([u8::from(self.later), 0]);
    }

    // Shared QL-700/600/800 monochrome sequence observed across the OEM
    // queues. The second cut command must not re-enable an explicit no-cut.
    pub fn monochrome_header(&self, profile: &Profile, out: &mut Vec<u8>) {
        self.info(profile, out);
        self.automatic_cut(out);
        self.expansion(out);
        self.interval(out);
        self.automatic_cut(out);
        self.feed(out);
        command(out, b'J', 1);
        self.compression(out);
    }

    pub fn automatic_cut(&self, out: &mut Vec<u8>) {
        command(
            out,
            b'M',
            if self.cut_interval.is_some() { 0x40 } else { 0 },
        );
    }

    pub fn interval(&self, out: &mut Vec<u8>) {
        if let Some(interval) = self.cut_interval {
            command(out, b'A', interval);
        }
    }

    pub fn expansion(&self, out: &mut Vec<u8>) {
        let mode = (u8::from(self.cut_at_end) * 8)
            | (u8::from(self.high_resolution) * 64)
            | u8::from(self.two_color);
        command(out, b'K', mode);
    }

    pub fn feed(&self, out: &mut Vec<u8>) {
        out.extend([0x1b, b'i', b'd']);
        out.extend(self.margin.to_le_bytes());
    }

    pub fn compression(&self, out: &mut Vec<u8>) {
        out.extend([b'M', if self.compressed { 2 } else { 0 }]);
    }
}

pub(super) fn command(out: &mut Vec<u8>, code: u8, value: u8) {
    out.extend([0x1b, b'i', code, value]);
}

pub(super) fn initialize(out: &mut Vec<u8>, nulls: usize) {
    out.resize(nulls, 0);
    out.extend([0x1b, b'@']);
}

pub(super) fn settings(
    profile: &Profile,
    stock: Stock,
    options: &PrintOptions,
) -> Result<(PrintOptions, u16), Error> {
    options.validate(&profile.model().capabilities.selectable_options)?;
    let resolution = options.resolution.unwrap_or(DPI_300);
    let color = options.color.unwrap_or(if stock.two_color {
        ColorMode::TwoColor
    } else {
        ColorMode::Monochrome
    });
    let compression = options.compression.unwrap_or(Compression::Disabled);
    let quality = options.quality.unwrap_or(PrintQuality::Speed);
    let cutting = options.cutting.unwrap_or(match profile.cutter {
        Cutter::Manual => Cutting::None,
        _ => Cutting::AfterEachLabel,
    });
    let unsupported = |option| Err(Error::UnsupportedOption(option));
    if resolution != DPI_300
        && !(profile.high_resolution && resolution == DPI_600 && !stock.two_color)
    {
        return unsupported(PrintOption::Resolution);
    }
    if color
        != if stock.two_color {
            ColorMode::TwoColor
        } else {
            ColorMode::Monochrome
        }
    {
        return unsupported(PrintOption::Color);
    }
    if stock.two_color && compression == Compression::Enabled {
        return unsupported(PrintOption::Compression);
    }
    if stock.two_color && options.quality.is_some() {
        return unsupported(PrintOption::Quality);
    }
    let supported_cut = match cutting {
        Cutting::None => true,
        Cutting::AfterEachLabel => profile.cutter != Cutter::Manual,
        Cutting::AfterJob => matches!(profile.cutter, Cutter::End | Cutter::Interval),
        Cutting::Every(_) | Cutting::EveryAndAfterJob(_) => profile.cutter == Cutter::Interval,
    };
    if !supported_cut {
        return unsupported(PrintOption::Cutting);
    }
    let feed_dots = margin(profile, stock, resolution, options)?;
    let dpi = u32::from(resolution.vertical_dpi.get());
    let feed_um = (u32::from(feed_dots) * 25_400 + dpi / 2) / dpi;
    let effective = PrintOptions {
        copies: Some(options.copies.unwrap_or(NonZeroU16::MIN)),
        resolution: Some(resolution),
        cutting: Some(cutting),
        compression: Some(compression),
        color: Some(color),
        quality: (!stock.two_color).then_some(quality),
        threshold: Some(options.threshold.unwrap_or(128)),
        feed_margins: Some(crate::options::FeedMargins {
            leading_um: feed_um,
            trailing_um: feed_um,
        }),
        ..options.clone()
    };
    Ok((effective, feed_dots))
}

fn margin(
    profile: &Profile,
    stock: Stock,
    dpi: Resolution,
    options: &PrintOptions,
) -> Result<u16, Error> {
    let scale = dpi.vertical_dpi.get() / 300;
    let default = if stock.length == 0 {
        35 * scale
    } else if stock.id == "d12" && matches!(profile.id, "QL-500" | "QL-560") {
        // V6 §3.2.3 specifies this exception. Other implicated models have OEM evidence for zero.
        35
    } else {
        0
    };
    let Some(margin) = options.feed_margins else {
        return Ok(default);
    };
    if margin.leading_um != margin.trailing_um {
        return Err(Error::UnsupportedOption(PrintOption::FeedMargins));
    }
    let dots = (u64::from(margin.leading_um) * u64::from(dpi.vertical_dpi.get()) + 12_700) / 25_400;
    if (stock.length == 0 && (u64::from(35 * scale)..=u64::from(1500 * scale)).contains(&dots))
        || (stock.length != 0 && dots == u64::from(default))
    {
        return Ok(dots as u16);
    }
    Err(Error::UnsupportedOption(PrintOption::FeedMargins))
}
