"""Opt-in private v2 comparison. No printer access or fixture extraction."""

import json
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from zipfile import ZipFile

from PIL import Image

import prent
from oem_conformance import require, unpack


def decode(job: bytes, count: int) -> list[int]:
    require(job[:100] == bytes(100), "invalidate")
    require(job[100:109] == b"\x1bia\x01\x1b@\x1biz", "initialization")
    require(job[109:113] == bytes([132, 1, 9, 0]), "media")
    require(int.from_bytes(job[113:117], "little") == count, "column count")
    require(job[117:122] == b"\0\0\x1biK" and job[123:126] == b"\x1biM", "modes")
    require(job[127:134] == b"\x1bid\x1c\0M\x02", "feed and compression")
    pos = 134
    columns = []
    for _ in range(count):
        require(job[pos] == ord("G"), "raster opcode")
        size = int.from_bytes(job[pos + 1 : pos + 3], "little")
        pos += 3
        line = unpack(job[pos : pos + size], 16)
        require(len(line) == 16, "head size")
        columns.append(int.from_bytes(line, "big"))
        pos += size
    require(job[pos:] == b"\x1a", "job end")
    return columns


def replay(server: socket.socket, exchanges: list[dict[str, str]]) -> None:
    with server.accept()[0] as client:
        client.settimeout(5)
        for item in exchanges:
            data = bytes.fromhex(item["data_hex"])
            if item["direction"] == "in":
                client.sendall(data)
            else:
                while data:
                    chunk = client.recv(len(data))
                    require(chunk and data.startswith(chunk), "outgoing exchange mismatch")
                    data = data[len(chunk) :]
        require(not client.recv(1), "unexpected transmission")


def compare(z: ZipFile) -> None:
    manifest = json.loads(z.read("manifest.json"))
    rgb = z.read("capture02/source.rgb")
    for fmt in ("rgb", "png"):
        digest = sha256(z.read(f"capture02/source.{fmt}")).hexdigest()
        require(digest == manifest["capture02"][f"source_{fmt}_sha256"], "source digest")
    image = Image.frombytes("RGB", (160, 50), rgb)
    expected = [
        sum((rgb[(160 * y + x) * 3] == 0) << (88 - y) for y in range(50)) for x in range(160)
    ]
    for name in ("capture01", "capture02", "capture03a", "capture03b"):
        case = manifest[name]
        job = z.read(f"{name}/job.bin")
        require(sha256(job).hexdigest() == case["sha256"], "job digest")
        exchanges = json.loads(z.read(f"{name}/exchanges.json"))
        outgoing = b"".join(
            bytes.fromhex(x["data_hex"]) for x in exchanges if x["direction"] == "out"
        )
        require(outgoing == b"\x1biS" * 2 + job + b"\x1bia\xff", "session framing")
        columns = decode(job, case.get("raster_columns", 160))
        if name == "capture01":
            require(sum(x.bit_count() for x in columns) == 1376, "ink count")
            print(name, "decoded only, original unavailable")
            continue
        require(columns == expected, "source or placement mismatch")
        with socket.socket() as server, ThreadPoolExecutor(1) as pool:
            server.bind(("127.0.0.1", 0))
            server.listen()
            server.settimeout(5)
            printer = prent.Printer(
                model="PT-P300BT",
                media="9",
                connection=f"tcp://127.0.0.1:{server.getsockname()[1]}",
            )
            prepared = printer.prepare(image, prent.PrintOptions(**case["options"]))
            require(prepared.payload == job, f"{name} binary mismatch")
            future = pool.submit(replay, server, exchanges)
            result = printer.submit(prepared)
            future.result()
            require(result.outcome == prent.PrintOutcome.PRINTED and result.detail is None, name)
        print(name, len(job), "bytes identical, all head bits and session verified")


if __name__ == "__main__":
    with ZipFile(sys.argv[1]) as archive:
        compare(archive)
