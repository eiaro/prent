use super::common::{self, status::Layout, Cutter, Family, Page, Profile, Stock, NARROW};

pub(super) struct Ql600;

const BASE: Profile = Profile {
    id: "QL-600",
    pid: 0x20c0,
    status_code: *b"4G",
    head_bytes: 90,
    min_rows: 150,
    max_rows: 11811,
    cutter: Cutter::Interval,
    compression: false,
    high_resolution: true,
    two_color: false,
    network: false,
};
const WIRELESS: Profile = Profile {
    compression: true,
    network: true,
    ..BASE
};
const PROFILES: &[Profile] = &[
    BASE,
    Profile {
        id: "QL-710W",
        pid: 0x2043,
        status_code: *b"46",
        ..WIRELESS
    },
    Profile {
        id: "QL-720NW",
        pid: 0x2044,
        status_code: *b"47",
        ..WIRELESS
    },
];

impl Family for Ql600 {
    fn reference(&self) -> &'static str {
        "BRO-QL600-R102"
    }
    fn profiles(&self) -> &'static [Profile] {
        PROFILES
    }

    fn stocks(&self, _: &Profile) -> Vec<Stock> {
        let mut stocks = NARROW.to_vec();
        stocks.extend([
            Stock::new("29x42", 29, 42, 306, 426, 6),
            Stock {
                status_length: 87,
                // The OEM raster uses 944 rows. Preserve the manual's 954-row input limit.
                min_rows: 944,
                ..Stock::new("60x86", 60, 86, 672, 954, 24)
            },
        ]);
        stocks
    }

    fn initialize(&self, _: &Profile, out: &mut Vec<u8>) {
        common::initialize(out, 200);
    }

    fn header(&self, profile: &Profile, page: &Page, out: &mut Vec<u8>) {
        common::command(out, b'a', 1);
        page.info(out);
        page.automatic_cut(out);
        page.interval(out);
        page.expansion(out);
        page.feed(out);
        if profile.compression {
            page.compression(out);
        }
    }

    fn finish(&self, profile: &Profile, out: &mut Vec<u8>) {
        if profile.id == "QL-600" {
            common::command(out, b'a', 0xff);
        }
    }

    fn status_layout(&self, _: &Profile) -> Layout {
        Layout::Ql600
    }
}
