#!/bin/sh
set -eu

: "${SEA_BATTLE_HOST:=127.0.0.1}"
: "${SEA_BATTLE_PORT:=8000}"
: "${SEA_BATTLE_DB:=/tmp/sea_battle.db}"

export SEA_BATTLE_HOST SEA_BATTLE_PORT SEA_BATTLE_DB

db_dir=$(dirname "$SEA_BATTLE_DB")
mkdir -p "$db_dir" 2>/dev/null || true

if command -v python >/dev/null 2>&1; then
  PY=python
else
  PY=python3
fi

exec "$PY" -m app.cli
