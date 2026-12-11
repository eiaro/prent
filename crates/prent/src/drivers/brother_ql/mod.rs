//! Brother QL raster printing across the four manufacturer command references.

mod common;
mod ql1100_series;
mod ql600_series;
mod ql800_series;
mod ql_series_v6;

use std::{sync::OnceLock, time::Duration};

use crate::{
    discovery::DeviceCandidate, job::EncodedJob, status::PrinterState, transport::write_all,
    Driver, Error, Image, MediaSpec, ModelProfile, PreparedJob, PrintOptions, PrintOutcome,
    PrintResult, PrinterStatus, Resolution, ResolvedMedia, Transport,
};

use common::{status, Family, Profile, Stock, DPI_300, DPI_600};
use status::PageOutcome;

pub const DRIVER_ID: &str = "brother_ql_raster";
const FAMILIES: [&dyn Family; 4] = [
    &ql_series_v6::V6,
    &ql600_series::Ql600,
    &ql800_series::Ql800,
    &ql1100_series::Ql1100,
];

/// Operational catalog for the 18 models covered by the four raster manuals.
#[derive(Default)]
pub struct BrotherQlRasterDriver;

/// Model information specific to the Brother QL catalog.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BrotherModelInfo {
    pub usb_vendor_id: u16,
    pub usb_product_id: u16,
    pub network: bool,
    pub head_dots: u16,
    pub min_continuous_rows_at_300_dpi: u16,
    pub max_continuous_rows_at_300_dpi: u16,
    pub automatic_cut: bool,
    pub interval_cut: bool,
    pub cut_at_end: bool,
    pub packbits: bool,
    pub black_and_red: bool,
}

/// Printable raster area for selected stock at the requested resolution.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BrotherMediaGeometry {
    pub width_dots: u16,
    pub length_dots: Option<u32>,
    pub leading_unused_head_dots: u16,
    pub round: bool,
    pub black_and_red: bool,
}

impl BrotherQlRasterDriver {
    pub fn documented_families() -> impl Iterator<Item = (&'static str, Vec<&'static str>)> {
        FAMILIES.into_iter().map(|family| {
            (
                family.reference(),
                family.profiles().iter().map(|profile| profile.id).collect(),
            )
        })
    }

    pub fn model_info(&self, model: &str) -> Result<BrotherModelInfo, Error> {
        let (_, profile) = lookup(model)?;
        Ok(BrotherModelInfo {
            usb_vendor_id: 0x04f9,
            usb_product_id: profile.pid,
            network: profile.network,
            head_dots: u16::from(profile.head_bytes) * 8,
            min_continuous_rows_at_300_dpi: profile.min_rows,
            max_continuous_rows_at_300_dpi: profile.max_rows,
            automatic_cut: profile.cutter != common::Cutter::Manual,
            interval_cut: profile.cutter == common::Cutter::Interval,
            cut_at_end: matches!(
                profile.cutter,
                common::Cutter::End | common::Cutter::Interval
            ),
            packbits: profile.compression,
            black_and_red: profile.two_color,
        })
    }

    pub fn media_geometry(
        &self,
        model: &str,
        media: &MediaSpec,
        resolution: Resolution,
    ) -> Result<BrotherMediaGeometry, Error> {
        let (family, profile) = lookup(model)?;
        let stock = resolve(family, profile, media)?;
        if resolution != DPI_300
            && !(resolution == DPI_600 && profile.high_resolution && !stock.two_color)
        {
            return Err(Error::UnsupportedOption(
                crate::options::PrintOption::Resolution,
            ));
        }
        let scale = u32::from(resolution.vertical_dpi.get() / 300);
        Ok(BrotherMediaGeometry {
            width_dots: stock.columns,
            length_dots: (stock.rows != 0).then_some(u32::from(stock.rows) * scale),
            leading_unused_head_dots: stock.offset,
            round: stock.round,
            black_and_red: stock.two_color,
        })
    }
}

fn lookup(id: &str) -> Result<(&'static dyn Family, &'static Profile), Error> {
    FAMILIES
        .into_iter()
        .find_map(|family| {
            family
                .profiles()
                .iter()
                .find(|profile| profile.id == id)
                .map(|profile| (family, profile))
        })
        .ok_or_else(|| Error::UnsupportedModel(id.into()))
}

fn resolve(family: &dyn Family, profile: &Profile, media: &MediaSpec) -> Result<Stock, Error> {
    let MediaSpec::Catalog(id) = media else {
        return Err(Error::UnsupportedMedia(
            "Brother DK requires a catalog media identifier".into(),
        ));
    };
    let id = match id.as_str() {
        "12Dia" => "d12",
        "24Dia" => "d24",
        "58Dia" => "d58",
        id => id,
    };
    family
        .stocks(profile)
        .into_iter()
        .find(|stock| stock.id == id)
        .ok_or_else(|| Error::UnsupportedMedia(id.into()))
}

impl Driver for BrotherQlRasterDriver {
    fn id(&self) -> &str {
        DRIVER_ID
    }

    fn models(&self) -> &[ModelProfile] {
        static CATALOG: OnceLock<Vec<ModelProfile>> = OnceLock::new();
        CATALOG.get_or_init(|| {
            FAMILIES
                .into_iter()
                .flat_map(|family| family.profiles().iter().map(Profile::model))
                .collect()
        })
    }

