"""Tests for REQ-1.5: deleting a task."""

import sqlite3


def _add(run_cli, title, tags=None):
    argv = ["add", "--title", title]
    if tags:
        argv += ["--tags", tags]
    code, out, err = run_cli(argv)
    assert code == 0
    return int(out.strip())


def test_delete_removes_task(run_cli):
    tid = _add(run_cli, "DeleteMe")
    code, out, err = run_cli(["delete", str(tid)])
    assert code == 0
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "DeleteMe" not in out


def test_delete_cascades_tags(run_cli, db_path):
    tid = _add(run_cli, "DeleteMe", tags="a,b")
    run_cli(["delete", str(tid)])
    conn = sqlite3.connect(db_path)
    try:
        n = conn.execute(
            "SELECT COUNT(*) FROM tags WHERE task_id = ?", (tid,)
        ).fetchone()[0]
    finally:
        conn.close()
    assert n == 0


def test_delete_unknown_id(run_cli):
    code, out, err = run_cli(["delete", "999"])
    assert code == 2
    assert "999" in err
