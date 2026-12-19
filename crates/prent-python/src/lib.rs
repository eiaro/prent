use std::{
    sync::{Arc, Mutex, OnceLock},
    time::Duration,
};

use prent::{
    drivers::brother_ql::BrotherQlRasterDriver, DriverRegistry, Image, NativeTransportFactory,
    Printer,
};
use pyo3::{prelude::*, pybacked::PyBackedBytes};

mod discovery;
mod errors;
mod types;

use discovery::DiscoveredPrinter;
use errors::{error, ConfigurationError, PrentError};
use types::{
    Capabilities, MediaInput, ModelProfile, PreparedJob, PrintOptions, PrintResult, PrinterStatus,
    ResolvedMedia,
};

pub(crate) fn registry() -> Arc<DriverRegistry> {
    static REGISTRY: OnceLock<Arc<DriverRegistry>> = OnceLock::new();
    REGISTRY
        .get_or_init(|| {
            let mut registry = DriverRegistry::new();
            registry
                .register(Arc::new(BrotherQlRasterDriver))
                .expect("unique built-in driver");
            registry
                .register(Arc::new(prent::drivers::dymo_rhino::DymoRhinoRasterDriver))
                .expect("unique built-in driver");
            registry
                .register(Arc::new(
                    prent::drivers::brother_ptouch::BrotherPtouchRasterDriver,
                ))
                .expect("unique built-in driver");
            Arc::new(registry)
        })
        .clone()
}

pub(crate) fn duration(seconds: f64) -> PyResult<Duration> {
    Duration::try_from_secs_f64(seconds)
        .ok()
        .filter(|value| !value.is_zero())
        .ok_or_else(|| ConfigurationError::new_err("timeout must be finite and positive"))
}

#[pyfunction]
fn list_drivers() -> Vec<String> {
    registry()
        .drivers()
        .map(|driver| driver.id().into())
        .collect()
}

#[pyfunction]
#[pyo3(signature = (driver=None))]
fn models(driver: Option<&str>) -> PyResult<Vec<ModelProfile>> {
    let registry = registry();
    if let Some(id) = driver {
        if !registry.drivers().any(|driver| driver.id() == id) {
            return Err(errors::DriverNotFoundError::new_err(id.to_owned()));
        }
    }
    Ok(registry
        .supported_models()
        .filter(|(id, _)| driver.is_none_or(|driver| *id == driver))
        .map(|(_, model)| ModelProfile(model.clone()))
        .collect())
}

#[pyfunction]
#[pyo3(signature = (model, *, driver=None))]
fn model(model: &str, driver: Option<&str>) -> PyResult<ModelProfile> {
    Ok(ModelProfile(
        registry().resolve(driver, model).map_err(error)?.1,
    ))
}

#[pyfunction]
#[pyo3(signature = (model, *, driver=None))]
fn media_catalog(model: &str, driver: Option<&str>) -> PyResult<Vec<ResolvedMedia>> {
    Ok(registry()
        .compatible_media(driver, model)
        .map_err(error)?
        .into_iter()
        .map(ResolvedMedia)
        .collect())
}

#[pyfunction]
#[pyo3(signature = (model, identifier, *, driver=None))]
fn resolve_media(
    model: &str,
    identifier: MediaInput,
    driver: Option<&str>,
) -> PyResult<ResolvedMedia> {
    let (driver, model) = registry().resolve(driver, model).map_err(error)?;
    driver
        .resolve_media(&model, &identifier.into())
        .map(ResolvedMedia)
        .map_err(error)
}

#[pyclass(module = "prent._native", frozen)]
struct _Printer {
    printer: Printer,
    // One handle serializes communication, while preparation and catalog reads stay independent.
    communication: Mutex<()>,
}

impl _Printer {
    fn build(
        builder: prent::PrinterBuilder,
        media: MediaInput,
        timeout: f64,
        connect_timeout: Option<f64>,
        usb_interface: Option<u8>,
        detach_usb_kernel_driver: bool,
    ) -> PyResult<Self> {
        let mut builder = builder
            .media(prent::MediaSpec::from(media))
            .timeout(duration(timeout)?)
            .transport_factory(Arc::new(NativeTransportFactory {
                usb_interface,
                detach_usb_kernel_driver,
            }));
        if let Some(seconds) = connect_timeout {
            builder = builder.connect_timeout(duration(seconds)?);
        }
        Ok(Self {
            printer: builder.build().map_err(error)?,
            communication: Mutex::new(()),
        })
    }

