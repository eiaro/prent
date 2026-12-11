use crate::options::PrintOption;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Resolution {
    pub horizontal_dpi: std::num::NonZeroU16,
    pub vertical_dpi: std::num::NonZeroU16,
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Capabilities {
    pub resolutions: Vec<Resolution>,
    /// Options that can be selected explicitly. The driver validates values and combinations.
    pub selectable_options: Vec<PrintOption>,
    pub status: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ModelProfile {
    pub id: String,
    pub manufacturer: String,
    pub capabilities: Capabilities,
}
