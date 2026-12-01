"""Tests for REQ-2.1 and REQ-2.2: SQLite persistence, schema, and durability."""

import os
import sqlite3

import pytest

from app.repository import TaskRepository


def test_first_run_creates_file_and_tables(db_path):
    assert not os.path.exists(db_path)
    TaskRepository()
    assert os.path.exists(db_path)
    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert {"tasks", "tags"}.issubset(tables)


def test_env_path_used(tmp_path, monkeypatch):
    custom = tmp_path / "nested" / "custom.db"
    custom.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("TODO_DB_PATH", str(custom))
    from app.cli import main

    assert main(["add", "--title", "abc"]) == 0
    assert custom.exists()


def test_check_constraint_rejects_invalid_state(db_path):
    TaskRepository()
    conn = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO tasks (title, state, priority, created_at) "
                "VALUES (?, ?, ?, ?)",
                ("x", "invalid", "medium", "2024-01-01T00:00:00+00:00"),
            )
            conn.commit()
    finally:
        conn.close()


def test_delete_cascades_to_tags(run_cli, db_path):
    code, out, err = run_cli(["add", "--title", "X", "--tags", "a,b"])
    assert code == 0
    tid = int(out.strip())
    run_cli(["delete", str(tid)])
    conn = sqlite3.connect(db_path)
    try:
        n = conn.execute(
            "SELECT COUNT(*) FROM tags WHERE task_id = ?", (tid,)
        ).fetchone()[0]
    finally:
        conn.close()
    assert n == 0


def test_data_survives_between_invocations(run_cli):
    run_cli(["add", "--title", "Persisted"])
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "Persisted" in out


def test_failed_mutation_leaves_db_unchanged(run_cli):
    code, out, err = run_cli(["add", "--title", "Original"])
    tid = int(out.strip())
    code, out, err = run_cli(["update", str(tid), "--title", ""])
    assert code == 2
    code, out, err = run_cli(["list"])
    assert "Original" in out
