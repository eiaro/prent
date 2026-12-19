//! Experimental original DYMO Rhino 6000. Image x advances along the tape,
//! y increases from head dot 36. The original OEM capture is tested
//! independently at dot 44 in the developer calibration module.
use std::{sync::OnceLock, time::Duration};

use crate::{
    discovery::DeviceCandidate,
    job::EncodedJob,
    options::PrintOption,
    status::{PrinterCondition, PrinterState},
    Capabilities, CustomMedia, Driver, Error, Image, MediaSpec, MediaTracking, ModelProfile,
    PreparedJob, PrintOptions, PrintResult, PrinterStatus, Resolution, ResolvedMedia, Transport,
};

/// Single-image, monochrome 9 mm tape driver with manual cutting.
pub struct DymoRhinoRasterDriver;

const MODEL: &str = "Rhino 6000";
// Physical test showed a complete 50-dot frame with tape-edge clearance.
// Mechanical tolerances and other 9 mm cassettes remain unqualified.
const FIRST_DOT: usize = 36;
const USB: (u16, u16) = (0x0922, 0x0016);
const PREAMBLE: [u8; 16] = [0; 16];
const QUERY: &[u8] = b"\x1bA";
const SYN: u8 = 0x16;
const BLANK: &[u8] = b"\x1bD\0";
const TRAILER: [usize; 2] = [75, 55];
const TRAILER_LEN: usize = TRAILER[0] + TRAILER[1] + 2 * BLANK.len();

fn tape() -> ResolvedMedia {
    ResolvedMedia {
        spec: "9".into(),
        dimensions: CustomMedia {
            width_um: 9000.try_into().unwrap(),
            length_um: None,
            tracking: MediaTracking::Continuous,
        },
    }
}

impl Driver for DymoRhinoRasterDriver {
    fn id(&self) -> &str {
        "dymo_rhino_raster"
    }

    fn models(&self) -> &[ModelProfile] {
        static PROFILE: OnceLock<ModelProfile> = OnceLock::new();
        std::slice::from_ref(PROFILE.get_or_init(|| {
            let dpi = 180.try_into().unwrap();
            ModelProfile {
                id: MODEL.into(),
                manufacturer: "DYMO".into(),
                capabilities: Capabilities {
                    resolutions: vec![Resolution {
                        horizontal_dpi: dpi,
                        vertical_dpi: dpi,
                    }],
                    selectable_options: vec![PrintOption::Threshold],
                    status: true,
                },
            }
        }))
    }

    fn identify(&self, device: &DeviceCandidate) -> Option<&str> {
        (device.connection.usb_ids() == Some(USB)).then_some(MODEL)
    }

    fn compatible_media(&self, model: &ModelProfile) -> Vec<ResolvedMedia> {
        if model.id == MODEL {
            vec![tape()]
        } else {
            vec![]
        }
    }

    fn resolve_media(
        &self,
        model: &ModelProfile,
        spec: &MediaSpec,
    ) -> Result<ResolvedMedia, Error> {
        if model.id != MODEL {
            return Err(Error::UnsupportedModel(model.id.clone()));
        }
        let media = tape();
        if *spec != media.spec {
            return Err(Error::UnsupportedMedia(format!("{spec:?}")));
        }
        Ok(media)
    }

    fn validate_options(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        options: &PrintOptions,
    ) -> Result<(), Error> {
        if self.resolve_media(model, &media.spec)? != *media {
            return Err(Error::UnsupportedMedia("9 mm dimensions".into()));
        }
        options.validate(&self.models()[0].capabilities.selectable_options)
    }

    fn prepare(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        image: &Image,
        options: &PrintOptions,
    ) -> Result<EncodedJob, Error> {
        self.validate_options(model, media, options)?;
        let (_, height) = image.dimensions_px();
        if height > 50 {
            return Err(Error::InvalidConfiguration(
                "image exceeds 50 dots across 9 mm tape",
            ));
        }
        let threshold = options.threshold.unwrap_or(128);
        Ok(encode_job(raster(image, threshold, FIRST_DOT), threshold))
    }

