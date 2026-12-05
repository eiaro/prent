"""A fake driver submission that uses the transport contract, for hardware-independent tests.

:class:`TransmittingSubmitter` plugs into :class:`fake_drivers.FakeDriver` as its ``submitter``.
It shows the intended driver pattern: parse the connection, create one transport through an
injected factory, transmit the payload once through a :class:`~prent.transports.Transmission`,
optionally read a status reply, and classify every failure by the job's submission state.

The status reply is fictional: four bytes, ``DONE`` or ``FAIL``. It encodes no real printer
protocol and says nothing about any real printer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from prent import (
    PreparedJob,
    PrinterCondition,
    PrinterError,
    PrintOutcome,
    PrintResult,
    ProtocolError,
    SubmissionState,
    Support,
    TransportError,
)
from prent.transports import Transmission, TransportFactory, TransportTimeouts, parse_connection

STATUS_SIZE = 4
DONE = b"DONE"
FAIL = b"FAIL"


@dataclass
class TransmittingSubmitter:
    """Submits a job over a transport from *factory*, in chunks of *chunk_size* bytes.

    With ``read_status`` the reply is read when both the model's ``status_reporting`` and the
    transport's ``reading`` are supported; otherwise the outcome is ``SENT`` (D4-SENT).
    """

    factory: TransportFactory
    timeouts: TransportTimeouts = field(default_factory=TransportTimeouts)
    chunk_size: int | None = None
    read_status: bool = False

    def __call__(self, job: PreparedJob, connection: str) -> PrintResult:
        address = parse_connection(connection)  # ConfigurationError: nothing was sent
        transport = self.factory(address, self.timeouts)
        transmission = Transmission(transport, job.payload)
        reply: bytes | None = None
        try:
            with transport:
                while transmission.remaining_bytes:
                    size = self.chunk_size
                    transmission.send(
                        None if size is None else min(size, transmission.remaining_bytes)
                    )
                if self._wants_status(job, transport.capabilities.reading):
                    reply = b""
                    while len(reply) < STATUS_SIZE:
                        reply += transmission.read(STATUS_SIZE - len(reply))
        except TransportError as exc:
            error = transmission.classify(exc)
            if error.submission.may_have_reached_printer:
                return PrintResult(PrintOutcome.UNKNOWN, error.submission, error)
            if error is exc:
                raise
            raise error from exc
        return _outcome(reply)

    def _wants_status(self, job: PreparedJob, reading: Support) -> bool:
        reporting = job.target.model.capabilities.status_reporting
        return self.read_status and reporting.is_supported and reading.is_supported


def _outcome(reply: bytes | None) -> PrintResult:
    completed = SubmissionState.COMPLETED
    if reply is None:
        return PrintResult(PrintOutcome.SENT, completed)
    if reply == DONE:
        return PrintResult(PrintOutcome.PRINTED, completed)
    if reply == FAIL:
        condition = PrinterCondition("fake_error", "the fake printer reported an error")
        error = PrinterError("printer error", submission=completed, conditions=(condition,))
        return PrintResult(PrintOutcome.FAILED, completed, error)
    unknown = ProtocolError(f"unexpected reply {reply!r}", submission=completed)
    return PrintResult(PrintOutcome.UNKNOWN, completed, unknown)
