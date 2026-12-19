use std::num::{NonZeroU16, NonZeroU32, NonZeroU8};

use prent::{options, status, MediaSpec};
use pyo3::{prelude::*, types::PyBytes};

use crate::errors::{ConfigurationError, PrentError};

macro_rules! value_enum {
    ($name:ident, $core:path, {$($variant:ident => $py_name:literal),+ $(,)?}) => {
        #[pyclass(module = "prent._native", frozen, eq, from_py_object)]
        #[derive(Clone, Copy, PartialEq)]
        pub(crate) enum $name {
            $(#[pyo3(name = $py_name)] $variant),+
        }

        impl From<$name> for $core {
            fn from(value: $name) -> Self {
                match value { $($name::$variant => Self::$variant),+ }
            }
        }

        impl TryFrom<$core> for $name {
            type Error = PyErr;
            #[allow(unreachable_patterns)]
            fn try_from(value: $core) -> PyResult<Self> {
                type Core = $core;
                match value {
                    $(Core::$variant => Ok(Self::$variant),)+
                    _ => Err(PrentError::new_err(concat!("unknown ", stringify!($name), " value"))),
                }
            }
        }
    };
}

value_enum!(Compression, options::Compression, { Disabled => "DISABLED", Enabled => "ENABLED" });
value_enum!(ColorMode, options::ColorMode, {
    Monochrome => "MONOCHROME", TwoColor => "TWO_COLOR", FullColor => "FULL_COLOR"
});
value_enum!(PrintPriority, options::PrintQuality, { Speed => "SPEED", Quality => "QUALITY" });
value_enum!(MediaTracking, prent::MediaTracking, { Continuous => "CONTINUOUS", Gap => "GAP", BlackMark => "BLACK_MARK" });
value_enum!(PrintOutcome, prent::PrintOutcome, { Sent => "SENT", Printed => "PRINTED", Failed => "FAILED", Unknown => "UNKNOWN" });
value_enum!(PrinterState, status::PrinterState, { Ready => "READY", Busy => "BUSY", Fault => "FAULT", Offline => "OFFLINE", Unknown => "UNKNOWN" });
value_enum!(PrintOption, options::PrintOption, {
    Copies => "COPIES", Cutting => "CUTTING", Compression => "COMPRESSION",
    Resolution => "RESOLUTION", FeedMargins => "FEED_MARGINS", Speed => "SPEED",
    Darkness => "DARKNESS", Color => "COLOR", TrimMarks => "TRIM_MARKS", FinalFeed => "FINAL_FEED", HalfCut => "HALF_CUT", Threshold => "THRESHOLD", Quality => "QUALITY"
});

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, Copy, PartialEq)]
pub(crate) enum CutMode {
    #[pyo3(name = "NONE")]
    None,
    #[pyo3(name = "EACH_LABEL")]
    EachLabel,
    #[pyo3(name = "END_OF_JOB")]
    EndOfJob,
    #[pyo3(name = "EVERY")]
    Every,
    #[pyo3(name = "INTERVAL")]
    Interval,
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, Copy, PartialEq)]
pub(crate) struct Resolution(prent::Resolution);

#[pymethods]
impl Resolution {
    #[new]
    fn new(horizontal_dpi: NonZeroU16, vertical_dpi: NonZeroU16) -> Self {
        Self(prent::Resolution {
            horizontal_dpi,
            vertical_dpi,
        })
    }
    #[getter]
    fn horizontal_dpi(&self) -> u16 {
        self.0.horizontal_dpi.get()
    }
    #[getter]
    fn vertical_dpi(&self) -> u16 {
        self.0.vertical_dpi.get()
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, Copy, PartialEq)]
pub(crate) struct FeedMargins(options::FeedMargins);

