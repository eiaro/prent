"""Brother QL status packets and print-job evidence (issue #43).

Implemented from docs/reference/brother-ql/status-and-transports.md §1-§2, which summarises the
manufacturer's references (V6 §4 p.13-17; QL800 p.26-31; QL1100 p.26-31). Apart from the QL-700
observations recorded in docs/reference/hardware-verification.md (issue #46), nothing here is
verified on hardware (BR-HW03, BR-HW06).

- :func:`decode_status_packet` checks only the print-head mark, the size and the fixed ``B``
  (bytes 0-2) and the 32-byte length; reserved and "not set" bytes are never checked (BR-Q15).
- :func:`error_conditions` turns every set error bit into one :class:`PrinterCondition`, with
  the meaning the model's own reference gives the bit. A bit that reference does not define
  (including bits marked "not used", BR-C15) becomes an ``unknown_error_<byte>_bit_<bit>``
  condition: it is reported, never dropped (TC-ST-03). Where a bit's meaning is established on
  hardware for one model, :data:`HARDWARE_ERROR_2` gives it for that model only (issue #46).
- :func:`printer_conditions` adds to them the conditions a status reply establishes without an
  error bit: the absent-media signature, for models in :data:`ABSENT_MEDIA_VERIFIED_MODELS`.
- :class:`PacketReader` assembles packets from reads of any size and rejects a stream that
  does not start with a packet header: it never skips bytes to find one.
- :class:`JobEvidence` collects the packets that follow a job and decides what they establish
  (status-and-transports.md §2): a printer error, or completion of every page (each page's
  "printing completed", then the return to the receiving state after the last one), or
  neither.
- :func:`job_result` turns that evidence into a :class:`~prent.core.jobs.PrintResult`.
  Completion yields ``PRINTED`` only for a model in :data:`COMPLETION_VERIFIED_MODELS`, whose
  evidence rule is qualified on hardware over USB (D4-PRT; the QL-700 since issue #49). For every
  other model a job whose completion evidence arrived is ``SENT``.

The package's driver decides which connections carry status and when to read them.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

from prent.core.exceptions import PrinterError, ProtocolError
from prent.core.jobs import PrintResult
from prent.core.media import MediaForm
from prent.core.outcomes import PrintOutcome, SubmissionState
from prent.core.status import PrinterCondition, PrinterState, PrinterStatus, ReportedMedia
from prent.core.support import Support
from prent.drivers.brother_ql_raster.identifiers import (
    BRO_QL800_R101,
    BRO_QL1100_R100,
    BRO_QL_V6,
)
from prent.drivers.brother_ql_raster.models import BrotherModel

__all__ = [
    "ABSENT_MEDIA_VERIFIED_MODELS",
    "COMPLETION_VERIFIED_MODELS",
    "HARDWARE_ERROR_2",
    "PACKET_SIZE",
    "JobEvidence",
    "Notification",
    "PacketReader",
    "Phase",
    "StatusPacket",
    "StatusType",
    "completion_support",
    "count_pages",
    "decode_status_packet",
    "error_conditions",
    "job_result",
    "media_absent",
    "printer_conditions",
    "printer_status",
]

PACKET_SIZE = 32
"""Every status packet is 32 bytes (§1)."""

_HEADER = b"\x80\x20\x42"  # print head mark, size 20h, fixed "B" (§1)

COMPLETION_VERIFIED_MODELS: frozenset[str] = frozenset({"QL-700"})
"""Models whose completion evidence over USB is verified on hardware (BR-HW06, D4-PRT).

For these, complete evidence without an error (:attr:`JobEvidence.complete`) is ``PRINTED``.
Status, and so completion evidence, is read only over USB, so this qualifies nothing over TCP or
a device file. A model is added only with a recorded hardware result for it:

