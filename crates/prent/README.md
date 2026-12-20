# Prent Rust core

Prent provides synchronous printing and offline job preparation. Register
`BrotherQlRasterDriver` with `DriverRegistry` and pass the registry to
`Printer::builder()`. Specify the driver when multiple drivers support the same
model ID. Query compatible catalog media through the registry.

```rust
use std::sync::Arc;
use prent::{drivers::brother_ql::BrotherQlRasterDriver, DriverRegistry, Image, PrintOptions, Printer};

let mut registry = DriverRegistry::new();
registry.register(Arc::new(BrotherQlRasterDriver))?;
let printer = Printer::builder()
    .registry(Arc::new(registry))
    .model("QL-700")
    .media("62")
    .build()?;
let image = Image::from_rgb8(1, 1, vec![0, 0, 0])?;
let job = printer.prepare(&image, &PrintOptions::default())?;
std::fs::write("PRENT.bin", job.payload())?;
# Ok::<(), Box<dyn std::error::Error>>(())
```

For the experimental original DYMO Rhino 6000, register
`prent::drivers::dymo_rhino::DymoRhinoRasterDriver` and select
`.model("Rhino 6000").media("9")`. Supply one image at nominal 180 dpi,
with x along feed and y from head dot 36 through at most 85. The fixed
20/130 blank columns reproduce one reference. The tested 9 mm cassette
clipped the lower border at 44–93 and preserved the frame at 44–83.
Physical testing of a 120 × 50 frame supports the corrected 36–85 placement.
Use bidirectional USB `usb://0x0922:0x0016` and manual cutting.
Submission requires `Transport::usb_port_status` and returns at most
`Sent` on success.

For Brother QL, use `prepare_pages` to encode separate images in page order. Copies repeat the
page sequence. RGB8 input is in logical page order and RGBA8 is composited onto
white. Width or height beyond the printable area is rejected. Each image
starts immediately after any fixed leading rows. Blank rows needed to
reach the minimum raster length follow the image. Query
`BrotherQlRasterDriver::media_geometry` for raster dimensions and offsets. A
second printer configuration can submit the job with the same registered driver
instance, model and resolved media.

Supply a connection URI for `submit`, `print_image`, or `status`. The builder
uses the native transport factory by default and accepts an injected factory.
Preparing jobs opens no connections. On bidirectional USB, the Brother driver
checks model, readiness, and stock before writing and waits for status between
pages. After final completion and return to receiving, the driver listens for
late faults for up to 200 ms. All Brother models use the manual-based USB
completion sequence. Physical completion evidence covers selected QL-700
configurations. Successful unmonitored submissions report `Sent`. A failure after print
transmission starts can return `Unknown` with the underlying error. Prent never
replays an ambiguous job.

The Brother catalog covers the four manuals and 18 models in
[AGENTS.md](../../AGENTS.md). It includes continuous, rectangular and round
stock, plus DK-22251 on QL-800-series models. X2–X4 are OEM page layouts.
To reproduce one, split the source into images in the desired page order.
Some models support PackBits and 300 × 600 dpi along the feed. Lengths in dots
at 600 dpi are derived from the documented 300 dpi geometry. The QL-1100 family
uses the 300 × 300 dpi specification. QL-650TD compression is serial-only and
outside the USB/TCP/device-file scope. The QL-1100 status table's 90 mm entry
provides no printable geometry. QL-570 compression is disabled because the V6
manual's supported-value list excludes it. QL-600 raster width follows the
manual's pin and compression tables (90 bytes).

The [four manuals](../../docs/reference/protocol-references.md) give the
initial limits. The following corrections use the original queue captures
and separate boundary jobs in prent-lab. Values are dots at 300 dpi.
Pin zero is the first wire bit. Logical x increases toward lower pins.