#[pymethods]
impl FeedMargins {
    #[new]
    fn new(leading_um: u32, trailing_um: u32) -> Self {
        Self(options::FeedMargins {
            leading_um,
            trailing_um,
        })
    }
    #[getter]
    fn leading_um(&self) -> u32 {
        self.0.leading_um
    }
    #[getter]
    fn trailing_um(&self) -> u32 {
        self.0.trailing_um
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct PrintOptions(pub(crate) prent::PrintOptions);

#[pymethods]
impl PrintOptions {
    #[new]
    #[pyo3(signature = (*, copies=None, cut=None, cut_interval=None, compression=None,
        resolution=None, feed_margins=None, speed_mm_per_second=None, darkness_percent=None,
        color=None, threshold=None, trim_marks=None, final_feed=None, half_cut=None, priority=None))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        copies: Option<NonZeroU16>,
        cut: Option<CutMode>,
        cut_interval: Option<NonZeroU8>,
        compression: Option<Compression>,
        resolution: Option<Resolution>,
        feed_margins: Option<FeedMargins>,
        speed_mm_per_second: Option<NonZeroU32>,
        darkness_percent: Option<u8>,
        color: Option<ColorMode>,
        threshold: Option<u16>,
        trim_marks: Option<bool>,
        final_feed: Option<bool>,
        half_cut: Option<bool>,
        priority: Option<PrintPriority>,
    ) -> PyResult<Self> {
        use options::Cutting;
        let cutting =
            match (cut, cut_interval) {
                (None, None) => None,
                (Some(CutMode::None), None) => Some(Cutting::None),
                (Some(CutMode::EachLabel), None) => Some(Cutting::AfterEachLabel),
                (Some(CutMode::EndOfJob), None) => Some(Cutting::AfterJob),
                (Some(CutMode::Every), Some(n)) => Some(Cutting::Every(n)),
                (Some(CutMode::Interval), Some(n)) => Some(Cutting::EveryAndAfterJob(n)),
                _ => return Err(ConfigurationError::new_err(
                    "cut_interval is required for EVERY and INTERVAL and invalid for other modes",
                )),
            };
        Ok(Self(prent::PrintOptions {
            copies,
            cutting,
            compression: compression.map(Into::into),
            resolution: resolution.map(|resolution| resolution.0),
            feed_margins: feed_margins.map(|margins| margins.0),
            speed_mm_per_second,
            darkness_percent,
            color: color.map(Into::into),
            threshold,
            trim_marks,
            final_feed,
            half_cut,
            quality: priority.map(Into::into),
        }))
    }

    #[getter]
    fn trim_marks(&self) -> Option<bool> {
        self.0.trim_marks
    }
    #[getter]
    fn final_feed(&self) -> Option<bool> {
        self.0.final_feed
    }
    #[getter]
    fn half_cut(&self) -> Option<bool> {
        self.0.half_cut
    }
    #[getter]
    fn copies(&self) -> Option<u16> {
        self.0.copies.map(NonZeroU16::get)
    }
    #[getter]
    fn cut(&self) -> Option<CutMode> {
        use options::Cutting;
        match self.0.cutting {
            Some(Cutting::None) => Some(CutMode::None),
            Some(Cutting::AfterEachLabel) => Some(CutMode::EachLabel),
            Some(Cutting::AfterJob) => Some(CutMode::EndOfJob),
            Some(Cutting::Every(_)) => Some(CutMode::Every),
            Some(Cutting::EveryAndAfterJob(_)) => Some(CutMode::Interval),
            _ => None,
        }
    }
    #[getter]
    fn cut_interval(&self) -> Option<u8> {
        match self.0.cutting {
            Some(options::Cutting::Every(n) | options::Cutting::EveryAndAfterJob(n)) => {
                Some(n.get())
            }
            _ => None,
        }
    }
    #[getter]
    fn compression(&self) -> PyResult<Option<Compression>> {
        self.0.compression.map(TryInto::try_into).transpose()
    }
    #[getter]
    fn resolution(&self) -> Option<Resolution> {
        self.0.resolution.map(Resolution)
    }
    #[getter]
    fn feed_margins(&self) -> Option<FeedMargins> {
        self.0.feed_margins.map(FeedMargins)
    }
    #[getter]
    fn speed_mm_per_second(&self) -> Option<u32> {
        self.0.speed_mm_per_second.map(NonZeroU32::get)
    }
    #[getter]
    fn darkness_percent(&self) -> Option<u8> {
        self.0.darkness_percent
    }
    #[getter]
    fn color(&self) -> PyResult<Option<ColorMode>> {
        self.0.color.map(TryInto::try_into).transpose()
    }
    #[getter]
    fn threshold(&self) -> Option<u16> {
        self.0.threshold
    }
    #[getter]
    fn priority(&self) -> PyResult<Option<PrintPriority>> {
        self.0.quality.map(TryInto::try_into).transpose()
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct CustomMedia(prent::CustomMedia);

#[pymethods]
impl CustomMedia {
    #[new]
    #[pyo3(signature = (width_um, *, length_um=None, tracking=MediaTracking::Continuous))]
    fn new(width_um: NonZeroU32, length_um: Option<NonZeroU32>, tracking: MediaTracking) -> Self {
        Self(prent::CustomMedia {
            width_um,
            length_um,
            tracking: tracking.into(),
        })
    }
    #[getter]
    fn width_um(&self) -> u32 {
        self.0.width_um.get()
    }
    #[getter]
    fn length_um(&self) -> Option<u32> {
        self.0.length_um.map(NonZeroU32::get)
    }
    #[getter]
    fn tracking(&self) -> PyResult<MediaTracking> {
        self.0.tracking.try_into()
    }
}

#[pyclass(
    name = "MediaSpec",
    module = "prent._native",
    frozen,
    eq,
    from_py_object
)]
#[derive(Clone, PartialEq)]
pub(crate) struct PyMediaSpec(pub(crate) MediaSpec);

