from __future__ import annotations

import io
import socket
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image

import prent


def test_native_catalog_and_errors() -> None:
    assert len(prent.models()) == 30
    assert prent.__version__ == sys.modules["prent._native"].__version__
    assert prent.list_drivers() == (
        "brother_ptouch_raster",
        "brother_ql_raster",
        "dymo_rhino_raster",
    )
    profile = prent.model("QL-700")
    assert profile.manufacturer == "Brother"
    assert prent.PrintOption.COPIES in profile.capabilities.selectable_options
    assert profile.capabilities.resolutions[0] == prent.Resolution(300, 300)
    assert prent.media("QL-700", prent.MediaSpec.catalog("62")).dimensions.width_um == 62000
    assert any(stock.identifier == "62" for stock in prent.media("QL-700"))
    with pytest.raises(prent.UnsupportedModelError, match="invented"):
        prent.model("invented")
    with pytest.raises(prent.UnsupportedMediaError, match="123"):
        prent.media("QL-700", "123")
    with pytest.raises(prent.ConfigurationError, match="timeout"):
        prent.Printer(model="QL-700", media="62", timeout=float("nan"))


def test_ptouch_firmware_finishing() -> None:
    printer = prent.Printer(model="PT-P300BT", media="9")
    image = Image.new("1", (160, 50), 1)
    assert prent.model("PT-P300BT").capabilities.resolutions == [prent.Resolution(180, 180)]
    baseline = printer.prepare(image)
    assert baseline.options.trim_marks
    assert baseline.options.final_feed
    assert baseline.options.cut is None
    assert baseline.options.half_cut is None
    for option, offset in [
        (prent.PrintOptions(trim_marks=False), 126),
        (prent.PrintOptions(final_feed=False), 122),
    ]:
        expected = bytearray(baseline.payload)
        expected[offset] = 0
        assert printer.prepare(image, option).payload == expected
    with pytest.raises(prent.UnsupportedCapabilityError):
        printer.prepare(image, prent.PrintOptions(cut=prent.CutMode.END_OF_JOB))
    with pytest.raises(prent.UnsupportedCapabilityError):
        prent.Printer(model="QL-700", media="62").prepare(image, prent.PrintOptions(half_cut=True))


def test_paths_pillow_modes_and_encoded_bytes(tmp_path: Path) -> None:
    printer = prent.Printer(model="QL-700", media="62")
    path = tmp_path / "label.png"
    source = Image.new("L", (7, 9), 0)
    source.putpixel((1, 4), 255)
    source.save(path)
    payload = printer.prepare(path).payload
    assert payload.startswith(bytes(200) + b"\x1b@")
    assert payload.endswith(b"\x1a")
    assert printer.prepare(path.read_bytes()).payload == payload
    for mode in ("1", "L", "RGB", "RGBA"):
        assert printer.prepare(source.convert(mode)).payload == payload
    transparent = Image.new("RGBA", (7, 9), (255, 0, 0, 0))
    assert (
        printer.prepare(transparent).payload == printer.prepare(Image.new("1", (7, 9), 1)).payload
    )
    with pytest.raises(prent.ImageValidationError):
        printer.prepare(b"not an image")
    with pytest.raises(prent.ConfigurationError, match="image exceeds"):
        printer.prepare(Image.new("RGB", (900, 1)))


def test_prepared_job_pages_options_and_compatibility() -> None:
    printer = prent.Printer(model="QL-820NWB", media="62red")
    black = Image.new("RGB", (10, 10))
    red = Image.new("RGB", (10, 10), "red")
    job = printer.prepare_pages((black, red), prent.PrintOptions(copies=2))
    assert job.model_id == "QL-820NWB"
    assert job.media.identifier == "62red"
    assert job.options.color == prent.ColorMode.TWO_COLOR
    assert job.options.copies == 2
    assert len(job.page_ends) == 4
    assert [job.payload[end - 1] for end in job.page_ends] == [12, 12, 12, 26]
    assert job.payload[: job.page_ends[0]] != job.payload[job.page_ends[0] : job.page_ends[1]]
    other = prent.Printer(model="QL-700", media="62")
    with pytest.raises(prent.PreparedJobError):
        other.print(job)
    with pytest.raises(prent.UnsupportedCapabilityError):
        other.prepare(black, prent.PrintOptions(color=prent.ColorMode.TWO_COLOR))


