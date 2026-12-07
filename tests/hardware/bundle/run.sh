#!/bin/sh
# Run the Brother QL hardware suite from this folder. Results go to results/.
#   sh run.sh smoke               the automated smoke test: PASS or FAIL, no questions asked;
#                                 PRINTS one multi-page job; log in results/smoke-<time>/
# Specialised diagnostics, interactive, run separately:
#   sh run.sh check               Python, architecture, libusb, USB printers, permissions
#   sh run.sh retest              the targeted retest (issue #48), then the report
#   sh run.sh list                list the tests
#   sh run.sh test <name>         run one test, e.g. br_hw03_idle
#   sh run.sh report              write results/br-hw-report.md
# Name the printer first (only the first three are required):
#   export PRENT_HW_MODEL=QL-700 PRENT_HW_CONNECTION=usb://0x04f9:0x2042 PRENT_HW_MEDIA=62
#   export PRENT_HW_DIE_CUT_MEDIA=29x90 PRENT_HW_ROLL=DK-22205 PRENT_HW_TESTER=...
set -eu
cd "$(dirname "$0")"
PY=.venv/bin/python
[ -x "$PY" ] || { echo "run 'sh setup.sh' first" >&2; exit 1; }
export PRENT_HW_RESULTS="$PWD/results"
export PRENT_HW_BUILD_INFO="$PWD/BUILD_INFO.json"
mkdir -p results
cp BUILD_INFO.json results/BUILD_INFO.json
case "${1:-}" in
  smoke)  stamp=$(date -u +%Y%m%dT%H%M%SZ)
          dir="results/smoke-$stamp"
          mkdir -p "$dir"
          cp BUILD_INFO.json "$dir/BUILD_INFO.json"
          export PRENT_HW_RESULTS="$PWD/$dir" PYTHONUNBUFFERED=1
          # Invoking "smoke" authorises the print. stdin is /dev/null: nothing can wait for input.
          {
            echo "Prent hardware smoke test, $stamp UTC"
            "$PY" check.py --save "$dir" || echo "check found a problem (above); smoke test runs anyway"
            code=0
            "$PY" -m pytest -c pytest.ini -s -m "hardware and smoke" \
                tests/test_brother_ql_hardware.py </dev/null || code=$?
            echo "$code" >"$dir/pytest-exit-status"
            "$PY" br_hw_report.py --results "$dir" || true
          } 2>&1 | tee "$dir/smoke.log"
          code=$(cat "$dir/pytest-exit-status" 2>/dev/null || echo missing)
          if [ "$code" = 0 ]; then verdict=PASS; else verdict="FAIL (pytest exit status $code)"; fi
          echo "SMOKE $verdict" | tee -a "$dir/smoke.log"
          echo "diagnostic log: $dir/ (smoke.log, br-hw-log.jsonl, br-hw-report.md)"
          [ "$code" = 0 ] ;;
  check)  "$PY" check.py --save results ;;
  retest) status=0
          "$PY" -m pytest -c pytest.ini -s -m "hardware and retest"               tests/test_brother_ql_hardware.py || status=$?
          "$PY" br_hw_report.py --results results
          exit "$status" ;;
  list)   "$PY" -m pytest -c pytest.ini --collect-only -q ;;
  test)   name="${2:?test name, e.g. br_hw03_idle}"
          case "$name" in test_*) ;; *) name="test_$name" ;; esac
          "$PY" -m pytest -c pytest.ini -s "tests/test_brother_ql_hardware.py::$name" ;;
  report) "$PY" br_hw_report.py --results results ;;
  *)      sed -n '2,13p' "$0"; exit 2 ;;
esac
