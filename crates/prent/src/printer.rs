use std::{io, sync::Arc, time::Duration};

use crate::{
    transport::TransportCapabilities, Capabilities, Connection, Driver, DriverRegistry, Error,
    Image, MediaSpec, ModelProfile, PreparedJob, PrintOptions, PrintOutcome, PrintResult,
    PrinterStatus, ResolvedMedia, Transport, TransportFactory,
};

pub struct Printer {
    driver: Arc<dyn Driver>,
    model: ModelProfile,
    media: ResolvedMedia,
    connection: Option<Connection>,
    factory: Option<Arc<dyn TransportFactory>>,
    timeout: Duration,
    connect_timeout: Duration,
}

impl Printer {
    pub fn builder() -> PrinterBuilder {
        PrinterBuilder::default()
    }

    pub fn model(&self) -> &ModelProfile {
        &self.model
    }

    pub fn capabilities(&self) -> &Capabilities {
        &self.model.capabilities
    }

    pub fn compatible_media(&self) -> Vec<ResolvedMedia> {
        self.driver.compatible_media(&self.model)
    }

    pub fn media(&self) -> &ResolvedMedia {
        &self.media
    }

    pub fn prepare(&self, image: &Image, options: &PrintOptions) -> Result<PreparedJob, Error> {
        self.prepare_pages(std::slice::from_ref(image), options)
    }

    pub fn prepare_pages(
        &self,
        pages: &[Image],
        options: &PrintOptions,
    ) -> Result<PreparedJob, Error> {
        options.validate(&self.capabilities().selectable_options)?;
        self.driver
            .validate_options(&self.model, &self.media, options)?;
        let encoded = self
            .driver
            .prepare_pages(&self.model, &self.media, pages, options)?;
        if encoded.page_ends.last().copied() != Some(encoded.payload.len())
            || encoded.page_ends.first() == Some(&0)
            || encoded.page_ends.windows(2).any(|pair| pair[0] >= pair[1])
        {
            return Err(Error::Protocol(
                "driver returned invalid page boundaries".into(),
            ));
        }
        Ok(PreparedJob {
            driver: Arc::clone(&self.driver),
            model_id: self.model.id.clone(),
            media: self.media.clone(),
            encoded,
        })
    }

    pub fn submit(&self, job: &PreparedJob) -> Result<PrintResult, Error> {
        if !Arc::ptr_eq(&self.driver, &job.driver)
            || self.model.id != job.model_id
            || self.media != job.media
        {
            return Err(Error::IncompatibleJob);
        }
        let mut connection = self.open()?;
        let mut transport = SubmissionTransport {
            inner: connection.as_mut(),
            connection: self.connection.as_ref(),
            write_attempted: false,
        };
        self.driver.preflight(&mut transport, job, self.timeout)?;
        transport.write_attempted = false;
        match self.driver.submit(&mut transport, job, self.timeout) {
            Err(error) if transport.write_attempted => Ok(PrintResult {
                outcome: PrintOutcome::Unknown,
                detail: Some(Error::AmbiguousSubmission(Box::new(error))),
            }),
            result => result,
        }
    }

    pub fn print_image(&self, image: &Image, options: &PrintOptions) -> Result<PrintResult, Error> {
        self.submit(&self.prepare(image, options)?)
    }

    pub fn status(&self) -> Result<PrinterStatus, Error> {
        if !self.capabilities().status {
            return Err(Error::StatusUnavailable);
        }
        let mut connection = self.open()?;
        let mut transport = SubmissionTransport {
            inner: connection.as_mut(),
            connection: self.connection.as_ref(),
            write_attempted: false,
        };
        self.driver
            .status(&mut transport, &self.model, self.timeout)
    }