def test_tcp_print_status_and_discovery_release_the_gil() -> None:
    image = Image.new("RGB", (5, 10))
    with socket.create_server(("127.0.0.1", 0)) as listener, ThreadPoolExecutor(1) as worker:
        listener.settimeout(3)
        port = listener.getsockname()[1]
        uri = f"tcp://127.0.0.1:{port}"
        printer = prent.Printer(model="QL-700", connection=uri, media="62", timeout=2)
        job = printer.prepare(image)

        devices = prent.discover(
            transport="tcp", network="127.0.0.1/32", timeout=1, ports=[port], mdns=False
        )
        assert len(devices) == 1
        assert devices[0].connection == uri
        assert devices[0].model is None
        assert devices[0].evidence == [{"source": "open_tcp_port"}]
        with pytest.raises(prent.ConfigurationError, match="no identified usable endpoint"):
            prent.Printer.from_discovered(devices[0], media="62")
        probe, _ = listener.accept()
        with probe:
            assert probe.recv(1) == b""

        def server() -> bytes:
            stream, _ = listener.accept()
            with stream:
                stream.settimeout(3)
                with stream.makefile("rb") as source:
                    return source.read()

        joined = worker.submit(server)
        result = printer.print(job)
        assert result.outcome == prent.PrintOutcome.SENT
        assert result.detail is None
        assert joined.result(timeout=4) == job.payload

        def reply() -> None:
            stream, _ = listener.accept()
            with stream:
                stream.settimeout(3)
                with stream.makefile("rb") as request:
                    assert request.read(3) == b"\x1biS"
                packet = bytearray(32)
                packet[:5] = b"\x80\x20B45"
                stream.sendall(packet)

        status_reply = worker.submit(reply)
        status = printer.status()
        status_reply.result(timeout=4)
        assert status.state == prent.PrinterState.FAULT
        assert status.conditions[0].kind == "no_media"
        assert status.loaded_media is None


def test_disconnected_tcp_submission_has_a_typed_cause() -> None:
    label = Image.new("L", (5, 10))
    with socket.create_server(("127.0.0.1", 0)) as listener, ThreadPoolExecutor(1) as worker:
        listener.settimeout(4)
        port = listener.getsockname()[1]
        printer = prent.Printer(
            model="QL-700", media="62", connection=f"tcp://127.0.0.1:{port}", timeout=2
        )
        job = printer.prepare(label, prent.PrintOptions(copies=1200))

        def disconnect() -> None:
            stream, _ = listener.accept()
            with stream:
                stream.settimeout(3)
                assert stream.recv(1)

        closed = worker.submit(disconnect)
        result = printer.print(job)
        closed.result(timeout=4)
        assert result.outcome == prent.PrintOutcome.UNKNOWN
        assert isinstance(result.detail, prent.AmbiguousSubmissionError)
        assert isinstance(result.detail.__cause__, prent.TransportError)
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()


def test_single_image_direct_print_without_an_endpoint() -> None:
    png = io.BytesIO()
    Image.new("1", (3, 3)).save(png, format="PNG")
    printer = prent.Printer(model="QL-700", media="62")
    with pytest.raises(prent.TransportError, match="connection"):
        printer.print(png.getvalue())


def test_rhino_offline() -> None:
    printer = prent.Printer(model="Rhino 6000", media="9")
    assert prent.model("Rhino 6000").manufacturer == "DYMO"
    assert prent.media("Rhino 6000", "9").dimensions.width_um == 9000
    image = Image.new("L", (2, 50), 255)
    image.putpixel((1, 49), 127)
    job = printer.prepare(image)
    assert job.driver_id == "dymo_rhino_raster"
    assert job.options.threshold == 128
    assert job.payload[44:-138] == b"\x16\x1bB\x0a\x1bD\x01\x16\x20"
    assert printer.prepare(image, prent.PrintOptions(threshold=127)).payload[44:-138] == b"\x16\x16"
    with pytest.raises(prent.UnsupportedCapabilityError):
        printer.prepare(image, prent.PrintOptions(cut=prent.CutMode.END_OF_JOB))
    with pytest.raises(prent.ConfigurationError):
        printer.prepare(Image.new("1", (1, 51)))
