use crate::Error;

pub(crate) fn luminance([r, g, b]: [u8; 3]) -> u32 {
    (299 * u32::from(r) + 587 * u32::from(g) + 114 * u32::from(b) + 500) / 1000
}

/// Row-major RGB8 pixels. RGBA input is composited onto white on construction.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Image {
    width_px: u32,
    height_px: u32,
    rgb: Vec<u8>,
}

impl Image {
    pub fn from_rgb8(width_px: u32, height_px: u32, rgb: Vec<u8>) -> Result<Self, Error> {
        Self::check_size(width_px, height_px, rgb.len(), 3)?;
        Ok(Self {
            width_px,
            height_px,
            rgb,
        })
    }

    pub fn from_rgba8(width_px: u32, height_px: u32, rgba: &[u8]) -> Result<Self, Error> {
        Self::check_size(width_px, height_px, rgba.len(), 4)?;
        let rgb = rgba
            .as_chunks::<4>()
            .0
            .iter()
            .flat_map(|p| {
                let alpha = u16::from(p[3]);
                [p[0], p[1], p[2]].map(|channel| {
                    ((u16::from(channel) * alpha + 255 * (255 - alpha) + 127) / 255) as u8
                })
            })
            .collect();
        Ok(Self {
            width_px,
            height_px,
            rgb,
        })
    }

    fn check_size(width: u32, height: u32, len: usize, channels: u64) -> Result<(), Error> {
        let size = (u64::from(width) * u64::from(height)).checked_mul(channels);
        if width == 0 || height == 0 || size != u64::try_from(len).ok() {
            return Err(Error::InvalidImage);
        }
        Ok(())
    }

    pub fn dimensions_px(&self) -> (u32, u32) {
        (self.width_px, self.height_px)
    }

    pub fn rgb8(&self) -> &[u8] {
        &self.rgb
    }
}
