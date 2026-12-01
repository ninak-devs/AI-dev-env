"""Tests for REQ-1.4: completing and reopening a task."""

import sqlite3
from datetime import datetime, timedelta


def _add(run_cli, title):
    code, out, err = run_cli(["add", "--title", title])
    assert code == 0
    return int(out.strip())


def test_done_sets_state_and_completed_at(run_cli, db_path):
    tid = _add(run_cli, "Task")
    code, out, err = run_cli(["done", str(tid)])
    assert code == 0
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT state, completed_at FROM tasks WHERE id = ?", (tid,)
        ).fetchone()
    finally:
        conn.close()
    assert row[0] == "done"
    assert row[1] is not None
    parsed = datetime.fromisoformat(row[1])
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)


def test_reopen_clears_completed_at(run_cli, db_path):
    tid = _add(run_cli, "Task")
    run_cli(["done", str(tid)])
    code, out, err = run_cli(["reopen", str(tid)])
    assert code == 0
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT state, completed_at FROM tasks WHERE id = ?", (tid,)
        ).fetchone()
    finally:
        conn.close()
    assert row[0] == "open"
    assert row[1] is None


def test_done_unknown_id(run_cli):
    code, out, err = run_cli(["done", "999"])
    assert code == 2
    assert "999" in err


def test_list_done_includes_task(run_cli):
    tid = _add(run_cli, "Task")
    run_cli(["done", str(tid)])
    code, out, err = run_cli(["list", "--done"])
    assert code == 0
    assert "Task" in out
