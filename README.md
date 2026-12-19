# Prent

Prent is a synchronous Rust and Python SDK for thermal label printers. It
supports 18 documented Brother QL models through the `brother_ql_raster`
driver and the original DYMO Rhino 6000 through the experimental
`dymo_rhino_raster` driver. It prepares jobs offline. Available transports
depend on the driver.

## Install

The examples apply to Prent 0.2.1 built from this checkout.

Build with Rust 1.95 or later and CPython 3.11 or later:

```sh
python -m pip install ".[image]"
```

Install a built wheel with `python -m pip install "<wheel path>[image]"`.
The `image` extra provides Pillow for file paths, encoded bytes, and Pillow
images. Catalogs, discovery, and status can be used without Pillow. Wheels
target the CPython 3.11 stable ABI for standard CPython builds.

## Discover and choose media

```python
import prent

print([profile.id for profile in prent.models()])
print(prent.model("QL-700").capabilities.resolutions)
print([stock.identifier for stock in prent.media("QL-700")])
print(prent.media("QL-700", "62").dimensions.width_um)

devices = prent.discover(transport="usb")
for device in devices:
    if device.model == "QL-700" and device.connection:
        printer = prent.Printer.from_discovered(device, media="62")
        break

network_devices = prent.discover(
    transport="tcp", network="10.0.1.0/24", timeout=3.0
)
```

Discovery uses local mDNS by default. An explicit IPv4 CIDR enables bounded
TCP probing. An open port alone leaves the model unidentified. IPP and LPD
advertisements carry identification evidence. Printing uses a confirmed raw
TCP endpoint. Pass `snmp_community=` to opt in to read-only SNMPv2c.
`discover_report(DiscoveryOptions(...))` also exposes warnings.

## Print, prepare, and inspect

```python
from pathlib import Path
import prent

printer = prent.Printer(
    model="QL-700",
    media="62",
    connection="usb://0x04f9:0x2042",
)
result = printer.print("label.png")

copies = prent.PrintOptions(copies=3, cut=prent.CutMode.EACH_LABEL)
result = printer.print("label.png", copies)

job = printer.prepare_pages(["first.png", "second.png"])
Path("PRENT.bin").write_bytes(job.payload)
result = printer.print(job)
```

Omit `connection` for an offline-only printer. `prepare()` and
`prepare_pages()` never open a connection. Images retain their source
dimensions and orientation. Rust composites alpha onto white and encodes the
selected media and print options. Use `PrintOptions` to select cutting,
compression, resolution, feed margins, color, and other model-supported
settings. Unspecified options use the Rust driver's defaults.

## Status and failures

```python
try:
    status = printer.status()
    print(status.state, [condition.kind for condition in status.conditions])
    result = printer.print("label.png")
    if result.outcome in (prent.PrintOutcome.UNKNOWN, prent.PrintOutcome.FAILED):
        print(result.detail)
except prent.PrentError as error:
    print(error)
```

`Sent` records transport acceptance. On TCP it means all bytes were accepted
by the local socket stack. Delivery and physical printing are unconfirmed.
`Printed` requires Brother completion evidence on bidirectional USB.
All 18 models implement the manual-based completion sequence. Physical evidence
covers selected QL-700 configurations. `Failed` records a known failure.
`Unknown` means the outcome is ambiguous.
Inspect the printer or job before deciding whether to submit again. Prent
does not automatically replay jobs.

### Timeouts

The ordinary I/O timeout is 5 seconds and can be set with `Printer(timeout=...)`.
`connect_timeout` can override the connection timeout. Each write is bounded by
the I/O timeout and accepted bytes refresh the 30-second progress budget.
Monitored Brother pages tolerate individual read timeouts. A valid printing
phase, cooling start or finish, or page completion refreshes the page budget
once per milestone. After the final completion and return to receiving, the
driver listens for late errors for up to 200 milliseconds.

## Experimental DYMO Rhino 6000

Use a working 9 mm cassette and cut manually. The original model uses
bidirectional USB `0922:0016`. The 6000+, other widths and heat-shrink
media are outside this profile. Check the cassette and cover yourself.

```python
import prent

printer = prent.Printer(
    model="Rhino 6000", media="9", connection="usb://0x0922:0x0016", timeout=10
)
job = printer.prepare("label.png")  # offline
```

