#!/bin/sh
set -eu
export PORT="${PORT:-8000}"
python3 -c '
import os, sys, urllib.request
port = os.environ.get("PORT", "8000")
try:
    with urllib.request.urlopen("http://127.0.0.1:" + port + "/health", timeout=3) as r:
        body = r.read().decode("utf-8", "replace")
    if r.status == 200 and "status" in body and "ok" in body:
        sys.exit(0)
except Exception as e:
    print(e, file=sys.stderr)
sys.exit(1)
'
