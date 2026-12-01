"""Tests for REQ-4.1: input validation and error reporting."""

import sqlite3


def test_empty_title_mentions_title(run_cli):
    code, out, err = run_cli(["add", "--title", ""])
    assert code == 2
    assert "title" in err.lower()


def test_long_tag_mentions_tag(run_cli):
    code, out, err = run_cli(["add", "--title", "X", "--tags", "a" * 51])
    assert code == 2
    assert "tag" in err.lower()


def test_non_integer_id_mentions_id(run_cli):
    code, out, err = run_cli(["done", "abc"])
    assert code == 2
    assert "id" in err.lower()


def test_unknown_option_exits_2_with_usage(run_cli):
    code, out, err = run_cli(["--unknown-option"])
    assert code == 2
    assert "usage" in err.lower()


def test_invalid_unknown_flag_on_command(run_cli):
    code, out, err = run_cli(["add", "--title", "X", "--bogus"])
    assert code == 2
    assert "usage" in err.lower()


def test_validation_failure_does_not_insert(run_cli, db_path):
    run_cli(["add", "--title", ""])
    conn = sqlite3.connect(db_path)
    try:
        n = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    finally:
        conn.close()
    assert n == 0


def test_error_message_single_line(run_cli):
    code, out, err = run_cli(["add", "--title", ""])
    assert code == 2
    non_empty = [line for line in err.splitlines() if line.strip()]
    assert len(non_empty) == 1
    assert len(non_empty[0]) <= 200
