use super::common::{self, status::Layout, Cutter, Family, Page, Profile, Stock, WIDE, WIDE_EXTRA};

pub(super) struct Ql1100;

const BASE: Profile = Profile {
    id: "QL-1100",
    pid: 0x20a7,
    status_code: *b"4C",
    head_bytes: 162,
    min_rows: 301,
    max_rows: 35434,
    cutter: Cutter::Interval,
    compression: true,
    high_resolution: false,
    two_color: false,
    network: false,
};
const PROFILES: &[Profile] = &[
    BASE,
    Profile {
        id: "QL-1110NWB",
        pid: 0x20a8,
        status_code: *b"4D",
        network: true,
        ..BASE
    },
    Profile {
        id: "QL-1115NWB",
        pid: 0x20ab,
        status_code: *b"4E",
        network: true,
        ..BASE
    },
];

impl Family for Ql1100 {
    fn reference(&self) -> &'static str {
        "BRO-QL1100-R100"
    }
    fn profiles(&self) -> &'static [Profile] {
        PROFILES
    }

    fn stocks(&self, profile: &Profile) -> Vec<Stock> {
        let mut stocks = WIDE.to_vec();
        stocks.extend(WIDE_EXTRA);
        stocks.extend([
            Stock::new("29x42", 29, 42, 306, 426, 50),
            Stock {
                status_length: 87,
                ..Stock::new("60x86", 60, 86, 672, 944, 68)
            },
        ]);
        if profile.id != "QL-1115NWB" {
            stocks.extend([
                Stock {
                    wire_width: 104,
                    ..Stock::new("103", 103, 0, 1200, 0, 38)
                },
                Stock {
                    wire_width: 104,
                    ..Stock::new("103x164", 103, 164, 1200, 1822, 38)
                },
            ]);
        }
        stocks
    }

    fn initialize(&self, _: &Profile, out: &mut Vec<u8>) {
        common::initialize(out, 350);
    }

    fn header(&self, _: &Profile, page: &Page, out: &mut Vec<u8>) {
        common::command(out, b'a', 1);
        common::command(out, b'!', 0);
        page.info(out);
        page.automatic_cut(out);
        page.interval(out);
        page.expansion(out);
        page.feed(out);
        page.compression(out);
    }

    fn status_layout(&self, _: &Profile) -> Layout {
        Layout::Ql1100
    }
}
