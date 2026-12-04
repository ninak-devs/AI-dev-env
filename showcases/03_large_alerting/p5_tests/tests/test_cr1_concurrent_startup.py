import subprocess
import sys
import time
from pathlib import Path


def test_concurrent_startup_no_database_locked(tmp_path):
    """Six processes initialising the same fresh SQLite database at the same
    instant must all succeed (no 'database is locked').

    Each child imports app.repository *before* waiting so that import time
    does not skew the synchronised start, then busy-waits until a shared
    start time and immediately constructs Repository and EventQueue on the
    same brand-new database file.
    """
    project_root = str(Path(__file__).resolve().parent.parent)

    child_code = (
        "import sys, time\n"
        f"sys.path.insert(0, {project_root!r})\n"
        "from app.repository import Repository, EventQueue\n"
        "start = float(sys.argv[1])\n"
        "db = sys.argv[2]\n"
        "while time.time() < start:\n"
        "    pass\n"
        "Repository(db)\n"
        "EventQueue(db)\n"
    )

    for round_num in range(10):
        round_dir = tmp_path / f"round{round_num}"
        round_dir.mkdir()
        db_path = str(round_dir / "test.db")
        start = time.time() + 1.0

        procs = [
            subprocess.Popen(
                [sys.executable, "-c", child_code, str(start), db_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(6)
        ]

        for proc in procs:
            out, err = proc.communicate(timeout=30)
            assert proc.returncode == 0, (
                f"round {round_num}: process exited with code "
                f"{proc.returncode}\nstderr:\n"
                f"{err.decode(errors='replace')}"
            )