- ``QL-700``: issue #49, from the issue #25 and #47 runs and the passing smoke test of
  2026-12-07 (docs/reference/hardware-verification.md, "QL-700 USB completion")."""


class StatusType(enum.IntEnum):
    """Byte 18, the reason the packet was sent (§1.4)."""

    REPLY = 0x00
    """Reply to a status request (``ESC i S``)."""
    PRINTING_COMPLETED = 0x01
    ERROR_OCCURRED = 0x02
    TURNED_OFF = 0x04
    """Newer references only."""
    NOTIFICATION = 0x05
    PHASE_CHANGE = 0x06


class Phase(enum.IntEnum):
    """Byte 19, the phase type (§1.5)."""

    RECEIVING = 0x00
    """Waiting to receive (phase number 0000h)."""
    PRINTING = 0x01


class Notification(enum.IntEnum):
    """Byte 22, the notification number (§1.6)."""

    NOT_AVAILABLE = 0x00
    COOLING_STARTED = 0x03
    COOLING_FINISHED = 0x04


@dataclass(frozen=True, slots=True)
class StatusPacket:
    """One 32-byte status packet, kept whole. Fields are read from it on access; values the
    references do not define are kept as numbers (``status_type`` and friends are ``int``)."""

    raw: bytes

    @property
    def series_code(self) -> int:
        """Byte 3 (§1.1)."""
        return self.raw[3]

    @property
    def model_code(self) -> int:
        """Byte 4 (§1.1)."""
        return self.raw[4]

    @property
    def error_information_1(self) -> int:
        """Byte 8, a bit field (§1.2)."""
        return self.raw[8]

    @property
    def error_information_2(self) -> int:
        """Byte 9, a bit field (§1.2)."""
        return self.raw[9]

    @property
    def media_width_mm(self) -> int:
        """Byte 10 (§1.3)."""
        return self.raw[10]

    @property
    def media_type(self) -> int:
        """Byte 11; its values differ per family (§1.3, BR-C16)."""
        return self.raw[11]

    @property
    def mode(self) -> int:
        """Byte 15: the last ``ESC i M`` value on the newer references; reserved on V6."""
        return self.raw[15]

    @property
    def media_length_mm(self) -> int:
        """Byte 17 (§1.3)."""
        return self.raw[17]

    @property
    def status_type(self) -> int:
        """Byte 18 (§1.4); compare with :class:`StatusType`."""
        return self.raw[18]

    @property
    def phase(self) -> int:
        """Byte 19 (§1.5); compare with :class:`Phase`."""
        return self.raw[19]

    @property
    def phase_number(self) -> int:
        """Bytes 20-21, high byte first (§1.5)."""
        return int.from_bytes(self.raw[20:22], "big")

    @property
    def notification(self) -> int:
        """Byte 22 (§1.6); compare with :class:`Notification`."""
        return self.raw[22]


def decode_status_packet(data: bytes) -> StatusPacket:
    """Check and wrap one status packet.

    Raises:
        ProtocolError: (``submission=NOT_STARTED``; decoding sends nothing) if *data* is not
            32 bytes starting with ``80 20 42``.
    """
    if type(data) is not bytes or len(data) != PACKET_SIZE or not data.startswith(_HEADER):
        raise ProtocolError(
            f"not a Brother QL status packet: {_describe(data)}",
            submission=SubmissionState.NOT_STARTED,
        )
    return StatusPacket(data)


class PacketReader:
    """Assembles status packets from reads of any size (fragments or several packets).

    A stream that does not start with a packet header is rejected at the first wrong byte;
    the reader never skips bytes to resynchronise, because the bytes it would skip could be an
    error report.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()

    @property
    def pending(self) -> int:
        """Bytes of an incomplete packet received so far."""
        return len(self._buffer)

    def feed(self, data: bytes) -> list[StatusPacket]:
        """Add *data*; return every packet it completes, in order.

        Raises:
            ProtocolError: (``NOT_STARTED``) if the bytes cannot start a packet. The reader is
                then unusable: the stream cannot be trusted.
        """
        self._buffer += data
        packets: list[StatusPacket] = []
        while self._buffer:
            head = bytes(self._buffer[: len(_HEADER)])
            if not _HEADER.startswith(head):
                found = _describe(bytes(self._buffer[:PACKET_SIZE]))
                self._buffer.clear()
                raise ProtocolError(
                    f"malformed status data from the printer: {found} does not start with "
                    f"{_HEADER.hex(' ')}",
                    submission=SubmissionState.NOT_STARTED,
                )
            if len(self._buffer) < PACKET_SIZE:
                break
            packets.append(StatusPacket(bytes(self._buffer[:PACKET_SIZE])))
            del self._buffer[:PACKET_SIZE]
        return packets


