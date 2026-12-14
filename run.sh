#!/usr/bin/env bash
# One command: set up, generate synthetic data, run the guardrails, write the report.
#
#   ./run.sh            data with the 3 planted defects (the submission should be BLOCKED)
#   ./run.sh --clean    clean data with normal noise only (the submission should PASS)
#
# The pipeline exits 1 when a BLOCK check fails. In this demo that is the expected
# outcome, so this script reports it as success; a real scheduler would stop on it.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON_BIN="${PYTHON_BIN:-python3.11}"
VENV=".venv"
export PYTHONPATH=src

if ! command -v java >/dev/null 2>&1; then
  echo "Java 11+ is required for Spark. Install a JDK (e.g. Temurin 17) and rerun." >&2
  exit 2
fi

if [ ! -f "$VENV/.installed" ] || [ requirements.txt -nt "$VENV/.installed" ]; then
  echo "Setting up $VENV (first run only)..."
  "$PYTHON_BIN" -m venv "$VENV"
  "$VENV/bin/python" -m pip install --quiet --upgrade pip
  "$VENV/bin/python" -m pip install --quiet -r requirements.txt
  touch "$VENV/.installed"
fi
PY="$VENV/bin/python"

if [ "${1:-}" = "--clean" ]; then
  DATA="data/clean"; OUT="reports/clean_run"; GEN_FLAGS="--no-defects"; EXPECT=0
else
  DATA="data/demo"; OUT="reports"; GEN_FLAGS=""; EXPECT=1
fi

"$PY" -m guardrails.generate --out "$DATA" $GEN_FLAGS
set +e
"$PY" -m guardrails.pipeline --data "$DATA" --output "$OUT"
CODE=$?
set -e

echo
case "$CODE" in
  0) echo "Result: submission APPROVED (exit 0). Report: $OUT/guardrail_report.html" ;;
  1) echo "Result: submission BLOCKED (exit 1). Report: $OUT/guardrail_report.html" ;;
  *) echo "Result: pipeline ERROR (exit $CODE). Results are not trustworthy; see the log above." >&2; exit "$CODE" ;;
esac

if [ "$CODE" -ne "$EXPECT" ]; then
  echo "Unexpected outcome for this demo (expected exit $EXPECT)." >&2
  exit 3
fi
