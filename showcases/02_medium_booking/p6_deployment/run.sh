#!/bin/sh
set -eu

export PYTHONPATH=/app

# Defaults for standalone/verification runs; compose supplies production values.
: "${PORT:=8000}"
: "${DB_PATH:=/tmp/bookings.sqlite3}"
: "${ADMIN_EMAIL:=admin@example.com}"
: "${ADMIN_NAME:=Administrator}"
: "${ADMIN_TOKEN:=}"
export PORT DB_PATH ADMIN_EMAIL ADMIN_NAME ADMIN_TOKEN

# Ensure the SQLite directory exists and is writable by the current user.
DB_DIR=$(dirname "$DB_PATH")
mkdir -p "$DB_DIR"

exec python3 -m app
