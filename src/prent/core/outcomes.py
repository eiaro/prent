"""Print outcomes and submission certainty.

These enums have no dependencies so that the exception hierarchy can use them.
"""

from __future__ import annotations

import enum

__all__ = ["PrintOutcome", "SubmissionState"]


class PrintOutcome(enum.StrEnum):
    """What Prent can honestly say about a print job after it was handled.

    Successful transmission is never evidence of physical printing (AGENTS.md §11).
    """

    SENT = "sent"
    """All data was transmitted. Physical printing is not confirmed."""

    PRINTED = "printed"
    """The printer gave sufficient evidence that the job completed."""

    FAILED = "failed"
    """A known failure occurred. Partial physical output is possible if data was transmitted."""

    UNKNOWN = "unknown"
    """The physical outcome cannot be determined reliably."""


class SubmissionState(enum.StrEnum):
    """How far transmission of a job got, as far as Prent can determine.

    This separates failures before submission (nothing reached the printer, so the job
    certainly did not print) from failures during or after submission (it may have printed).
    """

    NOT_STARTED = "not_started"
    """No job data was transmitted. The job did not print."""

    INTERRUPTED = "interrupted"
    """Transmission may have begun but was not confirmed complete. The printer may have
    received none, some or all of the data."""

    COMPLETED = "completed"
    """All job data was transmitted."""

    @property
    def may_have_reached_printer(self) -> bool:
        """``True`` unless it is certain that no job data reached the printer."""
        return self is not SubmissionState.NOT_STARTED
