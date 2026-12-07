"""Write the Brother QL hardware verification report from the recorded runs (issues #25, #48).

Reads ``br-hw-log.jsonl`` (written by the hardware tests) from the results directory and
writes ``br-hw-report.md`` next to it. Sends nothing to any printer. Standard library only, so
it runs in the portable bundle and on the development machine alike. The results directory is
``--results DIR``, else ``$PRENT_HW_RESULTS``, else ``tests/hardware/output/``::

    uv run python tests/hardware/br_hw_report.py                    # every run
    uv run python tests/hardware/br_hw_report.py BR-HW06            # test ids starting so
    uv run python tests/hardware/br_hw_report.py --results D:/hw/results

The report starts with a summary that keeps apart **driver failures** (Prent's behaviour or
the printed result differs from what is expected), **harness failures** (the test harness
itself is wrong, or a run ended without a verdict) and **inconclusive** runs (a precondition
or the intended fault did not hold, or an observation was left open). Details per run follow,
with the status packets received during and after transmission in separate tables. The
report only restates what was recorded; results become verification records only when
transcribed into ``docs/reference/hardware-verification.md`` and reviewed. This is not a pytest
module.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_RESULTS = Path(__file__).parent / "output"
SECTIONS = (
    ("driver-failure", "Driver failures"),
    ("harness-failure", "Test harness failures"),
    ("inconclusive", "Inconclusive"),
    ("not-run", "Not run"),
)
WINDOWS = (
    ("before-job", "Before the job (status request and reply)"),
    ("during-transmission", "During transmission"),
    ("after-transmission", "After transmission"),
)

Run = list[dict[str, Any]]


def _cell(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text.replace("|", "\\|").replace("\n", " ")


def load(log: Path, prefix: str = "") -> dict[str, Run]:
    """The recorded runs whose test id starts with *prefix*, by run id, in log order."""
    runs: dict[str, Run] = defaultdict(list)
    for line in log.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        event = json.loads(line)
        if "run" in event and event.get("test", "").startswith(prefix):
            runs[event["run"]].append(event)
    return dict(runs)


def run_verdict(events: Run) -> tuple[str, list[str]]:
    """The verdict recorded at the end of a run.

    A run without a ``run-end`` ended without a verdict (the process stopped): a harness
    failure. A run recorded before issue #48 has no verdict field: its failures are reported,
    unclassified, as inconclusive.
    """
    ends = [e for e in events if e.get("event") == "run-end"]
    if not ends:
        return "harness-failure", ["the run ended without a verdict (the process stopped)"]
    end = ends[-1]
    if "verdict" in end:
        return str(end["verdict"]), [str(r) for r in end.get("reasons", [])]
    failures = [str(f) for f in end.get("failures", [])]
    if end.get("skipped"):
        return "not-run", [str(end["skipped"])]
    if failures:
        return "inconclusive", ["recorded before issue #48, not classified", *failures]
    return "pass", []


def unresolved(events: list[dict[str, Any]]) -> list[str]:
    """Runs with a print intent but neither a result nor an acknowledgement."""
    settled = {
        e.get("run") for e in events if e.get("event") in ("print-result", "intent-acknowledged")
    }
    return [
        e["run"] for e in events if e.get("event") == "print-intent" and e["run"] not in settled
    ]


def summary(runs: dict[str, Run], all_events: list[dict[str, Any]]) -> list[str]:
    verdicts = {run_id: run_verdict(events) for run_id, events in runs.items()}
    counts: dict[str, int] = defaultdict(int)
    for result, _ in verdicts.values():
        counts[result] += 1
    out = [
        "## Summary",
        "",
        f"{len(runs)} runs: "
        + ", ".join(
            f"{counts[key]} {key}"
            for key in ("pass", "driver-failure", "harness-failure", "inconclusive", "not-run")
        )
        + ".",
        "",
    ]
    for key, title in SECTIONS:
        rows = [
            (run_id, reasons) for run_id, (result, reasons) in verdicts.items() if result == key
        ]
        out += [f"### {title} ({len(rows)})", ""]
        if not rows:
            out += ["None.", ""]
            continue
        for run_id, reasons in rows:
            test = runs[run_id][0].get("test")
            out.append(f"- **{test}** (`{run_id}`)")
            out += [f"  - {_cell(reason)}" for reason in reasons]
        out.append("")
    passed = [runs[r][0].get("test") for r, (result, _) in verdicts.items() if result == "pass"]
    out += [f"### Passed ({len(passed)})", "", ", ".join(str(t) for t in passed) or "None.", ""]
    observations = [
        (events[0].get("test"), e)
        for events in runs.values()
        for e in events
        if e.get("event") == "check"
        and e.get("kind") in ("recorded", "observed", "measured")
        and not str(e.get("id", "")).split("/")[-1].startswith(("packets-", "timings"))
    ]
    out += ["### Observations without a pass criterion", ""]
    out += [
        f"- {test} `{e['id']}`: {_cell(e['description'])} → {_cell(e.get('actual'))}"
        for test, e in observations
    ] or ["None."]
    out.append("")
    pending = unresolved(all_events)
    if pending:
        out += [
            "### Print intents without a result",
            "",
            "These prints may have happened; the process stopped before their result was "
            "recorded: " + ", ".join(f"`{r}`" for r in pending),
            "",
        ]
    return out


def _packet_table(packets: list[dict[str, Any]]) -> list[str]:
    out = [
        "| t (s) | job bytes sent | type | phase | err1 | err2 | media | decoded | raw |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for p in packets:
        d = p["decoded"]
        media = f"{p['media_type']} {p['media_width_mm']}x{p['media_length_mm']}"
        out.append(
            f"| {p['t']} | {p.get('job_bytes_accepted', '')} | {p['status_type']} | "
            f"{p['phase']} {p['phase_number']} | {p['error_information_1']} | "
            f"{p['error_information_2']} | {media} | "
            f"{d['state']} {d['errors'] or ''} {d['notices'] or ''} | `{p['hex']}` |"
        )
    return out


def run_section(events: Run) -> list[str]:
    start = events[0]
    result, _ = run_verdict(events)
    out = [
        f"### {start.get('test')}: {result} (`{start['run']}`)",
        "",
        f"- **When (UTC):** {start.get('utc')}; batch {start.get('batch', '-')}",
        f"- **Printer:** {start.get('model')}, serial {start.get('printer_serial')}, "
        f"firmware {start.get('firmware')}; `{start.get('connection')}`",
        f"- **Loaded media:** `{start.get('media')}`, roll {start.get('roll')}",
        f"- **Software:** Prent {start.get('prent')} at `{start.get('commit')}`"
        f"{' (uncommitted changes)' if start.get('uncommitted_changes') else ''} "
        f"from {start.get('source', 'git')}; Python {start.get('python')}; "
        f"PyUSB {start.get('pyusb')}; {start.get('platform')}",
    ]
    for e in events:
        if e.get("event") == "print-result":
            out += [
                "",
                f"**Print** ({e.get('terminal', 'returned')}): submission "
                f"`{e.get('submission')}`, outcome `{e.get('outcome')}`, conditions "
                f"{e.get('conditions') or 'none'}; {e.get('job_bytes_accepted', '?')} of "
                f"{e.get('payload_bytes', '?')} job bytes accepted in {e.get('job_writes', '?')} "
                f"writes; {e.get('polls', 0)} polls ({e.get('polls_with_data', 0)} with data)",
                "",
                f"Timings (s): {_cell(e.get('timings'))}",
            ]
            if e.get("error"):
                out.append(f"\nError: `{e['error']['type']}`: {_cell(e['error']['message'])}")
            if e.get("evidence"):
                out.append(f"\nEvidence replay: {_cell(e['evidence'])}")
            packets = e.get("packets") or []
            for window, title in WINDOWS:
                rows = [p for p in packets if p.get("window") == window]
                if rows:
                    out += ["", f"*{title}* ({len(rows)} packets)", "", *_packet_table(rows)]
        elif e.get("event") == "status":
            if e.get("error"):
                out.append(f"\nStatus `{e.get('label')}`: **error** {_cell(e['error'])}")
            else:
                out.append(f"\nStatus `{e.get('label')}`: {_cell(e.get('status'))}")
    checks = [e for e in events if e.get("event") == "check" and "passed" in e]
    if checks:
        out += [
            "",
            "| check | kind | category | expected | actual | result |",
            "|---|---|---|---|---|---|",
        ]
        for c in checks:
            mark = {True: "pass", False: "**FAIL**", None: "?"}[c.get("passed")]
            out.append(
                f"| {c['id']}: {_cell(c['description'])} | {c.get('kind')} | "
                f"{c.get('category', '-')} | {_cell(c.get('expected'))} | "
                f"{_cell(c.get('actual'))} | {mark} |"
            )
    out.append("")
    return out


def build(runs: dict[str, Run], all_events: list[dict[str, Any]]) -> str:
    lines = [
        "# Brother QL hardware verification report",
        "",
        "Generated from `br-hw-log.jsonl`. Restates recorded runs only; results become "
        "verification records only when transcribed into `docs/reference/hardware-verification.md` "
        "and reviewed.",
        "",
        *summary(runs, all_events),
        "## Runs",
        "",
    ]
    for events in runs.values():
        lines += run_section(events)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the hardware verification report.")
    parser.add_argument("prefix", nargs="?", default="", help="only test ids starting so")
    parser.add_argument("--results", type=Path, help="results directory")
    args = parser.parse_args()
    results = args.results or Path(os.environ.get("PRENT_HW_RESULTS") or DEFAULT_RESULTS)
    log, report = results / "br-hw-log.jsonl", results / "br-hw-report.md"
    if not log.exists():
        raise SystemExit(f"no hardware log at {log}")
    all_events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]
    runs = load(log, args.prefix)
    report.write_text(build(runs, all_events), encoding="utf-8")
    print(f"wrote {report} ({len(runs)} runs)")


if __name__ == "__main__":
    main()
