#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
scripts/setup.sh requirements-demo.txt
exec .venv/bin/streamlit run demo/app.py --server.headless=false --browser.gatherUsageStats=false