# -- Error conditions (§1.2) ----------------------------------------------------------------

_DESCRIPTIONS = {
    "no_media": "No media is loaded.",
    "end_of_media": "The end of the die-cut label roll was reached.",
    "cutter_jam": "The cutter is jammed.",
    "printer_in_use": "The printer is in use.",
    "printer_turned_off": "The printer was turned off.",
    "fan_error": "The cooling fan does not work.",
    "replace_media": "The loaded media does not match the job; replace the media.",
    "expansion_buffer_full": "The printer's expansion buffer is full.",
    "communication_error": "A communication error occurred.",
    "cover_open": "The cover is open.",
    "feed_error": "The media cannot be fed; it may have run out.",
    "system_error": "A printer system error occurred.",
    "unspecified_error": "The printer reported an error without details.",
}

# bit -> code, per reference. Bits a reference marks "not used" are absent: they are reported
# as unknown conditions (BR-Q15).
_ERROR_1 = {
    BRO_QL_V6: {
        0: "no_media",
        1: "end_of_media",
        2: "cutter_jam",
        4: "printer_in_use",
        7: "fan_error",
    },
    BRO_QL800_R101: {
        0: "no_media",
        1: "end_of_media",
        2: "cutter_jam",
        4: "printer_in_use",
        5: "printer_turned_off",
    },
    BRO_QL1100_R100: {0: "no_media", 2: "cutter_jam", 5: "printer_turned_off"},
}
_NEWER_ERROR_2 = {
    0: "replace_media",
    1: "expansion_buffer_full",
    2: "communication_error",
    4: "cover_open",
    6: "feed_error",
    7: "system_error",
}
_ERROR_2 = {
    BRO_QL_V6: {2: "communication_error", 4: "cover_open", 6: "feed_error", 7: "system_error"},
    BRO_QL800_R101: _NEWER_ERROR_2,
    BRO_QL1100_R100: _NEWER_ERROR_2,
}
HARDWARE_ERROR_2: dict[str, dict[int, str]] = {
    # BR-C15, BR-HW03-WRONGMEDIA (issue #46): a QL-700 over USB set error information 2 bit 0
    # when a 29 mm job was sent with 62 mm media loaded. V6 marks the bit "not used" but its
    # ESC i z text links it to wrong media; the other V6 models are not observed.
    "QL-700": {0: "replace_media"},
}
"""Error information 2 bits whose meaning is established on hardware for one model, keyed by
model identifier. They take precedence over the model's reference and apply to that model
only: a model with a similar name or the same reference is not covered."""

# Undefined bits with something on record about them.
_UNKNOWN_HINTS = {
    # BR-C15: V6 marks the bit "not used", but its ESC i z text links it to wrong media.
    (BRO_QL_V6, 2, 0): " The reference may use it for media that does not match the job.",
}

# Media type byte per reference (§1.3, BR-C16).
_MEDIA_FORMS = {
    BRO_QL_V6: {0x0A: MediaForm.CONTINUOUS, 0x0B: MediaForm.DIE_CUT},
    BRO_QL800_R101: {0x4A: MediaForm.CONTINUOUS, 0x4B: MediaForm.DIE_CUT},
    BRO_QL1100_R100: {0x0A: MediaForm.CONTINUOUS, 0x0B: MediaForm.DIE_CUT},
}
_NO_MEDIA = 0x00

ABSENT_MEDIA_VERIFIED_MODELS: frozenset[str] = frozenset({"QL-700"})
"""Models for which a status reply with the absent-media signature (:func:`media_absent`) is
established on hardware to mean that no media is loaded, while both error information bytes
are zero (BR-HW03-NOMEDIA, issue #46). For them :func:`printer_conditions` reports
``no_media``; for every other model the signature only means that no media is reported."""


def _reference(model: BrotherModel) -> str:
    reference = model.family.reference
    if reference not in _ERROR_1:
        # Every catalogued model has one of the three references; a new one needs its tables.
        raise ValueError(f"no status tables for reference {reference!r} of {model.identifier}")
    return reference


