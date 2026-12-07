"""Fixtures for the opt-in Brother QL hardware suite (issues #25 and #48).

Nothing here runs during an ordinary ``pytest`` invocation: every test in this directory is
marked ``hardware``, which the project configuration deselects. See
``docs/hardware-verification.md`` ("Hardware test suite") for prerequisites and commands.

The harness itself is ``brother_ql_hardware`` (``tests/support/`` in the repository, next to
this file in the portable bundle). This file only connects it to pytest:

- the ``hw_session`` fixture reads the configuration once and knows which tests are selected,
  so that a batch's approval prompt lists exactly the prints that will run;
- the ``run`` fixture starts one recorded run for the test's declared step, after the
  operator has approved its batch;
- a run that did not pass ends as a pytest failure (driver or harness failure) or skip
  (inconclusive, not run); a run whose test raised is recorded as a harness failure;
- in an automatic batch (the smoke test) nothing is asked and every verdict other than pass,
  including inconclusive and not run, is a pytest failure, so that the command's exit status
  alone says PASS or FAIL.

Records go to ``br-hw-log.jsonl`` in ``$PRENT_HW_RESULTS`` (the bundle sets it), otherwise in
``tests/hardware/output/`` (git-ignored).
"""

from __future__ import annotations

import os
from collections.abc import Generator, Iterator
from pathlib import Path

import pytest
from brother_ql_hardware import (
    Console,
    EventLog,
    HardwareConfig,
    HardwareRun,
    RunEnded,
    Session,
    Verdict,
    step_of,
)

OUTPUT = Path(os.environ.get("PRENT_HW_RESULTS") or Path(__file__).parent / "output")
_CALL = pytest.StashKey[pytest.TestReport]()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report: pytest.TestReport = yield
    if report.when == "call":
        item.stash[_CALL] = report
    return report


@pytest.fixture(scope="session")
def hw_session(request: pytest.FixtureRequest) -> Session:
    if request.config.getoption("capture") != "no":
        pytest.fail("hardware tests are interactive: run pytest with -s", pytrace=False)
    try:
        config = HardwareConfig.from_environment()
    except ValueError as exc:
        pytest.fail(str(exc), pytrace=False)
    planned = [step for item in request.session.items if (step := step_of(item)) is not None]
    return Session(config, Console(), EventLog(OUTPUT), planned)


@pytest.fixture
def run(hw_session: Session, request: pytest.FixtureRequest) -> Iterator[HardwareRun]:
    """One recorded run of the requesting test's step, after its batch is approved."""
    step = step_of(request.node)
    if step is None:
        pytest.fail(f"{request.node.name} declares no hardware_step", pytrace=False)
    unavailable = hw_session.unavailable(step.batch)
    if unavailable is not None:
        if step.batch.automatic:
            pytest.fail(f"{step.test_id}: {unavailable}", pytrace=False)
        pytest.skip(f"{step.test_id}: {unavailable}")
    if not hw_session.approve(step.batch):
        pytest.skip(f"{step.test_id}: batch {step.batch.id} not approved by the operator")
    hardware_run = hw_session.start(step)
    yield hardware_run
    if hardware_run.concluded is None:
        report = request.node.stash.get(_CALL, None)
        detail = "the test ended without a verdict"
        if report is not None and report.failed:
            detail = f"the test raised: {str(report.longrepr).strip().splitlines()[-1]}"
        hardware_run.harness_error(detail)


@pytest.hookimpl(wrapper=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> Generator[None, object, object]:
    """Turn a :class:`RunEnded` verdict into a pytest failure or skip."""
    try:
        return (yield)
    except RunEnded as exc:
        ended = exc  # handled below, outside the except block, to keep the report short
    message = f"{ended.verdict.value.upper()}: " + "; ".join(ended.reasons)
    step = step_of(pyfuncitem)
    automatic = step is not None and step.batch.automatic
    if automatic or ended.verdict in (Verdict.DRIVER_FAILURE, Verdict.HARNESS_FAILURE):
        pytest.fail(message, pytrace=False)
    pytest.skip(message)
