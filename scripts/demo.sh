#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
scripts/setup.sh
.venv/bin/python demo/build.py
PAGE="$PWD/demo/pulsechain.html"
if command -v open >/dev/null; then open "$PAGE"
elif command -v xdg-open >/dev/null; then xdg-open "$PAGE"
else echo "Open this file in a browser: $PAGE"; fi