    fn compatible_media(&self, model: &ModelProfile) -> Vec<ResolvedMedia> {
        lookup(&model.id).map_or_else(
            |_| Vec::new(),
            |(family, profile)| {
                family
                    .stocks(profile)
                    .into_iter()
                    .map(Stock::resolved)
                    .collect()
            },
        )
    }

    fn resolve_media(
        &self,
        model: &ModelProfile,
        spec: &MediaSpec,
    ) -> Result<ResolvedMedia, Error> {
        let (family, profile) = lookup(&model.id)?;
        Ok(resolve(family, profile, spec)?.resolved())
    }

    fn validate_options(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        options: &PrintOptions,
    ) -> Result<(), Error> {
        let (family, profile) = lookup(&model.id)?;
        let stock = resolve(family, profile, &media.spec)?;
        common::settings(profile, stock, options)?;
        Ok(())
    }

    fn prepare(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        image: &Image,
        options: &PrintOptions,
    ) -> Result<EncodedJob, Error> {
        self.prepare_pages(model, media, std::slice::from_ref(image), options)
    }

    fn prepare_pages(
        &self,
        model: &ModelProfile,
        media: &ResolvedMedia,
        images: &[Image],
        options: &PrintOptions,
    ) -> Result<EncodedJob, Error> {
        let (family, profile) = lookup(&model.id)?;
        common::encode(
            family,
            profile,
            resolve(family, profile, &media.spec)?,
            images,
            options,
        )
    }

    fn preflight(
        &self,
        transport: &mut dyn Transport,
        job: &PreparedJob,
        timeout: Duration,
    ) -> Result<(), Error> {
        if !status::tracks_submission(transport) {
            return Ok(());
        }
        let (family, profile) = lookup(job.model_id())?;
        let layout = family.status_layout(profile);
        let status = status::query(transport, layout, profile, timeout)?;
        if status.state != PrinterState::Ready {
            return Err(status::fault(&status));
        }
        status::validate_media(resolve(family, profile, job.media())?, &status)
    }

    fn submit(
        &self,
        transport: &mut dyn Transport,
        job: &PreparedJob,
        timeout: Duration,
    ) -> Result<PrintResult, Error> {
        let (family, profile) = lookup(job.model_id())?;
        if job.driver_id() != DRIVER_ID {
            return Err(Error::IncompatibleJob);
        }
        if !status::tracks_submission(transport) {
            write_all(transport, job.payload(), timeout)?;
            return Ok(PrintResult::sent());
        }
        let layout = family.status_layout(profile);
        let mut clean_completion = true;
        let mut start = 0;
        for &end in job.page_ends() {
            write_all(transport, &job.payload()[start..end], timeout)?;
            start = end;
            match status::await_page(transport, layout, profile, timeout, std::time::Instant::now)?
            {
                PageOutcome::Completed { clean } => clean_completion &= clean,
                PageOutcome::Fault(status) => return Ok(failed(&status)),
            }
        }
        match status::settle(transport, layout, profile, timeout)? {
            PageOutcome::Fault(status) => return Ok(failed(&status)),
            PageOutcome::Completed { clean } if clean && clean_completion => {
                return Ok(PrintResult {
                    outcome: PrintOutcome::Printed,
                    detail: None,
                });
            }
            PageOutcome::Completed { .. } => {}
        }
        Ok(PrintResult::sent())
    }

    fn status(
        &self,
        transport: &mut dyn Transport,
        model: &ModelProfile,
        timeout: Duration,
    ) -> Result<PrinterStatus, Error> {
        let (family, profile) = lookup(&model.id)?;
        status::query(transport, family.status_layout(profile), profile, timeout)
    }

    fn identify(&self, device: &DeviceCandidate) -> Option<&str> {
        let profiles = || FAMILIES.into_iter().flat_map(Family::profiles);
        if let Some((vendor_id, product_id)) = device.connection.usb_ids() {
            return (vendor_id == 0x04f9)
                .then(|| {
                    profiles()
                        .find(|profile| profile.pid == product_id)
                        .map(|profile| profile.id)
                })
                .flatten();
        }

        // Require an explicit Brother model string. Hostnames and open ports are not identities.
        let mut models = profiles().filter(|profile| {
            device.evidence.iter().any(|item| match item {
                crate::discovery::DiscoveryEvidence::NetworkIdentity {
                    manufacturer,
                    model: Some(model),
                    ..
                } => {
                    let model = model.trim();
                    (manufacturer
                        .as_deref()
                        .is_some_and(|name| name.trim().eq_ignore_ascii_case("Brother"))
                        && model.eq_ignore_ascii_case(profile.id))
                        || model.eq_ignore_ascii_case(&format!("Brother {}", profile.id))
                }
                crate::discovery::DiscoveryEvidence::Snmp {
                    description: Some(description),
                    ..
                } => {
                    let mut words =
                        description.split(|c: char| !c.is_ascii_alphanumeric() && c != '-');
                    let vendor = words.any(|word| word.eq_ignore_ascii_case("Brother"));
                    vendor
                        && description
                            .split(|c: char| !c.is_ascii_alphanumeric() && c != '-')
                            .any(|word| word.eq_ignore_ascii_case(profile.id))
                }
                _ => false,
            })
        });
        models
            .next()
            .filter(|_| models.next().is_none())
            .map(|profile| profile.id)
    }
}

fn failed(status: &PrinterStatus) -> PrintResult {
    PrintResult {
        outcome: PrintOutcome::Failed,
        detail: Some(status::fault(status)),
    }
}
