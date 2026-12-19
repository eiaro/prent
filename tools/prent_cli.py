"""Development CLI for Prent. No job is submitted without confirmation."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw

import prent

PATTERNS = ("geometry", "head", "feed", "dense", "long")


def pattern(name: str, width: int, height: int, axis: str) -> Image.Image:
    """Draw directly in input pixels. The axis specifies the direction of tape travel."""
    if width < 1 or height < 1:
        raise ValueError("Width and height must be positive")
    image = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(image)
    if name == "geometry":
        draw.rectangle((0, 0, width - 1, height - 1), outline=0)
        draw.line((0, 0, width - 1, height - 1), fill=0)
        draw.rectangle((0, 0, width // 5, height // 3), fill=0)
    elif name == "dense":
        draw.rectangle((0, 0, width - 1, height - 1), fill=0)
    else:
        length, span = (width, height) if axis == "x" else (height, width)

        def bar(start: int, thickness: int, extent: int) -> None:
            end = min(length, start + thickness) - 1
            if axis == "x":
                draw.rectangle((start, 0, end, extent - 1), fill=0)
            else:
                draw.rectangle((0, start, extent - 1, end), fill=0)

        if name == "head":
            for step in range(0, length, 16):
                bar(step, 8, span)
        elif name == "feed":
            for step in range(0, length, 10):
                bar(step, 1, span if step % 100 == 0 else max(1, span // 2))
        elif name == "long":
            for step in range(0, length, 512):
                bar(step, 32, span)
                if step + 32 < length:
                    bar(step + 32, 32, max(1, span // 2))
            bar(length - 1, 1, span)
        else:
            raise ValueError(f"Unknown pattern {name}")
    return image


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("drivers", help="List registered drivers")
    commands.add_parser("models", help="List supported models").add_argument("--driver")
    commands.add_parser("media", help="List catalog stock").add_argument("--model", required=True)
    for name, description in (
        ("discover", "List USB devices"),
        ("status", "Read printer status"),
        ("prepare", "Encode an image without printing"),
        ("print", "Prepare an image and ask before submission"),
        ("test", "Generate a test pattern and optionally print it"),
    ):
        sub = commands.add_parser(name, help=description, allow_abbrev=False)
        sub.add_argument("--timeout", type=float, default=5.0, help="Timeout in seconds")
        if name == "discover":
            continue
        sub.add_argument("--model", help="Exact Prent model ID")
        sub.add_argument("--media", required=True, help="Catalog stock ID")
        sub.add_argument("--connection", help="Connection URI, requires --model")
        if name == "status":
            continue
        sub.add_argument("--output", type=Path, help="Save prepared bytes to a new file")
        if name == "test":
            sub.add_argument("pattern", choices=PATTERNS)
            sub.add_argument("--width", type=int, required=True, help="Image width in pixels")
            sub.add_argument("--height", type=int, required=True, help="Image height in pixels")
            sub.add_argument("--feed-axis", choices=("x", "y"), default="x")
            sub.add_argument("--print", action="store_true", help="Ask to print this pattern")
        else:
            sub.add_argument("image", type=Path)
    args = parser.parse_args(argv)
    if hasattr(args, "timeout") and (not math.isfinite(args.timeout) or args.timeout <= 0):
        parser.error("--timeout must be finite and positive")
    return args


def usb(timeout: float) -> list[prent.DiscoveredPrinter]:
    report = prent.discover_report(prent.DiscoveryOptions(transport="usb", timeout=timeout))
    for warning in report.warnings:
        print(warning, file=sys.stderr)
    return report.printers


def select(args: argparse.Namespace, live: bool) -> prent.Printer:
    if args.connection is not None and not args.model:
        raise ValueError("Specify --model with --connection")
    if args.connection is None and (live or not args.model):
        devices = [d for d in usb(args.timeout) if d.model and d.driver and d.connection]
        if not devices:
            raise ValueError("No supported USB printer found")
        if len(devices) > 1:
            raise ValueError("Multiple USB printers. Use discover, then --model and --connection")
        device = devices[0]
        if args.model and args.model != device.model:
            raise ValueError(f"Expected {args.model}, discovered {device.model}")
        print(f"USB {device.connection}")
        return prent.Printer.from_discovered(device, media=args.media, timeout=args.timeout)
    if args.connection:
        print(f"Connection {args.connection}")
    return prent.Printer(
        model=args.model, media=args.media, connection=args.connection, timeout=args.timeout
    )


def show_status(printer: prent.Printer) -> None:
    status = printer.status()
    print("Status", status.state, status.message or "")
    for condition in status.conditions:
        detail = ""
        if condition.field is not None and condition.mask is not None:
            detail = f" field={condition.field} mask=0x{condition.mask:02x}"
        print(f"Condition {condition.kind}{detail}")
    if status.loaded_media:
        print(f"Loaded width {status.loaded_media.width_mm} mm")


def run(args: argparse.Namespace) -> int:
    if args.command == "drivers":
        for driver in prent.list_drivers():
            print(driver)
        return 0
    if args.command == "models":
        for model in prent.models(args.driver):
            print(model.manufacturer, model.id)
        return 0
    if args.command == "media":
        for stock in prent.media(args.model):
            size = stock.dimensions
            length = f"{size.length_um / 1000:g} mm" if size.length_um else "continuous"
            print(stock.identifier, f"{size.width_um / 1000:g} mm x {length}")
        return 0
    if args.command == "discover":
        for device in usb(args.timeout):
            print(device.model or "Unidentified", device.connection or "No usable endpoint")
        return 0

    submit = args.command == "print" or (args.command == "test" and args.print)
    printer = select(args, submit or args.command == "status")
    print(f"Model {printer.model.id}  Media {args.media}")
    if args.command == "status":
        show_status(printer)
        return 0

    source = (
        pattern(args.pattern, args.width, args.height, args.feed_axis)
        if args.command == "test"
        else args.image
    )
    start = perf_counter()
    job = printer.prepare(source)
    elapsed = perf_counter() - start
    payload = job.payload
    print(f"Preparation {elapsed:.6f} s  Payload {len(payload)} bytes")
    if args.output:
        with args.output.open("xb") as output:
            output.write(payload)
        print(f"Saved {args.output}")
    if not submit:
        return 0

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Printing requires an interactive terminal")
    if input("Type PRINT to submit this job once: ") != "PRINT":
        print("Cancelled")
        return 1
    try:
        show_status(printer)
    except prent.StatusUnavailableError:
        print("Status unavailable")
    start = perf_counter()
    try:
        result = printer.submit(job)
    finally:
        print(f"Submission {perf_counter() - start:.6f} s")
    print("Outcome", result.outcome)
    if result.detail:
        print(result.detail, file=sys.stderr)
    return 0 if result.outcome in (prent.PrintOutcome.SENT, prent.PrintOutcome.PRINTED) else 1


def main(argv: list[str] | None = None) -> int:
    try:
        return run(arguments(argv))
    except (prent.PrentError, ValueError, OSError, OverflowError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Interrupted. Check the printer before submitting again.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
