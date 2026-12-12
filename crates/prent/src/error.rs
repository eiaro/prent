use std::{fmt, io};

#[derive(Debug)]
#[non_exhaustive]
pub enum Error {
    InvalidConfiguration(&'static str),
    InvalidImage,
    DuplicateDriver(String),
    DriverNotFound(String),
    UnsupportedModel(String),
    AmbiguousModel(String),
    UnsupportedMedia(String),
    UnsupportedOption(crate::options::PrintOption),
    IncompatibleJob,
    TransportUnavailable,
    StatusUnavailable,
    Transport(io::Error),
    Protocol(String),
    AmbiguousSubmission(Box<Error>),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidConfiguration(field) => write!(f, "invalid or missing {field}"),
            Self::InvalidImage => f.write_str("invalid image dimensions or RGB buffer length"),
            Self::DuplicateDriver(id) => write!(f, "driver already registered: {id}"),
            Self::DriverNotFound(id) => write!(f, "driver is not registered: {id}"),
            Self::UnsupportedModel(model) => write!(f, "unsupported model: {model}"),
            Self::AmbiguousModel(model) => {
                write!(f, "select a driver explicitly for model {model}")
            }
            Self::UnsupportedMedia(media) => write!(f, "unsupported media: {media}"),
            Self::UnsupportedOption(option) => write!(f, "unsupported print option: {option:?}"),
            Self::IncompatibleJob => {
                f.write_str("job was prepared for a different driver, model or media")
            }
            Self::TransportUnavailable => {
                f.write_str("no transport factory or connection configured")
            }
            Self::StatusUnavailable => f.write_str("status is unavailable for this model"),
            Self::Transport(error) => write!(f, "transport error: {error}"),
            Self::Protocol(message) => write!(f, "printer protocol error: {message}"),
            Self::AmbiguousSubmission(error) => {
                write!(f, "physical print outcome is unknown: {error}")
            }
        }
    }
}

impl std::error::Error for Error {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Transport(error) => Some(error),
            Self::AmbiguousSubmission(error) => Some(error.as_ref()),
            _ => None,
        }
    }
}
