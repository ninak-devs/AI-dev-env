"""Tests for REQ-1.1: creating a task."""

import sqlite3
from datetime import datetime, timedelta


def test_add_returns_id_and_exits_zero(run_cli):
    code, out, err = run_cli(["add", "--title", "Buy milk", "--tags", "shopping,home"])
    assert code == 0
    assert err == ""
    lines = [line for line in out.strip().splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0].strip().isdigit()


def test_add_task_retrievable_via_list(run_cli):
    run_cli(["add", "--title", "Buy milk", "--tags", "shopping,home"])
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "Buy milk" in out
    assert "shopping" in out
    assert "home" in out
    assert "open" in out


def test_add_created_at_is_utc_iso(run_cli, db_path):
    run_cli(["add", "--title", "Buy milk"])
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute("SELECT created_at FROM tasks").fetchone()
    finally:
        conn.close()
    assert row is not None
    parsed = datetime.fromisoformat(row[0])
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)


def test_add_empty_title_rejected(run_cli, db_path):
    code, out, err = run_cli(["add", "--title", ""])
    assert code == 2
    assert "title" in err.lower()
    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    finally:
        conn.close()
    assert count == 0


def test_add_title_201_chars_rejected(run_cli, db_path):
    code, out, err = run_cli(["add", "--title", "a" * 201])
    assert code == 2
    assert "title" in err.lower()
    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    finally:
        conn.close()
    assert count == 0


def test_add_title_200_chars_accepted(run_cli):
    code, out, err = run_cli(["add", "--title", "a" * 200])
    assert code == 0
    assert out.strip().isdigit()


def test_add_dedupes_tags(run_cli, db_path):
    run_cli(["add", "--title", "X", "--tags", "Home,home,HOME"])
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT tag FROM tags ORDER BY tag").fetchall()
    finally:
        conn.close()
    assert [row[0] for row in rows] == ["home"]
