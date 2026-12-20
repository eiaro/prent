//! Brother P-touch continuous tape. Physical verification covers one PT-P300BT
//! label on 9 mm tape over Windows Bluetooth SPP with trim marks and final feed.
//! Other configurations remain experimental.
//! Supply a full printable-height canvas with image width along the feed direction.
mod raster;
mod status;

use crate::{
    job::EncodedJob,
    options::{ColorMode, Compression, Cutting, PrintOption},
    Capabilities, CustomMedia, Driver, Error, Image, MediaSpec, MediaTracking, ModelProfile,
    PreparedJob, PrintOptions, PrintResult, PrinterStatus, Resolution, ResolvedMedia, Transport,
};
use std::{num::NonZeroU16, sync::OnceLock, time::Duration};

pub const DRIVER_ID: &str = "brother_ptouch_raster";
/// Register once for the documented P-touch families and observed PT-P300BT variant.
pub struct BrotherPtouchRasterDriver;

#[derive(Clone, Copy, PartialEq)]
enum Family {
    H500,
    E550,
    P900,
    P300Bt,
}
use Family::*;

// BRO-PT-E550 pp. 5 and 22 restrict different status commands.
// BRO-PT-P900 pp. 5 and 33 require explicit notification on P910BT.
#[derive(Clone, Copy, PartialEq)]
enum StatusMode {
    Query,
    NotificationsOnly,
    QueryAndEnable,
}

#[derive(Clone, Copy, PartialEq)]
enum Cutter {
    Manual,
    Full,
    FullAndHalf,
}

struct Profile {
    id: &'static str,
    family: Family,
    // Missing from the P710BT manual. Never infer a model from a generic reply.
    codes: &'static [u8],
    max_mm_per_second: u16,
    cutter: Cutter,
    status_mode: StatusMode,
}
const fn profile(
    id: &'static str,
    family: Family,
    codes: &'static [u8],
    max_mm_per_second: u16,
    cutter: Cutter,
    status_mode: StatusMode,
) -> Profile {
    Profile {
        id,
        family,
        codes,
        max_mm_per_second,
        cutter,
        status_mode,
    }
}
use Cutter::{Full, FullAndHalf, Manual};
use StatusMode::{NotificationsOnly, Query, QueryAndEnable};

// Normal-mode speed ceilings from BRO-PT-SPEED. BRO-PT-P900 p. 24
// lists both 'o' and 69h for P900W. Neither has been verified on hardware.
const PROFILES: &[Profile] = &[
    profile("PT-H500", H500, &[0x64], 30, Full, Query),
    profile("PT-P700", H500, &[0x67], 30, Full, Query),
    profile("PT-E500", H500, &[0x65], 30, Full, Query),
    profile(
        "PT-E550W",
        E550,
        &[0x66],
        30,
        FullAndHalf,
        NotificationsOnly,
    ),
    profile(
        "PT-P750W",
        E550,
        &[0x68],
        30,
        FullAndHalf,
        NotificationsOnly,
    ),
    profile("PT-P710BT", E550, &[], 20, Full, QueryAndEnable),
    profile("PT-P900", P900, &[0x71], 60, FullAndHalf, Query),
    profile("PT-P900W", P900, &[0x69, b'o'], 60, FullAndHalf, Query),
    profile("PT-P950NW", P900, &[0x70], 60, FullAndHalf, Query),
    profile("PT-P910BT", P900, &[0x78], 20, FullAndHalf, QueryAndEnable),
    profile("PT-P300BT", P300Bt, &[0x72], 20, Manual, Query),
];

fn lookup(id: &str) -> Result<&'static Profile, Error> {
    PROFILES
        .iter()
        .find(|p| p.id == id)
        .ok_or_else(|| Error::UnsupportedModel(id.into()))
}

#[derive(Clone, Copy)]
struct Tape {
    id: &'static str,
    width: u8,
    start: usize,
    dots: u32,
}
const fn tape(id: &'static str, width: u8, start: usize, dots: u32) -> Tape {
    Tape {
        id,
        width,
        start,
        dots,
    }
}
// First transmitted bit is on the right side of the pin diagram (section 2.3).
const NINE_MM: Tape = tape("9", 9, 39, 50);
const STANDARD: &[Tape] = &[
    tape("3.5", 4, 52, 24),
    tape("6", 6, 48, 32),
    NINE_MM,
    tape("12", 12, 29, 70),
    tape("18", 18, 8, 112),
    tape("24", 24, 0, 128),
];
const WIDE: &[Tape] = &[
    tape("3.5", 4, 264, 48),
    tape("6", 6, 256, 64),
    tape("9", 9, 235, 106),
    tape("12", 12, 213, 150),
    tape("18", 18, 171, 234),
    tape("24", 24, 128, 320),
    tape("36", 36, 61, 454),
];

impl Tape {
    fn media(self) -> ResolvedMedia {
        let um = if self.width == 4 {
            3500
        } else {
            u32::from(self.width) * 1000
        };
        ResolvedMedia {
            spec: self.id.into(),
            dimensions: CustomMedia {
                width_um: um.try_into().unwrap(),
                length_um: None,
                tracking: MediaTracking::Continuous,
            },
        }
    }
}

impl Profile {
    fn dpi(&self) -> u16 {
        if self.family == P900 {
            360
        } else {
            180
        }
    }

    fn margin_dots(&self) -> u8 {
        if self.family == P300Bt {
            28
        } else {
            14
        }
    }