| Stock | Manual | Observed and implemented layout |
| --- | --- | --- |
| `102` | 1164 wide, offset 56 | All five wide queues preserve 1164 columns at pin 56 and 1146 at pin 74. Both start at logical origin 1219. |
| `54x29` | 602 x 271, offset 59 | All three QL-800 queues place 602 columns at pin 64 and 596 at 70. Prent keeps origin 665 for both. |
| `23x23` | 236 x 202, offset 84 on V6 wide, 85 on QL-1100 | All five wide queues use pin 84. Keep that alignment. |
| `29x42` | 306 x 425 | Prent accepts up to 426 rows and sends 427. One fixed blank row precedes the image. A 425-row input also has one trailing blank. |
| `60x86` | 672 x 954 | The nine captured layouts clipped ten marked rows at full height. Prent starts at row zero and pads inputs shorter than 944 rows at the end. Physical printing beyond 944 rows remains unverified. |
| `d12` | 94 x 94 | QL-550, QL-700 and the QL-600/800 families send 35 fixed leading blanks within a 129-row raster and zero feed. Other captured models send 94 rows without leading blanks. QL-500/560 retain V6's 35-dot feed. |

The lab's PostScript generator anchored short images to the bottom of the
test page. For example, it placed a 900-row image 44 rows into the
944-row `60x86` area. Those 44 rows came from the test page, not a printer
protocol offset. Prent places the 44 blank rows after the image. At 600 dpi
along the feed, fixed offsets and raster lengths double. Source pixels are
never scaled. The public boundary tests cover every catalog entry.
The corpus does not establish 600 dpi output, two-color encoding or maximum
continuous lengths. No physical placement is inferred from a capture.

The QL-1100 manual's margin totals for `62`, `62x29` and `62x100` conflict
with the 1296-pin head. Prent keeps the OEM and V6 layout of 56 unused
pins, 696 printable pins and 544 unused pins in wire order. The QL-800
manual lists 62 × 60 and 62 × 75 mm page sizes without corresponding pin
or status entries. These remain outside the catalog, as does the QL-1100
status-only 90 mm roll.

On `60x86`, Prent sends 945 to 954 rows as supplied. Print
information specifies 60 × 86 mm with zero feed. Status reports 60 × 87 mm
on the QL-600 and QL-1100 families and 60 × 86 mm on the QL-800 family.

