#!/bin/sh
set -eu

export PYTHONPATH=/app

python -c 'import app, app.cli, app.models, app.repository, app.service' >/dev/null 2>&1 || exit 1
exit 0
