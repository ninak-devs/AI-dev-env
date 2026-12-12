import os

import pytest

from app import cli


def test_env_float(monkeypatch):
    monkeypatch.setenv('X', '0.25')
    assert cli._env_float('X', 1.0) == 0.25


def test_env_float_invalid(monkeypatch):
    monkeypatch.setenv('X', 'abc')
    assert cli._env_float('X', 1.0) == 1.0


def test_env_int(monkeypatch):
    monkeypatch.setenv('X', '42')
    assert cli._env_int('X', 1) == 42


def test_env_list(monkeypatch):
    monkeypatch.setenv('X', 'a, b ,c')
    assert cli._env_list('X', []) == ['a', 'b', 'c']


def test_build_uses_env_path(monkeypatch, tmp_path):
    path = str(tmp_path / 'cli.sqlite3')
    monkeypatch.setenv('ALERT_DB_PATH', path)
    db, rules, measurements, alerts, queue = cli.build()
    assert db.db_path == path
    assert os.path.exists(path)
