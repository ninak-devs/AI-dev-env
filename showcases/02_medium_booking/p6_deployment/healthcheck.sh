#!/bin/sh
set -eu
PORT="${PORT:-8000}"
export PORT
python3 -c 'import os,sys,urllib.request
port=os.environ.get("PORT","8000")
try:
    r=urllib.request.urlopen("http://127.0.0.1:%s/health"%port, timeout=3)
    sys.exit(0 if r.status==200 else 1)
except Exception:
    sys.exit(1)'
