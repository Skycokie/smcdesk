#!/usr/bin/env bash
# Railway entry: Pepperstone paper runner + authenticated dashboard on $PORT
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p data
export PYTHONUNBUFFERED=1

CONFIG="${SMC_CONFIG:-config.pepperstone.yaml}"
POLL="${SMC_POLL_SECONDS:-15}"

echo "Starting runner config=${CONFIG} poll=${POLL}"
python -m src.runner --config "${CONFIG}" --poll "${POLL}" &
RUNNER_PID=$!

cleanup() {
  echo "Stopping runner pid=${RUNNER_PID}"
  kill "${RUNNER_PID}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting dashboard on PORT=${PORT:-8765}"
exec python -m src.app --config "${CONFIG}" --host 0.0.0.0 --port "${PORT:-8765}" --no-open
