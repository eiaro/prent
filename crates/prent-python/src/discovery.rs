use std::num::NonZeroU16;

use prent::discovery::{
    DiscoveryEvidence, DiscoveryOptions as CoreOptions, DiscoveryTransport, NativeDiscovery,
    SnmpOptions,
};
use pyo3::{prelude::*, types::PyDict};

use crate::{
    duration,
    errors::{error, ConfigurationError},
    registry,
};

#[pyclass(module = "prent._native", frozen)]
pub(crate) struct DiscoveryOptions {
    options: CoreOptions,
    config: NativeDiscovery,
    #[pyo3(get)]
    driver: Option<String>,
}

fn transport_name(transport: DiscoveryTransport) -> &'static str {
    match transport {
        DiscoveryTransport::Usb => "usb",
        DiscoveryTransport::Tcp => "tcp",
        _ => "unknown",
    }
}

#[pymethods]
impl DiscoveryOptions {
    #[new]
    #[pyo3(signature = (*, transport=None, network=None, timeout=3.0, driver=None, ports=None,
        mdns=true, concurrency=32, probe_timeout=0.25, snmp_community=None, snmp_timeout=0.25,
        snmp_port=161))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        transport: Option<&str>,
        network: Option<&str>,
        timeout: f64,
        driver: Option<String>,
        ports: Option<Vec<NonZeroU16>>,
        mdns: bool,
        concurrency: usize,
        probe_timeout: f64,
        snmp_community: Option<&str>,
        snmp_timeout: f64,
        snmp_port: u16,
    ) -> PyResult<Self> {
        let transport = match transport {
            None => None,
            Some("usb") => Some(DiscoveryTransport::Usb),
            Some("tcp") => Some(DiscoveryTransport::Tcp),
            _ => {
                return Err(ConfigurationError::new_err(
                    "transport must be 'usb' or 'tcp'",
                ))
            }
        };
        let network = network.map(str::parse).transpose().map_err(error)?;
        let timeout = duration(timeout)?;
        let snmp = snmp_community
            .map(|community| -> PyResult<_> {
                let mut options = SnmpOptions::new(community.as_bytes());
                options.timeout = duration(snmp_timeout)?;
                options.port = NonZeroU16::new(snmp_port)
                    .ok_or_else(|| ConfigurationError::new_err("SNMP port cannot be zero"))?;
                Ok(options)
            })
            .transpose()?;
        Ok(Self {
            options: CoreOptions {
                transport,
                network,
                timeout,
            },
            config: NativeDiscovery {
                ports: ports.unwrap_or_else(|| NativeDiscovery::default().ports),
                mdns,
                concurrency,
                probe_timeout: duration(probe_timeout)?,
                snmp,
            },
            driver,
        })
    }

    #[getter]
    fn transport(&self) -> Option<&'static str> {
        self.options.transport.map(transport_name)
    }
    #[getter]
    fn network(&self) -> Option<String> {
        self.options
            .network
            .map(|network| format!("{}/{}", network.address, network.prefix_length))
    }
    #[getter]
    fn timeout(&self) -> f64 {
        self.options.timeout.as_secs_f64()
    }
    #[getter]
    fn ports(&self) -> Vec<u16> {
        self.config
            .ports
            .iter()
            .copied()
            .map(NonZeroU16::get)
            .collect()
    }
    #[getter]
    fn mdns(&self) -> bool {
        self.config.mdns
    }
    #[getter]
    fn concurrency(&self) -> usize {
        self.config.concurrency
    }
    #[getter]
    fn probe_timeout(&self) -> f64 {
        self.config.probe_timeout.as_secs_f64()
    }
    #[getter]
    fn snmp_timeout(&self) -> Option<f64> {
        self.config
            .snmp
            .as_ref()
            .map(|snmp| snmp.timeout.as_secs_f64())
    }
    #[getter]
    fn snmp_port(&self) -> Option<u16> {
        self.config.snmp.as_ref().map(|snmp| snmp.port.get())
    }
}

#[pyclass(module = "prent._native", frozen, eq)]
#[derive(Clone, PartialEq)]
pub(crate) struct DiscoveredPrinter(pub(crate) prent::DiscoveredPrinter);

