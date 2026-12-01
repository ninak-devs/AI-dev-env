"""Tests for REQ-4.2: storage failure handling."""


def test_nonexistent_directory_exits_3(tmp_path, monkeypatch, run_cli):
    target = tmp_path / "does-not-exist" / "x.db"
    monkeypatch.setenv("TODO_DB_PATH", str(target))
    code, out, err = run_cli(["list"])
    assert code == 3
    assert str(target) in err
    assert "Traceback" not in err


def test_corrupt_database_exits_3(tmp_path, monkeypatch, run_cli):
    target = tmp_path / "corrupt.db"
    target.write_bytes(b"not a real sqlite database\n" * 50)
    monkeypatch.setenv("TODO_DB_PATH", str(target))
    code, out, err = run_cli(["list"])
    assert code == 3
    assert err.strip()
    assert "Traceback" not in err


def test_corrupt_database_add_also_exits_3(tmp_path, monkeypatch, run_cli):
    target = tmp_path / "corrupt2.db"
    target.write_bytes(b"\x00\x01\x02garbage binary\xff" * 100)
    monkeypatch.setenv("TODO_DB_PATH", str(target))
    code, out, err = run_cli(["add", "--title", "X"])
    assert code == 3
    assert "Traceback" not in err
