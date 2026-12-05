"""Printer configuration and identity (TC-ID-01, TC-ID-03, TC-CN-04)."""

import pytest

from prent import ConfigurationError, PrinterConfig

VALID = {
    "driver": "brother",
    "model": "QL-820NWB",
    "media": "62",
    "connection": "tcp://192.168.1.100:9100",
}


def make(**overrides: object) -> PrinterConfig:
    return PrinterConfig(**{**VALID, **overrides})  # type: ignore[arg-type]


def test_values_are_kept_verbatim() -> None:
    """TC-ID-01, TC-ID-03, TC-CN-04: identifiers and connection string are not reformatted."""
    config = make(connection="usb://0x04f9:0x209d/000F1Z401370", media="62red")
    assert config.model == "QL-820NWB"
    assert config.media == "62red"
    assert config.connection == "usb://0x04f9:0x209d/000F1Z401370"


def test_identifiers_are_case_sensitive() -> None:
    """TC-ID-01: compared exactly and case-sensitively."""
    assert make(model="QL-700") != make(model="ql-700")


@pytest.mark.parametrize(
    "overrides",
    [
        {"driver": ""},
        {"driver": "Brother"},
        {"driver": "brother-ql"},
        {"driver": "1brother"},
        {"model": ""},
        {"model": " QL-700"},
        {"media": "62 "},
        {"media": 62},
        {"connection": ""},
        {"connection": "tcp://host\n"},
        {"connection": None},
    ],
)
def test_invalid_configuration_is_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError):
        make(**overrides)


def test_config_is_immutable() -> None:
    config = make()
    with pytest.raises(AttributeError):
        config.media = "29"  # type: ignore[misc]


def test_config_requires_keywords() -> None:
    with pytest.raises(TypeError):
        PrinterConfig("brother", "QL-700", "62", "file:///dev/usb/lp0")  # type: ignore[call-arg]