def _condition(code: str) -> PrinterCondition:
    return PrinterCondition(code, _DESCRIPTIONS[code])


def error_conditions(packet: StatusPacket, model: BrotherModel) -> tuple[PrinterCondition, ...]:
    """The error conditions *packet* reports for *model*, in bit order: error information 1,
    then 2.

    Every set bit is reported: with the meaning established on hardware for the model
    (:data:`HARDWARE_ERROR_2`), else the meaning the model's reference gives it, or as
    ``unknown_error_<byte>_bit_<bit>``. An "error occurred" packet without a set bit gives
    ``unspecified_error``, and a "turned off" packet ``printer_turned_off``, so neither is
    lost.
    """
    reference = _reference(model)
    error_2 = _ERROR_2[reference] | HARDWARE_ERROR_2.get(model.identifier, {})
    found: list[PrinterCondition] = []
    for byte, value, table in (
        (1, packet.error_information_1, _ERROR_1[reference]),
        (2, packet.error_information_2, error_2),
    ):
        for bit in range(8):
            if not value & (1 << bit):
                continue
            code = table.get(bit)
            if code is not None:
                found.append(_condition(code))
                continue
            hint = _UNKNOWN_HINTS.get((reference, byte, bit), "")
            found.append(
                PrinterCondition(
                    f"unknown_error_{byte}_bit_{bit}",
                    f"The printer set error information {byte}, bit {bit}, which its reference "
                    f"does not define.{hint}",
                )
            )
    codes = {condition.code for condition in found}
    if packet.status_type == StatusType.TURNED_OFF and "printer_turned_off" not in codes:
        found.append(_condition("printer_turned_off"))
    elif packet.status_type == StatusType.ERROR_OCCURRED and not found:
        found.append(_condition("unspecified_error"))
    return tuple(found)


def media_absent(packet: StatusPacket) -> bool:
    """Whether *packet* has the absent-media signature: media type ``00h`` ("no media", §1.3)
    with media width and length both 0.

    A media type of ``00h`` with a non-zero width or length is not this signature: it is media
    the driver cannot identify, reported as such.
    """
    return packet.media_type == _NO_MEDIA and packet.media_width_mm == packet.media_length_mm == 0


def printer_conditions(packet: StatusPacket, model: BrotherModel) -> tuple[PrinterCondition, ...]:
    """The error conditions *packet* establishes for *model* as the printer's current status:
    :func:`error_conditions`, preceded by ``no_media`` for a reply to a status request with the
    absent-media signature from a model in :data:`ABSENT_MEDIA_VERIFIED_MODELS`, when no error
    bit already reports it.

    Used for status queries and the check before a job. The evidence after a job uses
    :func:`error_conditions` alone: the absent-media signature is established only for replies.
    """
    found = error_conditions(packet, model)
    if (
        packet.status_type == StatusType.REPLY
        and model.identifier in ABSENT_MEDIA_VERIFIED_MODELS
        and media_absent(packet)
        and not any(condition.code == "no_media" for condition in found)
    ):
        found = (_condition("no_media"), *found)
    return found


def _notices(packet: StatusPacket) -> tuple[PrinterCondition, ...]:
    value = packet.notification
    if value == Notification.NOT_AVAILABLE:
        return ()
    if value == Notification.COOLING_STARTED:
        return (PrinterCondition("cooling", "The print head is cooling; printing is paused."),)
    if value == Notification.COOLING_FINISHED:
        return (PrinterCondition("cooling_finished", "Cooling has finished."),)
    return (
        PrinterCondition(
            f"unknown_notification_{value:02x}",
            f"The printer sent notification {value:02X}h, which its reference does not define.",
        ),
    )


def _media(packet: StatusPacket, model: BrotherModel) -> ReportedMedia | None:
    if media_absent(packet):
        return None
    return ReportedMedia(
        form=_MEDIA_FORMS[_reference(model)].get(packet.media_type),
        width_mm=packet.media_width_mm,
        length_mm=packet.media_length_mm,
    )


_STATES: dict[int, PrinterState] = {
    Phase.RECEIVING: PrinterState.IDLE,
    Phase.PRINTING: PrinterState.PRINTING,
}


