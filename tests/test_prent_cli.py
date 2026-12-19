from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image
from tools import prent_cli as cli

import prent

RHINO = ["--model", "Rhino 6000", "--media", "9"]
TARGET = [*RHINO, "--connection", "usb://0x0922:0x0016"]


def test_prepare_preserves_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "usb", Mock(side_effect=AssertionError("offline only")))
    source = tmp_path / "asymmetric.png"
    output = tmp_path / "job.bin"
    image = Image.new("1", (73, 21), 1)
    image.putpixel((69, 2), 0)
    image.save(source)
    assert cli.main(["prepare", str(source), *RHINO, "--output", str(output)]) == 0
    expected = prent.Printer(model="Rhino 6000", media="9").prepare(image)
    assert output.read_bytes() == expected.payload
    Image.new("1", (21, 73)).save(source)
    assert cli.main(["prepare", str(source), *RHINO]) == 1


@pytest.mark.parametrize("name", cli.PATTERNS)
def test_patterns(name: str) -> None:
    image = cli.pattern(name, 1025, 50, "x")
    assert image.size == (1025, 50)
    assert image.tobytes() == cli.pattern(name, 1025, 50, "x").tobytes()
    assert image.getpixel((0, 0)) == 0
    if name == "feed":
        assert image.getpixel((10, 49))
        assert not image.getpixel((100, 49))
    if name == "long":
        assert image.getpixel((500, 0))
        assert not image.getpixel((512, 0))


def test_test_command_is_offline_by_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli, "usb", Mock(side_effect=AssertionError("offline only")))
    output = tmp_path / "head.bin"
    args = ["test", "head", "--width", "32", "--height", "100", "--feed-axis", "y"]
    assert cli.main([*args, "--model", "QL-700", "--media", "62", "--output", str(output)]) == 0
    assert output.stat().st_size > 0


def test_usb_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    device = SimpleNamespace(model="Rhino 6000", driver="dymo_rhino_raster", connection="usb://a")
    devices = [SimpleNamespace(model=None, driver=None, connection=None), device]
    discover = Mock(return_value=devices)
    monkeypatch.setattr(cli, "usb", discover)
    selected = Mock()
    monkeypatch.setattr(prent.Printer, "from_discovered", selected)
    args = cli.arguments(["status", "--media", "9", "--timeout", "3"])
    cli.select(args, True)
    discover.assert_called_once_with(3.0)
    selected.assert_called_once_with(device, media="9", timeout=3.0)
    devices.append(SimpleNamespace(model=device.model, driver=device.driver, connection="usb://b"))
    assert cli.main(["status", *RHINO]) == 1
    devices.clear()
    assert cli.main(["status", "--media", "9"]) == 1
    assert selected.call_count == 1


def test_confirmation_and_unknown_outcome(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    printer = Mock()
    printer.model.id = "Rhino 6000"
    printer.prepare.return_value.payload = b"job"
    printer.status.return_value = SimpleNamespace(
        state=prent.PrinterState.READY, message=None, conditions=[], loaded_media=None
    )
    printer.submit.return_value = SimpleNamespace(
        outcome=prent.PrintOutcome.UNKNOWN, detail="interrupted"
    )
    monkeypatch.setattr(prent, "Printer", Mock(return_value=printer))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", Mock(side_effect=["no", "PRINT"]))
    assert cli.main(["print", "input.png", *TARGET]) == 1
    printer.submit.assert_not_called()
    args = ["test", "dense", "--width", "20", "--height", "10", "--print", *TARGET]
    assert cli.main(args) == 1
    printer.submit.assert_called_once_with(printer.prepare.return_value)
    captured = capsys.readouterr()
    for field in ("Preparation", "Payload 3 bytes", "READY", "Submission", "UNKNOWN"):
        assert field in captured.out
    assert "interrupted" in captured.err


def test_piped_confirmation_cannot_print(monkeypatch: pytest.MonkeyPatch) -> None:
    printer = Mock()
    printer.prepare.return_value.payload = b"job"
    monkeypatch.setattr(prent, "Printer", Mock(return_value=printer))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr("builtins.input", Mock(return_value="PRINT"))
    assert cli.main(["print", "input.png", *TARGET]) == 1
    printer.status.assert_not_called()
    printer.submit.assert_not_called()


def test_interrupted_submission_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    printer = Mock()
    printer.prepare.return_value.payload = b"job"
    printer.status.side_effect = prent.StatusUnavailableError("write only")
    printer.submit.side_effect = KeyboardInterrupt
    monkeypatch.setattr(prent, "Printer", Mock(return_value=printer))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", Mock(return_value="PRINT"))
    assert cli.main(["print", "input.png", *TARGET]) == 130
    printer.submit.assert_called_once_with(printer.prepare.return_value)


def test_status_preserves_conditions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    printer = Mock()
    printer.status.return_value = SimpleNamespace(
        state=prent.PrinterState.FAULT,
        message="USB port 30",
        conditions=[
            SimpleNamespace(kind="media_not_ready", field=None, mask=None),
            SimpleNamespace(kind="unknown", field=2, mask=128),
        ],
        loaded_media=None,
    )
    monkeypatch.setattr(prent, "Printer", Mock(return_value=printer))
    assert cli.main(["status", *TARGET]) == 0
    output = capsys.readouterr().out
    assert "media_not_ready" in output
    assert "field=2 mask=0x80" in output
    printer.submit.assert_not_called()
