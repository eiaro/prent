//! Developer-only absolute head diagnostic. See tools/README.md.
use std::{
    io::{self, IsTerminal, Write},
    sync::Arc,
    time::Duration,
};

use super::{encode_job, raster, DymoRhinoRasterDriver, MODEL};
use crate::{DriverRegistry, Image, PreparedJob, PrintOutcome, Printer};

const DOTS: std::ops::RangeInclusive<usize> = 28..=95;
const WIDTH: usize = 28;

fn comb() -> [[u8; 16]; WIDTH] {
    let mut columns = [[0; 16]; WIDTH];
    for dot in DOTS {
        let mut mark = |start, end| {
            for column in &mut columns[start..end] {
                column[dot / 8] |= 1 << (dot % 8);
            }
        };
        if dot % 2 == 1 {
            mark(24, 28);
        } else if dot % 16 == 0 {
            mark(0, 12);
            mark(14, 16);
            if dot == 64 {
                mark(18, 20);
            }
        } else if dot % 8 == 0 {
            mark(0, 8);
        } else {
            mark(0, 4);
        }
    }
    columns
}

fn diagram_row(columns: &[[u8; 16]], dot: usize) -> String {
    columns
        .iter()
        .map(|line| {
            if line[dot / 8] & (1 << (dot % 8)) != 0 {
                '#'
            } else {
                '.'
            }
        })
        .collect()
}

#[test]
fn comb_addresses_only_the_requested_dots() {
    let columns = comb();
    for dot in 0..128 {
        let marks = diagram_row(&columns, dot);
        let expected = match dot {
            64 => "############..##..##........",
            32 | 48 | 80 => "############..##............",
            40 | 56 | 72 | 88 => "########....................",
            28..=95 if dot % 2 == 0 => "####........................",
            28..=95 => "........................####",
            _ => "............................",
        };
        assert_eq!(marks, expected, "head dot {dot}");
    }
}

#[test]
#[ignore = "manual Rhino 6000 diagnostic, offline unless explicitly enabled and confirmed"]
fn rhino_comb() -> Result<(), Box<dyn std::error::Error>> {
    diagnostic(&comb(), DOTS, "PRENT_RHINO_COMB_PRINT")
}

// Keep the OEM wire reference independent of physical placement policy.
#[test]
#[ignore = "requires private capture 19 and source.rgb"]
fn oem_placement_reference() {
    let root = std::path::PathBuf::from(std::env::var_os("RHINO_GDI_DIR").unwrap());
    let image = Image::from_rgb8(480, 50, std::fs::read(root.join("source.rgb")).unwrap()).unwrap();
    let job = encode_job(raster(&image, 128, 44), 128);
    let wire = std::fs::read(root.join("19-corrected-wire.bin")).unwrap();
    assert_eq!(job.payload.len(), 5465);
    assert!(
        job.payload == wire,
        "capture 19 differs at its original placement"
    );
}

fn geometry_36() -> Vec<[u8; 16]> {
    let mut rgb = vec![255; 120 * 50 * 3];
    for y in 0..50 {
        for x in 0..120 {
            let diagonal = (x * 49 + 59) / 119;
            if x == 0 || x == 119 || y == 0 || y == 49 || y == diagonal || (x <= 24 && y <= 16) {
                let i = 3 * (y * 120 + x);
                rgb[i..i + 3].fill(0);
            }
        }
    }
    let image = Image::from_rgb8(120, 50, rgb).unwrap();
    raster(&image, 128, 36).collect()
}

#[test]
fn geometry_preserves_frame_at_36() {
    let columns = geometry_36();
    assert_eq!(columns.len(), 120);
    for dot in 0..128 {
        let row = diagram_row(&columns, dot);
        match dot {
            36 | 85 => assert_eq!(row, "#".repeat(120)),
            37..=84 => assert!(row.starts_with('#') && row.ends_with('#')),
            _ => assert!(!row.contains('#')),
        }
    }
}

#[test]
#[ignore = "manual 9 mm placement check, offline unless enabled and confirmed"]
fn rhino_offset_36() -> Result<(), Box<dyn std::error::Error>> {
    diagnostic(&geometry_36(), 36..=85, "PRENT_RHINO_OFFSET36_PRINT")
}

fn diagnostic(
    columns: &[[u8; 16]],
    dots: std::ops::RangeInclusive<usize>,
    enable: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    let mut registry = DriverRegistry::new();
    let driver = Arc::new(DymoRhinoRasterDriver);
    registry.register(driver.clone())?;
    let printer = Printer::builder()
        .registry(Arc::new(registry))
        .model(MODEL)
        .media("9")
        .connection("usb://0x0922:0x0016")
        .timeout(Duration::from_secs(10))
        .build()?;
    // Only test builds can construct a job from these absolute columns.
    let job = PreparedJob {
        driver,
        model_id: MODEL.into(),
        media: printer.media().clone(),
        encoded: encode_job(columns.iter().copied(), 128),
    };
    println!("Absolute dot, feed right");
    for dot in dots.clone() {
        println!("{dot:3}  {}", diagram_row(columns, dot));
    }
    println!("{} bytes, offsets in hex", job.payload().len());
    for (i, bytes) in job.payload().chunks(16).enumerate() {
        println!("{:04x}  {bytes:02x?}", i * 16);
    }
    if std::env::var(enable).as_deref() != Ok("1") {
        println!("Offline preview only");
        return Ok(());
    }
    if !io::stdin().is_terminal() || !io::stdout().is_terminal() {
        return Err("Confirmation requires an interactive terminal".into());
    }
    println!(
        "One Rhino 6000 (0922:0016), {} feed columns at dots {dots:?}.",
        columns.len()
    );
    print!("Verify working 9 mm tape and closed cover. Type PRINT 9MM to submit once: ");
    io::stdout().flush()?;
    let mut answer = String::new();
    io::stdin().read_line(&mut answer)?;
    if answer.trim_end() != "PRINT 9MM" {
        println!("Cancelled before USB access");
        return Ok(());
    }
    let result = printer.submit(&job)?;
    println!("Outcome {:?}, detail {:?}", result.outcome, result.detail);
    if result.outcome != PrintOutcome::Sent {
        return Err("Inspect the printer before considering another submission".into());
    }
    println!("Physical completion unconfirmed. Wait for feed to stop before manually cutting.");
    Ok(())
}