    fn communicate<T>(
        &self,
        py: Python<'_>,
        f: impl FnOnce(&Printer) -> Result<T, prent::Error> + Send,
    ) -> PyResult<T>
    where
        T: Send,
    {
        py.detach(|| {
            let _guard = self
                .communication
                .lock()
                .map_err(|_| PrentError::new_err("printer communication lock is poisoned"))?;
            f(&self.printer).map_err(error)
        })
    }
}

#[pymethods]
impl _Printer {
    #[new]
    #[pyo3(signature = (*, model, media, driver=None, connection=None, timeout=5.0,
        connect_timeout=None, usb_interface=None, detach_usb_kernel_driver=false))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        model: &str,
        media: MediaInput,
        driver: Option<&str>,
        connection: Option<&str>,
        timeout: f64,
        connect_timeout: Option<f64>,
        usb_interface: Option<u8>,
        detach_usb_kernel_driver: bool,
    ) -> PyResult<Self> {
        let mut builder = Printer::builder().registry(registry()).model(model);
        if let Some(driver) = driver {
            builder = builder.driver(driver);
        }
        if let Some(connection) = connection {
            builder = builder.connection(connection);
        }
        Self::build(
            builder,
            media,
            timeout,
            connect_timeout,
            usb_interface,
            detach_usb_kernel_driver,
        )
    }

    #[staticmethod]
    fn from_discovered(
        device: &DiscoveredPrinter,
        media: MediaInput,
        timeout: f64,
        connect_timeout: Option<f64>,
        usb_interface: Option<u8>,
        detach_usb_kernel_driver: bool,
    ) -> PyResult<Self> {
        let builder = device.0.printer_builder(registry()).ok_or_else(|| {
            ConfigurationError::new_err("discovered device has no identified usable endpoint")
        })?;
        Self::build(
            builder,
            media,
            timeout,
            connect_timeout,
            usb_interface,
            detach_usb_kernel_driver,
        )
    }

    #[getter]
    fn model(&self) -> ModelProfile {
        ModelProfile(self.printer.model().clone())
    }

    #[getter]
    fn media(&self) -> ResolvedMedia {
        ResolvedMedia(self.printer.media().clone())
    }

    #[getter]
    fn capabilities(&self) -> Capabilities {
        Capabilities(self.printer.capabilities().clone())
    }

    #[pyo3(signature = (pages, options=None))]
    fn prepare_pages(
        &self,
        py: Python<'_>,
        pages: Vec<(u32, u32, bool, PyBackedBytes)>,
        options: Option<&PrintOptions>,
    ) -> PyResult<PreparedJob> {
        let options = options.map(|options| options.0.clone()).unwrap_or_default();
        py.detach(|| {
            let images = pages
                .into_iter()
                .map(|(width, height, alpha, pixels)| {
                    if alpha {
                        Image::from_rgba8(width, height, &pixels)
                    } else {
                        Image::from_rgb8(width, height, pixels.to_vec())
                    }
                })
                .collect::<Result<Vec<_>, _>>()?;
            self.printer.prepare_pages(&images, &options)
        })
        .map(PreparedJob)
        .map_err(error)
    }

    fn submit(&self, py: Python<'_>, job: &PreparedJob) -> PyResult<PrintResult> {
        self.communicate(py, |printer| printer.submit(&job.0))
            .map(PrintResult)
    }

    fn status(&self, py: Python<'_>) -> PyResult<PrinterStatus> {
        self.communicate(py, Printer::status).map(PrinterStatus)
    }
}

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("__version__", env!("CARGO_PKG_VERSION"))?;
    module.add_class::<_Printer>()?;
    module.add_function(wrap_pyfunction!(list_drivers, module)?)?;
    module.add_function(wrap_pyfunction!(models, module)?)?;
    module.add_function(wrap_pyfunction!(model, module)?)?;
    module.add_function(wrap_pyfunction!(media_catalog, module)?)?;
    module.add_function(wrap_pyfunction!(resolve_media, module)?)?;
    errors::register(module)?;
    types::register(module)?;
    discovery::register(module)?;
    Ok(())
}
