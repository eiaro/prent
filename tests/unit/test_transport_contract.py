"""Transport contract types: capabilities, timeouts, readability and the factory protocol.

TC-CN-08 (the architectural part: validated, documented timeouts with bounded defaults) and
TC-ST-08 (per-transport reading capability, and its one-way refinement by ``open()``,
decision 43). Enforcement by concrete transports belongs to
their own issues.
"""

import math
from types import TracebackType

import pytest

from prent import ConfigurationError, SubmissionState, Support, UnsupportedCapabilityError
from prent.transports import (
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    DEFAULT_WRITE_TIMEOUT,
    ReadableTransport,
    Transmission,
    Transport,
    TransportCapabilities,
    TransportFactory,
    TransportTimeouts,
    require_readable,
)
from prent.transports.mock import MockTransport, MockTransportFactory

# --- Timeouts ---------------------------------------------------------------------------------


def test_default_timeouts_are_finite_and_documented() -> None:
    """TC-CN-08: no operation is unbounded by default."""
    timeouts = TransportTimeouts()
    assert (timeouts.connect, timeouts.write, timeouts.read) == (5.0, 10.0, 5.0)
    assert (DEFAULT_CONNECT_TIMEOUT, DEFAULT_WRITE_TIMEOUT, DEFAULT_READ_TIMEOUT) == (
        5.0,
        10.0,
        5.0,
    )
    assert all(math.isfinite(value) and value > 0 for value in (5.0, 10.0, 5.0))


def test_timeouts_accept_ints_and_store_floats() -> None:
    timeouts = TransportTimeouts(connect=3, write=0.25, read=30)
    assert (timeouts.connect, timeouts.write, timeouts.read) == (3.0, 0.25, 30.0)
    assert all(type(value) is float for value in (timeouts.connect, timeouts.write, timeouts.read))


@pytest.mark.parametrize("name", ["connect", "write", "read"])
@pytest.mark.parametrize(
    "value", [0, 0.0, -1, -0.5, math.nan, math.inf, -math.inf, True, None, "5", 1j]
)
def test_invalid_timeouts_are_rejected(name: str, value: object) -> None:
    """TC-CN-08: zero, negative, infinite ("wait forever") and non-numeric values are rejected."""
    with pytest.raises(ConfigurationError) as info:
        TransportTimeouts(**{name: value})  # type: ignore[arg-type]
    assert name in str(info.value)


def test_timeouts_are_immutable_and_keyword_only() -> None:
    timeouts = TransportTimeouts()
    with pytest.raises(AttributeError):
        timeouts.read = 1.0  # type: ignore[misc]
    with pytest.raises(TypeError):
        TransportTimeouts(1.0, 2.0, 3.0)  # type: ignore[call-arg]


# --- Capabilities -----------------------------------------------------------------------------


def test_capabilities_default_to_unknown() -> None:
    """Unknown is never represented as supported (AGENTS.md §9)."""
    capabilities = TransportCapabilities()
    assert capabilities.reading is Support.UNKNOWN
    assert capabilities.timeouts is Support.UNKNOWN


@pytest.mark.parametrize("field", ["reading", "timeouts"])
@pytest.mark.parametrize("value", ["supported", True, None])
def test_capabilities_require_support_values(field: str, value: object) -> None:
    with pytest.raises(ConfigurationError):
        TransportCapabilities(**{field: value})  # type: ignore[arg-type]


# --- Readable versus write-only ---------------------------------------------------------------


def test_require_readable_returns_a_readable_transport() -> None:
    transport = MockTransport(reading=Support.SUPPORTED)
    assert require_readable(transport) is transport


@pytest.mark.parametrize("reading", [Support.UNSUPPORTED, Support.UNKNOWN])
def test_require_readable_rejects_write_only_and_unknown(reading: Support) -> None:
    """TC-ST-08: reading is used only where it is established; unknown is not enough."""
    with pytest.raises(UnsupportedCapabilityError) as info:
        require_readable(MockTransport(reading=reading))
    assert info.value.support is reading
    assert info.value.submission is SubmissionState.NOT_STARTED


class WriteOnly:
    """A minimal write-only transport with no read method, to check the protocols."""

    def __init__(self, reading: Support = Support.UNSUPPORTED) -> None:
        self.capabilities = TransportCapabilities(reading=reading, timeouts=Support.SUPPORTED)

    def open(self) -> None: ...

    def write(self, data: bytes | memoryview) -> int:
        return len(data)

    def close(self) -> None: ...

    def __enter__(self) -> "WriteOnly":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


def test_write_only_transports_need_no_read_method() -> None:
    """A transport does not have to support reading."""
    transport = WriteOnly()
    candidate: object = transport
    assert isinstance(candidate, Transport)
    assert not isinstance(candidate, ReadableTransport)
    with pytest.raises(UnsupportedCapabilityError):
        require_readable(transport)


def test_claiming_reading_without_a_read_method_is_a_defect() -> None:
    with pytest.raises(TypeError, match="no read"):
        require_readable(WriteOnly(reading=Support.SUPPORTED))


def test_mock_satisfies_the_protocols() -> None:
    transport: ReadableTransport = MockTransport()
    factory: TransportFactory = MockTransportFactory(MockTransport())
    assert isinstance(transport, Transport)
    assert isinstance(transport, ReadableTransport)
    assert callable(factory)


# --- One-way refinement of reading (decision 43) ----------------------------------------------


class RefinedOnOpen:
    """A minimal transport that learns ``reading`` only in ``open()`` (as USB does)."""

    def __init__(self, reading: Support) -> None:
        self._established = reading
        self.capabilities = TransportCapabilities(timeouts=Support.UNSUPPORTED)
        self.data = b"\x80"

    def open(self) -> None:
        # A new immutable snapshot replaces the old one; timeouts are unchanged.
        self.capabilities = TransportCapabilities(
            reading=self._established, timeouts=self.capabilities.timeouts
        )

    def write(self, data: bytes | memoryview) -> int:
        return len(data)

    def read(self, max_bytes: int) -> bytes:
        return self.data[:max_bytes]

    def close(self) -> None:
        return None

    def __enter__(self) -> "RefinedOnOpen":
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


def test_readability_is_checked_at_call_time_after_open() -> None:
    """Decision 43: require_readable and Transmission.read see the refined capability."""
    transport = RefinedOnOpen(Support.SUPPORTED)
    assert isinstance(transport, ReadableTransport)
    with pytest.raises(UnsupportedCapabilityError):
        require_readable(transport)  # UNKNOWN before open
    with transport:
        assert require_readable(transport) is transport
        transmission = Transmission(transport, b"job")
        transmission.send()
        assert transmission.read(8) == b"\x80"
    assert transport.capabilities.timeouts is Support.UNSUPPORTED


def test_refinement_to_unsupported_rejects_reading_before_job_data() -> None:
    with RefinedOnOpen(Support.UNSUPPORTED) as transport:
        transmission = Transmission(transport, b"job")
        with pytest.raises(UnsupportedCapabilityError) as caught:
            transmission.read(8)
        assert caught.value.submission is SubmissionState.NOT_STARTED
