use crate::{Error, Resolution};
use std::num::{NonZeroU16, NonZeroU32};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum PrintOption {
    Copies,
    Cutting,
    Compression,
    Resolution,
    FeedMargins,
    Speed,
    Darkness,
    Color,
    TrimMarks,
    FinalFeed,
    HalfCut,
    Threshold,
    Quality,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum Cutting {
    None,
    AfterJob,
    AfterEachLabel,
    Every(std::num::NonZeroU8),
    EveryAndAfterJob(std::num::NonZeroU8),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PrintQuality {
    Speed,
    Quality,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum Compression {
    Disabled,
    Enabled,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum ColorMode {
    Monochrome,
    TwoColor,
    FullColor,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FeedMargins {
    pub leading_um: u32,
    pub trailing_um: u32,
}

/// Unspecified values delegate to the driver. Darkness is a percentage from 0 to 100.
/// Use struct update syntax to leave unrequested settings at their defaults.
///
/// ```
/// use prent::PrintOptions;
/// let options = PrintOptions { threshold: Some(128), ..PrintOptions::default() };
/// assert_eq!(options.final_feed, None);
/// ```
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct PrintOptions {
    pub copies: Option<NonZeroU16>,
    pub cutting: Option<Cutting>,
    pub compression: Option<Compression>,
    pub resolution: Option<Resolution>,
    pub feed_margins: Option<FeedMargins>,
    pub speed_mm_per_second: Option<NonZeroU32>,
    pub darkness_percent: Option<u8>,
    pub color: Option<ColorMode>,
    /// Pixels below this luminance are printed. Range is 0 through 256.
    pub threshold: Option<u16>,
    /// Generate trim marks in printer firmware.
    pub trim_marks: Option<bool>,
    /// Feed the label after printing. Completion alone does not imply delivery.
    pub final_feed: Option<bool>,
    /// Cut the top layer without cutting the backing.
    pub half_cut: Option<bool>,
    pub quality: Option<PrintQuality>,
}

impl PrintOptions {
    pub(crate) fn validate(&self, supported: &[PrintOption]) -> Result<(), Error> {
        for (requested, option) in [
            (self.copies.is_some(), PrintOption::Copies),
            (self.cutting.is_some(), PrintOption::Cutting),
            (self.compression.is_some(), PrintOption::Compression),
            (self.resolution.is_some(), PrintOption::Resolution),
            (self.feed_margins.is_some(), PrintOption::FeedMargins),
            (self.speed_mm_per_second.is_some(), PrintOption::Speed),
            (self.darkness_percent.is_some(), PrintOption::Darkness),
            (self.color.is_some(), PrintOption::Color),
            (self.threshold.is_some(), PrintOption::Threshold),
            (self.trim_marks.is_some(), PrintOption::TrimMarks),
            (self.final_feed.is_some(), PrintOption::FinalFeed),
            (self.half_cut.is_some(), PrintOption::HalfCut),
            (self.quality.is_some(), PrintOption::Quality),
        ] {
            if requested && !supported.contains(&option) {
                return Err(Error::UnsupportedOption(option));
            }
        }
        if self.threshold.is_some_and(|value| value > 256) {
            return Err(Error::InvalidConfiguration("luminance threshold"));
        }
        if self.darkness_percent.is_some_and(|value| value > 100) {
            return Err(Error::InvalidConfiguration("darkness percentage"));
        }
        Ok(())
    }
}
