use super::{Cutting, EncodedJob, Error, Family::*, Image, PrintOptions, Profile, Tape};
use crate::{drivers::brother::ptouch_packbits, image::luminance};

pub(super) fn encode(
    p: &Profile,
    t: Tape,
    image: &Image,
    options: PrintOptions,
) -> Result<EncodedJob, Error> {
    let (columns, height) = image.dimensions_px();
    if height != t.dots {
        return Err(Error::InvalidConfiguration("full printable tape height"));
    }
    // Manual length limits include both commanded margins. No P300BT limit
    // was established by the captures.
    let valid = match p.family {
        H500 | E550 => (3..=7058).contains(&columns),
        P900 => (29..=14145).contains(&columns),
        P300Bt => true,
    };
    if !valid {
        return Err(Error::InvalidConfiguration("tape length"));
    }
    let mut out = vec![0; if p.family == P900 { 200 } else { 100 }];
    if p.family == P300Bt {
        out.extend(b"\x1bia\x01\x1b@");
    } else {
        out.extend(b"\x1b@\x1bia\x01");
        if p.family == E550 || p.id == "PT-P910BT" {
            out.extend(b"\x1bi!\x00");
        }
    }
    out.extend(b"\x1biz");
    out.extend([0x84, u8::from(p.family == P300Bt), t.width, 0]);
    out.extend(columns.to_le_bytes());
    out.extend([if p.family == P900 { 2 } else { 0 }, 0]);
    let advanced = u8::from(options.final_feed == Some(true)) << 3
        | u8::from(options.half_cut == Some(true)) << 2;
    let auto = matches!(
        options.cutting,
        Some(Cutting::AfterJob | Cutting::AfterEachLabel)
    );
    if p.family == P300Bt {
        // OEM 02/03: mode bit 6 generates trim marks on the manual cutter.
        out.extend(b"\x1biK");
        out.push(advanced);
        out.extend(b"\x1biM");
        out.push(if options.trim_marks == Some(true) {
            64
        } else {
            0
        });
    } else {
        out.extend(b"\x1biM");
        out.push(if auto { 64 } else { 0 });
        if auto && (p.family == P900 || (p.family == E550 && p.id != "PT-P710BT")) {
            out.extend(b"\x1biA\x01");
        }
        out.extend(b"\x1biK");
        out.push(advanced);
    }
    out.extend(b"\x1bid");
    out.extend([if p.family == P300Bt { 28 } else { 14 }, 0, b'M', 2]);

    let bytes = if p.family == P900 { 70 } else { 16 };
    let opcode = if p.family == H500 { b'g' } else { b'G' };
    let threshold = u32::from(options.threshold.unwrap());
    for x in 0..columns as usize {
        let mut line = [0u8; 70];
        for (y, row) in image.rgb8().chunks_exact(columns as usize * 3).enumerate() {
            let pixel = row[x * 3..][..3].try_into().unwrap();
            if luminance(pixel) < threshold {
                let bit = t.start + y;
                line[bit / 8] |= 0x80 >> (bit % 8);
            }
        }
        out.extend([opcode, 0, 0]);
        let start = out.len();
        ptouch_packbits(&line[..bytes], &mut out);
        let size = (out.len() - start) as u16;
        out[start - 2..start].copy_from_slice(&size.to_le_bytes());
    }
    out.push(0x1a);
    Ok(EncodedJob {
        page_ends: vec![out.len()],
        payload: out,
        options,
    })
}
