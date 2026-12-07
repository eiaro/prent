# Prent hardware verification bundle (Brother QL, issue #25)

Prent's Brother QL hardware tests, packaged for a Linux machine with the printer attached,
such as a Raspberry Pi. No Git, uv or repository checkout is needed. Everything is installed
into `.venv` in this folder; system-wide Python packages are not touched. Results stay in
`results/`; nothing is sent anywhere.

`BUILD_INFO.json` names the Prent source commit, the Prent version and the SHA-256 of the
bundled Prent wheel. Every test record and every report includes them.

## Prerequisites

- Linux on aarch64 or x86-64 (Raspberry Pi OS 64-bit, Debian, Ubuntu). On 32-bit Raspberry Pi
  OS, Pillow may have to come from piwheels or be built from source.
- Python 3.11 or newer with `venv`: `sudo apt install python3-venv` if `setup.sh` asks for it.
- libusb 1.0, used by PyUSB: `sudo apt install libusb-1.0-0` (usually already installed).
- Internet access during `setup.sh` (it installs Pillow, PyUSB and pytest from PyPI).
- Read/write permission on the printer's USB device. `sh run.sh check` reports it. Either run
  the tests as root, or add a udev rule yourself, for example
  `/etc/udev/rules.d/60-brother-ql.rules`:
  `SUBSYSTEM=="usb", ATTRS{idVendor}=="04f9", MODE="0660", GROUP="plugdev"`, then
  `sudo udevadm control --reload && sudo udevadm trigger` and replug the printer. Nothing here
  changes permissions, udev rules or drivers.
- QL-700: **Editor Lite off** (its lamp dark). The printer then appears as
  `usb://0x04f9:0x2042`; with Editor Lite on it is a storage device (`0x2049`) and cannot print.

If the Linux `usblp` driver is bound to the printer, Prent's USB transport detaches it while a
job runs and reattaches it afterwards; nothing else about the system is changed. If CUPS (or
another print service) has a queue for this printer, pause that queue yourself while testing.
`check` reports a running CUPS but never stops or reconfigures it.

## Setup (once)

```sh
tar xzf prent-hw-<commit>.tar.gz && cd prent-hw-<commit>
sh setup.sh                    # or: sh setup.sh python3.12
```

## Running

```sh
export PRENT_HW_MODEL=QL-700 PRENT_HW_CONNECTION=usb://0x04f9:0x2042 PRENT_HW_MEDIA=62
export PRENT_HW_ROLL=DK-22205 PRENT_HW_TESTER=...     # optional, copied into the record
sh run.sh check                # Python, architecture, libusb, USB printers, permission, printer present
sh run.sh list                 # the tests
sh run.sh test br_hw03_idle    # one test; another example: sh run.sh test 'br_hw05_cut[each]'
sh run.sh report               # results/br-hw-report.md
```

`check` lists every Brother device with its `usb://` identifier (with the serial number when
readable; add `/SERIAL` to `PRENT_HW_CONNECTION` if two identical printers are attached) and
exits with status 1 if a check failed. Optional settings, all copied into the record:
`PRENT_HW_ROLL`, `PRENT_HW_PRINTER_SERIAL`, `PRENT_HW_FIRMWARE`, `PRENT_HW_TESTER`.

Tests are interactive and run one at a time. A test prints only after you type its identifier
(for example `BR-HW06-SINGLE`); anything else skips it. Nothing is retried. If a print's
outcome was not recorded (for example after a crash), the next print shows a warning: inspect
the printer first.

Suggested order for QL-700 over USB: `br_hw03_idle` (prints nothing), `br_hw03_power_on`,
`br_hw03_cover_open`, `br_hw03_no_media`, `br_hw03_wrong_media`, then `br_hw06_single_page`,
`br_hw06_copies`, `br_hw06_multi_page`, `br_hw06_error_last_page`, then the cutting, feed and
orientation tests. `docs/hardware-verification.md` in the repository lists every test with its
media consumption.

## Results

`results/` can be copied back to the development machine as is (for example
`tar czf results.tar.gz results`):

- `br-hw-log.jsonl`: one JSON object per event: run start (printer, media, platform, Python,
  PyUSB and Pillow versions, Prent version, commit, wheel SHA-256), every transport operation
  with timestamps, every status packet in hex with its decoding, print intents and results,
  timings, automated checks, operator observations and measurements;
- `previews/`: the prepared label images (synthetic test patterns);
- `check-*.json`: the results of `check`, with the USB devices found;
- `BUILD_INFO.json`: a copy of the bundle's build information;
- `br-hw-report.md`: the report, after `report`.

On the development machine the report can be regenerated from the copied folder with
`uv run python tests/hardware/br_hw_report.py --results <folder>`.

Prent is MIT-licensed (`LICENSE`).