#[pymethods]
impl DiscoveredPrinter {
    #[getter]
    fn manufacturer(&self) -> Option<&str> {
        self.0.manufacturer.as_deref()
    }
    #[getter]
    fn model(&self) -> Option<&str> {
        self.0
            .identity
            .as_ref()
            .map(|identity| identity.model_id.as_str())
    }
    #[getter]
    fn driver(&self) -> Option<&str> {
        self.0
            .identity
            .as_ref()
            .map(|identity| identity.driver_id.as_str())
    }
    #[getter]
    fn transport(&self) -> Option<&'static str> {
        self.0.transport().map(transport_name)
    }
    #[getter]
    fn connection(&self) -> Option<String> {
        self.0.device.connection.uri()
    }
    #[getter]
    fn endpoints(&self) -> Vec<String> {
        self.0
            .endpoints
            .iter()
            .filter_map(prent::Connection::uri)
            .collect()
    }
    #[getter]
    fn serial_number(&self) -> Option<&str> {
        self.0.serial_number()
    }
    #[getter]
    fn hostname(&self) -> Option<&str> {
        self.0.hostname()
    }
    #[getter]
    fn evidence<'py>(&self, py: Python<'py>) -> PyResult<Vec<Bound<'py, PyDict>>> {
        self.0
            .device
            .evidence
            .iter()
            .map(|evidence| evidence_dict(py, evidence))
            .collect()
    }
}

fn evidence_dict<'py>(
    py: Python<'py>,
    evidence: &DiscoveryEvidence,
) -> PyResult<Bound<'py, PyDict>> {
    let value = PyDict::new(py);
    let source = match evidence {
        DiscoveryEvidence::UsbDescriptor {
            manufacturer,
            product,
        } => {
            value.set_item("manufacturer", manufacturer)?;
            value.set_item("product", product)?;
            "usb_descriptor"
        }
        DiscoveryEvidence::DnsSd { service_type, txt } => {
            value.set_item("service_type", service_type)?;
            value.set_item("txt", txt)?;
            "dns_sd"
        }
        DiscoveryEvidence::OpenTcpPort => "open_tcp_port",
        DiscoveryEvidence::UsbInterfaces {
            bus,
            address,
            serial,
            interfaces,
        } => {
            value.set_item("bus", bus)?;
            value.set_item("address", address)?;
            value.set_item("serial", serial)?;
            let interfaces: Vec<_> = interfaces
                .iter()
                .map(|i| (i.number, i.class, i.subclass, i.protocol))
                .collect();
            value.set_item("interfaces", interfaces)?;
            "usb_interfaces"
        }
        DiscoveryEvidence::AdvertisedService {
            instance,
            hostname,
            addresses,
            raw,
        } => {
            value.set_item("instance", instance)?;
            value.set_item("hostname", hostname)?;
            value.set_item(
                "addresses",
                addresses
                    .iter()
                    .map(ToString::to_string)
                    .collect::<Vec<_>>(),
            )?;
            value.set_item("raw", raw)?;
            "advertised_service"
        }
        DiscoveryEvidence::NetworkIdentity {
            manufacturer,
            model,
            serial,
            printer_name,
        } => {
            value.set_item("manufacturer", manufacturer)?;
            value.set_item("model", model)?;
            value.set_item("serial", serial)?;
            value.set_item("printer_name", printer_name)?;
            "network_identity"
        }
        DiscoveryEvidence::Snmp {
            object_id,
            description,
        } => {
            value.set_item("object_id", object_id)?;
            value.set_item("description", description)?;
            "snmp"
        }
        _ => "unknown",
    };
    value.set_item("source", source)?;
    Ok(value)
}

#[pyclass(module = "prent._native", frozen, get_all)]
pub(crate) struct DiscoveryReport {
    printers: Vec<DiscoveredPrinter>,
    warnings: Vec<String>,
}

#[pyfunction]
pub(crate) fn discover_report(
    py: Python<'_>,
    options: &DiscoveryOptions,
) -> PyResult<DiscoveryReport> {
    let result = py
        .detach(|| {
            options
                .config
                .discover(&registry(), &options.options, options.driver.as_deref())
        })
        .map_err(error)?;
    Ok(DiscoveryReport {
        printers: result.printers.into_iter().map(DiscoveredPrinter).collect(),
        warnings: result.warnings,
    })
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<DiscoveryOptions>()?;
    module.add_class::<DiscoveredPrinter>()?;
    module.add_class::<DiscoveryReport>()?;
    module.add_function(wrap_pyfunction!(discover_report, module)?)
}