    fn preflight(
        &self,
        t: &mut dyn Transport,
        _: &PreparedJob,
        timeout: Duration,
    ) -> Result<(), Error> {
        ready(t, timeout)
    }

    fn submit(
        &self,
        t: &mut dyn Transport,
        job: &PreparedJob,
        timeout: Duration,
    ) -> Result<PrintResult, Error> {
        // Both queries have fixed positions relative to the ends. Raster bytes are opaque.
        let bytes = job.payload();
        let trailer = bytes
            .len()
            .checked_sub(TRAILER_LEN)
            .ok_or(Error::IncompatibleJob)?;
        let start = PREAMBLE.len() + QUERY.len();
        if job.driver_id() != self.id() || trailer <= start + QUERY.len() {
            return Err(Error::IncompatibleJob);
        }
        write(t, &PREAMBLE, timeout)?;
        poll(t, timeout)?;
        ready(t, timeout)?;
        write_raster(t, &bytes[start..trailer - QUERY.len()], timeout)?;
        poll(t, timeout)?;
        ready(t, timeout)?;
        write_raster(t, &bytes[trailer..], timeout)?;
        ready(t, timeout)?;
        Ok(PrintResult::sent())
    }

    fn status(
        &self,
        t: &mut dyn Transport,
        _: &ModelProfile,
        timeout: Duration,
    ) -> Result<PrinterStatus, Error> {
        let byte = port(t, timeout)?;
        let reply = query(t, timeout)?;
        let state = match byte {
            0x30 => PrinterState::Fault,
            0x18 if reply == [0x40] => PrinterState::Ready,
            _ => PrinterState::Unknown,
        };
        let mut status = PrinterStatus::new(state);
        if byte == 0x30 {
            status.conditions.push(PrinterCondition::MediaNotReady);
        }
        status.message = Some(format!("USB port {byte:02x}, ESC A {reply:02x?}"));
        Ok(status)
    }
}

/// Persistent ESC B and blank-run state. Each inked column reasserts ESC D.
/// The sink consumes instruction and data slices synchronously without allocation.
#[derive(Default)]
struct ColumnEncoder {
    offset: Option<usize>,
    blank: bool,
}

impl ColumnEncoder {
    fn column(&mut self, line: &[u8; 16], mut emit: impl FnMut(&[u8])) {
        let Some(first) = line.iter().position(|&b| b != 0) else {
            if !self.blank {
                emit(BLANK);
            }
            emit(&[SYN]);
            self.blank = true;
            return;
        };
        if self.offset != Some(first) {
            emit(&[27, b'B', first as u8]);
            self.offset = Some(first);
        }
        let last = line.iter().rposition(|&b| b != 0).unwrap();
        let data = &line[first..=last];
        emit(&[27, b'D', data.len() as u8, SYN]);
        emit(data);
        self.blank = false;
    }
}

fn encode_job(columns: impl IntoIterator<Item = [u8; 16]>, threshold: u16) -> EncodedJob {
    let mut payload = PREAMBLE.to_vec();
    payload.extend(QUERY);
    payload.extend(b"\x1bC\0");
    let mut encoder = ColumnEncoder::default();
    for _ in 0..20 {
        encoder.column(&[0; 16], |bytes| payload.extend_from_slice(bytes));
    }
    for line in columns {
        encoder.column(&line, |bytes| payload.extend_from_slice(bytes));
    }
    payload.extend(QUERY);
    // Preserve the reference's repeated zero-length command at EndDoc.
    for count in TRAILER {
        payload.extend(BLANK);
        payload.extend(std::iter::repeat_n(SYN, count));
    }
    EncodedJob {
        page_ends: vec![payload.len()],
        payload,
        options: PrintOptions {
            threshold: Some(threshold),
            ..Default::default()
        },
    }
}

