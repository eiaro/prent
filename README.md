# Prent

Prent is a typed Python SDK for thermal label printers. It prepares Pillow images,
encodes print jobs, and submits them to supported Brother QL printers over USB,
raw TCP, or a Linux printer device file. Use it to print monochrome labels on
continuous, die-cut, and round media, with options for copies and cutting.

## Install

Prent requires Python 3.11 or newer. For v0.1.0, install the published package
with the image preparation extra:

```sh
python -m pip install "prent[image]==0.1.0"
```

Before v0.1.0 is published, run `python -m pip install ".[image]"` from a local
checkout. For USB printing, include both extras (`prent[image,usb]`).

## Print a label

This example uses a QL-820NWB with 62 mm continuous media. Replace the example
address with your printer's address before submitting.

```python
from PIL import Image, ImageDraw

from prent import CutMode, Printer, PrintOptions

printer = Printer(
    driver="brother_ql_raster",
    model="QL-820NWB",
    media="62",
    connection="tcp://192.0.2.10:9100",
)
image = Image.new("L", (printer.printable_area.width_dots, 240), "white")
draw = ImageDraw.Draw(image)
draw.rectangle((20, 20, image.width - 21, image.height - 21), outline="black", width=4)
draw.text((40, 40), "Prent test label", fill="black")

job = printer.prepare(image, PrintOptions(cut=CutMode.EACH_LABEL))
result = printer.print(job)
print(result.outcome)
```

Over TCP, `sent` means transmission completed. Check the printer for physical
output. Prent submits the job once.

## Supported printers

QL-550, QL-570, QL-580N, QL-650TD, QL-700, QL-800, QL-810W, QL-820NWB,
QL-1050, QL-1060N, QL-1100, and QL-1110NWB. Supported media and options vary by
model. Physical evidence covers selected QL-700 USB and QL-820NWB TCP cases.

- [User guide](https://github.com/eiaro/prent/blob/main/docs/user/user-guide.md)
- [Supported printers and media](https://github.com/eiaro/prent/blob/main/docs/user/supported-printers-and-media.md)
- [API reference](https://github.com/eiaro/prent/blob/main/docs/user/api.md)
- [Troubleshooting](https://github.com/eiaro/prent/blob/main/docs/user/troubleshooting.md)
- [Developer documentation](https://github.com/eiaro/prent/blob/main/docs/README.md)

Prent is independently maintained under the [MIT License](https://github.com/eiaro/prent/blob/main/LICENSE).
Brother is a trademark of its owner. Prent is independent of Brother.
