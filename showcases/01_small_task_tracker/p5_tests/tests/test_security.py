"""Tests for NFR-3, NFR-4, and REQ-5.1: security and offline operation."""

import os
import pathlib
import sqlite3
import stat
import sys

import pytest

import app


def _app_dir():
    return pathlib.Path(app.__file__).parent


def test_database_file_permissions_0600(run_cli, db_path):
    if sys.platform.startswith("win"):
        pytest.skip("POSIX permissions only")
    run_cli(["add", "--title", "X"])
    mode = stat.S_IMODE(os.stat(db_path).st_mode)
    assert mode == 0o600


def test_sql_injection_title_stored_verbatim(run_cli, db_path):
    evil = "'; DROP TABLE tasks; --"
    code, out, err = run_cli(["add", "--title", evil])
    assert code == 0
    code, out, err = run_cli(["list"])
    assert code == 0
    assert evil in out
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
    assert "tasks" in tables
    assert "tags" in tables


def test_no_network_client_imports():
    forbidden_tokens = [
        "import requests",
        "import httpx",
        "import aiohttp",
        "import urllib",
        "from urllib",
        "import http",
        "from http",
        "import socket",
        "from socket",
        "import ftplib",
        "import smtplib",
    ]
    for path in _app_dir().glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in forbidden_tokens:
            assert token not in text, f"{token!r} found in {path.name}"


def test_no_user_or_session_tables(run_cli, db_path):
    run_cli(["add", "--title", "X"])
    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0].lower()
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    finally:
        conn.close()
    forbidden = {"users", "user", "accounts", "account", "sessions", "session"}
    assert tables & forbidden == set()
