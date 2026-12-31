#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${ROOT}/.venv/bin/python"
export HCM_MODE="${HCM_MODE:-mock}"
export ORCHESTRATION_MODE="${ORCHESTRATION_MODE:-local}"

if [[ ! -f "${ROOT}/.env" ]]; then
  cp "${ROOT}/.env.example" "${ROOT}/.env"
fi

if [[ "${HCM_MODE}" == "mock" ]]; then
  "${PY}" "${ROOT}/scripts/seed-data.py"
  (cd "${ROOT}/mock-hcm-api" && "${PY}" -m uvicorn app.main:app --host 127.0.0.1 --port 8001) &
fi

if [[ "${ORCHESTRATION_MODE}" == "local" ]]; then
  (cd "${ROOT}/integration-service" && "${PY}" -m uvicorn app.main:app --host 127.0.0.1 --port 8002) &
fi

(cd "${ROOT}/mcp-server" && "${PY}" -m app.server) &

if [[ "${1:-}" == "--with-ui" ]]; then
  (cd "${ROOT}" && "${PY}" demo-ui/app.py) &
  echo "Web Demo UI started on http://127.0.0.1:8004"
fi

echo "Services launched (HCM_MODE=${HCM_MODE}, ORCHESTRATION_MODE=${ORCHESTRATION_MODE}). Press Ctrl+C to stop."
wait
