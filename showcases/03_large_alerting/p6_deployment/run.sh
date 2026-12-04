#!/bin/sh
set -eu

export DB_PATH="${DB_PATH:-/tmp/alerts.db}"
export WEB_PORT="${WEB_PORT:-8000}"
export PORT="${PORT:-$WEB_PORT}"
export COLLECTION_INTERVAL_SECONDS="${COLLECTION_INTERVAL_SECONDS:-10}"
export RETRY_BACKOFF_SECONDS="${RETRY_BACKOFF_SECONDS:-1,2,4}"
export FRONTEND_REFRESH_SECONDS="${FRONTEND_REFRESH_SECONDS:-10}"
export FAILURE_RATE="${FAILURE_RATE:-0}"
export PYTHONUNBUFFERED=1

cleanup() {
  trap - INT TERM EXIT
  kill "$WEB_PID" "$COL_PID" "$EVAL_PID" 2>/dev/null || true
  wait "$WEB_PID" "$COL_PID" "$EVAL_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

python -m app.cli web &
WEB_PID=$!
python -m app.cli collector &
COL_PID=$!
python -m app.cli evaluator &
EVAL_PID=$!

while kill -0 "$WEB_PID" 2>/dev/null && kill -0 "$COL_PID" 2>/dev/null && kill -0 "$EVAL_PID" 2>/dev/null; do
  sleep 1
done

exit 1
