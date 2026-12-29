#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

ARGS=()
if [ "${1:-}" = "--quick" ]; then
  ARGS=(--seeds 3 --long 300 --short 60)
  export PULSECHAIN_RESULTS=results-quick
  echo "Quick mode: 3 seeds, 5-min scalability runs, 60 s sweeps. Output goes to results-quick/ (results/ is untouched)."
else
  export PULSECHAIN_RESULTS=results
  echo "Full mode: 10 seeds, 30-min scalability runs, 120 s sweeps (~25 min on 8 cores)."
fi

scripts/setup.sh
echo "== 1/4 tests"
.venv/bin/python -m pytest -q
echo "== 2/4 experiments"
mkdir -p "$PULSECHAIN_RESULTS"
.venv/bin/python experiments/run_experiments.py "${ARGS[@]}" | tee "$PULSECHAIN_RESULTS/run_log.txt"
echo "== 3/4 tables and figures"
.venv/bin/python experiments/analyze.py
echo "== 4/4 requirement check"
.venv/bin/python experiments/check_goals.py
echo
echo "Done. See $PULSECHAIN_RESULTS/goals.md, $PULSECHAIN_RESULTS/tables.md and $PULSECHAIN_RESULTS/figures/."
