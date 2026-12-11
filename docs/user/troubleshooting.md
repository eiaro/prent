# Troubleshooting

- **Image rejected.** Install `prent[image]`. Verify its pixel dimensions
  against the printable area at the selected resolution. Prent preserves
  source dimensions and orientation.
- **USB connection failed.** Use the serial number if several devices share
  a VID/PID. Check Linux permissions or WinUSB on Windows. Replacing an OEM
  driver with WinUSB can affect the OEM software and print queue. On macOS,
  check whether another application or the OS holds the interface.
- **Wrong stock.** Bidirectional USB requires matching reported dimensions
  and tracking before sending job bytes. Verify the loaded roll, then query
  `printer.status()`. Check that the roll is actually black/red before using
  `62red`; the status packet does not identify the ink chemistry.
- **TCP returned `SENT` but no label appeared.** Verify the endpoint accepts
  raw Brother raster jobs and check the printer. `SENT` confirms acceptance by
  the local socket stack. A discovery result for IPP or LPD may have no raw
  endpoint.
- **A print returned `UNKNOWN`.** Inspect the printer and
  `result.detail` before deciding whether to submit again. A timeout or
  broken connection can occur after one or more pages have printed.
