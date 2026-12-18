#!/bin/sh
# Run from any directory. The clean-room codec checks need no third-party packages.
set -eu
cd "$(dirname "$0")"
python=${PYTHON:-python3}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$python" -B -S integrated.py --out "$work"
cmp "$work/report.json" examples/integrated-results.json
cmp "$work/differential.json" examples/differential.json
"$python" -B -S demo.py --out "$work/demo.html"
cmp "$work/demo.html" demo.html
"$python" -B -m unittest discover -s tests -b
