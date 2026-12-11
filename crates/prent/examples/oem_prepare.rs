use std::{
    error::Error,
    io::{self, Read, Write},
    num::{NonZeroU16, NonZeroU8},
    sync::Arc,
};

use prent::{
    drivers::brother_ql::BrotherQlRasterDriver,
    options::{Compression, Cutting, FeedMargins, PrintQuality},
    DriverRegistry, Image, PrintOptions, Printer, Resolution,
};

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [model, media, copies, cut_interval, cut_at_end, compression, margin, quality, x_dpi, y_dpi, pages @ ..] =
        args.as_slice()
    else {
        return Err("invoke this example through tests/oem_conformance.py".into());
    };
    let cutting = match (cut_interval.as_str(), cut_at_end.as_str()) {
        ("default", _) => None,
        ("0", "0") => Some(Cutting::None),
        ("0", "1") => Some(Cutting::AfterJob),
        ("1", "1") => Some(Cutting::AfterEachLabel),
        (interval, "0") => Some(Cutting::Every(interval.parse::<NonZeroU8>()?)),
        (interval, "1") => Some(Cutting::EveryAndAfterJob(interval.parse::<NonZeroU8>()?)),
        _ => return Err("invalid cutting settings".into()),
    };
    let options = PrintOptions {
        copies: Some(copies.parse()?),
        cutting,
        compression: match compression.as_str() {
            "default" => None,
            "0" => Some(Compression::Disabled),
            "2" => Some(Compression::Enabled),
            _ => return Err("invalid compression".into()),
        },
        feed_margins: if margin == "default" {
            None
        } else {
            let um = margin.parse()?;
            Some(FeedMargins {
                leading_um: um,
                trailing_um: um,
            })
        },
        quality: Some(match quality.as_str() {
            "speed" => PrintQuality::Speed,
            "quality" => PrintQuality::Quality,
            _ => return Err("invalid quality".into()),
        }),
        resolution: Some(Resolution {
            horizontal_dpi: x_dpi.parse::<NonZeroU16>()?,
            vertical_dpi: y_dpi.parse::<NonZeroU16>()?,
        }),
        ..PrintOptions::default()
    };

    let mut input = io::stdin().lock();
    let images = pages
        .iter()
        .map(|dimensions| -> Result<Image, Box<dyn Error>> {
            let (width, height) = dimensions
                .split_once('x')
                .ok_or("invalid page dimensions")?;
            let (width, height) = (width.parse::<u32>()?, height.parse::<u32>()?);
            let mut rgb = vec![0; width as usize * height as usize * 3];
            input.read_exact(&mut rgb)?;
            Ok(Image::from_rgb8(width, height, rgb)?)
        })
        .collect::<Result<Vec<_>, _>>()?;

    let mut registry = DriverRegistry::new();
    registry.register(Arc::new(BrotherQlRasterDriver))?;
    let printer = Printer::builder()
        .registry(Arc::new(registry))
        .model(model.as_str())
        .media(media.as_str())
        .build()?;
    let job = printer.prepare_pages(&images, &options)?;
    io::stdout().lock().write_all(job.payload())?;
    Ok(())
}