DK-22251 uses 62 mm raster geometry with black in the high-energy plane and red
in the low-energy plane. Two-color status identification is undocumented.
[Brother DK-22251](https://www.brother.in/en/supplies/supplies-detail/dk-22251)
[CAPS Universe colour-plane observations](https://caps-printing.org/documentation/caps_brother_ql_user_manual.html)

## Cargo features

All three features are enabled by default. The Python binding enables `mdns`
and `snmp` explicitly.

| Feature | Enables | Dependencies |
| --- | --- | --- |
| `native-discovery` | Platform USB enumeration and explicit IPv4 TCP probes | None added |
| `mdns` | Local mDNS/DNS-SD browsing, on by default when compiled in | `native-discovery`, `mdns-sd` |
| `snmp` | Read-only SNMP identification, off until configured | `native-discovery`, `snmp2` |

Applications that discover printers themselves, or connect to a known
address, can disable all three:

```toml
[dependencies]
prent = { git = "https://github.com/eiaro/prent.git", default-features = false }
```

With all features disabled, `NativeDiscovery`, `DiscoveryReport` and
`SnmpOptions` are omitted. Generic `discover`, providers and evidence remain
available, as do all drivers, media, offline preparation, status, submission
and native or custom printing transports.

Cargo unifies features across the dependency graph, so any other dependency
that enables a feature enables it for every user of `prent` in that build.
This can change runtime behavior, not only the available API: if `mdns` is
enabled elsewhere, `NativeDiscovery::default()` browses mDNS and sends
multicast queries on the local network. Set `NativeDiscovery::mdns`
explicitly when discovery behavior must be deterministic. An explicit `true`
returns `Error::InvalidConfiguration` rather than silently skipping browsing
when `mdns` is not compiled in.

Add `features = ["native-discovery"]` to the dependency for USB and TCP
discovery alone. Supply an IPv4 scope to probe TCP endpoints. Without
`mdns`, `NativeDiscovery::default().mdns` is false. Network discovery returns
`Error::InvalidConfiguration` if you enable browsing or supply SNMP settings
without the corresponding feature.

## Native connections and discovery

- TCP supports hostnames, IPv4, and bracketed IPv6 (for example
  `tcp://printer.local:9100`). Raw Brother print jobs return `Sent` after a successful
  submission to the local socket stack. Explicit `status()` works when the
  endpoint answers Brother status requests. Use `connect_timeout` for opening
  and `timeout` for individual I/O calls (default 5 seconds). The job uses a
  separate rolling 30-second progress deadline. Direct `Transport` calls accept per-read and per-write
  timeouts. A system hostname lookup can finish in the background after the
  caller's deadline.
- USB uses nusb on Linux, Windows, and macOS. Use `usb://0x04f9:0x2042` for a
  unique device or append its serial. Discovery supplies a session-local bus
  address when a serial is absent or ambiguous. Rediscover after unplugging
  a printer addressed this way. The backend selects and claims a raw printer
  interface and prefers bulk IN plus bulk OUT. For a vendor-specific
  interface, specify its number with `NativeTransportFactory::usb_interface`.
  Linux needs access to the USB device node, typically via a udev rule or
  group permissions. An occupied interface remains attached by default.
  Opt in with `detach_usb_kernel_driver` on Linux to detach the selected
  interface during communication. nusb attempts to reattach it on release.
  Windows requires a WinUSB driver binding for the selected interface.
  On macOS, the interface must be available to IOKit and may be held by the OS
  or printing software. Enumeration never claims interfaces or detaches drivers.
- Linux `file:///dev/usb/lp0` uses nonblocking device I/O and polling. The
  process needs permission to open the character device. Reads are enabled
  only for a confirmed bidirectional usblp interface. The kernel's writable
  indication does not verify physical printing. This transport is Linux-only.

With `native-discovery`, register the relevant drivers before discovery:

```rust
use std::sync::Arc;
use prent::{
    discovery::DiscoveryTransport, drivers::brother_ql::BrotherQlRasterDriver,
    DiscoveryOptions, DriverRegistry, NativeDiscovery,
};

let mut registry = DriverRegistry::new();
registry.register(Arc::new(BrotherQlRasterDriver))?;
let registry = Arc::new(registry);
let options = DiscoveryOptions {
    transport: Some(DiscoveryTransport::Tcp),
    network: Some("192.168.1.0/24".parse()?),
    ..DiscoveryOptions::default()
};
let report = NativeDiscovery::default().discover(&registry, &options, None)?;
for candidate in &report.printers {
    if let Some(builder) = candidate.printer_builder(registry.clone()) {
        let _printer = builder.media("62").build()?;
    }
}
# Ok::<(), prent::Error>(())
```

With defaults and no range, network discovery browses local mDNS services. An explicit
IPv4 CIDR enables TCP probing, with configurable ports, worker count, and
per-probe timeouts under the discovery deadline. Each scan is limited to 4,096
address/port pairs. IPP/IPPS and LPD service records carry evidence only.
`_pdl-datastream._tcp` advertises a raw endpoint directly. An open port alone
leaves the model unidentified. Opt in to read-only SNMPv2c with `SnmpOptions`
to gather system and Printer-MIB identity data. SNMPv2c sends its community in
cleartext. A failed query leaves the other evidence available. Discovered
printers expose usable endpoints separately from advertised services. The
optional driver filter retains only results identified by that driver.
`discover` also continues to accept injected discovery providers.

## Local OEM conformance

With Python 3.11+, the existing optional Pillow dependency (10.4+), Cargo on
PATH, and the private capture corpus in `tests/fixtures/brother_ql`, run:

```sh
python tests/oem_conformance.py
python tests/oem_conformance.py --model QL-600
python tests/oem_conformance.py --reference QL-600/62/three-pages
```

Use `--media` and `--profile` for additional filters. The runner checks the
capture digests, prepares jobs through `Printer::prepare_pages`, and checks
byte equality before decoding. It writes one classification and its reasons
per reference to `target/oem-conformance.json` (override with `--results`) and
exits nonzero if any reference fails. Ordinary Cargo tests require no captures
or printers. The private manifest, inputs, companion files and payloads are
excluded from Git and source distributions.

The 38 supplemental lab captures are stored separately under the ignored
`tests/fixtures/brother_ql/supplemental/0.2.1/` directory. Its private
manifest indexes the original inputs, settings and output by relative path
and SHA-256. They are excluded from the standard comparison counts.

The 562 references cover 16 models. QL-500 and QL-560 have manual-based
coverage. The report compares entire streams first, then accounts for each
header, decoded row, feed, cut command and page boundary. It reports
`EXACT`, `EQUIVALENT`, `INTENTIONAL`, `UNRESOLVED`, `NON_COMPARABLE` or `NO_JOB`. Unresolved
comparisons cause a nonzero exit. Image content and commanded placement
are separate diagnostics. For the 12 unsupported profiles, the runner
checks the OEM source pixels and verifies rejection by Prent.

### Command differences

- The V6 queues differ from the generic initialization flow in invalidate
  length and mode order. Prent follows the observed per-model sequences.
  QL-600 emits 400 invalidate bytes and ends at the print command, as
  captured, without the manual's trailing mode reset. QL-700 and the
  QL-600/800 monochrome queues share a repeated cut command, ESC i J
  with value 1 and an explicit compression selector even when off.
  The purpose of ESC i J is undocumented. Two-color jobs retain the manual
  sequence.
- The manuals define type, width and length validity bits. All captured
  queues select width only for die-cuts except `d12`. Prent follows this
  because nominal lengths can differ from sensor values. Monitored
  preflight checks actual stock separately. The OEM-compatible `0x84`
  flag disables both media-type and length checking. On raw TCP and
  unmonitored Linux usblp connections, a same-width roll of the wrong
  type or length may therefore print without a media mismatch error.
- QL-800 queues disable automatic notifications and QL-1100 queues omit
  the command. Their manuals say the setting persists until power-off.
  Prent enables notifications explicitly to observe completion even after
  another host disabled them.
- QL-550/570/580N/650TD roll captures have zero feed and a fixed
  1109-row raster with bottom-aligned PostScript input. A QL-550 probe lost 91 of
  1200 rows. A 10 mm margin probe on each model lost 82 of 800 rows.
  Prent uses the requested length and manual feed instead of clipping or
  adding a fixed-length blank region. This changes placement.
- For no-cut jobs, four queues re-enable auto-cut with interval zero.
  The manuals allow intervals 1 through 255. Prent keeps auto-cut off
  and omits the invalid interval. It also emits all requested copies
  when the queue suppresses them.
- X2 through X4 jobs are compared as explicit roll-width pages, recorded
  as `EXPLICIT_STRIPS`. The OEM 12X4 path loses three marked columns
  and the QL-800 50X2 path rotates and clips a row. Prent preserves
  orientation and overflow. These differences affect the output.
- Independent pages repeat their controls in the lab. Poster continuations
  sometimes omit the interval and expansion. Only with explicit auto-cut
  on each strip, interval one, cut at end, monochrome and 300 dpi do both
  retained and default values agree (V6 PDF p.21, QL-600 pp.37-38,
  QL-800 pp.38-39).
- Other equivalent encodings are restricted to a digest-checked optional
  job identifier and losslessly decoded PackBits with unchanged settings.

### QL-650TD poster and independent page boundaries

All 18 X2–X4 captures request one source page, one copy and automatic
cutting. Across six roll widths the OEM sends ESC i K (cut at end) on
all 54 strips and ESC i M (auto-cut on) only on the first strip of each
job. The 36 continuation strips omit ESC i M.

The independent 62X1 capture requests two source pages. Its queue settings
match the 62X2 poster except for PageSize. Both jobs use first/subsequent
page flags 0/1 and terminators 0C/1A. Their first headers match exactly.
The only second-header difference is the extra ESC i M after ESC i K in
the independent job. Prent repeats both commands for each explicit page,
matching that operation. The legacy roll feed difference described above
still applies.

The runner reports these posters as `NON_COMPARABLE`. It checks the strip
rasters, headers and boundaries for regressions, but excludes the 18 jobs
from equivalence and placement totals. The captures establish command
scope. They do not establish how many physical cuts occur.
