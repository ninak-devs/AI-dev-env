#!/bin/sh
set -eu

PORT="${WEB_PORT:-${PORT:-8000}}"

python3 - "$PORT" <<'PY'
import sys
import urllib.request

port = sys.argv[1]
url = f"http://127.0.0.1:{port}/health"
try:
    with urllib.request.urlopen(url, timeout=2) as response:
        if response.status == 200:
            sys.exit(0)
except Exception:
    pass
sys.exit(1)
PY
