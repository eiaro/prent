use crate::MediaTracking;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum PrinterState {
    Ready,
    Busy,
    Fault,
    Offline,
    Unknown,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[non_exhaustive]
pub enum PrinterCondition {
    NoMedia,
    /// Media unavailable or cover open, with no more specific evidence.
    MediaNotReady,
    EndOfMedia,
    CutterJam,
    InUse,
    PoweredOff,
    FanFault,
    WrongMedia,
    BufferFull,
    CommunicationError,
    CoverOpen,
    FeedError,
    SystemError,
    /// The printer reported an error event without accompanying error flags.
    UnspecifiedPrinterError,
    Cooling,
    Unknown {
        field: u8,
        mask: u8,
    },
}

/// Media dimensions reported by the printer, in millimetres.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LoadedMedia {
    pub tracking: MediaTracking,
    pub width_mm: u8,
    pub length_mm: Option<u8>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PrinterStatus {
    pub state: PrinterState,
    pub message: Option<String>,
    pub loaded_media: Option<LoadedMedia>,
    pub conditions: Vec<PrinterCondition>,
}

impl PrinterStatus {
    pub fn new(state: PrinterState) -> Self {
        Self {
            state,
            message: None,
            loaded_media: None,
            conditions: Vec::new(),
        }
    }
}
