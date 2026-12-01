#!/bin/sh
set -eu

export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
export HOME=/tmp
export TODO_DB_PATH=${TODO_DB_PATH:-/tmp/todo.db}

case $TODO_DB_PATH in
  /tmp/*) ;;
  *)
    echo 'healthcheck: TODO_DB_PATH must be under /tmp' >&2
    exit 1
    ;;
esac

cd /app

[ -f /tmp/todo.ready ] || exit 1

python -m app.cli list >/dev/null 2>&1