#[pymethods]
impl PyMediaSpec {
    #[staticmethod]
    fn catalog(identifier: String) -> Self {
        Self(MediaSpec::Catalog(identifier))
    }
    #[staticmethod]
    fn custom(dimensions: CustomMedia) -> Self {
        Self(MediaSpec::Custom(dimensions.0))
    }
    #[getter]
    fn identifier(&self) -> Option<&str> {
        match &self.0 {
            MediaSpec::Catalog(id) => Some(id),
            MediaSpec::Custom(_) => None,
        }
    }
    #[getter]
    fn custom_dimensions(&self) -> Option<CustomMedia> {
        match &self.0 {
            MediaSpec::Custom(media) => Some(CustomMedia(media.clone())),
            MediaSpec::Catalog(_) => None,
        }
    }
}

#[derive(FromPyObject)]
pub(crate) enum MediaInput {
    Identifier(String),
    Spec(PyMediaSpec),
    Custom(CustomMedia),
}

impl From<MediaInput> for MediaSpec {
    fn from(input: MediaInput) -> Self {
        match input {
            MediaInput::Identifier(identifier) => Self::Catalog(identifier),
            MediaInput::Spec(spec) => spec.0,
            MediaInput::Custom(custom) => Self::Custom(custom.0),
        }
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct ResolvedMedia(pub(crate) prent::ResolvedMedia);

#[pymethods]
impl ResolvedMedia {
    #[getter]
    fn spec(&self) -> PyMediaSpec {
        PyMediaSpec(self.0.spec.clone())
    }
    #[getter]
    fn identifier(&self) -> Option<&str> {
        match &self.0.spec {
            MediaSpec::Catalog(id) => Some(id),
            MediaSpec::Custom(_) => None,
        }
    }
    #[getter]
    fn dimensions(&self) -> CustomMedia {
        CustomMedia(self.0.dimensions.clone())
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct Capabilities(pub(crate) prent::Capabilities);

#[pymethods]
impl Capabilities {
    #[getter]
    fn resolutions(&self) -> Vec<Resolution> {
        self.0.resolutions.iter().copied().map(Resolution).collect()
    }
    #[getter]
    fn selectable_options(&self) -> PyResult<Vec<PrintOption>> {
        self.0
            .selectable_options
            .iter()
            .copied()
            .map(TryInto::try_into)
            .collect()
    }
    #[getter]
    fn status(&self) -> bool {
        self.0.status
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct ModelProfile(pub(crate) prent::ModelProfile);

#[pymethods]
impl ModelProfile {
    #[getter]
    fn id(&self) -> &str {
        &self.0.id
    }
    #[getter]
    fn identifier(&self) -> &str {
        &self.0.id
    }
    #[getter]
    fn manufacturer(&self) -> &str {
        &self.0.manufacturer
    }
    #[getter]
    fn capabilities(&self) -> Capabilities {
        Capabilities(self.0.capabilities.clone())
    }
}

#[pyclass(module = "prent._native", frozen)]
pub(crate) struct PreparedJob(pub(crate) prent::PreparedJob);

#[pymethods]
impl PreparedJob {
    #[getter]
    fn payload<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, self.0.payload())
    }
    #[getter]
    fn driver_id(&self) -> &str {
        self.0.driver_id()
    }
    #[getter]
    fn model_id(&self) -> &str {
        self.0.model_id()
    }
    #[getter]
    fn media(&self) -> ResolvedMedia {
        ResolvedMedia(self.0.resolved_media().clone())
    }
    #[getter]
    fn options(&self) -> PrintOptions {
        PrintOptions(self.0.options().clone())
    }
    #[getter]
    fn page_ends(&self) -> Vec<usize> {
        self.0.page_ends().to_vec()
    }
}

#[pyclass(module = "prent._native", frozen)]
pub(crate) struct PrintResult(pub(crate) prent::PrintResult);

#[pymethods]
impl PrintResult {
    #[getter]
    fn outcome(&self) -> PyResult<PrintOutcome> {
        self.0.outcome.try_into()
    }
    #[getter]
    fn detail(&self, py: Python<'_>) -> Option<Py<PyAny>> {
        self.0
            .detail
            .as_ref()
            .map(|detail| crate::errors::borrowed(detail).into_value(py).into_any())
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct PrinterCondition(status::PrinterCondition);

#[pymethods]
impl PrinterCondition {
    #[getter]
    fn kind(&self) -> &'static str {
        use status::PrinterCondition::*;
        match self.0 {
            MediaNotReady => "media_not_ready",
            NoMedia => "no_media",
            EndOfMedia => "end_of_media",
            CutterJam => "cutter_jam",
            InUse => "in_use",
            PoweredOff => "powered_off",
            FanFault => "fan_fault",
            WrongMedia => "wrong_media",
            BufferFull => "buffer_full",
            CommunicationError => "communication_error",
            CoverOpen => "cover_open",
            FeedError => "feed_error",
            SystemError => "system_error",
            UnspecifiedPrinterError => "unspecified_printer_error",
            Cooling => "cooling",
            _ => "unknown",
        }
    }
    #[getter]
    fn field(&self) -> Option<u8> {
        match self.0 {
            status::PrinterCondition::Unknown { field, .. } => Some(field),
            _ => None,
        }
    }
    #[getter]
    fn mask(&self) -> Option<u8> {
        match self.0 {
            status::PrinterCondition::Unknown { mask, .. } => Some(mask),
            _ => None,
        }
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct LoadedMedia(status::LoadedMedia);

#[pymethods]
impl LoadedMedia {
    #[getter]
    fn tracking(&self) -> PyResult<MediaTracking> {
        self.0.tracking.try_into()
    }
    #[getter]
    fn width_mm(&self) -> u8 {
        self.0.width_mm
    }
    #[getter]
    fn length_mm(&self) -> Option<u8> {
        self.0.length_mm
    }
}

#[pyclass(module = "prent._native", frozen, eq, from_py_object)]
#[derive(Clone, PartialEq)]
pub(crate) struct PrinterStatus(pub(crate) prent::PrinterStatus);

#[pymethods]
impl PrinterStatus {
    #[getter]
    fn state(&self) -> PyResult<PrinterState> {
        self.0.state.try_into()
    }
    #[getter]
    fn message(&self) -> Option<&str> {
        self.0.message.as_deref()
    }
    #[getter]
    fn loaded_media(&self) -> Option<LoadedMedia> {
        self.0.loaded_media.map(LoadedMedia)
    }
    #[getter]
    fn conditions(&self) -> Vec<PrinterCondition> {
        self.0
            .conditions
            .iter()
            .copied()
            .map(PrinterCondition)
            .collect()
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Compression>()?;
    module.add_class::<ColorMode>()?;
    module.add_class::<PrintPriority>()?;
    module.add_class::<MediaTracking>()?;
    module.add_class::<PrintOutcome>()?;
    module.add_class::<PrinterState>()?;
    module.add_class::<PrintOption>()?;
    module.add_class::<CutMode>()?;
    module.add_class::<Resolution>()?;
    module.add_class::<FeedMargins>()?;
    module.add_class::<PrintOptions>()?;
    module.add_class::<CustomMedia>()?;
    module.add_class::<PyMediaSpec>()?;
    module.add_class::<ResolvedMedia>()?;
    module.add_class::<Capabilities>()?;
    module.add_class::<ModelProfile>()?;
    module.add_class::<PreparedJob>()?;
    module.add_class::<PrintResult>()?;
    module.add_class::<PrinterCondition>()?;
    module.add_class::<LoadedMedia>()?;
    module.add_class::<PrinterStatus>()?;
    Ok(())
}
