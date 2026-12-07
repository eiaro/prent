#!/bin/sh
# Run the Brother QL hardware suite from this folder. Results go to results/.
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
  *)      sed -n '2,10p' "$0"; exit 2 ;;
esac
