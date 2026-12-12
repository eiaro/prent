"""Offline OEM conformance for the public Rust Brother QL API."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageOps

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/brother_ql"
WIDE = {"QL-1050", "QL-1060N", "QL-1100", "QL-1110NWB", "QL-1115NWB"}
LEGACY = {"QL-550", "QL-570", "QL-580N", "QL-650TD"}
V6 = LEGACY | {"QL-700", "QL-1050", "QL-1060N"}
QL600 = {"QL-600", "QL-710W", "QL-720NW"}
QL800 = {"QL-800", "QL-810W", "QL-820NWB"}
QL1100 = WIDE - V6


def require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def unpack(data: bytes, width: int) -> bytes:
    row = bytearray()
    pos = 0
    while pos < len(data):
        count = data[pos]
        pos += 1
        if count < 128:
            size = count + 1
            require(pos + size <= len(data), "truncated PackBits literal")
            row.extend(data[pos : pos + size])
            pos += size
        else:
            require(count > 128 and pos < len(data), "invalid PackBits repeat")
            row.extend(bytes([data[pos]]) * (257 - count))
            pos += 1
        require(len(row) <= width, "oversize PackBits row")
    return bytes(row)


@dataclass
class Page:
    header: bytes
    media: tuple[int, ...]
    index: int
    feed: int
    mode: int
    expanded: int
    auto_cut: bool
    interval: int
    notification: int
    compression: int
    rows: list[bytes]
    end: int


def decode(
    data: bytes, model: str, prefix: dict[str, Any] | None = None
) -> tuple[list[Page], bool, bool]:
    """Decode only the monochrome raster command subset used in this corpus."""
    pos = 0
    header_start = 0
    header = b""
    width = 162 if model in WIDE else 90
    pages: list[Page] = []
    rows: list[bytes] = []
    info = None
    initialized = False
    selected_mode = False
    reset_mode = False
    feed_seen = False
    modes = {
        ord("a"): 0 if model in (QL600 - {"QL-600"}) | QL800 | QL1100 else 1,
        ord("!"): 0,
        ord("M"): 0,
        ord("A"): 1,
        ord("K"): 0,
        ord("d"): 0,
    }
    compression = 0

    def take(count: int) -> bytes:
        nonlocal pos
        require(pos + count <= len(data), f"truncated command at byte {pos}")
        chunk = data[pos : pos + count]
        pos += count
        return chunk

    if prefix:
        start = prefix["command_offset"]
        length = prefix["length"]
        zeros = prefix["leading_zeros"]
        end = start + 132
        require(
            0 <= zeros <= start
            and end <= length
            and not any(data[:zeros])
            and data[zeros : zeros + 1] != b"\x00"
            and data[start : start + 3] == b"\x1biU"
            and data[length : length + 2] == b"\x1b@"
            and sha256(data[:length]).hexdigest() == prefix["sha256"],
            "job identifier does not match metadata digest",
        )
        # Remove only ESC i U and its payload. The invalidate run and any
        # pre-initialization mode command remain in the first page header
        # for byte comparison against this model's actual Prent sequence.
        data = data[:start] + data[end:]

    while pos < len(data):
        code = take(1)[0]
        if pages and pages[-1].end == 0x1A:
            require(
                model == "QL-600" and not reset_mode and code == 0x1B and take(3) == b"i\x61\xff",
                "unexpected bytes after final print",
            )
            reset_mode = True
            continue
        if code == 0:
            require(not rows and info is None and not pages, "unexpected invalidate")
        elif code == 0x1B:
            require(not rows, "control command inside raster")
            tag = take(1)
            if tag == b"@":
                require(not initialized and not pages and info is None, "unexpected initialization")
                initialized = True
                continue
            require(tag == b"i", f"unknown ESC command at byte {pos - 2}")
            command = take(1)[0]
            if command == ord("z"):
                require(initialized and info is None, "unexpected print information")
                info = take(10)
                require(info[9] == 0 and info[8] in (0, 1), "invalid print information trailer")
                require(info[0] & ~0xCE == 0, "unknown print-information flags")
            elif command == ord("J"):
                require(
                    take(1) == b"\x01" and model in QL600 | QL800 | {"QL-700"},
                    "unrecognized OEM ESC i J variant",
                )
            else:
                require(command in modes, f"unknown ESC i command 0x{command:02x}")
                value = int.from_bytes(take(2 if command == ord("d") else 1), "little")
                modes[command] = value
                if command == ord("a"):
                    require(value == 1, "unexpected raster mode")
                    selected_mode = True
                if command == ord("d"):
                    feed_seen = True
        elif code == ord("M"):
            require(info is not None and not rows, "compression command outside header")
            compression = take(1)[0]
            require(compression in (0, 2), "unknown compression")
        elif code in (ord("g"), ord("Z")):
            if not rows:
                header = data[header_start : pos - 1]
            require(info is not None and feed_seen, "raster without complete header")
            if code == ord("Z"):
                require(compression == 2, "zero raster without PackBits")
                row = bytes(width)
            else:
                channel, length = take(2)
                require(channel == 0, "unexpected raster channel")
                row = take(length)
                if compression == 2:
                    row = unpack(row, width)
            require(len(row) == width, f"decoded row width {len(row)} != {width}")
            rows.append(row)
        elif code in (0x0C, 0x1A):
            if info is None or not rows:
                raise ValueError("empty page or missing print information")
            require(len(rows) == int.from_bytes(info[4:8], "little"), "declared row count mismatch")
            require(
                modes[ord("M")] in (0, 0x40)
                and modes[ord("K")] & ~0x48 == 0
                and modes[ord("!")] in (0, 1),
                "unrecognized mode bits",
            )
            pages.append(
                Page(
                    header,
                    tuple(info[:4]),
                    info[8],
                    modes[ord("d")],
                    modes[ord("a")],
                    modes[ord("K")],
                    bool(modes[ord("M")]),
                    modes[ord("A")],
                    modes[ord("!")],
                    compression,
                    rows,
                    code,
                )
            )
            header_start = pos
            info, rows, feed_seen = None, [], False
        else:
            raise ValueError(f"unknown opcode 0x{code:02x} at byte {pos - 1}")
    require(pages and pages[-1].end == 0x1A and info is None, "missing final print")
    return pages, selected_mode, reset_mode


def load_images(folder: Path, meta: dict[str, Any], media: str) -> tuple[str, list[Image.Image]]:
    images = []
    for name in meta["input_images"]:
        with Image.open(folder / name) as image:
            require(
                image.mode == "1" and list(image.size) == meta["input_dimensions_px"],
                "unexpected input image mode or dimensions",
            )
            images.append(image.copy())
    require(len(images) == meta["requested_pages"], "wrong number of input images")

    layout = re.fullmatch(r"(\d+)X([234])", media)
    if layout:
        media, sections = layout.groups()
        width = {"12": 106, "29": 306, "38": 413, "50": 554, "54": 590, "62": 696}[media]
        require(len(images) == 1, "poster layout expects one source image")
        source = images[0]
        # The poster is wider than its physical roll. Pass explicit roll-width strips.
        images = [
            source.crop((x, 0, min(x + width, source.width), source.height))
            for x in range(0, source.width, width)
        ]
        require(int(sections) <= len(images) <= int(sections) + 1, "invalid poster strip count")
    return media, images


def settings(meta: dict[str, Any]) -> list[str]:
    options = meta["effective_options"]
    require(
        options["BrMirror"] == "OFF"
        and options["BrHalftonePattern"] == "BrBinary"
        and options["BrBrightness"] == options["BrContrast"] == "0"
        and options["number-up"] == "1"
        and options["orientation-requested"] == "3"
        and options["print-scaling"] == "none"
        and options.get("Resolution", "Normal") == "Normal",
        "unsupported reference input transformation",
    )
    interval = options.get("BrCutLabel", "1" if options.get("BrAutoTapeCut") == "ON" else "0")
    cut_end = str(int(options.get("BrCutAtEnd", options.get("BrAutoTapeCut", "OFF")) == "ON"))
    compression = {None: "default", "ON": "2", "OFF": "0"}[options.get("BrCompress")]
    # BrMargin applies to continuous rolls only. Pass even the 3 mm setting
    # explicitly so changing a Prent default cannot change the operation.
    margin = (
        str(int(options["BrMargin"]) * 1000)
        if meta["ppd_geometry"]["kind"] == "continuous"
        else "default"
    )
    quality = {"BrSpeed": "speed", "BrQuality": "quality"}[options["BrPriority"]]
    return [
        str(meta["requested_copies"]),
        interval,
        cut_end,
        compression,
        margin,
        quality,
        *map(str, meta["resolution_dpi"]),
    ]


def raster_image(page: Page) -> Image.Image:
    # The wire uses one bits for marks. Pillow mode 1 uses zero bits for black.
    raw = b"".join(page.rows)
    return Image.frombytes("1", (len(page.rows[0]) * 8, len(page.rows)), raw.translate(INVERT))


INVERT = bytes(range(255, -1, -1))


def describe_raster(oem: Page, rust: Page) -> str:
    first, second = raster_image(oem), raster_image(rust)
    a, b = [ImageChops.invert(image).getbbox() for image in (first, second)]
    if a and b and a[2] - a[0] == b[2] - b[0] and a[3] - a[1] == b[3] - b[1]:
        left, right = first.crop(a), second.crop(b)
        transforms = {
            "same": right,
            "mirror X": ImageOps.mirror(right),
            "mirror Y": ImageOps.flip(right),
            "rotate 180": right.rotate(180),
        }
        errors = {
            key: ImageChops.difference(left, value).histogram()[255]
            for key, value in transforms.items()
        }
        return f"marks OEM {a}, Rust {b}; pixel errors {errors}"
    return f"marks OEM {a}, Rust {b}"


def matches_image(page: Page, image: Image.Image, pin: int, leading: int = 0) -> bool:
    canvas = Image.new("1", (len(page.rows[0]) * 8, len(page.rows)), 1)
    require(
        pin >= 0 and pin + image.width <= canvas.width and leading + image.height <= canvas.height,
        "input exceeds comparison canvas",
    )
    canvas.paste(ImageOps.mirror(image), (pin, leading))
    return canvas.convert("L").tobytes() == raster_image(page).convert("L").tobytes()


def compare_page(
    oem: Page,
    rust: Page,
    model: str,
    reference_media: str,
    profile: str,
    number: int,
    images: list[Image.Image],
    differences: set[str],
) -> bool:
    """Check controls and placement and return whether all marks survived."""
    require(oem.media == rust.media, "print information flags or stock differ")
    require(oem.compression == rust.compression, "compression selection differs")
    require(
        oem.index == rust.index and oem.mode == rust.mode and oem.expanded == rust.expanded,
        "page index, command mode, resolution, color, or cut-at-end mismatch",
    )
    # Preserve every control byte, including repeated commands and ordering.
    # Each allowed edit below requires independent evidence of its purpose.
    header = oem.header
    if model in QL800 | QL1100:
        if model in QL800 and number == 0:
            require(oem.notification == 1, "unexpected OEM notification mode")
            header = header.replace(b"\x1bi!\x01", b"\x1bi!\x00", 1)
        elif model in QL1100:
            header = header.replace(b"\x1bia\x01", b"\x1bia\x01\x1bi!\x00", 1)
        require(rust.notification == 0, "completion notifications disabled")
        differences.add(
            "Prent explicitly enables persistent status notifications for monitored completion."
        )
    if profile == "no-cut":
        require(not rust.auto_cut and not rust.expanded & 8, "Prent violates no-cut")
        if model in QL600 | {"QL-820NWB"}:
            require(oem.auto_cut and oem.interval == 0, "unexpected OEM no-cut sequence")
            header = header.replace(b"\x1biA\x00\x1biM\x40", b"\x1biM\x00", 1)
            differences.add("OEM re-enables automatic cutting despite the no-cut request.")
        elif model in QL1100:
            require(not oem.auto_cut and oem.interval == 0, "unexpected cut interval")
            header = header.replace(b"\x1biA\x00", b"", 1)
            differences.add("Omit zero cut interval while automatic cutting is disabled.")
    else:
        require((oem.auto_cut, oem.interval) == (rust.auto_cut, rust.interval), "cutting differs")
    if len(oem.rows) != len(rust.rows):
        header = header.replace(
            b"\x1biz" + bytes(oem.media) + len(oem.rows).to_bytes(4, "little"),
            b"\x1biz" + bytes(oem.media) + len(rust.rows).to_bytes(4, "little"),
            1,
        )
    legacy_roll = model in LEGACY and oem.media[1] == 0x0A and (oem.feed, rust.feed) == (0, 35)
    if legacy_roll:
        header = header.replace(b"\x1bid\x00\x00", b"\x1bid\x23\x00", 1)
    poster_continuation = (
        number > 0 and bool(re.fullmatch(r"\d+X[234]", reference_media)) and model != "QL-550"
    )
    if poster_continuation and model == "QL-650TD":
        # Separate operations. Validate both complete continuation headers
        # independently; do not infer cutter persistence from the last ESC i M.
        info = b"\x1biz" + bytes(rust.media) + len(rust.rows).to_bytes(4, "little") + b"\x01\x00"
        common = info + b"\x1biK\x08"
        tail = b"\x1bid\x23\x00M\x00"
        require(legacy_roll and header == common + tail, "unexpected OEM poster controls")
        require(
            rust.header == common + b"\x1biM\x40" + tail, "unexpected independent page controls"
        )
    else:
        if poster_continuation:
            # V6 PDF p.21, QL-600 pp.37-38, QL-800 pp.38-39. Interval
            # one cannot accumulate a partial count. Both reset and carry
            # give the same expansion bits. Never apply this to other modes.
            require(
                model in QL600 | QL800 | {"QL-570", "QL-580N", "QL-700"}
                and oem.auto_cut
                and oem.interval == 1
                and oem.expanded == 8,
                "omitted non-default poster controls",
            )
            if model in LEGACY:
                short, full = b"\x1biM\x40", b"\x1biK\x08\x1biA\x01\x1biM\x40"
            else:
                short, full = b"\x1biM\x40\x1biM\x40", b"\x1biM\x40\x1biK\x08\x1biA\x01\x1biM\x40"
            require(header.count(short) == 1, "unexpected poster continuation controls")
            header = header.replace(short, full, 1)
            differences.add(
                "Auto-cut is explicitly on for every strip. The omitted interval "
                "and expansion equal both the preceding and default settings "
                "(every label, cut at end, 300 dpi, monochrome)."
            )
        require(header == rust.header, "unaccounted control bytes or command order")
    if legacy_roll:
        leading = len(oem.rows) - len(rust.rows)
        require(
            len(oem.rows) == 1109
            and leading in (109, 309)
            and oem.rows == [bytes(len(rust.rows[0]))] * leading + rust.rows,
            f"legacy layout does not preserve pixels: {describe_raster(oem, rust)}",
        )
        differences.add(
            f"The captured 1109-row roll layout has {leading} leading blanks and zero feed "
            "despite the requested 3 mm margin. The same layout clips taller inputs. "
            f"Prent sends 35 dots of margin at each end. Commanded leading placement differs "
            f"by {leading - 35} dots and trailing placement by 35 dots."
        )
        return True
    require(oem.feed == rust.feed, f"feed OEM {oem.feed} dots, Rust {rust.feed} dots")
    if oem.rows == rust.rows:
        return True
    if model in QL800 and reference_media == "50X2":
        # This OEM landscape path rotates the source 90 degrees, skips its first
        # rotated row, and splits at the horizontal midpoint of the rotated image.
        source = Image.new("1", (sum(image.width for image in images), images[0].height), 1)
        for i, image in enumerate(images):
            source.paste(image, (i * images[0].width, 0))
        rotated = source.transpose(Image.Transpose.ROTATE_90)
        strip_width, origin = 554, 12
        require(
            rotated.size == (1000, 1108) and len(oem.rows) == 1107,
            "unexpected 50 mm landscape poster dimensions",
        )
        left = number * (rotated.width // 2)
        right = min(rotated.width, left + strip_width - (54 if number == 0 else 0))
        strip = rotated.crop((left, 1, right, rotated.height))
        require(
            matches_image(oem, strip, origin + (0 if number == 0 else 54))
            and matches_image(rust, images[number], origin),
            "landscape poster raster differs beyond the verified transform: "
            + describe_raster(oem, rust),
        )
        differences.add(
            "OEM rotates the 50X2 poster 90 degrees and clips one row, then splits "
            "the rotated image across two labels. Prent preserves the source orientation."
        )
        omitted = rotated.crop((left, 0, right, 1)).convert("L")
        return ImageChops.invert(omitted).getbbox() is None
    raise ValueError(f"raster {len(oem.rows)}/{len(rust.rows)} rows: {describe_raster(oem, rust)}")


def unsupported_reference(model: str, media: str) -> str | None:
    if model in {"QL-1050", "QL-1060N"} and media in {"90", "103", "103x164"}:
        return "V6 does not identify this OEM queue stock for these models."
    if model == "QL-700" and media in {"29x42", "60x86"}:
        return "V6 does not identify this OEM queue stock for QL-700."
    if model == "QL-1115NWB" and media in {"DT90X1", "DT102X1", "DT102x51", "DT102x152"}:
        return (
            "OEM exposes a separate DT stock profile; Prent does not infer support from the queue."
        )
    return None


def compare(entry: dict[str, Any], exe: str) -> tuple[str, list[str], str, str]:
    folder = FIXTURES / entry["path"]
    meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    model, profile, reference_media = (entry[key] for key in ("model", "profile", "media"))
    require(
        all(meta[key] == entry[key] for key in ("model", "media", "profile", "path")),
        "manifest and metadata disagree",
    )
    media, images = load_images(folder, meta, reference_media)
    for name in [*meta["input_images"], "input.ps", "OEM.bin"]:
        require(
            sha256((folder / name).read_bytes()).hexdigest() == meta["sha256"][name],
            f"capture digest mismatch for {name}",
        )
    oem = (folder / "OEM.bin").read_bytes()
    require(len(oem) == entry["capture_bytes"], "OEM capture length mismatch")
    result = subprocess.run(  # noqa: S603 - launch the example built by Cargo
        [
            exe,
            model,
            media,
            *settings(meta),
            *(f"{image.width}x{image.height}" for image in images),
        ],
        input=b"".join(image.convert("RGB").tobytes() for image in images),
        capture_output=True,
    )
    poster = re.fullmatch(r"\d+X([234])", reference_media) if model == "QL-650TD" else None
    if result.returncode == 0 and result.stdout == oem and not poster:
        return "EXACT", [], "BIT_EXACT", "IDENTICAL"
    try:
        expected, oem_mode, oem_reset = decode(oem, model, meta["pages"][0]["job_id_prefix"])
    except ValueError as error:
        raise ValueError(f"OEM decode: {error}") from error
    require(len(expected) == entry["pages"], "manifest page count mismatch")
    if result.returncode:
        stderr = result.stderr.decode().strip()
        explanation = unsupported_reference(model, media)
        if explanation and stderr == f'Error: UnsupportedMedia("{media}")':
            require(len(expected) == len(images) == 1, "unsupported stock layout differs")
            (observation,) = meta["pages"][0]["pixel_comparison_by_input_page"]
            pin, leading, _, _ = observation["active_bounds"]
            require(
                observation["orientation"] == "mirror-horizontal"
                and matches_image(expected[0], images[0], pin, leading),
                "unsupported stock capture raster does not match the input",
            )
            return (
                "NO_JOB",
                [explanation + " OEM raster verified; public API rejects the stock."],
                "UNSUPPORTED_MEDIA",
                "NOT_APPLICABLE",
            )
        raise ValueError(stderr)

    actual, rust_mode, rust_reset = decode(result.stdout, model)
    differences = set()
    require((oem_mode, oem_reset) == (rust_mode, rust_reset), "command mode sequence differs")
    if poster:
        require(
            meta["requested_pages"] == meta["requested_copies"] == 1
            and meta["effective_options"]["PageSize"] == reference_media
            and meta["effective_options"]["BrAutoTapeCut"] == "ON"
            and len(expected) == int(poster[1])
            and len(actual) == len(images)
            and expected[0].header.count(b"\x1biM\x40") == 1
            and all(p.header.count(b"\x1biM\x40") == 1 for p in actual)
            and all(p.expanded == 8 for p in expected + actual),
            "unexpected QL-650TD input layout or cutter scope",
        )
        differences.add(
            "One OEM source page is tiled across strips with auto-cut set once. "
            "Prent receives separate pages and repeats auto-cut on each, as in "
            "the independent OEM multipage capture. Strip checks are diagnostic only."
        )
    identifier = meta["pages"][0]["job_id_prefix"]
    if identifier:
        differences.add("Digest-verified optional OEM job identifier omitted.")
    if any(page.compression for page in expected):
        differences.add("PackBits streams compared after lossless decoding.")
    lost_copies = profile == "three-copies" and len(expected) == 1 and len(actual) == 3
    poster_overflow = reference_media == "12X4" and len(expected) == 4 and len(actual) == 5
    require(
        len(expected) == len(actual) or lost_copies or poster_overflow,
        f"page count OEM {len(expected)}, Rust {len(actual)}",
    )
    if lost_copies:
        first_header = actual[0].header
        start = (
            first_header.index(b"\x1biz") if model not in QL1100 else first_header.index(b"\x1bia")
        )
        later = bytearray(first_header[start:])
        later[later.index(b"\x1biz") + 11] = 1
        require(
            all(
                p.header == later and p.end == end
                for p, end in zip(actual[1:], (0x0C, 0x1A), strict=True)
            ),
            "unexpected copy controls",
        )
        require(
            meta["requested_copies"] == 3
            and len(images) == 1
            and all(page.rows == actual[0].rows for page in actual[1:]),
            "Rust copies do not reproduce the original page",
        )
        differences.add("OEM emits one page for three requested copies; Prent emits all three.")
    if poster_overflow:
        require(
            actual[-1].header == actual[-2].header
            and actual[-1].end == 0x1A
            and images[-1].width == 3
            and ImageChops.invert(images[-1].convert("L")).getbbox()
            and matches_image(actual[-1], images[-1], 29 + 106 - images[-1].width),
            "poster overflow page does not preserve the input marks",
        )
        differences.add(
            "OEM clips three marked columns beyond four 106-dot strips; "
            "Prent retains them on an additional label."
        )
    require(
        [p.end for p in actual] == [12] * (len(actual) - 1) + [26]
        and [p.index for p in actual] == [0] + [1] * (len(actual) - 1)
        and [p.index for p in expected] == [0] + [1] * (len(expected) - 1),
        "incorrect first/subsequent page flags",
    )
    all_marks_retained = not poster_overflow
    for number, (oem_page, rust_page) in enumerate(zip(expected, actual, strict=False)):
        require(
            oem_page.end == rust_page.end
            or ((lost_copies or poster_overflow) and number == len(expected) - 1),
            f"page {number + 1}: wrong print terminator",
        )
        try:
            marks_retained = compare_page(
                oem_page,
                rust_page,
                model,
                reference_media,
                profile,
                number,
                images,
                differences,
            )
            all_marks_retained &= marks_retained
        except ValueError as error:
            raise ValueError(f"page {number + 1}: {error}") from error
    # Compare commanded layout independently of normalized image content.
    if len(expected) != len(actual):
        placement = "PAGE_COUNT_DIFFERS"
    elif not all_marks_retained:
        placement = "OEM_CLIPPING"
    elif all(a.feed == b.feed and a.rows == b.rows for a, b in zip(expected, actual, strict=True)):
        placement = "IDENTICAL"
    else:
        placement = "SHIFTED"
    if poster:
        status = "NON_COMPARABLE"
    elif placement != "IDENTICAL" or model in QL800 | QL1100 or profile == "no-cut":
        require(differences, "no evidence for binary difference")
        status = "INTENTIONAL"
    else:
        # Page controls have been compared byte-for-byte above, except for
        # the proven default poster commands. Include all decoded fields here.
        require(
            differences
            and all(
                replace(a, header=b"") == replace(b, header=b"")
                for a, b in zip(expected, actual, strict=True)
            ),
            "unaccounted binary difference",
        )
        status = "EQUIVALENT"
    return (
        status,
        sorted(differences),
        "BIT_EXACT" if all_marks_retained else "OEM_CLIPPING",
        placement,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--media")
    parser.add_argument("--profile")
    parser.add_argument("--reference", help="manifest path, e.g. QL-600/62/three-pages")
    parser.add_argument("--results", type=Path, default=ROOT / "target/oem-conformance.json")
    args = parser.parse_args()
    entries = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))["entries"]
    filtered = [
        entry
        for entry in entries
        if all(
            value is None or entry[key].casefold() == value.casefold()
            for key, value in (
                ("model", args.model),
                ("media", args.media),
                ("profile", args.profile),
                ("path", args.reference),
            )
        )
    ]
    if not filtered:
        parser.error("no references match the filters")
    cargo = shutil.which("cargo")
    if cargo is None:
        parser.error("Cargo must be on PATH")
    build = subprocess.run(  # noqa: S603 - Cargo was resolved from PATH
        [cargo, "build", "-p", "prent", "--example", "oem_prepare", "--message-format=json"],
        cwd=ROOT,
        capture_output=True,
    )
    if build.returncode:
        for line in build.stdout.splitlines():
            message = json.loads(line)
            if message["reason"] == "compiler-message":
                print(message["message"]["rendered"], file=sys.stderr)
        print(build.stderr.decode(), file=sys.stderr)
        return build.returncode
    executable = next(
        message["executable"]
        for line in build.stdout.splitlines()
        if (message := json.loads(line)).get("executable")
    )
    results = []
    for entry in filtered:
        try:
            status, details, raster, placement = compare(entry, executable)
        except (ValueError, KeyError, OSError, TypeError, IndexError) as error:
            placement = "UNVERIFIED"
            status, details, raster = "UNRESOLVED", [str(error)], "UNVERIFIED"
        results.append(
            {
                "reference": entry["path"],
                "model": entry["model"],
                "status": status,
                "binary_identical": status == "EXACT"
                if status != "NO_JOB" and placement != "UNVERIFIED"
                else None,
                "input_layout": "EXPLICIT_STRIPS"
                if re.fullmatch(r"\d+X[234]", entry["media"])
                else "DIRECT",
                "details": details,
                "raster": raster,
                "placement": placement,
            }
        )
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(json.dumps(results, separators=(",", ":")) + "\n", encoding="utf-8")
    comparisons = [
        result for result in results if result["status"] not in {"NO_JOB", "NON_COMPARABLE"}
    ]
    print(f"{len(results)} references processed:", dict(Counter(r["status"] for r in results)))
    print("Commanded placement:", dict(Counter(r["placement"] for r in comparisons)))
    print("Image content:", dict(Counter(r["raster"] for r in comparisons)))
    print(f"Results: {args.results}")
    return int(any(r["status"] == "UNRESOLVED" for r in results))


if __name__ == "__main__":
    sys.exit(main())
