#!/bin/sh
set -eu

cd /app || exit 1

# Process/import health probe for the CLI-only application.
test -f /tmp/todo.ready || exit 1
python -c "import app.cli" >/dev/null 2>&1 || exit 1

# Verify the configured database directory is writable.
python -c "import os; p=os.environ.get('TODO_DB_PATH','/tmp/todo.db'); d=os.path.dirname(p) or '.'; raise SystemExit(0 if os.access(d, os.W_OK) else 1)" >/dev/null 2>&1 || exit 1

exit 0
