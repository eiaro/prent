//! Synchronous thermal label printer contracts with offline job preparation.

pub mod discovery;
pub mod driver;
pub mod drivers;
pub mod error;
pub mod image;
pub mod job;
pub mod media;
pub mod model;
pub mod options;
pub mod printer;
pub mod status;
pub mod transport;
pub mod transports;

#[cfg(feature = "native-discovery")]
pub use discovery::NativeDiscovery;
pub use discovery::{discover, DiscoveredPrinter, DiscoveryOptions};
pub use driver::{Driver, DriverRegistry};
pub use error::Error;
pub use image::Image;
pub use job::{PreparedJob, PrintOutcome, PrintResult};
pub use media::{CustomMedia, MediaSpec, MediaTracking, ResolvedMedia};
pub use model::{Capabilities, ModelProfile, Resolution};
pub use options::PrintOptions;
pub use printer::{Printer, PrinterBuilder};
pub use status::PrinterStatus;
pub use transport::{Connection, Transport, TransportFactory};
pub use transports::NativeTransportFactory;
