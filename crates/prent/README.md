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

Use `prepare_pages` to encode separate images in page order. Copies repeat the
page sequence. RGB8 input is in logical page order and RGBA8 is composited onto
white. Width or height beyond the printable area is rejected. Smaller images
begin at the logical origin and blank dots fill the remainder of each fixed
label or the model's minimum continuous length. Query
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

The [protocol references](../../docs/reference/protocol-references.md) document
the four manuals. The [geometry findings](../../docs/archive/brother-ql/model-and-media-investigation.md#94-raster-geometry-from-the-driver-output)
explain OEM-derived geometry for 54 × 29, 29 × 42, 60 × 86, and wide 102 mm stock.
DK-22251 uses 62 mm raster geometry with black in the high-energy plane and red
in the low-energy plane. Two-color status identification is undocumented.
[Brother DK-22251](https://www.brother.in/en/supplies/supplies-detail/dk-22251)
[CAPS Universe colour-plane observations](https://caps-printing.org/documentation/caps_brother_ql_user_manual.html)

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

Register the relevant drivers before discovery:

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

Without a range, network discovery browses local mDNS services. An explicit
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

The corpus covers 16 models. QL-500 and QL-560 retain manual-based coverage.
Twelve OEM queue profiles use stock combinations outside the documented Prent
catalog. For these profiles the runner verifies the OEM raster against the
source pixels and checks that the public API rejects the stock. The results
identify these as OEM differences with no corresponding Rust payload and count
them separately. The raster subtotal distinguishes jobs that match bit for bit
after accounting for layout and copy differences from jobs where the OEM clips
verified printable marks.

For other OEM differences, the report records the specific command or layout
effect. In particular, 0-dot OEM feed with leading blank raster rows on legacy
continuous jobs does not give the same commanded leading or trailing placement
as Prent's 35-dot margins. Extra leading rows on 12 mm round and 29 ? 42 mm
labels also shift the marks despite equal feed commands. Poster input is split
into explicit pages, preserving marks at the boundary even where OEM output
clips them. The OEM status-notification and die-cut media-check flags differ
from Prent's settings. OEM copy suppression and conflicting auto-cut settings
are also reported. Capture comparisons do not establish physical printer
behavior for undocumented settings.