Supply one finished monochrome design at nominal 180 dpi. Image width
is the feed length in dots, with the left column first. Image height
is 1–50 dots across the tape. Row zero maps to head dot 44 and row y
to dot 44 + y on the nominal 128-dot head. Shorter images keep the same
origin. Prent applies no scaling, centering or rotation. The only selectable
option is luminance threshold (default 128). Profile 00 is fixed.

The 20 leading and 130 trailing blank columns and dots 44–93 reproduce
one 480 × 50 Windows GDI reference. These are provisional settings.
Physical margins, usable limits and repeatability remain uncalibrated.
An independent prototype printed on 9 mm tape with some line gaps.
Prent's verification is offline and uses mocked USB. Linux, Windows and
macOS have native USB transports subject to the requirements below.
Live Rhino operation on each platform remains unqualified.

Use `printer.status()` for diagnostics and `printer.print(job)` for submission.
The five stages are preamble, ESC A exchange, profile and image, ESC A
exchange, and trailer. USB readiness is checked before the preamble,
image and trailer and once after the trailer. Image transfers split only
between columns without extra polls. The 130-column trailer stays in one
136-byte transfer. Port 0x30 means
`media_not_ready` and can indicate an open cover or missing cassette.
`Ready` means the observed status bytes permit transmission. It cannot
confirm loaded tape width, mechanical health or physical completion.
Success yields `Sent`. A short write, timeout or unexpected status after
transmission starts yields `Unknown`. Inspect the printer before proceeding.
Never send the flattened payload directly.

Each raster transfer carries at most 160 columns (including blank feed)
and 1,024 bytes. The byte budget allows two typical 506-byte prototype
buffers and stays below the native 64 KiB ceiling. In two prototype runs,
86 columns took 526–572 ms to write and the next poll took 737–818 ms.
Allowing both upper values per 86 columns suggests about 2.6 seconds
for 160 columns, leaving headroom under the default 5-second timeout.
The driver assumes the printer retains the ESC B offset and ESC D length
across USB bulk transfers. This assumption, the mechanical pacing estimate
and the transfer limits remain unverified on hardware. Shorter timeouts can still fail.
No total label length limit is imposed by this policy.

## Transport requirements

- **USB** uses a unique VID/PID or an explicit serial such as
  `usb://0x04f9:0x2042/000A6G808554`. Linux needs access to the USB device
  node. Opt in to release a busy kernel interface with
  `detach_usb_kernel_driver=True`. Windows needs WinUSB on the selected
  interface. Replacing an OEM USB driver with WinUSB can make Brother
  software or the existing print queue stop working with that interface.
  macOS needs the interface to be available to IOKit.
- **Raw TCP** uses a printer or print server that accepts raw raster bytes,
  for example `tcp://192.168.1.100:9100` or `tcp://printer.local:9100`.
  `status()` requires a device that responds to Brother status requests.
- **Device file** uses a Linux character device such as
  `file:///dev/usb/lp0` with appropriate permissions. Windows Print Spooler
  support is outside the MVP.

For most Brother QL die-cut jobs, the OEM-compatible `0x84` flag checks
width only. It disables both media-type and length checking. On raw TCP or
unmonitored Linux usblp connections, check the loaded stock before sending.
A same-width roll of the wrong type or length may be accepted.

## Migration from v0.1.0

The top-level `Printer`, model and media queries, `prepare()`, `print(job)`,
`print_image()`, and `status()` remain the main entry points. Use
`list_media(driver, model)` or `media(model)` for a model-specific media
catalog. The Rust-backed package replaces the Python driver and transport
submodules, entry-point plugins, and Python registry and mock-injection
interfaces. Print options use integer luminance thresholds, native enum
values, and explicit units. Set options explicitly if your application
relied on the old default cutter or compression behavior. Details now come
from native status records and typed errors.

## Verification

The OEM comparison covers 562 Brother references. It reports 18 QL-650TD
poster layouts separately because the driver treats their strips as one
logical page. Twelve OEM-only media combinations are checked separately
because the Rust driver does not generate jobs for them. QL-500 and QL-560
have manual-based coverage. USB, discovery, and transport contracts are
exercised in automated tests. See the historical
[hardware evidence](docs/reference/hardware-verification.md) for physical
checks and the [Rust guide](crates/prent/README.md) for local conformance and
native API details.
