#!/bin/sh
set -eu

PORT="${SEA_BATTLE_PORT:-8000}"

if command -v python >/dev/null 2>&1; then
  PY=python
else
  PY=python3
fi

"$PY" -c 'import sys,urllib.request; urllib.request.urlopen("http://127.0.0.1:%s/" % sys.argv[1], timeout=3).read(1)' "$PORT"