def printer_status(packet: StatusPacket, model: BrotherModel) -> PrinterStatus:
    """*packet* as a protocol-independent :class:`PrinterStatus` for *model*.

    Media sizes are the printer's own values, which differ from the nominal size for some media
    (for example 103 mm media reports 104, §1.3); they are not mapped to media identifiers.
    ``media`` is ``None`` for the absent-media signature (:func:`media_absent`); media of a type
    the model's reference does not define, including type ``00h`` with a size, is reported with
    ``form=None``. ``errors`` are :func:`printer_conditions`.
    """
    state = _STATES.get(packet.phase, PrinterState.UNKNOWN)
    return PrinterStatus(
        printer_conditions(packet, model),
        state=state,
        media=_media(packet, model),
        notices=_notices(packet),
        raw=packet.raw,
    )


# -- Print-job evidence (§2) ----------------------------------------------------------------

_ESC = 0x1B
_ESC_I_LENGTHS = {  # ESC i <letter>: whole command length (raster-protocol.md §1.2, §2)
    0x61: 4,  # ESC i a n
    0x21: 4,  # ESC i ! n
    0x7A: 13,  # ESC i z n1..n10
    0x4D: 4,  # ESC i M n
    0x41: 4,  # ESC i A n
    0x4B: 4,  # ESC i K n
    0x64: 5,  # ESC i d n1 n2
}


def count_pages(payload: bytes) -> int | None:
    """The number of pages in an encoded raster job, or ``None`` if *payload* is not a job of
    the documented structure (raster-protocol.md §1, §8, §9).

    Walks the commands by their lengths, so raster data is never mistaken for a command: the
    invalidate run and ``ESC @``, then per page its control codes, ``M n``, ``g 00 n`` lines
    with their *n* data bytes and ``Z`` lines, ended by ``0C`` (more pages follow) or ``1A``
    (the last page). Only ``ESC i a`` may follow the final ``1A``.
    """
    index, end = 0, len(payload)
    while index < end and payload[index] == 0:
        index += 1
    if payload[index : index + 2] != b"\x1b\x40":
        return None
    index += 2
    pages = 0
    while index < end:
        byte = payload[index]
        if byte == _ESC:
            if payload[index + 1 : index + 2] != b"\x69":
                return None
            length = _ESC_I_LENGTHS.get(payload[index + 2] if index + 2 < end else -1)
            if length is None:
                return None
            index += length
        elif byte == 0x4D:  # M n: select compression
            index += 2
        elif byte == 0x67:  # g 00 n d1..dn
            if index + 3 > end:
                return None
            index += 3 + payload[index + 2]
        elif byte == 0x5A:  # Z
            index += 1
        elif byte == 0x0C:
            pages += 1
            index += 1
        elif byte == 0x1A:
            pages += 1
            rest = payload[index + 1 :]
            if rest and not (len(rest) == 4 and rest.startswith(b"\x1b\x69\x61")):
                return None
            return pages
        else:
            return None
    return None