    fn open(&self) -> Result<Box<dyn Transport>, Error> {
        let connection = self
            .connection
            .as_ref()
            .ok_or(Error::TransportUnavailable)?;
        match &self.factory {
            Some(factory) => factory.open(connection, self.connect_timeout),
            None => crate::transports::NativeTransportFactory::default()
                .open(connection, self.connect_timeout),
        }
    }
}

struct SubmissionTransport<'a> {
    inner: &'a mut dyn Transport,
    connection: Option<&'a Connection>,
    write_attempted: bool,
}

impl Transport for SubmissionTransport<'_> {
    fn connection(&self) -> Option<&Connection> {
        self.connection
    }
    fn usb_port_status(&mut self, timeout: Duration) -> io::Result<u8> {
        self.inner.usb_port_status(timeout)
    }

    fn capabilities(&self) -> TransportCapabilities {
        self.inner.capabilities()
    }

    fn write(&mut self, bytes: &[u8], timeout: Duration) -> io::Result<usize> {
        self.write_attempted |= !bytes.is_empty();
        self.inner.write(bytes, timeout)
    }

    fn read(&mut self, buffer: &mut [u8], timeout: Duration) -> io::Result<usize> {
        self.inner.read(buffer, timeout)
    }
}

pub struct PrinterBuilder {
    registry: Arc<DriverRegistry>,
    driver: Option<String>,
    model: Option<String>,
    connection: Option<Result<Connection, Error>>,
    factory: Option<Arc<dyn TransportFactory>>,
    media: Option<MediaSpec>,
    timeout: Duration,
    connect_timeout: Option<Duration>,
}

impl Default for PrinterBuilder {
    fn default() -> Self {
        Self {
            registry: Arc::new(DriverRegistry::default()),
            driver: None,
            model: None,
            connection: None,
            factory: None,
            media: None,
            timeout: Duration::from_secs(5),
            connect_timeout: None,
        }
    }
}

impl PrinterBuilder {
    pub fn registry(mut self, registry: Arc<DriverRegistry>) -> Self {
        self.registry = registry;
        self
    }

    pub fn driver(mut self, id: impl Into<String>) -> Self {
        self.driver = Some(id.into());
        self
    }

    pub fn model(mut self, id: impl Into<String>) -> Self {
        self.model = Some(id.into());
        self
    }

    pub fn media(mut self, media: impl Into<MediaSpec>) -> Self {
        self.media = Some(media.into());
        self
    }

    pub fn connection(mut self, uri: &str) -> Self {
        self.connection = Some(Connection::parse(uri));
        self
    }

    pub fn endpoint(mut self, connection: Connection) -> Self {
        self.connection = Some(Ok(connection));
        self
    }

    pub fn transport_factory(mut self, factory: Arc<dyn TransportFactory>) -> Self {
        self.factory = Some(factory);
        self
    }

    pub fn timeout(mut self, timeout: Duration) -> Self {
        self.timeout = timeout;
        self
    }

    /// Overrides the connection budget. Otherwise the I/O timeout also applies to opening.
    pub fn connect_timeout(mut self, timeout: Duration) -> Self {
        self.connect_timeout = Some(timeout);
        self
    }

    /// Resolves configuration without opening a transport.
    pub fn build(self) -> Result<Printer, Error> {
        let connection = self.connection.transpose()?;
        let connect_timeout = self.connect_timeout.unwrap_or(self.timeout);
        if self.timeout.is_zero() || connect_timeout.is_zero() {
            return Err(Error::InvalidConfiguration("timeout"));
        }
        let model = self
            .model
            .as_deref()
            .ok_or(Error::InvalidConfiguration("model"))?;
        let (driver, model) = self.registry.resolve(self.driver.as_deref(), model)?;
        let spec = self.media.ok_or(Error::InvalidConfiguration("media"))?;
        let media = driver.resolve_media(&model, &spec)?;
        Ok(Printer {
            driver,
            model,
            media,
            connection,
            factory: self.factory,
            timeout: self.timeout,
            connect_timeout,
        })
    }
}
