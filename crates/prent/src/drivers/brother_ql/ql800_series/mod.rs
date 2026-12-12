use super::common::{self, status::Layout, Cutter, Family, Page, Profile, Stock, NARROW};

pub(super) struct Ql800;

const BASE: Profile = Profile {
    id: "QL-800",
    pid: 0x209b,
    status_code: *b"48",
    head_bytes: 90,
    min_rows: 150,
    max_rows: 11811,
    cutter: Cutter::Interval,
    compression: false,
    high_resolution: true,
    two_color: true,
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
        id: "QL-810W",
        pid: 0x209c,
        status_code: *b"49",
        ..WIRELESS
    },
    Profile {
        id: "QL-820NWB",
        pid: 0x209d,
        status_code: *b"4A",
        ..WIRELESS
    },
];

impl Family for Ql800 {
    fn reference(&self) -> &'static str {
        "BRO-QL800-R101"
    }
    fn profiles(&self) -> &'static [Profile] {
        PROFILES
    }

    fn stocks(&self, _: &Profile) -> Vec<Stock> {
        let mut stocks = NARROW.to_vec();
        common::pad_small_round(&mut stocks);
        stocks.extend([
            Stock::label_29x42(6),
            // The 602-column lab job starts at pin 64, preserving pin
            // 70 for 596 columns. The manual's symmetric 59 shifts both.
            Stock::new("54x29", 54, 29, 602, 271, 64),
            Stock::label_60x86(24, 86),
            // DK-22251 is the 62 mm black/red roll; see the media reference.
            Stock {
                two_color: true,
                ..Stock::new("62red", 62, 0, 696, 0, 12)
            },
        ]);
        stocks
    }

    fn initialize(&self, _: &Profile, out: &mut Vec<u8>) {
        common::initialize(out, 400);
    }

    fn header(&self, profile: &Profile, page: &Page, out: &mut Vec<u8>) {
        if !page.later || page.two_color {
            common::command(out, b'a', 1);
            common::command(out, b'!', 0);
        }
        if !page.two_color {
            page.monochrome_header(profile, out);
            return;
        }
        page.info(profile, out);
        page.automatic_cut(out);
        page.interval(out);
        page.expansion(out);
        page.feed(out);
        if profile.compression {
            page.compression(out);
        }
    }

    fn status_layout(&self, _: &Profile) -> Layout {
        Layout::Ql800
    }
}
