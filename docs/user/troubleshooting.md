# Troubleshooting

## Model, media, or image rejected

Check exact model and media IDs in [Supported printers and media](supported-printers-and-media.md).
Use the printable dimensions in dots for the selected combination. Continuous
media has a maximum image length. Die-cut and round media require the exact
printable length. Use a supported single-frame Pillow image and confirm that
`prent[image]` is installed. Check the prepared preview for clipping in the
source image or for marks that disappear under the selected threshold.

## USB printer unavailable

Install `prent[usb]` and confirm your system has a native USB backend.
Check the vendor and product IDs, add the serial if several identical printers
are attached, and check permission to access the USB printer interface.
On models with Editor Lite, turn it off so the printer is available as a
printer-class device. If an OS driver or another process owns the interface,
release it using the platform's supported procedure before trying again.

Bidirectional status requires an interface with an input endpoint. If status
is unavailable, confirm the operating mode and connection type. See
[connection setup](user-guide.md#configure-a-printer).

## TCP or Linux device-file connection fails

For TCP, check the address, port, and access from the sending machine. Try the
printer's numeric address if hostname resolution stalls. For a Linux device
file, confirm the node belongs to the expected printer and is writable by your
user. Some OS operations, including DNS and device opening, can outlast
Prent's configured operation timeouts.

## Failed or ambiguous jobs

If an exception reports `NOT_STARTED`, fix the underlying error before
submitting. For a `failed` or `unknown` result, inspect the submission state,
the printer's error indications, and physical output before resubmitting.
Clear issues such as an open cover, exhausted media, or a cutter jam according
to the printer's manual. Query `status()` where supported. Prent does not
establish what the printer retained after an interrupted transmission.

A `sent` result can accompany a successful physical print. Verify actual
output before sending another copy. Per-copy results are unavailable.
