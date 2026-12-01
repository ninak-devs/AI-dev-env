"""Tests for REQ-1.3: updating a task."""

import sqlite3


def _add(run_cli, title, tags=None):
    argv = ["add", "--title", title]
    if tags:
        argv += ["--tags", tags]
    code, out, err = run_cli(argv)
    assert code == 0
    return int(out.strip())


def test_update_title(run_cli):
    tid = _add(run_cli, "Buy milk")
    code, out, err = run_cli(["update", str(tid), "--title", "Buy oat milk"])
    assert code == 0
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "Buy oat milk" in out


def test_update_tags_replaces(run_cli, db_path):
    tid = _add(run_cli, "Buy milk", tags="shopping,home")
    code, out, err = run_cli(["update", str(tid), "--tags", "errands"])
    assert code == 0
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT tag FROM tags WHERE task_id = ? ORDER BY tag", (tid,)
        ).fetchall()
    finally:
        conn.close()
    assert [row[0] for row in rows] == ["errands"]


def test_update_unknown_id(run_cli):
    code, out, err = run_cli(["update", "999", "--title", "X"])
    assert code == 2
    assert "999" in err


def test_update_empty_title_leaves_stored_title(run_cli, db_path):
    tid = _add(run_cli, "Buy milk")
    code, out, err = run_cli(["update", str(tid), "--title", ""])
    assert code == 2
    assert "title" in err.lower()
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT title FROM tasks WHERE id = ?", (tid,)).fetchone()
    finally:
        conn.close()
    assert row[0] == "Buy milk"
