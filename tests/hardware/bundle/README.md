# Prent hardware verification bundle (Brother QL, issues #25 and #48)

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

## Smoke test (the normal acceptance procedure)

Name the printer and run one command. It asks nothing: running it is the authorisation to print.

```sh
export PRENT_HW_MODEL=QL-700 PRENT_HW_CONNECTION=usb://0x04f9:0x2042 PRENT_HW_MEDIA=62
sh run.sh smoke
```

It queries the printer, prints **one job of 4 labels with interval cutting** (2 pieces) on the
loaded roll, evaluates the transmission, the status packets and the completion evidence, and
ends with `SMOKE PASS` (exit status 0) or `SMOKE FAIL` with the reasons (exit status 1). PASS
requires a fully transmitted job with the expected API outcome and complete
completion evidence without errors. The current harness expects `printed` for
QL-700 over bidirectional USB and `sent` for models without qualified completion.
Any other result, including a printer that is
not reachable or not ready, or a `tcp://` connection (no status channel), is FAIL. If the
printer is not idle before the job, nothing is printed.

The complete diagnostic log is saved in `results/smoke-<UTC time>/`: `smoke.log` (everything
shown on screen), `br-hw-log.jsonl`, `br-hw-report.md`, `check-*.json`, `previews/` and
`BUILD_INFO.json`.

Everything below is a specialised diagnostic, interactive, and never part of the smoke test.

## Targeted retest (issue #48)

Name the printer, check the machine, then run the retest. It takes one terminal session:

```sh
export PRENT_HW_MODEL=QL-700 PRENT_HW_CONNECTION=usb://0x04f9:0x2042 PRENT_HW_MEDIA=62
export PRENT_HW_DIE_CUT_MEDIA=29x90                # optional: the die-cut batch is skipped without it
export PRENT_HW_ROLL=DK-22205 PRENT_HW_DIE_CUT_ROLL=DK-11201 PRENT_HW_TESTER=...  # record only
sh run.sh check                                    # Python, libusb, USB printers, permission
sh run.sh retest                                   # the retest, then results/br-hw-report.md
```

What to expect:

1. **Three batches**, one roll each: `RT-STATUS` and `RT-PRINT` with the continuous roll,
   then `RT-DIECUT` with the die-cut roll. Each batch first lists every print it makes and
   what you will be asked to do. Type the batch name (for example `RT-PRINT`) to run it;
   anything else skips it. Nothing prints before that, and nothing asks again inside the batch.
2. **At the printer.** When a step needs you (open or close the cover, remove or reload the
   roll, power-cycle), it says so and waits for Enter. Take your time; nothing is timed.
3. **Interruption test.** Read the instruction, press Enter, walk to the printer: the job is
   sent after a countdown (`PRENT_HW_COUNTDOWN`, default 20 s). It is 8 labels of about 100 mm
   (`PRENT_HW_FAULT_PAGES`). Open the cover as soon as the second label starts coming out, and
   leave it open until asked. If the printer does not report the open cover, the test is
   *inconclusive*, not failed: you were not too slow for Prent, the fault simply did not happen.
4. **Looking at labels.** After each print, compare the labels with the preview in
   `results/previews/` (or with the description: a frame closed on all four sides, a solid
   square top-left, readable text), first-out edge at the top. Answer `y`, `n` or `?`. You never
   measure anything in the retest.
5. **Recovery.** After an error the suite checks that the printer is idle again; if not, it
   asks you to open and close the cover, then to switch the printer off and on.

About 1.3 m of the continuous roll is used, most of it by the interruption test, plus two
die-cut labels. Every protocol detail is recorded automatically. The report starts with a
summary: driver failures, test harness failures and inconclusive runs, each with its reasons.

## Other commands

```sh
sh run.sh smoke                # the automated smoke test (above)
sh run.sh list                 # every test
sh run.sh test br_hw03_idle    # one test (its batch is approved first)
sh run.sh report               # results/br-hw-report.md
```

`check` lists every Brother device with its `usb://` identifier (with the serial number when
readable; add `/SERIAL` to `PRENT_HW_CONNECTION` if two identical printers are attached) and
exits with status 1 if a check failed. Optional settings, all copied into the record:
`PRENT_HW_ROLL`, `PRENT_HW_DIE_CUT_ROLL`, `PRENT_HW_PRINTER_SERIAL`, `PRENT_HW_FIRMWARE`,
`PRENT_HW_TESTER`. `PRENT_HW_DIAGNOSTICS=1` enables the measurement diagnostics, which the
retest does not need.

Nothing is retried. Every print attempt records its result, also when it fails. Only if the
process is killed during a print does the next batch show a warning: inspect the printer first.

## Results

`results/` can be copied back to the development machine as is (for example
`tar czf results.tar.gz results`):

- `br-hw-log.jsonl`: one JSON object per event: run start (printer, media, platform, Python,
  PyUSB and Pillow versions, Prent version, commit, wheel SHA-256), batch approvals, every
  transport operation (writes with accepted bytes, reads and polls) with timestamps, every
  status packet in hex with its decoding and whether it arrived during or after transmission,
  print intents and results, timings, checks, operator observations and each run's verdict;
- `previews/`: the prepared label images (synthetic test patterns);
- `check-*.json`: the results of `check`, with the USB devices found;
- `BUILD_INFO.json`: a copy of the bundle's build information;
- `br-hw-report.md`: the report, after `report`.

On the development machine the report can be regenerated from the copied folder with
`uv run python tests/hardware/br_hw_report.py --results <folder>`.

Prent is MIT-licensed (`LICENSE`).

For repository commands and recorded physical evidence, see
[Testing](https://github.com/eiaro/prent/blob/main/docs/developer/testing.md) and
[Hardware verification](https://github.com/eiaro/prent/blob/main/docs/reference/hardware-verification.md).