fn raster(image: &Image, threshold: u16, first_dot: usize) -> impl Iterator<Item = [u8; 16]> + '_ {
    let width = image.dimensions_px().0 as usize;
    (0..width).map(move |x| {
        let mut line = [0u8; 16];
        for (y, row) in image.rgb8().chunks_exact(width * 3).enumerate() {
            let i = 3 * x;
            if crate::image::luminance([row[i], row[i + 1], row[i + 2]]) < u32::from(threshold) {
                let dot = first_dot + y;
                line[dot / 8] |= 1 << (dot % 8);
            }
        }
        line
    })
}

fn port(t: &mut dyn Transport, timeout: Duration) -> Result<u8, Error> {
    if t.connection().is_some_and(|c| c.usb_ids() != Some(USB)) || !t.capabilities().readable {
        return Err(Error::StatusUnavailable);
    }
    t.usb_port_status(timeout.min(Duration::from_secs(2)))
        .map_err(|error| match error.kind() {
            std::io::ErrorKind::Unsupported => Error::StatusUnavailable,
            _ => Error::Transport(error),
        })
}

fn ready(t: &mut dyn Transport, timeout: Duration) -> Result<(), Error> {
    match port(t, timeout)? {
        0x18 => Ok(()),
        0x30 => Err(Error::Protocol("USB port 30 (media not ready)".into())),
        byte => Err(Error::Protocol(format!(
            "unexpected USB port status {byte:02x}"
        ))),
    }
}

// Prototype: 86 steps took up to 572 ms plus an 818 ms post-write poll.
// Even budgeting both per 86 steps gives ~2.6 s for 160, below the default
// 5 s timeout. This is an unqualified pacing estimate, not a device limit.
const MAX_COLUMNS: usize = 160;
const MAX_BYTES: usize = 1024;
const _: () = assert!(MAX_BYTES <= crate::transports::USB_WRITE_LIMIT);

/// Walk the prepared grammar, skipping exactly D bytes after each SYN.
/// A transfer ends after a whole column, including its preceding commands.
/// No polls between chunks. Persistence of ESC B and ESC D across USB
/// bulk transfers is assumed and remains unverified on hardware.
fn write_raster(t: &mut dyn Transport, data: &[u8], timeout: Duration) -> Result<(), Error> {
    let mut length = 0;
    let mut start = 0;
    let mut end = 0;
    let mut columns = 0;
    while end < data.len() {
        let column = end;
        loop {
            match &data[end..] {
                [27, b'B' | b'C', _, ..] => end += 3,
                [27, b'D', n @ 0..=16, ..] => {
                    length = usize::from(*n);
                    end += 3;
                }
                [SYN, rest @ ..] if rest.len() >= length => {
                    end += 1 + length;
                    break;
                }
                _ => return Err(Error::IncompatibleJob),
            }
        }
        if end - column > MAX_BYTES {
            return Err(Error::IncompatibleJob);
        }
        if columns == MAX_COLUMNS || end - start > MAX_BYTES {
            write(t, &data[start..column], timeout)?;
            start = column;
            columns = 0;
        }
        columns += 1;
    }
    write(t, &data[start..], timeout)
}

fn write(t: &mut dyn Transport, data: &[u8], timeout: Duration) -> Result<(), Error> {
    let n = t.write(data, timeout).map_err(Error::Transport)?;
    if n != data.len() {
        return Err(Error::Protocol(format!(
            "Rhino write accepted {n} of {} bytes",
            data.len()
        )));
    }
    Ok(())
}

fn query(t: &mut dyn Transport, timeout: Duration) -> Result<Vec<u8>, Error> {
    write(t, QUERY, timeout)?;
    let mut reply = [0; 64];
    let count = t.read(&mut reply, timeout).map_err(Error::Transport)?;
    reply
        .get(..count)
        .map(<[u8]>::to_vec)
        .ok_or_else(|| Error::Protocol("invalid ESC A read count".into()))
}

fn poll(t: &mut dyn Transport, timeout: Duration) -> Result<(), Error> {
    let reply = query(t, timeout)?;
    if reply != [0x40] {
        return Err(Error::Protocol(format!(
            "unexpected ESC A reply {reply:02x?}"
        )));
    }
    Ok(())
}

#[cfg(test)]
mod calibration;
