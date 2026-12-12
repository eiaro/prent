use std::num::NonZeroU32;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum MediaTracking {
    Continuous,
    Gap,
    BlackMark,
}

/// Physical dimensions in micrometres.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CustomMedia {
    pub width_um: NonZeroU32,
    pub length_um: Option<NonZeroU32>,
    pub tracking: MediaTracking,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum MediaSpec {
    Catalog(String),
    Custom(CustomMedia),
}

impl From<&str> for MediaSpec {
    fn from(id: &str) -> Self {
        Self::Catalog(id.into())
    }
}

impl From<CustomMedia> for MediaSpec {
    fn from(media: CustomMedia) -> Self {
        Self::Custom(media)
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedMedia {
    pub spec: MediaSpec,
    pub dimensions: CustomMedia,
}
