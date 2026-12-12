#!/bin/sh
set -eu

export PYTHONPATH=/app

python - <<'PY'
import os
import sys
import urllib.error
import urllib.request

port = os.environ.get("WEB_PORT", "8080")
url = f"http://127.0.0.1:{port}/"
try:
    with urllib.request.urlopen(url, timeout=5) as response:
        if response.status >= 500:
            sys.exit(1)
except urllib.error.HTTPError as exc:
    if exc.code >= 500:
        sys.exit(1)
except Exception as exc:
    print(f"healthcheck failed: {exc}", file=sys.stderr)
    sys.exit(1)
PY
