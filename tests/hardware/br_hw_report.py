"""Write the Brother QL hardware verification report from the recorded runs (issue #25).

Reads ``br-hw-log.jsonl`` (written by the hardware tests) from the results directory and
writes ``br-hw-report.md`` next to it. Sends nothing to any printer. The results directory is
``--results DIR``, else ``$PRENT_HW_RESULTS``, else ``tests/hardware/output/``. A results
directory copied back from the standalone bundle can be reported on here::

    uv run python tests/hardware/br_hw_report.py                    # every run
    uv run python tests/hardware/br_hw_report.py BR-HW06            # test ids starting so
    uv run python tests/hardware/br_hw_report.py --results D:/hw/results

The report only restates what was recorded. Automated checks, operator observations and
open-question measurements are listed separately; a run without a print-result was never
printed (or its outcome was not recorded: inspect the printer). This is not a pytest module.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_RESULTS = Path(__file__).parent / "output"


def _cell(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text.replace("|", "\\|").replace("\n", " ")


def _verdict(checks: list[dict[str, Any]], kind: str) -> str:
    relevant = [c for c in checks if c.get("kind") == kind]
    if not relevant:
        return "-"
    passed = sum(1 for c in relevant if c.get("passed") is True)
    failed = sum(1 for c in relevant if c.get("passed") is False)
    open_ = len(relevant) - passed - failed
    return f"{passed} pass / {failed} fail" + (f" / {open_} ?" if open_ else "")


def _run_section(events: list[dict[str, Any]]) -> list[str]:
    start = events[0]
    out = [
        f"### {start['test']} — `{start['run']}`",
        "",
        f"- **When (UTC):** {start['utc']}",
        f"- **Printer:** {start.get('model')}, serial {start.get('printer_serial')}, "
        f"firmware {start.get('firmware')}",
        f"- **Connection:** `{start.get('connection')}`; media `{start.get('media')}`, "
        f"roll {start.get('roll')}",
        f"- **Software:** Prent {start.get('prent')} at `{start.get('commit')}`"
        f"{' (uncommitted changes)' if start.get('uncommitted_changes') else ''} "
        f"from {start.get('source', 'git')}"
        f"{', wheel ' + start['wheel_sha256'][:16] + '…' if start.get('wheel_sha256') else ''}; "
        f"Python {start.get('python')}; PyUSB {start.get('pyusb')}; {start.get('platform')}",
        f"- **Tester:** {start.get('tester')}",
    ]
    opened = [e for e in events if e["event"] == "io" and e.get("op") == "open"]
    if opened:
        out.append(f"- **Transport reading after open:** {opened[0].get('reading', 'error')}")
    for e in events:
        if e["event"] == "operator-confirmation" and not e.get("accepted"):
            out.append(f"- **Not started by the operator** ({e.get('action')})")
    for e in (e for e in events if e["event"] == "print-result"):
        out += [
            "",
            f"**Print result:** outcome `{e['outcome']}`, submission `{e['submission']}`, "
            f"pages {e.get('pages')}, conditions {e.get('conditions') or 'none'}",
            "",
            f"Timings (s): {_cell(e.get('timings'))}",
        ]
        if e.get("error"):
            out.append(f"\nError: `{e['error']['type']}`: {_cell(e['error']['message'])}")
        if e.get("evidence"):
            out.append(f"\nEvidence replay: {_cell(e['evidence'])}")
        if e.get("packets"):
            out += [
                "",
                "| t (s) | after tx end (s) | job | type | phase | err1 | err2 | media | "
                "decoded | raw |",
                "|---|---|---|---|---|---|---|---|---|---|",
            ]
            for p in e["packets"]:
                d = p["decoded"]
                media = f"{p['media_type']} {p['media_width_mm']}x{p['media_length_mm']}"
                out.append(
                    f"| {p['t']} | {p['relative_to_transmit_end']} | "
                    f"{'yes' if p['attributed_to_job'] else 'no'} | {p['status_type']} | "
                    f"{p['phase']} {p['phase_number']} | {p['error_information_1']} | "
                    f"{p['error_information_2']} | {media} | "
                    f"{d['state']} {d['errors'] or ''} {d['notices'] or ''} | `{p['hex']}` |"
                )
    for e in (e for e in events if e["event"] == "status"):
        if "error" in e:
            out.append(f"\nStatus query at {e['start']} s: **error** {_cell(e['error'])}")
            continue
        out.append(f"\nStatus query at {e['start']} to {e['end']} s: {_cell(e['status'])}")
        for p in e.get("packets_read", []):
            out.append(f"- packet at {p['t']} s: {p['status_type']}, raw `{p['hex']}`")
    checks = [e for e in events if e["event"] == "check"]
    for kind, title in (
        ("automated", "Automated checks"),
        ("physical", "Physical observations (operator)"),
    ):
        rows = [c for c in checks if c.get("kind") == kind]
        if rows:
            out += ["", f"**{title}**", "", "| id | check | expected | actual | result | note |"]
            out.append("|---|---|---|---|---|---|")
            for c in rows:
                result = {True: "pass", False: "**FAIL**", None: "?"}[c.get("passed")]
                out.append(
                    f"| {c['id']} | {_cell(c['description'])} | {_cell(c.get('expected'))} | "
                    f"{_cell(c.get('actual'))} | {result} | {_cell(c.get('note', ''))} |"
                )
    rows = [c for c in checks if c.get("kind") in ("recorded", "measured")]
    if rows:
        out += ["", "**Recorded and measured (no pass criterion)**", ""]
        out += [
            f"- {c['id']} ({c['kind']}): {_cell(c['description'])} → {_cell(c['actual'])}"
            for c in rows
        ]
    out.append("")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the hardware verification report.")
    parser.add_argument("prefix", nargs="?", default="", help="only test ids starting so")
    parser.add_argument("--results", type=Path, help="results directory")
    args = parser.parse_args()
    results = args.results or Path(os.environ.get("PRENT_HW_RESULTS") or DEFAULT_RESULTS)
    prefix: str = args.prefix
    log, report = results / "br-hw-log.jsonl", results / "br-hw-report.md"
    if not log.exists():
        raise SystemExit(f"no hardware log at {log}")
    runs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in log.read_text(encoding="utf-8").splitlines():
        if line:
            event = json.loads(line)
            if event.get("test", "").startswith(prefix):
                runs[event["run"]].append(event)
    lines = [
        "# Brother QL hardware verification report",
        "",
        "Generated from `br-hw-log.jsonl`. Restates recorded runs only; results become "
        "verification records only when transcribed into `docs/hardware-verification.md` and "
        "reviewed.",
        "",
        "Software under test (every run records its own):",
        "",
    ]
    revisions = sorted(
        {
            (
                str(events[0].get("prent")),
                str(events[0].get("commit")),
                bool(events[0].get("uncommitted_changes")),
                str(events[0].get("source", "git")),
                str(events[0].get("wheel_sha256", "-")),
            )
            for events in runs.values()
        }
    )
    lines += [
        f"- Prent {version}, commit `{commit}`{' (uncommitted changes)' if dirty else ''}, "
        f"from {source}, wheel SHA-256 `{wheel}`"
        for version, commit, dirty, source, wheel in revisions
    ]
    lines += [
        "",
        "| run | test | model | connection | media | commit | outcome | automated | physical |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for run_id, events in runs.items():
        start = events[0]
        results = [e["outcome"] for e in events if e["event"] == "print-result"]
        checks = [e for e in events if e["event"] == "check"]
        lines.append(
            f"| `{run_id}` | {start['test']} | {start.get('model')} | "
            f"`{start.get('connection')}` | {start.get('media')} | "
            f"`{str(start.get('commit'))[:12]}` | {', '.join(results) or 'no print'} | "
            f"{_verdict(checks, 'automated')} | "
            f"{_verdict(checks, 'physical')} |"
        )
    lines.append("")
    for events in runs.values():
        lines += _run_section(events)
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {report} ({len(runs)} runs)")


if __name__ == "__main__":
    main()
