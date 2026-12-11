use pyo3::{create_exception, exceptions::PyException, prelude::*};

create_exception!(_native, PrentError, PyException);
create_exception!(_native, ConfigurationError, PrentError);
create_exception!(_native, ImageValidationError, PrentError);
create_exception!(_native, DriverNotFoundError, ConfigurationError);
create_exception!(_native, UnsupportedModelError, ConfigurationError);
create_exception!(_native, UnsupportedMediaError, ConfigurationError);
create_exception!(_native, UnsupportedCapabilityError, ConfigurationError);
create_exception!(_native, PreparedJobError, PrentError);
create_exception!(_native, TransportError, PrentError);
create_exception!(_native, TransportTimeoutError, TransportError);
create_exception!(_native, ProtocolError, PrentError);
create_exception!(_native, StatusUnavailableError, PrentError);
create_exception!(_native, AmbiguousSubmissionError, PrentError);

pub(crate) fn error(err: prent::Error) -> PyErr {
    borrowed(&err)
}

pub(crate) fn borrowed(err: &prent::Error) -> PyErr {
    use prent::Error::*;
    let message = err.to_string();
    match err {
        InvalidConfiguration(_) | AmbiguousModel(_) => ConfigurationError::new_err(message),
        InvalidImage => ImageValidationError::new_err(message),
        DriverNotFound(_) => DriverNotFoundError::new_err(message),
        UnsupportedModel(_) => UnsupportedModelError::new_err(message),
        UnsupportedMedia(_) => UnsupportedMediaError::new_err(message),
        UnsupportedOption(_) => UnsupportedCapabilityError::new_err(message),
        IncompatibleJob => PreparedJobError::new_err(message),
        Transport(detail) => {
            let py_err = if detail.kind() == std::io::ErrorKind::TimedOut {
                TransportTimeoutError::new_err(message)
            } else {
                TransportError::new_err(message)
            };
            let cause = match detail.raw_os_error() {
                Some(code) => pyo3::exceptions::PyOSError::new_err((code, detail.to_string())),
                None => pyo3::exceptions::PyOSError::new_err(detail.to_string()),
            };
            Python::attach(|py| py_err.set_cause(py, Some(cause)));
            py_err
        }
        TransportUnavailable => TransportError::new_err(message),
        Protocol(_) => ProtocolError::new_err(message),
        StatusUnavailable => StatusUnavailableError::new_err(message),
        AmbiguousSubmission(cause) => {
            let py_err = AmbiguousSubmissionError::new_err(message);
            Python::attach(|py| py_err.set_cause(py, Some(borrowed(cause))));
            py_err
        }
        _ => PrentError::new_err(message),
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    let py = module.py();
    module.add("PrentError", py.get_type::<PrentError>())?;
    module.add("ConfigurationError", py.get_type::<ConfigurationError>())?;
    module.add(
        "ImageValidationError",
        py.get_type::<ImageValidationError>(),
    )?;
    module.add("DriverNotFoundError", py.get_type::<DriverNotFoundError>())?;
    module.add(
        "UnsupportedModelError",
        py.get_type::<UnsupportedModelError>(),
    )?;
    module.add(
        "UnsupportedMediaError",
        py.get_type::<UnsupportedMediaError>(),
    )?;
    module.add(
        "UnsupportedCapabilityError",
        py.get_type::<UnsupportedCapabilityError>(),
    )?;
    module.add("PreparedJobError", py.get_type::<PreparedJobError>())?;
    module.add("TransportError", py.get_type::<TransportError>())?;
    module.add(
        "TransportTimeoutError",
        py.get_type::<TransportTimeoutError>(),
    )?;
    module.add("ProtocolError", py.get_type::<ProtocolError>())?;
    module.add(
        "StatusUnavailableError",
        py.get_type::<StatusUnavailableError>(),
    )?;
    module.add(
        "AmbiguousSubmissionError",
        py.get_type::<AmbiguousSubmissionError>(),
    )
}
