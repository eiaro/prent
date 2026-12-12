use std::sync::Arc;

use crate::{Driver, MediaSpec, PrintOptions, ResolvedMedia};

/// Driver output before the SDK attaches the job's compatibility metadata.
#[derive(Debug)]
pub struct EncodedJob {
    pub payload: Vec<u8>,
    /// The effective generic settings after applying the driver's defaults.
    pub options: PrintOptions,
    /// Exclusive byte offsets for page ends, including any final job trailer.
    pub page_ends: Vec<usize>,
}

pub struct PreparedJob {
    pub(crate) driver: Arc<dyn Driver>,
    pub(crate) model_id: String,
    pub(crate) media: ResolvedMedia,
    pub(crate) encoded: EncodedJob,
}

impl PreparedJob {
    pub fn payload(&self) -> &[u8] {
        &self.encoded.payload
    }

    pub fn driver_id(&self) -> &str {
        self.driver.id()
    }

    pub fn model_id(&self) -> &str {
        &self.model_id
    }

    pub fn media(&self) -> &MediaSpec {
        &self.media.spec
    }

    pub fn resolved_media(&self) -> &ResolvedMedia {
        &self.media
    }

    pub fn options(&self) -> &PrintOptions {
        &self.encoded.options
    }

    pub fn page_ends(&self) -> &[usize] {
        &self.encoded.page_ends
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PrintOutcome {
    /// Transmission completed.
    Sent,
    /// The printer provided evidence of physical completion.
    Printed,
    /// A known failure occurred.
    Failed,
    /// The physical outcome is uncertain.
    Unknown,
}

#[derive(Debug)]
pub struct PrintResult {
    pub outcome: PrintOutcome,
    pub detail: Option<crate::Error>,
}

impl PrintResult {
    pub fn sent() -> Self {
        Self {
            outcome: PrintOutcome::Sent,
            detail: None,
        }
    }
}
