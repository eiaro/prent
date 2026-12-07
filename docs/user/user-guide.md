# User guide

## Install Prent

Use Python 3.11 or newer. The base package provides the SDK and driver without
additional runtime dependencies. Choose the extras for your application:

| Need | Install after publication |
|---|---|
| SDK only | `python -m pip install prent` |
| Prepare Pillow images | `python -m pip install "prent[image]"` |
| Direct USB printing with Pillow | `python -m pip install "prent[image,usb]"` |

From a checkout, replace the package specification with `.`, `".[image]"`,
or `".[image,usb]"` respectively. The USB extra installs PyUSB. Your system
also needs a native USB backend such as libusb and access to the printer
interface. See [Troubleshooting](troubleshooting.md) for USB setup issues.

## Configure a printer

Start with the [print example](../../README.md#print-a-label). Use the exact
`brother_ql_raster` driver ID and a supported model and media ID. Find them in
[Supported printers and media](supported-printers-and-media.md) or call
`list_models("brother_ql_raster")` and `list_media("brother_ql_raster", model)`.

| Connection | Example | Requirements |
|---|---|---|
| Raw TCP | `tcp://192.0.2.10:9100` | Network printer reachable at the configured address. Port 9100 is the default. Raw TCP provides neither authentication nor encryption. |
| Direct USB | `usb://0x04f9:0x2042` | Use the actual USB vendor and product IDs. Append `/SERIAL` to select a particular unit when needed. |
| Linux printer device | `file:///dev/usb/lp0` | The printer must have a Linux device node and the application needs write access. |

Construction validates the model and media without connecting. Use
`printer.test_connection()` to check the connection without printing. It does
not check whether the loaded media matches the configuration. The driver opens
its transport for each hardware operation. See the [API reference](api.md) for
exceptions and return values.

## Prepare the image

Use `printer.printable_area` to size the Pillow image in dots. Match its width.
For die-cut and round labels, also match the printable length. For continuous
media, choose a length within the model's maximum. Prent centers shorter images
in white padding when they fall below the minimum length.

The driver handles single-frame Pillow images in modes `1`, `L`, `LA`,
`RGB`, `RGBA`, and `P`. It composites transparency over white, converts to
luminance, and applies a monochrome threshold. It does not resize, rotate,
crop, or dither the image. For round media, leave the corners white yourself.

Call `printer.prepare(image, options)` to validate and encode without printer
I/O. Use `job.image` as a preview of the prepared content and call
`printer.print(job)` to submit the encoded job. Editing the preview does not
change the payload. Use `printer.print_image(image, options)` to do both steps
when you don't need the preview. The Brother driver also accepts a list or tuple of
images with the same target media. A list or tuple produces a tuple of previews.

## Choose printing options

- `PrintOptions(copies=2)` repeats each label twice in a single job. A sequence
  A, B is sent as A, A, B, B.
- `CutMode.NONE` is the default. Use `EACH_LABEL`, `END_OF_JOB`, or
  `INTERVAL` with `cut_interval` for other cutting behavior. Interval cutting
  can depend on the model. See [model capabilities](../reference/brother-ql/model-capabilities.md).
- The default threshold is one half. Use `Threshold.from_luminance(180)`, for
  example, to set the threshold on the 0–255 luminance scale.
- Compression defaults to `CompressionMode.PREFERRED`. Use `DISABLED` for
  uncompressed raster or `REQUIRED` to reject models without compression support.
- `PrintPriority.QUALITY` selects the model's quality priority at the same
  raster resolution. Speed priority is the default.

## Read status and print results

`printer.status_capabilities()` reports query, job-error, and completion
support without I/O. `printer.status()` reads state, errors, and reported
media on a bidirectional USB printer interface. TCP and Linux printer device
connections do not provide Brother status in Prent.

| Outcome | Meaning |
|---|---|
| `sent` | The payload was transmitted. Physical output is unconfirmed. |
| `printed` | The driver obtained sufficient completion evidence. See the [compatibility page](supported-printers-and-media.md#status-and-completion) for available configurations. |
| `failed` | A known failure occurred. The printer may have produced some labels. |
| `unknown` | Prent could not determine the outcome. Some or all labels may have printed. |

Check the result's submission state and `may_have_printed` before deciding
whether to submit again. A pre-submission failure can raise an exception with
`NOT_STARTED`. Prent never retries a print automatically. See
[troubleshooting ambiguous results](troubleshooting.md#failed-or-ambiguous-jobs).
