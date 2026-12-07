#!/bin/sh
# Create .venv in this folder and install Prent from the bundled wheel, plus Pillow, PyUSB and
# pytest from PyPI (pinned by constraints.txt). Touches nothing outside this folder.
#   sh setup.sh [python-executable]        (default: python3)
set -eu
cd "$(dirname "$0")"
PYTHON="${1:-python3}"
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
    || { echo "Python 3.11 or newer is required ($PYTHON)" >&2; exit 1; }
"$PYTHON" -m venv .venv \
    || { echo "creating .venv failed: sudo apt install python3-venv" >&2; exit 1; }
.venv/bin/python -m pip install --requirement requirements.txt --constraint constraints.txt
.venv/bin/python -c 'import prent, PIL, usb; print("installed prent", prent.__version__)'
.venv/bin/python check.py || true
echo "Setup complete. Next: set PRENT_HW_MODEL, PRENT_HW_CONNECTION, PRENT_HW_MEDIA; sh run.sh check"
