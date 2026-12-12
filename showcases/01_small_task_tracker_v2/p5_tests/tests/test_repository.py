'''Tests for SqliteTaskRepository (REQ-3.1, REQ-4.2, NFR-3, NFR-6).'''
from __future__ import annotations

import hashlib
import os
import stat

import pytest

from app.models import (
    SearchQuery,
    StorageError,
    Task,
    TaskNotFoundError,
    TaskStatus,
)
from app.repository import SqliteTaskRepository


def test_open_creates_database_file(tmp_path):
    path = tmp_path / 'todo.db'
    repo = SqliteTaskRepository(str(path))
    assert repo.open() is True
    assert path.is_file()


def test_open_is_idempotent(tmp_path):
    repo = SqliteTaskRepository(str(tmp_path / 'todo.db'))
    assert repo.open() is True
    assert repo.open() is True


def test_open_rejects_directory_path(tmp_path):
    directory = tmp_path / 'adir'
    directory.mkdir()
    repo = SqliteTaskRepository(str(directory))
    with pytest.raises(StorageError):
        repo.open()


def test_open_rejects_missing_parent_directory(tmp_path):
    path = tmp_path / 'missing' / 'todo.db'
    repo = SqliteTaskRepository(str(path))
    with pytest.raises(StorageError):
        repo.open()
    assert not path.exists()


def test_open_failure_leaves_existing_file_unchanged(tmp_path, monkeypatch):
    path = tmp_path / 'todo.db'
    repo = SqliteTaskRepository(str(path))
    repo.open()
    repo.save(Task(title='Keep me', description='important'))
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    real_access = os.access

    def fake_access(target, mode, *args, **kwargs):
        if os.fspath(target) == str(path):
            return False
        return real_access(target, mode, *args, **kwargs)

    monkeypatch.setattr(os, 'access', fake_access)

    failing = SqliteTaskRepository(str(path))
    with pytest.raises(StorageError):
        failing.open()

    after = hashlib.sha256(path.read_bytes()).hexdigest()
    assert before == after

    monkeypatch.undo()
    reopened = SqliteTaskRepository(str(path))
    reopened.open()
    assert [t.title for t in reopened.findAll()] == ['Keep me']


def test_operations_before_open_raise_storage_error(tmp_path):
    repo = SqliteTaskRepository(str(tmp_path / 'todo.db'))
    with pytest.raises(StorageError):
        repo.findAll()
    with pytest.raises(StorageError):
        repo.findById(1)
    with pytest.raises(StorageError):
        repo.save(Task(title='x'))
    with pytest.raises(StorageError):
        repo.delete(1)
    with pytest.raises(StorageError):
        repo.search(SearchQuery(text='x'))


def test_find_all_empty(repo):
    assert repo.findAll() == []


def test_save_inserts_and_assigns_id(repo):
    task = repo.save(Task(title='First', description='d'))
    assert task.id == 1
    stored = repo.findAll()
    assert len(stored) == 1
    assert stored[0].title == 'First'
    assert stored[0].description == 'd'
    assert stored[0].status is TaskStatus.Open


def test_save_updates_existing(repo):
    task = repo.save(Task(title='First'))
    task.title = 'Second'
    task.status = TaskStatus.Completed
    repo.save(task)
    stored = repo.findById(task.id)
    assert stored.title == 'Second'
    assert stored.status is TaskStatus.Completed
    assert len(repo.findAll()) == 1


def test_save_update_unknown_id_raises(repo):
    with pytest.raises(TaskNotFoundError):
        repo.save(Task(id=999, title='Ghost'))


def test_save_rejects_non_task(repo):
    with pytest.raises(TypeError):
        repo.save('not a task')


def test_find_by_id_unknown_raises(repo):
    with pytest.raises(TaskNotFoundError):
        repo.findById(123)


def test_delete_removes_task(repo):
    task = repo.save(Task(title='Gone'))
    repo.delete(task.id)
    assert repo.findAll() == []
    with pytest.raises(TaskNotFoundError):
        repo.findById(task.id)


def test_delete_unknown_raises(repo):
    with pytest.raises(TaskNotFoundError):
        repo.delete(5)


def test_search_rejects_non_query(repo):
    with pytest.raises(TypeError):
        repo.search('text')


def test_data_survives_new_repository_instance(tmp_path):
    path = str(tmp_path / 'todo.db')
    first = SqliteTaskRepository(path)
    first.open()
    task = first.save(Task(title='Persisted', description='still here'))

    second = SqliteTaskRepository(path)
    second.open()
    found = second.findById(task.id)
    assert found.title == 'Persisted'
    assert found.description == 'still here'


def test_only_one_database_file_is_created(tmp_path):
    path = tmp_path / 'todo.db'
    repo = SqliteTaskRepository(str(path))
    repo.open()
    repo.save(Task(title='One'))
    repo.save(Task(title='Two'))
    assert sorted(p.name for p in tmp_path.iterdir()) == ['todo.db']


@pytest.mark.skipif(os.name != 'posix', reason='POSIX file permissions only')
def test_database_file_is_private_to_owner(tmp_path):
    path = tmp_path / 'todo.db'
    repo = SqliteTaskRepository(str(path))
    repo.open()
    mode = stat.S_IMODE(os.stat(path).st_mode)
    assert mode == 0o600


def test_repository_rejects_blank_path():
    with pytest.raises(ValueError):
        SqliteTaskRepository('')
