use crate::{
    job::EncodedJob,
    options::{ColorMode, Compression, Cutting, PrintQuality},
    Error, Image, PrintOptions,
};

use super::{settings, Family, Page, Profile, Stock, DPI_600};

pub(in crate::drivers::brother_ql) fn encode(
    family: &dyn Family,
    profile: &Profile,
    stock: Stock,
    images: &[Image],
    requested: &PrintOptions,
) -> Result<EncodedJob, Error> {
    if images.is_empty() {
        return Err(Error::InvalidConfiguration("page count"));
    }
    let (options, margin) = settings(profile, stock, requested)?;
    let resolution = options.resolution.unwrap();
    let scale = u32::from(resolution.vertical_dpi.get() / 300);
    let copies = usize::from(options.copies.unwrap().get());
    let total_pages = images
        .len()
        .checked_mul(copies)
        .ok_or(Error::InvalidConfiguration("page count"))?;
    let rows_per_page = images
        .iter()
        .map(|image| {
            let (width, height) = image.dimensions_px();
            let (min_rows, max_rows) = if stock.rows == 0 {
                (profile.min_rows, profile.max_rows)
            } else {
                (stock.min_rows, stock.rows)
            };
            if width > u32::from(stock.columns) || height > u32::from(max_rows) * scale {
                return Err(Error::InvalidConfiguration(
                    "image exceeds printable media area",
                ));
            }
            Ok(height.max(u32::from(min_rows) * scale))
        })
        .collect::<Result<Vec<_>, _>>()?;

    let (cut_interval, cut_at_end) = match options.cutting.unwrap() {
        Cutting::None => (None, false),
        Cutting::AfterEachLabel => (Some(1), true),
        Cutting::AfterJob => (None, true),
        Cutting::Every(n) => (Some(n.get()), false),
        Cutting::EveryAndAfterJob(n) => (Some(n.get()), true),
    };
    let mut page = Page {
        stock,
        rows: 0,
        leading_rows: u32::from(stock.leading_rows) * scale,
        later: false,
        quality: options.quality == Some(PrintQuality::Quality),
        margin,
        compressed: options.compression == Some(Compression::Enabled),
        high_resolution: resolution == DPI_600,
        two_color: options.color == Some(ColorMode::TwoColor),
        cut_interval,
        cut_at_end,
    };
    let mut payload = Vec::new();
    family.initialize(profile, &mut payload);
    let mut page_ends = Vec::new();
    page_ends
        .try_reserve_exact(total_pages)
        .map_err(|_| Error::InvalidConfiguration("page count"))?;
    for _ in 0..copies {
        for (image, &rows) in images.iter().zip(&rows_per_page) {
            page.rows = rows;
            page.later = !page_ends.is_empty();
            let row_capacity =
                (usize::from(profile.head_bytes) + 5) * if page.two_color { 2 } else { 1 };
            payload
                .try_reserve(rows as usize * row_capacity + 48)
                .map_err(|_| Error::InvalidConfiguration("encoded job size"))?;
            family.header(profile, &page, &mut payload);
            raster(
                &page,
                profile,
                image,
                options.threshold.unwrap(),
                &mut payload,
            );
            let last = page_ends.len() + 1 == total_pages;
            payload.push(if last { 0x1a } else { 0x0c });
            page_ends.push(payload.len());
        }
    }
    Ok(EncodedJob {
        payload,
        options,
        page_ends,
    })
}

fn raster(page: &Page, profile: &Profile, image: &Image, threshold: u16, out: &mut Vec<u8>) {
    let (width, height) = image.dimensions_px();
    let stride = width as usize * 3;
    let head_bytes = usize::from(profile.head_bytes);
    let mut planes = [[0; 162]; 2];
    let mut compressed = Vec::with_capacity(head_bytes + 2);
    for row_index in 0..page.rows {
        planes[0].fill(0);
        planes[1].fill(0);
        if let Some(y) = row_index
            .checked_sub(page.leading_rows)
            .filter(|&y| y < height)
        {
            let start = y as usize * stride;
            for (x, p) in image.rgb8()[start..start + stride]
                .as_chunks::<3>()
                .0
                .iter()
                .enumerate()
            {
                let red =
                    page.two_color && p[0] >= 128 && p[0].saturating_sub(p[1].max(p[2])) >= 64;
                let luma =
                    (299 * u32::from(p[0]) + 587 * u32::from(p[1]) + 114 * u32::from(p[2]) + 500)
                        / 1000;
                if red || luma < u32::from(threshold) {
                    // Map logical x into the head's wire order. Feed order remains unchanged.
                    let pin = usize::from(page.stock.offset + page.stock.columns - 1) - x;
                    planes[usize::from(red)][pin / 8] |= 0x80 >> (pin % 8);
                }
            }
        }
        let first = &planes[0][..head_bytes];
        if page.two_color {
            row(out, b'w', 1, first);
            row(out, b'w', 2, &planes[1][..head_bytes]);
        } else if page.compressed {
            if first.iter().all(|&value| value == 0) {
                out.push(b'Z');
            } else {
                compressed.clear();
                packbits(first, &mut compressed);
                row(out, b'g', 0, &compressed);
            }
        } else {
            row(out, b'g', 0, first);
        }
    }
}

fn row(out: &mut Vec<u8>, code: u8, channel: u8, data: &[u8]) {
    out.extend([code, channel, data.len() as u8]);
    out.extend_from_slice(data);
}

fn packbits(data: &[u8], out: &mut Vec<u8>) {
    fn repeats(data: &[u8]) -> usize {
        data.iter()
            .take(128)
            .take_while(|&&byte| byte == data[0])
            .count()
    }
    let start = out.len();
    let mut i = 0;
    while i < data.len() {
        let count = repeats(&data[i..]);
        if count >= 3 {
            out.extend([(1_i16 - count as i16) as u8, data[i]]);
            i += count;
        } else {
            let first = i;
            i += 1;
            while i < data.len() && i - first < 128 && repeats(&data[i..]) < 3 {
                i += 1;
            }
            out.push((i - first - 1) as u8);
            out.extend_from_slice(&data[first..i]);
        }
    }
    if out.len() - start > data.len() {
        out.truncate(start);
        for literal in data.chunks(128) {
            out.push((literal.len() - 1) as u8);
            out.extend_from_slice(literal);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::packbits;

    #[test]
    fn packbits_round_trips_literal_limit_and_repeats() {
        for input in [
            (0..162).collect::<Vec<_>>(),
            vec![0x8b; 162],
            vec![1, 2, 2, 2, 3, 4, 4, 5],
        ] {
            let mut packed = Vec::new();
            packbits(&input, &mut packed);
            assert!(packed.len() <= input.len() + input.len().div_ceil(128));
            let mut decoded = Vec::new();
            let mut encoded = packed.as_slice();
            while let Some((&count, rest)) = encoded.split_first() {
                match count as i8 {
                    n @ 0..=127 => {
                        let (literal, tail) = rest.split_at(n as usize + 1);
                        decoded.extend(literal);
                        encoded = tail;
                    }
                    n @ -127..=-1 => {
                        decoded.extend(std::iter::repeat_n(rest[0], (1 - i16::from(n)) as usize));
                        encoded = &rest[1..];
                    }
                    _ => panic!("reserved PackBits count"),
                }
            }
            assert_eq!(decoded, input);
        }
    }
}
