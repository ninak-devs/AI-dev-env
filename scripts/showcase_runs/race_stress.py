"""Start N processes that initialise the same fresh SQLite DB at the same instant."""

import os
import subprocess
import sys
import tempfile
import time

CODE = sys.argv[1]
N = int(sys.argv[2])
ROUNDS = int(sys.argv[3])
child = (
    "import sys,time; sys.path.insert(0, sys.argv[1]); from app.repository import Repository\n"
    "t=float(sys.argv[3])\nwhile time.time()<t: pass\nRepository(sys.argv[2])"
)
fails = 0
for r in range(ROUNDS):
    d = tempfile.mkdtemp()
    path = os.path.join(d, "x.db")
    t = time.time() + 1.0
    ps = [
        subprocess.Popen(
            [sys.executable, "-c", child, CODE, path, str(t)], stderr=subprocess.PIPE
        )
        for _ in range(N)
    ]
    errs = [p.communicate()[1].decode() for p in ps]
    bad = [e.strip().splitlines()[-1] for e, p in zip(errs, ps) if p.returncode != 0]
    if bad:
        fails += 1
        print(r, bad[0][:120])
print(f"rounds with crash: {fails}/{ROUNDS}")
