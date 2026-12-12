use super::common::{
    self, status::Layout, Cutter, Family, Page, Profile, Stock, NARROW, WIDE, WIDE_EXTRA,
};

pub(super) struct V6;

const BASE: Profile = Profile {
    id: "QL-500",
    pid: 0x2015,
    status_code: *b"0O",
    head_bytes: 90,
    min_rows: 295,
    max_rows: 11811,
    cutter: Cutter::Manual,
    compression: false,
    high_resolution: false,
    two_color: false,
    network: false,
};
const PROFILES: &[Profile] = &[
    BASE,
    Profile {
        id: "QL-550",
        pid: 0x2016,
        cutter: Cutter::Automatic,
        ..BASE
    },
    Profile {
        id: "QL-560",
        pid: 0x2027,
        status_code: *b"41",
        cutter: Cutter::Interval,
        ..BASE
    },
    Profile {
        id: "QL-570",
        pid: 0x2028,
        status_code: *b"42",
        cutter: Cutter::Interval,
        min_rows: 150,
        high_resolution: true,
        ..BASE
    },
    Profile {
        id: "QL-580N",
        pid: 0x2029,
        status_code: *b"43",
        cutter: Cutter::Interval,
        min_rows: 150,
        high_resolution: true,
        compression: true,
        network: true,
        ..BASE
    },
    Profile {
        id: "QL-650TD",
        pid: 0x201b,
        status_code: *b"0Q",
        cutter: Cutter::End,
        ..BASE
    },
    Profile {
        id: "QL-700",
        pid: 0x2042,
        status_code: *b"45",
        cutter: Cutter::Interval,
        min_rows: 150,
        high_resolution: true,
        ..BASE
    },
    Profile {
        id: "QL-1050",
        pid: 0x2020,
        status_code: *b"0P",
        cutter: Cutter::Interval,
        head_bytes: 162,
        max_rows: 35433,
        compression: true,
        ..BASE
    },
    Profile {
        id: "QL-1060N",
        pid: 0x202a,
        status_code: *b"44",
        cutter: Cutter::Interval,
        head_bytes: 162,
        max_rows: 35433,
        compression: true,
        network: true,
        ..BASE
    },
];

impl Family for V6 {
    fn reference(&self) -> &'static str {
        "BRO-QL-V6"
    }
    fn profiles(&self) -> &'static [Profile] {
        PROFILES
    }

    fn stocks(&self, profile: &Profile) -> Vec<Stock> {
        if profile.head_bytes == 90 {
            let mut stocks = NARROW;
            if matches!(profile.id, "QL-550" | "QL-700") {
                common::pad_small_round(&mut stocks);
            }
            return stocks.to_vec();
        }
        let mut stocks = WIDE.to_vec();
        let mut wide = WIDE_EXTRA;
        // The 102 × 152 mm stock is identified as 153 mm in the V6 media table.
        wide[2].status_length = 153;
        stocks.extend(wide);
        stocks
    }

    fn initialize(&self, profile: &Profile, out: &mut Vec<u8>) {
        // These V6 queues enter raster mode before initialization.
        match profile.id {
            "QL-570" | "QL-580N" | "QL-650TD" => {
                out.resize(350, 0);
                common::command(out, b'a', 1);
                out.extend([0x1b, b'@']);
            }
            "QL-550" | "QL-1050" | "QL-1060N" => common::initialize(out, 350),
            _ => common::initialize(out, 200),
        }
    }

    fn header(&self, profile: &Profile, page: &Page, out: &mut Vec<u8>) {
        if profile.id == "QL-700" {
            if !page.later {
                common::command(out, b'a', 1);
            }
            page.monochrome_header(profile, out);
            return;
        }
        if profile.head_bytes == 162 {
            common::command(out, b'a', 1);
        }
        page.info(profile, out);
        if matches!(profile.id, "QL-570" | "QL-580N" | "QL-650TD") {
            page.expansion(out);
            if profile.cutter == Cutter::Interval {
                page.interval(out);
            }
            page.automatic_cut(out);
            page.feed(out);
            if profile.id != "QL-570" {
                page.compression(out);
            }
            return;
        }
        if profile.cutter != Cutter::Manual {
            page.automatic_cut(out);
        }
        if profile.cutter == Cutter::Interval {
            page.interval(out);
        }
        if matches!(profile.cutter, Cutter::End | Cutter::Interval) {
            page.expansion(out);
        }
        page.feed(out);
        if profile.compression || profile.id == "QL-550" {
            page.compression(out);
        }
    }

    fn status_layout(&self, profile: &Profile) -> Layout {
        Layout::V6 {
            in_use: matches!(profile.id, "QL-560" | "QL-650TD" | "QL-1050"),
            fan: profile.head_bytes == 162,
            cover: profile.id != "QL-500",
        }
    }
}
