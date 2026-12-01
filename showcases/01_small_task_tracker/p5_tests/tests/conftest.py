"""Shared pytest fixtures for the to-do list test suite."""

import pytest

from app.cli import main as cli_main


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "todo.db"
    monkeypatch.setenv("TODO_DB_PATH", str(path))
    return str(path)


@pytest.fixture
def run_cli(db_path, capsys):
    """Invoke the CLI entrypoint and return (exit_code, stdout, stderr)."""

    def _run(argv):
        try:
            code = cli_main(list(argv))
        except SystemExit as exc:
            code = 0 if exc.code is None else exc.code
        out, err = capsys.readouterr()
        return code, out, err

    return _run


@pytest.fixture
def repo(db_path):
    from app.repository import TaskRepository

    return TaskRepository()


@pytest.fixture
def insert_task(repo):
    """Insert a task directly through the repository with explicit attributes."""

    def _insert(title, tags=None, created_at=None, done=False):
        from app.models import Task

        task = Task.create(title, tags=tags)
        if created_at is not None:
            task.createdAt = created_at
        if done:
            task.markDone()
        repo.insert(task)
        return task

    return _insert
