#!/bin/sh
set -eu

export PYTHONUNBUFFERED=1
export PYTHONDONTWRITEBYTECODE=1
export HOME=/tmp
export TODO_DB_PATH=${TODO_DB_PATH:-/tmp/todo.db}

rm -f /tmp/todo.ready

case $TODO_DB_PATH in
  /tmp/*) ;;
  *)
    echo 'run: TODO_DB_PATH must be under /tmp for verification' >&2
    exit 1
    ;;
esac

cd /app

mkdir -p $(dirname $TODO_DB_PATH)

# The self-check uses a throwaway database, so it never adds tasks to the
# user's list (the compose volume keeps $TODO_DB_PATH between starts).
real_db=$TODO_DB_PATH
export TODO_DB_PATH=/tmp/todo-smoke.db
rm -f "$TODO_DB_PATH" "$TODO_DB_PATH-journal"

id=$(python -m app.cli add --title 'deploy smoke task' --tags smoke,deploy)
case $id in
  ''|*[!0-9]*)
    echo run: add did not return a numeric task id: $id >&2
    exit 1
    ;;
esac

python -m app.cli list > /tmp/todo-smoke-list.out
grep -q 'deploy smoke task' /tmp/todo-smoke-list.out

python -m app.cli search smoke > /tmp/todo-smoke-search.out
grep -q 'deploy smoke task' /tmp/todo-smoke-search.out

python -m app.cli done $id

python -m app.cli list --done > /tmp/todo-smoke-done.out
grep -q 'deploy smoke task' /tmp/todo-smoke-done.out

rm -f "$TODO_DB_PATH" "$TODO_DB_PATH-journal" /tmp/todo-smoke-*.out
export TODO_DB_PATH=$real_db

: > /tmp/todo.ready

while true; do
  sleep 3600
done
