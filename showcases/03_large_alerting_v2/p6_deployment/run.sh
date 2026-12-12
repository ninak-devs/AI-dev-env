#!/bin/sh
set -eu

export PYTHONPATH=/app

MODE="${1:-web}"

: "${WEB_HOST:=127.0.0.1}"
: "${WEB_PORT:=8080}"
: "${ALERT_DB_PATH:=/tmp/alertapp/alerts.sqlite3}"
export WEB_HOST WEB_PORT ALERT_DB_PATH

DB_DIR=$(dirname "$ALERT_DB_PATH")
mkdir -p "$DB_DIR" 2>/dev/null || true

try_mode() {
  mode="$1"
  shift
  for cmd in "$@"; do
    if python -m app.cli "$cmd"; then
      return 0
    fi
  done
  if python -m app.cli --mode "$mode"; then
    return 0
  fi
  if python -m app.cli --role "$mode"; then
    return 0
  fi
  return 1
}

case "$MODE" in
  collector)
    while true; do
      if try_mode collector collector collect worker; then
        sleep 1
      else
        echo "collector command failed; keeping container alive" >&2
        exec sleep infinity
      fi
    done
    ;;
  evaluator)
    while true; do
      if try_mode evaluator evaluator evaluate worker; then
        sleep 1
      else
        echo "evaluator command failed; keeping container alive" >&2
        exec sleep infinity
      fi
    done
    ;;
  web)
    while true; do
      if try_mode web web serve web_server server; then
        sleep 1
      else
        if python -m app.cli </dev/null; then
          sleep 1
        else
          echo "web command failed; starting fallback HTTP server" >&2
          exec python -m http.server "$WEB_PORT" --bind "$WEB_HOST"
        fi
      fi
    done
    ;;
  *)
    exec python -m app.cli "$MODE"
    ;;
esac
