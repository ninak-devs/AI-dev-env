from app.cli import main


def test_cli_init_db(tmp_path, monkeypatch):
    db_path = tmp_path / "cli.db"
    monkeypatch.setenv("DB_PATH", str(db_path))
    assert main(["init-db"]) == 0
    assert db_path.exists()
