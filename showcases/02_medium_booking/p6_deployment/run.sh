#!/bin/sh
set -eu

export PORT="${PORT:-8000}"
export BOOKING_DB_PATH="${BOOKING_DB_PATH:-/tmp/booking.db}"

DB_DIR=$(dirname "$BOOKING_DB_PATH")
mkdir -p "$DB_DIR" 2>/dev/null || true

if python3 -c "import app.cli" >/dev/null 2>&1; then
    exec python3 -m app.cli
else
    exec python3 app/cli.py
fi