    fn tapes(&self) -> &'static [Tape] {
        match self.family {
            P300Bt => &[NINE_MM],
            P900 => WIDE,
            _ => STANDARD,
        }
    }
    fn tape(&self, spec: &MediaSpec) -> Result<Tape, Error> {
        self.tapes()
            .iter()
            .copied()
            .find(|t| matches!(spec, MediaSpec::Catalog(id) if id == t.id))
            .ok_or_else(|| Error::UnsupportedMedia(format!("{spec:?}")))
    }
    fn model(&self) -> ModelProfile {
        use PrintOption as O;
        let mut selectable_options = vec![
            O::Threshold,
            O::FinalFeed,
            O::Color,
            O::Compression,
            O::Resolution,
        ];
        let dpi = NonZeroU16::new(self.dpi()).unwrap();
        let resolutions = vec![Resolution {
            horizontal_dpi: dpi,
            vertical_dpi: dpi,
        }];
        selectable_options.push(if self.cutter == Manual {
            O::TrimMarks
        } else {
            O::Cutting
        });
        if self.cutter == Cutter::FullAndHalf {
            selectable_options.push(O::HalfCut);
        }
        ModelProfile {
            id: self.id.into(),
            manufacturer: "Brother".into(),
            capabilities: Capabilities {
                selectable_options,
                resolutions,
                status: self.status_mode != StatusMode::NotificationsOnly,
            },
        }
    }
    fn settings(&self, media: &ResolvedMedia, o: &PrintOptions) -> Result<PrintOptions, Error> {
        if self.tape(&media.spec)?.media() != *media {
            return Err(Error::UnsupportedMedia("tape dimensions".into()));
        }
        let caps = &BrotherPtouchRasterDriver
            .models()
            .iter()
            .find(|m| m.id == self.id)
            .expect("each profile has a public model")
            .capabilities;
        o.validate(&caps.selectable_options)?;
        if o.resolution.is_some_and(|r| !caps.resolutions.contains(&r)) {
            return Err(Error::UnsupportedOption(PrintOption::Resolution));
        }
        if o.color.is_some_and(|c| c != ColorMode::Monochrome) {
            return Err(Error::UnsupportedOption(PrintOption::Color));
        }
        if o.compression == Some(Compression::Disabled) {
            return Err(Error::UnsupportedOption(PrintOption::Compression));
        }
        let feed = o.final_feed.unwrap_or(true);
        let cut = o.cutting.unwrap_or(Cutting::None);
        if !matches!(
            cut,
            Cutting::None | Cutting::AfterJob | Cutting::AfterEachLabel
        ) {
            return Err(Error::InvalidConfiguration("single-label cutting"));
        }
        if self.family == P300Bt && !feed && o.trim_marks == Some(false) {
            return Err(Error::InvalidConfiguration(
                "unverified trim and feed combination",
            ));
        }
        Ok(PrintOptions {
            threshold: Some(o.threshold.unwrap_or(128)),
            final_feed: Some(feed),
            trim_marks: (self.cutter == Cutter::Manual).then_some(o.trim_marks.unwrap_or(true)),
            half_cut: (self.cutter == Cutter::FullAndHalf).then_some(o.half_cut.unwrap_or(false)),
            cutting: (self.cutter != Cutter::Manual).then_some(cut),
            resolution: caps.resolutions.first().copied(),
            color: Some(ColorMode::Monochrome),
            compression: Some(Compression::Enabled),
            ..Default::default()
        })
    }
}

impl Driver for BrotherPtouchRasterDriver {
    fn id(&self) -> &str {
        DRIVER_ID
    }
    fn models(&self) -> &[ModelProfile] {
        static MODELS: OnceLock<Vec<ModelProfile>> = OnceLock::new();
        MODELS.get_or_init(|| PROFILES.iter().map(Profile::model).collect())
    }
    fn compatible_media(&self, m: &ModelProfile) -> Vec<ResolvedMedia> {
        lookup(&m.id)
            .map(|p| p.tapes().iter().map(|t| t.media()).collect())
            .unwrap_or_default()
    }
    fn resolve_media(&self, m: &ModelProfile, s: &MediaSpec) -> Result<ResolvedMedia, Error> {
        Ok(lookup(&m.id)?.tape(s)?.media())
    }
    fn validate_options(
        &self,
        m: &ModelProfile,
        media: &ResolvedMedia,
        o: &PrintOptions,
    ) -> Result<(), Error> {
        lookup(&m.id)?.settings(media, o).map(drop)
    }
    fn prepare(
        &self,
        m: &ModelProfile,
        media: &ResolvedMedia,
        image: &Image,
        o: &PrintOptions,
    ) -> Result<EncodedJob, Error> {
        let p = lookup(&m.id)?;
        raster::encode(p, p.tape(&media.spec)?, image, p.settings(media, o)?)
    }
    fn status(
        &self,
        t: &mut dyn Transport,
        m: &ModelProfile,
        timeout: Duration,
    ) -> Result<PrinterStatus, Error> {
        status::query(t, lookup(&m.id)?, timeout).map(|packet| packet.status)
    }
    fn preflight(
        &self,
        t: &mut dyn Transport,
        j: &PreparedJob,
        timeout: Duration,
    ) -> Result<(), Error> {
        status::preflight(t, lookup(j.model_id())?, j, timeout)
    }
    fn submit(
        &self,
        t: &mut dyn Transport,
        j: &PreparedJob,
        timeout: Duration,
    ) -> Result<PrintResult, Error> {
        status::submit(t, lookup(j.model_id())?, j, timeout)
    }
}