class JobEvidence:
    """What the status packets received after a job establish about it.

    Feed it, in order, only the packets that arrived after the printer's reply to the status
    request sent before the job: packets queued before that reply belong to earlier activity
    and must not be attributed to the job. It then reports:

    - :attr:`errors`: the first packet with an error condition ends the job as failed. What
      the printer then keeps of the job is not established: the references show it discarding
      received data only for the errors in their examples (§2), and this is not observed on
      hardware, so no buffer clearing is assumed (architecture decision 59);
    - :attr:`complete`: the printer reported "printing completed" once for each of the job's
      *pages* pages and then returned to the receiving state. Not proof of physical completion
      (§2 consequences 1-3);
    - :attr:`inconsistent`: more "printing completed" packets than pages arrived, so the
      packets cannot be attributed to this job reliably.

    Any of these finishes the evidence; later packets are recorded in :attr:`unrelated`, as
    are replies to status requests and status types the references do not define. Notifications
    such as cooling are recorded in :attr:`notices`.

    Raises:
        ValueError: if *pages* is not a positive ``int``.
    """

    def __init__(self, model: BrotherModel, pages: int) -> None:
        value: object = pages
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"pages must be a positive int, got {pages!r}")
        self._model = model
        self.pages = pages
        self.pages_completed = 0
        self.errors: tuple[PrinterCondition, ...] = ()
        self.complete = False
        self.inconsistent = False
        self.notices: list[PrinterCondition] = []
        self.unrelated: list[StatusPacket] = []

    @property
    def model(self) -> BrotherModel:
        """The model the packets are decoded for."""
        return self._model

    @property
    def finished(self) -> bool:
        """``True`` once the evidence is settled; later packets cannot change it."""
        return bool(self.errors) or self.complete or self.inconsistent

    def observe(self, packet: StatusPacket) -> None:
        """Take the next packet into account."""
        if self.finished:
            self.unrelated.append(packet)
            return
        conditions = error_conditions(packet, self._model)
        if conditions:
            self.errors = conditions
            return
        kind = packet.status_type
        if kind == StatusType.PRINTING_COMPLETED:
            self.pages_completed += 1
            if self.pages_completed > self.pages:
                self.inconsistent = True
        elif kind == StatusType.PHASE_CHANGE:
            if packet.phase == Phase.RECEIVING and self.pages_completed == self.pages:
                self.complete = True
        elif kind == StatusType.NOTIFICATION:
            self.notices.extend(_notices(packet))
        else:
            self.unrelated.append(packet)


def completion_support(model: BrotherModel) -> Support:
    """Whether completion evidence yields ``PRINTED`` for *model*: ``SUPPORTED`` only for a
    model in :data:`COMPLETION_VERIFIED_MODELS`, otherwise ``UNKNOWN`` (D4-PRT, BR-HW06)."""
    if model.identifier in COMPLETION_VERIFIED_MODELS:
        return Support.SUPPORTED
    return Support.UNKNOWN


def job_result(
    evidence: JobEvidence, *, submission: SubmissionState = SubmissionState.COMPLETED
) -> PrintResult:
    """The outcome of a job from the status evidence that followed the start of its
    transmission.

    - A printer error: ``FAILED``, with a :class:`~prent.core.exceptions.PrinterError`
      carrying the conditions. Pages already reported completed may have printed.
    - Completion of every page: ``PRINTED`` if :func:`completion_support` is ``SUPPORTED`` for
      the model, otherwise ``SENT``.
    - Anything else (no evidence yet, or inconsistent evidence): ``SENT``.

    *submission* is ``COMPLETED`` (the default) for a completely transmitted job, or
    ``INTERRUPTED`` for a job whose transmission was stopped by a printer error reported while
    it was being sent (issue #47): only an error result is possible then.

    A failure of the status communication itself is the driver's concern (``UNKNOWN``).

    Raises:
        ValueError: if *submission* is ``INTERRUPTED`` without an error in *evidence*, or is
            ``NOT_STARTED``.
    """
    completed = SubmissionState.COMPLETED
    if submission is not completed and (
        submission is not SubmissionState.INTERRUPTED or not evidence.errors
    ):
        raise ValueError(
            f"a job result from status evidence needs submission COMPLETED, or INTERRUPTED with "
            f"a printer error; got {submission!r}"
        )
    if evidence.errors:
        listed = "; ".join(condition.description for condition in evidence.errors)
        when, after = "after receiving the job", ""
        if submission is not completed:
            when = "while the job was being sent, so the rest of the job was not sent"
            after = (
                ". What the printer kept of the job is not known; check its status before "
                "printing again"
            )
        error = PrinterError(
            f"the printer reported an error {when} ({evidence.pages_completed} of "
            f"{evidence.pages} pages reported completed before it): {listed}{after}",
            submission=submission,
            conditions=evidence.errors,
        )
        return PrintResult(PrintOutcome.FAILED, submission, error)
    if evidence.complete and completion_support(evidence.model) is Support.SUPPORTED:
        return PrintResult(PrintOutcome.PRINTED, completed)
    return PrintResult(PrintOutcome.SENT, completed)


def _describe(data: object) -> str:
    if isinstance(data, bytes | bytearray):
        shown = bytes(data[:PACKET_SIZE]).hex(" ")
        return f"{len(data)} bytes ({shown})" if data else "0 bytes"
    return repr(data)
