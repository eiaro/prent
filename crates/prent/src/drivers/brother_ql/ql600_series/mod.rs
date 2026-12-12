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
        common::pad_small_round(&mut stocks);
        stocks.extend([Stock::label_29x42(6), Stock::label_60x86(24, 87)]);
        stocks
    }

    fn initialize(&self, profile: &Profile, out: &mut Vec<u8>) {
        common::initialize(out, if profile.id == "QL-600" { 400 } else { 200 });
        common::command(out, b'a', 1);
    }

    fn header(&self, profile: &Profile, page: &Page, out: &mut Vec<u8>) {
        page.monochrome_header(profile, out);
    }

    fn status_layout(&self, _: &Profile) -> Layout {
        Layout::Ql600
    }
}
