use std::{collections::BTreeMap, sync::Arc, time::Duration};

use crate::{
    discovery::DeviceCandidate, job::EncodedJob, Error, Image, MediaSpec, ModelProfile,
    PreparedJob, PrintOptions, PrintResult, PrinterStatus, ResolvedMedia, Transport,
};

/// A synchronous printer protocol implementation. Discovery identification and preparation
/// operate only on the supplied data.
pub trait Driver: Send + Sync {
    fn id(&self) -> &str;
    fn models(&self) -> &[ModelProfile];
    fn compatible_media(&self, model: &ModelProfile) -> Vec<ResolvedMedia>;
    fn resolve_media(&self, model: &ModelProfile, spec: &MediaSpec)
        -> Result<ResolvedMedia, Error>;

    /// Validate model-, media- and protocol-specific values and combinations.
    fn validate_options(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        options: &PrintOptions,
    ) -> Result<(), Error>;

    fn prepare(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        image: &Image,
        options: &PrintOptions,
    ) -> Result<EncodedJob, Error>;

    /// Encode pages in order. The default driver implementation accepts a single page.
    fn prepare_pages(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        pages: &[Image],
        options: &PrintOptions,
    ) -> Result<EncodedJob, Error> {
        match pages {
            [image] => self.prepare(model, media, image, options),
            _ => Err(Error::InvalidConfiguration("page count")),
        }
    }

    /// Optional non-printing probe before any job bytes have been attempted.
    fn preflight(
        &self,
        _transport: &mut dyn Transport,
        _job: &PreparedJob,
        _timeout: Duration,
    ) -> Result<(), Error> {
        Ok(())
    }

    /// Execute one submission. Report explicit printer failures through the result.
    /// Return communication errors directly and never resubmit an ambiguous job.
    fn submit(
        &self,
        transport: &mut dyn Transport,
        job: &PreparedJob,
        timeout: Duration,
    ) -> Result<PrintResult, Error>;

    fn status(
        &self,
        transport: &mut dyn Transport,
        model: &ModelProfile,
        timeout: Duration,
    ) -> Result<PrinterStatus, Error>;

    /// Returns a supported canonical model ID only when the evidence identifies it.
    fn identify(&self, _device: &DeviceCandidate) -> Option<&str> {
        None
    }
}

#[derive(Default)]
pub struct DriverRegistry {
    drivers: BTreeMap<String, Arc<dyn Driver>>,
}

impl DriverRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn register(&mut self, driver: Arc<dyn Driver>) -> Result<(), Error> {
        let id = driver.id();
        if id.is_empty() {
            return Err(Error::InvalidConfiguration("driver identifier"));
        }
        if self.drivers.contains_key(id) {
            return Err(Error::DuplicateDriver(id.into()));
        }
        self.drivers.insert(id.into(), driver);
        Ok(())
    }

    pub fn drivers(&self) -> impl Iterator<Item = &Arc<dyn Driver>> {
        self.drivers.values()
    }

    pub fn supported_models(&self) -> impl Iterator<Item = (&str, &ModelProfile)> {
        self.drivers().flat_map(|driver| {
            driver
                .models()
                .iter()
                .map(move |model| (driver.id(), model))
        })
    }

    pub fn compatible_media(
        &self,
        driver: Option<&str>,
        model: &str,
    ) -> Result<Vec<ResolvedMedia>, Error> {
        let (driver, profile) = self.resolve(driver, model)?;
        Ok(driver.compatible_media(&profile))
    }

    pub fn resolve(
        &self,
        driver: Option<&str>,
        model: &str,
    ) -> Result<(Arc<dyn Driver>, ModelProfile), Error> {
        let candidates: Box<dyn Iterator<Item = &Arc<dyn Driver>> + '_> = match driver {
            Some(id) => Box::new(std::iter::once(
                self.drivers
                    .get(id)
                    .ok_or_else(|| Error::DriverNotFound(id.into()))?,
            )),
            None => Box::new(self.drivers()),
        };
        let mut matches = candidates.flat_map(|driver| {
            driver
                .models()
                .iter()
                .filter(move |profile| profile.id == model)
                .map(move |profile| (driver, profile))
        });
        let (driver, profile) = matches
            .next()
            .ok_or_else(|| Error::UnsupportedModel(model.into()))?;
        if matches.next().is_some() {
            return Err(Error::AmbiguousModel(model.into()));
        }
        Ok((Arc::clone(driver), profile.clone()))
    }
}
