#!/bin/sh
set -u

cd /app || exit 1

export PYTHONUNBUFFERED=1
export TODO_DB_PATH="${TODO_DB_PATH:-/tmp/todo.db}"

# Ensure the database parent directory exists when it is writable.
db_dir=$(dirname "$TODO_DB_PATH")
mkdir -p "$db_dir" 2>/dev/null || true

# Non-interactive smoke checks. They are best-effort so the container can
# still stay up for health probing if the CLI reports a transient issue.
if ! python -m app.cli --help >/tmp/todo-help.out 2>/tmp/todo-help.err; then
  echo "warning: CLI help smoke check failed" >&2
  cat /tmp/todo-help.err >&2 || true
fi

python -m app.cli add --title "smoke test" --tags "smoke" >/tmp/todo-add.out 2>/tmp/todo-add.err || true
python -m app.cli list >/tmp/todo-list.out 2>/tmp/todo-list.err || true
python -m app.cli search smoke >/tmp/todo-search.out 2>/tmp/todo-search.err || true

# Signal readiness for the process/import health probe.
touch /tmp/todo.ready

# Keep the container in the foreground.
while true; do
  sleep 3600
done
