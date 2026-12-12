#!/bin/sh
set -eu

export PYTHONPATH=/app

# Keep the configured data location for later; the self-check uses /tmp only.
real_db="${TODO_DB_PATH:-/data/todo.db}"
check_dir="/tmp/todo-selfcheck"

rm -rf "$check_dir"
mkdir -p "$check_dir"

TODO_DB_PATH="$check_dir/todo.db" python - <<'PY'
import os
import sqlite3

import app
import app.cli
import app.models
import app.repository
import app.service

db = os.environ["TODO_DB_PATH"]
con = sqlite3.connect(db)
con.execute("CREATE TABLE IF NOT EXISTS _selfcheck (id INTEGER)")
con.commit()
con.close()
print("self-check ok")
PY

rm -rf "$check_dir"
export TODO_DB_PATH="$real_db"

# CLI application: verification checks are done, stay in the foreground.
exec sleep infinity
