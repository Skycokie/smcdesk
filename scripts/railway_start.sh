#!/usr/bin/env bash
# Railway entry: Pepperstone runner + authenticated dashboard on $PORT
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p data/runtime data/omega/proposals
export PYTHONUNBUFFERED=1

BASE_CONFIG="${SMC_CONFIG:-config.pepperstone.yaml}"
BASE_NAME="$(basename "${BASE_CONFIG}")"
RUNTIME_CONFIG="data/runtime/${BASE_NAME}"

# Prefer persistent overlay on volume; seed from image on first boot
if [[ ! -f "${RUNTIME_CONFIG}" && -f "${BASE_CONFIG}" ]]; then
  echo "Seeding ${RUNTIME_CONFIG} from ${BASE_CONFIG}"
  cp "${BASE_CONFIG}" "${RUNTIME_CONFIG}"
fi
if [[ -f "${RUNTIME_CONFIG}" ]]; then
  CONFIG="${RUNTIME_CONFIG}"
else
  CONFIG="${BASE_CONFIG}"
fi
export SMC_CONFIG="${CONFIG}"

# Repair bad Omega killzones (e.g. London/New York strings) before boot
echo "Repairing config if needed: ${CONFIG}"
python -c "from src.config import load_config; load_config('${CONFIG}'); print('config ok')"

POLL="${SMC_POLL_SECONDS:-15}"

echo "Starting runner config=${CONFIG} poll=${POLL}"
python -m src.runner --config "${CONFIG}" --poll "${POLL}" &
RUNNER_PID=$!
echo "${RUNNER_PID}" > data/runner.pid
echo "Runner pid=${RUNNER_PID} written to data/runner.pid"

cleanup() {
  echo "Stopping runner pid=${RUNNER_PID}"
  kill "${RUNNER_PID}" 2>/dev/null || true
  if [[ -f data/runner.pid ]]; then
    rm -f data/runner.pid
  fi
}
trap cleanup EXIT INT TERM

echo "Starting dashboard on PORT=${PORT:-8765}"
exec python -m src.app --config "${CONFIG}" --host 0.0.0.0 --port "${PORT:-8765}" --no-open
