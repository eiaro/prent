# Brother QL status packets captured from a QL-700 (issue #46)

`ql700_usb_2026-12-07.json` holds four 32-byte status packets read from a physical QL-700 over
USB during the issue #25 hardware runs that produced the findings of issue #46. They are used
as regression fixtures by `tests/unit/test_brother_ql_raster_status.py` and
`tests/integration/test_brother_ql_status.py`, through `tests/support/brother_ql_status_captures.py`.
Scenarios that were not observed on hardware keep synthetic packets built from the documented
layout in those test files.

Fixture record (provenance decision 3, [docs/provenance.md](../../../../docs/provenance.md)):

| Field | Content |
|---|---|
| Origin | Captured by the project maintainer on 2026-12-07 with the hardware suite at commit `47f9eb85eada4b43e73174a4f60de357437363cc` (branch `test/brother-ql-hardware`) |
| Capture method | The suite's recording transport factory around Prent's production USB transport, which logs the raw bytes of every status packet read. Raspberry Pi, Linux ARM64, kernel `6.18.50+rpt-rpi-v8-aarch64`, Python 3.13.5, PyUSB 1.3.1. The packets were produced by the printer in reply to Prent's `ESC i S` request (idle, cover open, no media) and after a Prent print job (media mismatch) |
| Applicable rights | The bytes are status data emitted by the maintainer's own printer in response to Prent's commands: factual device output, with no Brother text, software or other copyrighted material, and no label contents |
| Printer model | Brother QL-700, USB `04f9:2042`, serial `000A6G808554` |
| Firmware | Not recorded (the suite does not read it, and it was not noted during the run) |
| Media | 62 mm continuous; exact roll product code not recorded. No roll for `no_media` |
| Content | Status packets only; the mismatch job was a synthetic 29 mm test label from the suite |
| Evidence class | [H] observations of the printer's status output. They do not verify Prent's handling of them, which was changed afterwards (issue #46) |

The hex strings are the packets exactly as captured, byte 0 first. Do not edit them; a new
capture is a new file with its own record.

See the [hardware verification summary](../../../../docs/reference/hardware-verification.md)
for the physical scope of the captures.
